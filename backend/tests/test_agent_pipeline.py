import io
import os
import sys
from pathlib import Path
import openpyxl
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Ensure backend/app is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ForwarderState  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402


@pytest_asyncio.fixture
async def test_client(tmp_path):
    db_file = tmp_path / "test_freight.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        await get_or_create_settings(db)
        await get_or_create_active_campaign(db)

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_full_bilingual_flow_stage1_to_step4_and_export(test_client: AsyncClient):
    # Legacy multi-turn email test explicitly disables one_shot_outreach_only
    p_set = await test_client.patch("/api/settings", json={"one_shot_outreach_only": False})
    assert p_set.status_code == 200

    # 1. Create forwarder manually
    create_resp = await test_client.post(
        "/api/forwarders",
        json={
            "company_name": "Guangzhou StarPH Logistics",
            "website_url": "https://starph-logistics.example.com",
            "primary_email": "sales@starph-logistics.example.com",
            "whatsapp_number": "+8613800138000",
            "wechat_id": "wx_starph88",
            "queue_outreach": True,
        },
    )
    assert create_resp.status_code == 200
    fwd = create_resp.json()
    fid = fwd["id"]
    assert fwd["state"] == ForwarderState.OUTREACH_QUEUED

    # 2. Trigger initial bilingual outreach (in Dry-Run mode by default)
    out_resp = await test_client.post(f"/api/forwarders/{fid}/trigger-outreach")
    assert out_resp.status_code == 200
    msg = out_resp.json()
    assert msg["status"] == "dry_run"
    assert "Baesa, Quezon City" in msg["body_original"]
    assert "HC Warehouse" not in msg["body_original"]
    assert "双清包税" in msg["body_original"]
    assert "Lighting fixtures" in msg["body_original"]

    # 3. Simulate Stage 1 reply (Chinese + English rates, NO COD -> should flag red on COD but STILL trigger Step 4!)
    stage1_reply = (
        "您好，我们可以承接灯具双清包税(DDP)到马尼拉HC Warehouse。\n"
        "海运散货 LCL: 9,500 PHP/CBM，按实际比例(pro-rata)计费，每周3条柜，海运15-18天。\n"
        "空运 Air: 420 PHP/kg (volumetric divisor /6000)，空运 3-5 days。\n"
        "中国仓库提供免费验货(free inspection)和免费贴易碎标签(fragile tape)。\n"
        "注意：不支持货到付款(no COD)，货物到马尼拉仓库后需先付款后派送。"
    )
    r1 = await test_client.post(
        f"/api/forwarders/{fid}/paste-reply",
        data={"channel": "email", "reply_text": stage1_reply, "auto_respond": "true"},
    )
    assert r1.status_code == 200
    res1 = r1.json()
    assert res1["state"] == ForwarderState.REQUESTING_WAREHOUSE_DETAILS
    assert res1["flags"]["cod"] == "red"
    assert res1["flags"]["ddp"] == "green"
    assert res1["flags"]["free_inspection"] == "green"
    assert res1["flags"]["fragile_tape"] == "green"
    assert res1["auto_sent_message_id"] is not None  # Step 4 auto-sent!

    # 4. Simulate Step 4 reply with China & PH warehouse details + Excel rate card attachment
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Service", "Rate", "Transit"])
    ws.append(["LCL Sea DDP", "9500 PHP/CBM", "15-18 days"])
    buf = io.BytesIO()
    wb.save(buf)

    step4_reply = (
        "China Warehouse: No. 88 Baiyun District Logistics Park, Guangzhou, China (+86 13812345678)\n"
        "PH Warehouse: Binondo / Valenzuela Warehouse, Metro Manila\n"
        "PH Contact Person: Maria Santos\n"
        "PH Contact Number: +63 917 555 0199"
    )
    r2 = await test_client.post(
        f"/api/forwarders/{fid}/paste-reply",
        data={"channel": "email", "reply_text": step4_reply, "auto_respond": "true"},
        files={"attachment": ("rate_card.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r2.status_code == 200
    res2 = r2.json()
    assert res2["state"] == ForwarderState.COMPLETE_FLAGGED
    assert res2["flags"]["warehouses"] == "green"
    assert res2["compliance_score"] >= 75

    # 5. Verify detail endpoint & assisted draft
    detail = (await test_client.get(f"/api/forwarders/{fid}")).json()
    assert detail["quote"]["china_warehouse_address"]
    assert detail["quote"]["ph_warehouse_address"]
    assert detail["quote"]["ph_contact_person"] == "Maria Santos"
    assert detail["quote"]["ph_contact_number"] == "+63 917 555 0199"
    assert len(detail["messages"]) == 4  # initial + reply1 + auto Step4 + reply2

    # 6. Verify Excel & CSV exports work
    xl = await test_client.get("/api/export/excel")
    assert xl.status_code == 200
    assert xl.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert len(xl.content) > 1000

    csv_resp = await test_client.get("/api/export/csv")
    assert csv_resp.status_code == 200
    assert "Guangzhou StarPH Logistics" in csv_resp.text


@pytest.mark.asyncio
async def test_daily_email_cap_guardrail(test_client: AsyncClient):
    # Set daily email limit to 1
    patch_resp = await test_client.patch("/api/settings", json={"daily_email_limit": 1})
    assert patch_resp.status_code == 200

    f1 = (await test_client.post("/api/forwarders", json={"company_name": "CapCo 1", "primary_email": "a@cap1.com", "queue_outreach": True})).json()
    f2 = (await test_client.post("/api/forwarders", json={"company_name": "CapCo 2", "primary_email": "b@cap2.com", "queue_outreach": True})).json()

    ok = await test_client.post(f"/api/forwarders/{f1['id']}/trigger-outreach")
    assert ok.status_code == 200

    blocked = await test_client.post(f"/api/forwarders/{f2['id']}/trigger-outreach")
    assert blocked.status_code == 429
    assert "Daily email send limit reached" in blocked.json()["detail"]


@pytest.mark.asyncio
async def test_csv_import_assisted_draft_and_hard_disqualify(test_client: AsyncClient):
    csv_content = (
        "company_name,email,whatsapp,wechat,telegram\n"
        "Yiwu Express Cargo,,+8613911112222,wx_yiwu99,@yiwucargo\n"
        "NoPH Shipping Co,info@noph.example.com,,,\n"
    ).encode("utf-8")

    imp = await test_client.post(
        "/api/discovery/import",
        data={"auto_queue_outreach": "true"},
        files={"file": ("leads.csv", csv_content, "text/csv")},
    )
    assert imp.status_code == 200
    assert imp.json()["imported"] == 2

    fwds = (await test_client.get("/api/forwarders")).json()
    yiwu = next(f for f in fwds if f["company_name"] == "Yiwu Express Cargo")
    noph = next(f for f in fwds if f["company_name"] == "NoPH Shipping Co")

    assert yiwu["state"] == ForwarderState.ASSISTED_READY
    draft = (await test_client.post(f"/api/forwarders/{yiwu['id']}/assisted-draft")).json()
    assert draft["whatsapp_url"].startswith("https://wa.me/8613911112222")
    assert draft["telegram_url"] == "https://t.me/yiwucargo"
    assert "Baesa, Quezon City" in draft["message_text"]
    assert "HC Warehouse" not in draft["message_text"]

    dq = await test_client.post(
        f"/api/forwarders/{noph['id']}/paste-reply",
        data={"channel": "email", "reply_text": "Sorry, we do not ship to Philippines.", "auto_respond": "true"},
    )
    assert dq.status_code == 200
    assert dq.json()["state"] == ForwarderState.DISQUALIFIED_HARD


@pytest.mark.asyncio
async def test_channel_mode_api_switches_fb_alibaba_and_flags(test_client: AsyncClient, tmp_path: Path, monkeypatch):
    from app.api import settings as settings_api

    master_f = tmp_path / "automation_paused.flag"
    fb_f = tmp_path / "fb_paused.flag"
    ali_f = tmp_path / "alibaba_paused.flag"
    monkeypatch.setattr(settings_api, "PAUSE_FLAG_FILE", master_f)
    monkeypatch.setattr(settings_api, "FB_PAUSE_FLAG_FILE", fb_f)
    monkeypatch.setattr(settings_api, "ALIBABA_PAUSE_FLAG_FILE", ali_f)

    r_fb = await test_client.post("/api/scheduler/channel-mode", json={"mode": "fb_only"})
    assert r_fb.status_code == 200
    assert r_fb.json() == {"automation_paused": False, "fb_enabled": True, "alibaba_enabled": False, "channel_mode": "fb_only"}
    assert not master_f.exists() and not fb_f.exists() and ali_f.exists()

    stats_fb = (await test_client.get("/api/dashboard/stats")).json()
    assert stats_fb["channel_mode"] == "fb_only"
    assert stats_fb["fb_enabled"] is True and stats_fb["alibaba_enabled"] is False

    r_ali = await test_client.post("/api/scheduler/channel-mode", json={"mode": "alibaba_only"})
    assert r_ali.status_code == 200
    assert r_ali.json()["channel_mode"] == "alibaba_only"
    assert not master_f.exists() and fb_f.exists() and not ali_f.exists()

    r_both = await test_client.post("/api/scheduler/channel-mode", json={"mode": "both"})
    assert r_both.status_code == 200
    assert r_both.json()["channel_mode"] == "both"
    assert not master_f.exists() and not fb_f.exists() and not ali_f.exists()

    r_pause = await test_client.post("/api/scheduler/channel-mode", json={"mode": "paused"})
    assert r_pause.status_code == 200
    assert r_pause.json()["channel_mode"] == "paused"
    assert master_f.exists()

