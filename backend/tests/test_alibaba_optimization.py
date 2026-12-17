"""Unit & integration tests for Alibaba Human-Grade Air+LCL Optimization & 24/7 Flight Recorder."""
import json
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BACKEND_DIR.parent / "scripts"
for p in (str(BACKEND_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from alibaba_harvester import (  # noqa: E402
    extract_alibaba_shop_key,
    normalize_alibaba_store_url,
    parse_alibaba_trust_signals,
    strip_fcl_modes,
)
from alibaba_human import build_alibaba_store_urls, scrape_alibaba_store_contacts  # noqa: E402
from alibaba_watcher import extract_contacts_from_text  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402
from flight_recorder import (  # noqa: E402
    append_obsidian_flight_digest,
    load_recent_flight_events,
    record_flight_event,
    reset_channel_streak,
)


@pytest_asyncio.fixture
async def opt_client(tmp_path):
    db_file = tmp_path / "test_ali_opt.db"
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


def test_alibaba_storefront_dedupe_fcl_strip_and_human_vetting():
    assert extract_alibaba_shop_key("https://tworthy.en.alibaba.com/product/12345.html") == "shop:tworthy"
    assert extract_alibaba_shop_key("https://tworthy.en.alibaba.com/company_profile.html") == "shop:tworthy"
    assert normalize_alibaba_store_url("https://tworthy.en.alibaba.com/contactinfo.html?foo=1") == (
        "https://tworthy.en.alibaba.com/company_profile.html"
    )
    assert build_alibaba_store_urls("https://tworthy.en.alibaba.com/company_profile.html") == (
        "https://tworthy.en.alibaba.com/",
        "https://tworthy.en.alibaba.com/contactinfo.html",
    )

    assert strip_fcl_modes("lcl,fcl") == "lcl"
    assert strip_fcl_modes("air,lcl,fcl") == "air,lcl"
    assert strip_fcl_modes("fcl", fallback="air") == "air"

    good = parse_alibaba_trust_signals("Verified Supplier · Trade Assurance · 5 yrs · 4.8/5 · <=2h response · Guangzhou")
    assert good["passes_human_vetting"] is True
    assert good["verified"] is True
    assert good["trade_assurance"] is True
    assert good["rating"] == 4.8
    assert good["resp_hours"] == 2
    assert good["hub"] == "Guangzhou"

    bad_rating = parse_alibaba_trust_signals("Verified Supplier · 3 yrs · 3.6/5 · Shenzhen")
    assert bad_rating["passes_human_vetting"] is False

    unverified_new = parse_alibaba_trust_signals("1 yr · new seller")
    assert unverified_new["passes_human_vetting"] is False


def test_alibaba_contact_scraping_captures_viber_whatsapp_and_contactinfo():
    # Chat reply contact extraction includes Viber + E.164 WhatsApp
    chat_txt = "Hi sir! Reach me on WhatsApp: +86 138 0013 8888 or Viber: 0917-555-2233. Email: air@gzcargo.cn"
    got = extract_contacts_from_text(chat_txt)
    assert got["whatsapp_number"] == "+8613800138888"
    assert got["viber_number"] == "+639175552233"
    assert got["primary_email"] == "air@gzcargo.cn"

    # Simulated Playwright page for company_profile -> /contactinfo.html fallback
    class FakePage:
        def __init__(self):
            self.url = "https://gzair.en.alibaba.com/company_profile.html"
            self.visited = []

        def evaluate(self, _script):
            if "contactinfo" in self.url:
                return {
                    "text": "Contact Person: Amy\nWhatsApp/Viber: 0918 777 6655\nWeChat: gzair88",
                    "links": ["https://wa.me/639187776655"],
                }
            return {"text": "Guangzhou Air Freight DDP to Manila", "links": []}

        def goto(self, u, **_kwargs):
            self.visited.append(u)
            self.url = u

        def wait_for_timeout(self, _ms):
            pass

    pg = FakePage()
    res = scrape_alibaba_store_contacts(pg, pg.url, check_contactinfo=True)
    assert "https://gzair.en.alibaba.com/contactinfo.html" in pg.visited
    assert res["whatsapp_number"] == "+639187776655"
    assert res["viber_number"] == "+639187776655"
    assert res["wechat_id"] == "gzair88"


@pytest.mark.asyncio
async def test_review_draft_critic_endpoint_blocks_hc_and_qc_abbreviation(opt_client: AsyncClient):
    fwd = (
        await opt_client.post(
            "/api/forwarders",
            json={
                "company_name": "Shenzhen AirLink Logistics Co., Ltd.",
                "website_url": "https://airlink.en.alibaba.com/company_profile.html",
                "queue_outreach": False,
            },
        )
    ).json()

    # Bad draft mentioning HC and bare 'QC' on Alibaba -> Layer-1 rejects cleanly
    bad = (
        await opt_client.post(
            f"/api/forwarders/{fwd['id']}/review-draft",
            json={
                "draft": "Please quote DDP Airfreight to HC warehouse in QC.",
                "inbound": "Where is your destination?",
                "channel": "alibaba",
            },
        )
    ).json()
    assert bad["passed"] is False
    assert "mentions_HC" in bad["issues"]
    assert "abbreviated_QC_on_alibaba" in bad["issues"]

    # Clean natural B2B English draft -> passes!
    good = (
        await opt_client.post(
            f"/api/forwarders/{fwd['id']}/review-draft",
            json={
                "draft": "Our destination is Baesa, Quezon City, Metro Manila 1106, Philippines. Could you share your all-in DDP Air Freight rate per kg (with volumetric divisor) and LCL sea rate per CBM?",
                "inbound": "Where is your destination?",
                "channel": "alibaba",
            },
        )
    ).json()
    assert good["passed"] is True
    assert good["issues"] == []


def test_flight_recorder_streaks_alerts_and_obsidian_digest(tmp_path):
    shots_dir = tmp_path / "debug_shots"
    obs_log = tmp_path / "Flight Recorder Log.md"
    alerts: list[tuple[str, str]] = []

    def fake_alert(_api, title, detail):
        alerts.append((title, detail))
        return True

    # 2 non-critical failures -> no alert yet (threshold=3)
    e1 = record_flight_event(
        channel="alibaba",
        job="alibaba_chatter",
        event="no_composer",
        detail="Composer missing on #89",
        forwarder_id=89,
        company_name="Wingspeed",
        shots_dir=shots_dir,
        streak_threshold=3,
        alert_fn=fake_alert,
    )
    e2 = record_flight_event(
        channel="alibaba",
        job="alibaba_chatter",
        event="no_composer",
        detail="Composer missing on #90",
        forwarder_id=90,
        shots_dir=shots_dir,
        streak_threshold=3,
        alert_fn=fake_alert,
    )
    assert e1["streak"] == 1 and e1["alert_sent"] is False
    assert e2["streak"] == 2 and e2["alert_sent"] is False
    assert len(alerts) == 0

    # 3rd consecutive failure -> triggers Telegram critical alert!
    e3 = record_flight_event(
        channel="alibaba",
        job="alibaba_chatter",
        event="no_composer",
        detail="Composer missing on #91",
        forwarder_id=91,
        shots_dir=shots_dir,
        streak_threshold=3,
        alert_fn=fake_alert,
    )
    assert e3["streak"] == 3 and e3["alert_sent"] is True
    assert len(alerts) == 1

    # Reset clears streak
    reset_channel_streak("alibaba", state_path=shots_dir / "streak_state.json")
    e_crit = record_flight_event(
        channel="alibaba",
        job="alibaba_watcher",
        event="gate_hit",
        detail="CAPTCHA slider shown",
        shots_dir=shots_dir,
        streak_threshold=3,
        alert_fn=fake_alert,
    )
    assert e_crit["streak"] == 1
    assert e_crit["alert_sent"] is True  # critical event always alerts immediately!
    assert len(alerts) == 2

    recent = load_recent_flight_events(jsonl_path=shots_dir / "flight_recorder.jsonl", hours=24)
    assert len(recent) == 4

    out_md = append_obsidian_flight_digest(jsonl_path=shots_dir / "flight_recorder.jsonl", obsidian_path=obs_log)
    assert out_md.exists()
    content = out_md.read_text(encoding="utf-8")
    assert "24/7 Chrome Flight Recorder Log" in content
    assert "alibaba:no_composer" in content
    assert "alibaba:gate_hit" in content
