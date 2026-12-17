"""Unit & integration tests for Full Polish: Deep FB WA/Viber/Phone extraction, badges, filters, delivery check, active hours, Excel contacts tab, and daily SQLite backup."""
import io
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

from alibaba_harvester import is_valid_alibaba_forwarder  # noqa: E402
from app.database import Base, backup_sqlite_daily, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402
from app.services.exporter import CONTACTS_EXPORT_COLUMNS, EXPORT_COLUMNS, generate_excel_bytes  # noqa: E402
from fb_auto_chatter import STAGE1_DM_VARIANTS, verify_fb_message_sent  # noqa: E402
from fb_contacts import build_fb_about_contact_url, parse_contacts_from_text_and_links  # noqa: E402
from fb_human import NON_FREIGHT_RED_FLAGS  # noqa: E402
from fb_safety import is_within_active_hours, validate_outbound_reply  # noqa: E402


@pytest_asyncio.fixture
async def polish_client(tmp_path):
    db_file = tmp_path / "test_polish.db"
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


def test_parse_contacts_separates_whatsapp_viber_phone_and_china_numbers():
    # 1. Combined 'WhatsApp/Viber' populates BOTH whatsapp_number and viber_number
    txt_both = (
        "KingLogistics China to PH Air & Sea DDP!\n"
        "WhatsApp/Viber: 0999-302-8907\n"
        "China Warehouse Contact: +86 134 5037 3568\n"
        "WeChat: kinglog88\n"
        "Email: sales@kinglogistics.ph"
    )
    res = parse_contacts_from_text_and_links(txt_both)
    assert res["whatsapp_number"] == "+639993028907"
    assert res["viber_number"] == "+639993028907"
    assert "+8613450373568" in res["phone_numbers"]
    assert res["wechat_id"] == "kinglog88"
    assert res["primary_email"] == "sales@kinglogistics.ph"

    # 2. Separate WhatsApp link + separate Viber label + unlabeled phone
    txt_sep = "Call us at 0917 888 4455 or Viber: +63 918 222 3344. China office: +86 13800138999"
    links = ["https://l.facebook.com/l.php?u=https%3A%2F%2Fwa.me%2F8613800138999"]
    res2 = parse_contacts_from_text_and_links(txt_sep, links)
    assert res2["whatsapp_number"] == "+8613800138999"
    assert res2["viber_number"] == "+639182223344"
    assert "+639178884455" in res2["phone_numbers"]

    # 3. Unlabeled phone only -> goes to phone_numbers, does NOT falsely invent Viber or WhatsApp
    res3 = parse_contacts_from_text_and_links("Contact: 0915 444 7788 · PHP 7,200/CBM")
    assert "viber_number" not in res3
    assert "whatsapp_number" not in res3
    assert res3["phone_numbers"] == ["+639154447788"]

    # 4. About Contact Info URL builder skips groups/posts and handles profile.php vs vanity URLs
    assert build_fb_about_contact_url("https://www.facebook.com/KingLogisticsPH/") == "https://www.facebook.com/KingLogisticsPH/about_contact_and_basic_info"
    assert build_fb_about_contact_url("https://www.facebook.com/profile.php?id=61592233241438&sk=photos") == "https://www.facebook.com/profile.php?id=61592233241438&sk=about_contact_and_basic_info"
    assert build_fb_about_contact_url("https://www.facebook.com/groups/575245383668298/") is None


@pytest.mark.asyncio
async def test_viber_crud_duplicate_guard_and_outreach_badges(polish_client: AsyncClient):
    # 1. Create lead with Viber & Phone only (no outbound message) -> badge = wa_viber_only
    f1 = (
        await polish_client.post(
            "/api/forwarders",
            json={
                "company_name": "ViberOnly Air Cargo PH",
                "website_url": "https://www.facebook.com/viberonlyair",
                "viber_number": "+639175551234",
                "phone_numbers": ["+639175551234", "+8613922223333"],
                "queue_outreach": False,
            },
        )
    ).json()
    assert f1["viber_number"] == "+639175551234"
    assert f1["phone_numbers"] == ["+639175551234", "+8613922223333"]
    assert f1["outreach_badge"] == "wa_viber_only"

    # 2. Mark as assisted sent -> badge flips to sent_1shot, outbound_message_count = 1
    await polish_client.post(
        f"/api/forwarders/{f1['id']}/mark-assisted-sent",
        data={"channel": "facebook", "body": "Hi! Airfreight & LCL inquiry"},
    )
    f1_after = (await polish_client.get(f"/api/forwarders/{f1['id']}")).json()
    assert f1_after["outbound_message_count"] == 1
    assert f1_after["outreach_badge"] == "sent_1shot"

    # 3. Duplicate lead sharing the exact same Viber number -> blocked by /can-contact!
    f_dup = (
        await polish_client.post(
            "/api/forwarders",
            json={
                "company_name": "Different Name Same Viber Cargo",
                "viber_number": "0917-555-1234",
                "queue_outreach": False,
            },
        )
    ).json()
    cc = (await polish_client.get(f"/api/forwarders/{f_dup['id']}/can-contact")).json()
    assert cc["can_contact"] is False
    assert cc["duplicate_id"] == f1["id"]

    # 4. Scraped FB Group post (inbound only, 0 outbound messages) -> badge = scraped_only (NEVER sent_1shot!)
    f_post = (
        await polish_client.post(
            "/api/forwarders",
            json={"company_name": "Personal Promoter Post Only", "queue_outreach": False},
        )
    ).json()
    await polish_client.post(
        f"/api/forwarders/{f_post['id']}/paste-reply",
        data={"channel": "facebook", "reply_text": "Sea Freight PHP 7500/CBM Guangzhou to Manila", "auto_respond": "false"},
    )
    f_post_after = (await polish_client.get(f"/api/forwarders/{f_post['id']}")).json()
    assert f_post_after["outbound_message_count"] == 0
    assert f_post_after["outreach_badge"] == "scraped_only"

    # 5. Workmate existing chat detected in browser -> badge = workmate_existing
    f_wm = (
        await polish_client.post(
            "/api/forwarders",
            json={"company_name": "Workmate Existing Chat Co", "queue_outreach": False},
        )
    ).json()
    await polish_client.post(
        f"/api/forwarders/{f_wm['id']}/mark-already-contacted",
        json={"reason": "prior_article_by_you", "channel": "facebook"},
    )
    f_wm_after = (await polish_client.get(f"/api/forwarders/{f_wm['id']}")).json()
    assert f_wm_after["outreach_badge"] == "workmate_existing"

    # 6. Active Hours settings update
    s_upd = (await polish_client.patch("/api/settings", json={"active_hours_start": 19, "active_hours_end": 7})).json()
    assert s_upd["active_hours_start"] == 19
    assert s_upd["active_hours_end"] == 7


def test_excel_includes_viber_column_and_contacts_ready_tab():
    fwd = SimpleNamespace(
        company_name="FastAir Manila Forwarder",
        source="facebook",
        state="INITIAL_SENT",
        google_rating=None,
        google_reviews_count=None,
        maps_address=None,
        primary_email="air@fastair.ph",
        phone_numbers_json='["+639171112222"]',
        whatsapp_number="+639171112222",
        viber_number="+639189998888",
        wechat_id="fastair_wx",
        telegram_handle=None,
        website_url="https://www.facebook.com/fastairmanila",
        quote=None,
        messages=[],
    )
    raw = generate_excel_bytes([fwd])
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    assert "Executive Overview" in wb.sheetnames
    assert "Active Forwarder Comparison" in wb.sheetnames
    assert "Contacts Ready (WA & Viber)" in wb.sheetnames

    ws1 = wb["Active Forwarder Comparison"]
    assert [ws1.cell(3, i).value for i in range(1, len(EXPORT_COLUMNS) + 1)] == EXPORT_COLUMNS
    viber_col = EXPORT_COLUMNS.index("Viber") + 1
    assert ws1.cell(4, viber_col).value == "+639189998888"

    ws2 = wb["Contacts Ready (WA & Viber)"]
    assert [ws2.cell(3, i).value for i in range(1, len(CONTACTS_EXPORT_COLUMNS) + 1)] == CONTACTS_EXPORT_COLUMNS
    assert ws2.cell(4, 1).value == "FastAir Manila Forwarder"
    wa_col = CONTACTS_EXPORT_COLUMNS.index("WhatsApp") + 1
    vb_col = CONTACTS_EXPORT_COLUMNS.index("Viber") + 1
    assert ws2.cell(4, wa_col).value == "+639171112222"
    assert ws2.cell(4, vb_col).value == "+639189998888"


def test_non_forwarder_desiccant_filter_delivery_check_active_hours_and_backup(tmp_path):
    # 1. Product-factory filter catches Cargo Dry Desiccant
    assert any(flag in "shenzhen cargo dry desiccant co.,ltd" for flag in NON_FREIGHT_RED_FLAGS)
    assert is_valid_alibaba_forwarder("Shenzhen Cargo Dry Desiccant Co.,Ltd", "Moisture absorber container dry bag") is False
    assert is_valid_alibaba_forwarder("Guangzhou Direct Air Cargo Logistics Co., Ltd.", "China to Philippines DDP air freight") is True

    # 2. FB post-send delivery verification rejects stuck unsent text, accepts cleared composer
    msg = "Hi! Looking for China-to-Manila DDP Air Freight and LCL rates."
    assert verify_fb_message_sent(msg, (False, "clean_empty_chat"), msg) is False
    assert verify_fb_message_sent("", (False, "clean_empty_chat"), msg) is True
    assert verify_fb_message_sent("Aa", (True, "prior_article_by_you"), msg) is True

    # 3. Active hours (daytime + overnight wrap)
    assert is_within_active_hours(9, 20, 14) is True
    assert is_within_active_hours(9, 20, 22) is False
    assert is_within_active_hours(20, 6, 23) is True
    assert is_within_active_hours(20, 6, 3) is True
    assert is_within_active_hours(20, 6, 12) is False

    # 4. All 1-shot FB variants mention Viber and pass outbound sanity gate
    for v in STAGE1_DM_VARIANTS:
        assert "viber" in v.lower()
        ok, why = validate_outbound_reply(v, "Test Forwarder", "")
        assert ok, f"Variant failed gate: {why}"

    # 5. Daily SQLite online backup creates readable backup and prunes stale files
    db_path = tmp_path / "freight_agent.db"
    c = sqlite3.connect(str(db_path))
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    c.execute("INSERT INTO t VALUES (1)")
    c.commit()
    c.close()
    backups_dir = tmp_path / "backups"
    backups_dir.mkdir()
    for d in ("2026-01-01", "2026-01-02", "2026-01-03"):
        (backups_dir / f"freight_agent_{d}.db").write_bytes(b"old")
    created = backup_sqlite_daily(db_path, retain_days=2)
    assert created is not None and created.exists()
    remaining = sorted(backups_dir.glob("freight_agent_*.db"))
    assert len(remaining) == 2
    chk = sqlite3.connect(str(created))
    assert chk.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1
    chk.close()
