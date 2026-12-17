"""Tests for WhatsApp Web One-Shot Outreach, Deterministic FB Proof, Multi-Source Viber Capture, Backfill & Executive Excel Export."""
import io
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BACKEND_DIR.parent / "scripts"
for p in (str(BACKEND_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.api.serializers import infer_platform  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402
from app.services.discovery import _parse_contacts_from_html  # noqa: E402
from app.services.exporter import CONTACTS_EXPORT_COLUMNS, EXPORT_COLUMNS, generate_excel_bytes  # noqa: E402
from backfill_contacts_and_urls import backfill_db  # noqa: E402
from wa_chatter import (  # noqa: E402
    WA_ONESHOT_TEMPLATES,
    build_wa_oneshot_message,
    collect_candidate_numbers,
    is_wa_eligible,
    phone_to_wa_digits,
)


@pytest_asyncio.fixture
async def wa_client(tmp_path):
    db_file = tmp_path / "test_wa.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal as _dummy:  # pragma: no cover
        pass


@pytest_asyncio.fixture
async def api_client(tmp_path):
    db_file = tmp_path / "test_wa_api.db"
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


def test_wa_number_collection_eligibility_and_oneshot_templates():
    fwd = {
        "id": 10,
        "company_name": "Manila Direct Air Cargo",
        "state": "INITIAL_SENT",  # 0-hr parallel reach allowed even if already INITIAL_SENT on FB!
        "last_reply_at": None,
        "wa_status": None,
        "whatsapp_number": "0917-555-8899",
        "viber_number": "+63 917 555 8899",  # duplicate of WA -> deduped
        "phone_numbers": ["+86 138 0013 8000", "(02) 8123-4567"],  # PH landline excluded for WA
    }
    nums = collect_candidate_numbers(fwd)
    assert nums == ["+639175558899", "+8613800138000"]
    assert phone_to_wa_digits("+639175558899") == "639175558899"
    assert phone_to_wa_digits("+63281234567") == ""

    empty_state = {"sent_phones": [], "already_chatted_phones": [], "invalid_phones": [], "sent_forwarder_ids": []}
    assert is_wa_eligible(fwd, empty_state) is True

    # Global normalized-phone dedupe blocks re-messaging the same number
    blocked_state = {
        "sent_phones": ["+639175558899", "+8613800138000"],
        "already_chatted_phones": [],
        "invalid_phones": [],
        "sent_forwarder_ids": [],
    }
    assert is_wa_eligible(fwd, blocked_state) is False

    # Excluded states & terminal wa_status
    assert is_wa_eligible({**fwd, "state": "DISQUALIFIED_HARD"}, empty_state) is False
    assert is_wa_eligible({**fwd, "state": "COMPLETE_FLAGGED"}, empty_state) is False
    assert is_wa_eligible({**fwd, "last_reply_at": "2026-12-17T01:00:00Z"}, empty_state) is False
    assert is_wa_eligible({**fwd, "wa_status": "sent"}, empty_state) is False
    assert is_wa_eligible({**fwd, "wa_status": "not_on_whatsapp"}, empty_state) is False
    assert is_wa_eligible({**fwd, "wa_status": "already_chatted"}, empty_state) is False

    # All 5 rotating English Air+LCL templates must exclude FCL & HC
    seen_texts = set()
    for i in range(len(WA_ONESHOT_TEMPLATES)):
        txt = build_wa_oneshot_message("Manila Direct Air Cargo", variant_idx=i)
        low = txt.lower()
        assert "air freight" in low
        assert "lcl" in low
        assert "fcl" not in low
        assert "20ft" not in low and "40ft" not in low
        assert " hc " not in f" {low} "
        seen_texts.add(txt)
    assert len(seen_texts) == len(WA_ONESHOT_TEMPLATES)


def test_website_html_parser_captures_viber_links_and_text():
    html = """
    <html><head><title>Cebu Air Cargo</title></head><body>
      <a href="viber://chat?number=%2B639178889999">Chat on Viber</a>
      <a href="https://wa.me/8613900001111">WhatsApp</a>
      <p>Email: sales@cebuair.ph</p>
    </body></html>
    """
    info = _parse_contacts_from_html(html, "https://cebuair.ph")
    assert info["viber"] == "+639178889999"
    assert info["whatsapp"] == "8613900001111"
    assert "sales@cebuair.ph" in info["emails"]


@pytest.mark.asyncio
async def test_wa_settings_fb_proof_and_wa_status_endpoints(api_client: AsyncClient):
    s = (
        await api_client.patch(
            "/api/settings",
            json={"wa_outreach_enabled": True, "wa_daily_limit": 15, "wa_min_delay_sec": 60, "wa_max_delay_sec": 120},
        )
    ).json()
    assert s["wa_outreach_enabled"] is True
    assert s["wa_daily_limit"] == 15

    f_ali = (
        await api_client.post(
            "/api/forwarders",
            json={
                "company_name": "Shenzhen SkyBridge Logistics Co., Ltd.",
                "website_url": "https://skybridge.en.alibaba.com/company_profile.html",
                "whatsapp_number": "+8613811112222",
                "queue_outreach": False,
            },
        )
    ).json()
    assert f_ali["platform"] == "Alibaba"

    f_fb = (
        await api_client.post(
            "/api/forwarders",
            json={
                "company_name": "Pinoy Air Express",
                "website_url": "https://www.facebook.com/profile.php?id=61599999999999",
                "viber_number": "+639185554444",
                "queue_outreach": False,
            },
        )
    ).json()
    assert f_fb["platform"] == "Facebook"

    patched = (
        await api_client.patch(
            f"/api/forwarders/{f_fb['id']}",
            json={
                "fb_outreach_status": "NO_MESSAGE_BUTTON",
                "fb_outreach_reason": "Opened FB page; observed WhatsApp button only",
                "wa_status": "sent",
                "wa_sent_number": "+639185554444",
            },
        )
    ).json()
    assert patched["fb_outreach_status"] == "NO_MESSAGE_BUTTON"
    assert patched["wa_status"] == "sent"
    assert patched["fb_outreach_checked_at"] is not None
    assert patched["wa_last_checked_at"] is not None

    st = (await api_client.get("/api/discovery/wa-status")).json()
    assert st["wa_outreach_enabled"] is True
    assert st["wa_daily_limit"] == 15
    assert st["sent_total"] == 1
    assert st["eligible_queue"] == 1  # f_ali is eligible!


def test_executive_excel_workbook_design_formulas_and_hyperlinks():
    q = SimpleNamespace(
        compliance_score=82,
        lcl_currency="PHP",
        lcl_rate_per_cbm="6800",
        lcl_min_cbm="0.5",
        lcl_pro_rata_status="yes",
        air_currency="PHP",
        air_rate_per_kg="380",
        air_volumetric_divisor="6000",
        lcl_transit_days="14-18",
        air_transit_days="3-5",
        free_inspection_status="yes",
        free_inspection_notes="Included",
        fragile_tape_status="yes",
        ddp_to_hc_status="yes",
        cod_delivery_first_status="yes",
        china_warehouse_address="Baiyun, Guangzhou",
        china_contact_person="Mei",
        china_contact_number="+8613800001111",
        ph_warehouse_address="Valenzuela",
        ph_contact_person="Ana",
        ph_contact_number="+639171112222",
        ai_summary_en="Strong Air + LCL DDP forwarder.",
        flags_json='{"lcl_price_target":"green","ddp":"green","cod":"green"}',
    )
    f_fb = SimpleNamespace(
        company_name="Guangzhou Manila Express",
        source="manual",
        state="COMPLETE_QUALIFIED",
        website_url="https://www.facebook.com/profile.php?id=61591111111111",
        primary_email="ops@gzmnl.com",
        phone_numbers_json='["+639171112222"]',
        whatsapp_number="+639171112222",
        viber_number="+639189998888",
        wechat_id="gzmnl88",
        fb_page_id="61591111111111",
        fb_thread_id="61591111111111",
        fb_outreach_status="NO_MESSAGE_BUTTON",
        fb_outreach_reason="Opened FB page; WhatsApp button only",
        wa_status="sent",
        notes="",
        quote=q,
        messages=[],
    )
    f_ali = SimpleNamespace(
        company_name="Shenzhen TopAir Logistics",
        source="manual",
        state="DISCOVERED",
        website_url="https://topair.en.alibaba.com/company_profile.html",
        primary_email=None,
        phone_numbers_json="[]",
        whatsapp_number="+8613822223333",
        viber_number=None,
        wechat_id=None,
        fb_page_id=None,
        fb_thread_id=None,
        fb_outreach_status=None,
        fb_outreach_reason=None,
        wa_status=None,
        notes="",
        quote=None,
        messages=[],
    )
    f_excl = SimpleNamespace(
        company_name="Shenzhen Cargo Dry Desiccant Co.,Ltd",
        source="manual",
        state="DISQUALIFIED_HARD",
        website_url="https://www.facebook.com/profile.php?id=61569660344506",
        primary_email="x@y.com",
        phone_numbers_json="[]",
        whatsapp_number=None,
        viber_number=None,
        notes="Non-forwarder desiccant factory",
        quote=None,
        messages=[],
    )

    wb = openpyxl.load_workbook(io.BytesIO(generate_excel_bytes([f_fb, f_ali, f_excl])))
    assert wb.sheetnames == [
        "Executive Overview",
        "Active Forwarder Comparison",
        "Contacts Ready (WA & Viber)",
        "Excluded or Disqualified",
    ]
    assert wb.calculation.fullCalcOnLoad is True

    # Overview has live KPI formulas & top shortlist
    ws_ov = wb["Executive Overview"]
    assert str(ws_ov["A5"].value).startswith("=COUNTA(")
    assert ws_ov["A17"].value == "Guangzhou Manila Express"

    # Active Comparison has Platform inference (Alibaba vs Facebook), clickable hyperlinks, FB Proof, WA Status
    ws_act = wb["Active Forwarder Comparison"]
    plat_col = EXPORT_COLUMNS.index("Platform") + 1
    link_col = EXPORT_COLUMNS.index("Direct Page / Store Link") + 1
    fb_col = EXPORT_COLUMNS.index("FB Chat Status") + 1
    wa_st_col = EXPORT_COLUMNS.index("WA Status") + 1

    assert ws_act.cell(4, 1).value == "Guangzhou Manila Express"
    assert ws_act.cell(4, plat_col).value == "Facebook"
    assert ws_act.cell(4, link_col).hyperlink.target == "https://www.facebook.com/profile.php?id=61591111111111"
    assert ws_act.cell(4, fb_col).value == "No Message Button"
    assert ws_act.cell(4, wa_st_col).value == "WA Sent"

    assert ws_act.cell(5, 1).value == "Shenzhen TopAir Logistics"
    assert ws_act.cell(5, plat_col).value == "Alibaba"
    assert ws_act.cell(5, fb_col).value == "N/A (Alibaba)"
    assert ws_act.cell(5, wa_st_col).value == "Pending WA"

    # Contacts Ready has clickable wa.me and viber:// links
    ws_ct = wb["Contacts Ready (WA & Viber)"]
    wa_col = CONTACTS_EXPORT_COLUMNS.index("WhatsApp") + 1
    vb_col = CONTACTS_EXPORT_COLUMNS.index("Viber") + 1
    assert ws_ct.cell(4, wa_col).hyperlink.target == "https://wa.me/639171112222"
    assert ws_ct.cell(4, vb_col).hyperlink.target == "viber://chat?number=%2B639189998888"


def test_backfill_db_deterministic_fb_proof_and_viber(tmp_path):
    db_file = tmp_path / "bf.db"
    st_file = tmp_path / "fb_freight_state.json"
    st_file.write_text(json.dumps({"skipped_no_message_ids": [2]}), encoding="utf-8")

    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """CREATE TABLE forwarders (
            id INTEGER PRIMARY KEY, company_name TEXT, website_url TEXT, source TEXT,
            state TEXT, primary_email TEXT, whatsapp_number TEXT, phone_numbers_json TEXT, notes TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE messages (
            id INTEGER PRIMARY KEY, forwarder_id INTEGER, channel TEXT, direction TEXT,
            body_original TEXT, body_english TEXT, created_at TEXT
        )"""
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (1, 'Issay Trixie Chen (China-Philippines sea freight promoter)', NULL, 'manual', 'DISCOVERED', NULL, NULL, '[]', 'FB post https://www.facebook.com/groups/123/posts/456 Viber: 0917-222-3333')"
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (2, 'Leizi Logistics Cebu', 'https://www.facebook.com/leizilogisticscebu', 'manual', 'ASSISTED_READY', NULL, '09953813102', '[]', '')"
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (3, 'Shenzhen Cargo Dry Desiccant Co.,Ltd', 'https://www.facebook.com/profile.php?id=61569660344506', 'manual', 'INITIAL_SENT', NULL, NULL, '[]', '')"
    )
    conn.commit()
    conn.close()

    res = backfill_db(db_file, fb_state_path=st_file, dry_run=False)
    assert res["viber_found"] == 1
    assert res["wa_normalized"] == 1
    assert res["urls_recovered"] == 1
    assert res["names_cleaned"] == 1
    assert res["legacy_disqualified"] == 1

    conn = sqlite3.connect(str(db_file))
    r1 = conn.execute("SELECT company_name, website_url, viber_number, fb_outreach_status FROM forwarders WHERE id=1").fetchone()
    r2 = conn.execute("SELECT whatsapp_number, fb_outreach_status FROM forwarders WHERE id=2").fetchone()
    r3 = conn.execute("SELECT state FROM forwarders WHERE id=3").fetchone()
    conn.close()

    assert r1 == ("Issay Trixie Chen", "https://www.facebook.com/groups/123/posts/456", "+639172223333", "NO_FB_PAGE_URL")
    assert r2 == ("+639953813102", "NO_MESSAGE_BUTTON")
    assert r3 == ("DISQUALIFIED_HARD",)
    assert infer_platform("https://abc.en.alibaba.com/company_profile.html", "manual") == "Alibaba"
