"""Unit & integration tests for Air + LCL One-Shot Outreach & Shared-Account Workmate Safety."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BACKEND_DIR.parent / "scripts"
for p in (str(BACKEND_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Forwarder, ForwarderState, Message  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402
from app.services.chat_reviewer import deterministic_review  # noqa: E402
import alibaba_chatter  # noqa: E402
import alibaba_watcher  # noqa: E402
import fb_messenger_watcher  # noqa: E402
from alibaba_chatter import run_alibaba_followup  # noqa: E402
from alibaba_human import has_prior_alibaba_outbound  # noqa: E402
from alibaba_watcher import run_watcher as run_alibaba_watcher  # noqa: E402
from fb_auto_chatter import STAGE1_DM_VARIANTS, detect_prior_fb_outbound_from_snapshot  # noqa: E402
from fb_messenger_watcher import run_watcher as run_fb_watcher  # noqa: E402
from fb_nudge import run_48h_nudges  # noqa: E402
from fb_safety import validate_outbound_reply  # noqa: E402
from idle_worker import decide_idle_action  # noqa: E402
from sync_existing_chats_blocklist import match_and_sync_sidebar_entries  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_live_logs(tmp_path, monkeypatch):
    """Prevent unit tests from appending to production data/*_live.log files."""
    for mod in (alibaba_chatter, alibaba_watcher, fb_messenger_watcher):
        monkeypatch.setattr(mod, "LIVE_LOG_FILE", tmp_path / f"{mod.__name__}.log")


@pytest_asyncio.fixture
async def one_shot_env(tmp_path):
    db_file = tmp_path / "test_one_shot.db"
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
        yield client, SessionLocal
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_default_settings_enable_one_shot_and_disable_inbox_watchers(one_shot_env):
    client, _ = one_shot_env
    s = (await client.get("/api/settings")).json()
    assert s["one_shot_outreach_only"] is True
    assert s["inbox_watcher_enabled"] is False


@pytest.mark.asyncio
async def test_can_contact_blocks_outbound_message_duplicates_and_mark_already_contacted(one_shot_env):
    client, SessionLocal = one_shot_env

    # 1. Fresh forwarder -> allowed
    f1 = (
        await client.post(
            "/api/forwarders",
            json={
                "company_name": "AirSpeed Guangzhou Cargo",
                "website_url": "https://www.facebook.com/airspeedgz/?ref=page_internal",
                "primary_email": "quote@airspeedgz.example.com",
                "whatsapp_number": "+86 138-1111-2222",
                "wechat_id": "airspeed_wx",
                "fb_page_id": "1000888777666",
                "queue_outreach": False,
            },
        )
    ).json()
    cc1 = (await client.get(f"/api/forwarders/{f1['id']}/can-contact")).json()
    assert cc1["can_contact"] is True

    # 2. Forwarder with an outbound Message even if last_contacted_at is NULL -> MUST BLOCK!
    async with SessionLocal() as db:
        db.add(
            Message(
                forwarder_id=f1["id"],
                channel="facebook",
                direction="outbound",
                body_original="Initial inquiry",
                body_english="Initial inquiry",
                status="sent",
            )
        )
        await db.commit()

    cc1_after = (await client.get(f"/api/forwarders/{f1['id']}/can-contact")).json()
    assert cc1_after["can_contact"] is False
    assert cc1_after["reason"] == "already_has_outbound_message"

    # 3. Duplicate by normalized website URL (different query string & company name) -> MUST BLOCK!
    f_dup_url = (
        await client.post(
            "/api/forwarders",
            json={
                "company_name": "AirSpeed GZ Alternate Name",
                "website_url": "https://facebook.com/airspeedgz",
                "queue_outreach": False,
            },
        )
    ).json()
    cc_url = (await client.get(f"/api/forwarders/{f_dup_url['id']}/can-contact")).json()
    assert cc_url["can_contact"] is False
    assert cc_url["duplicate_id"] == f1["id"]

    # 4. Duplicate by WeChat ID -> MUST BLOCK!
    f_dup_wx = (
        await client.post(
            "/api/forwarders",
            json={
                "company_name": "Totally Different Name Freight",
                "wechat_id": "AIRSPEED_WX",
                "queue_outreach": False,
            },
        )
    ).json()
    cc_wx = (await client.get(f"/api/forwarders/{f_dup_wx['id']}/can-contact")).json()
    assert cc_wx["can_contact"] is False
    assert cc_wx["duplicate_id"] == f1["id"]

    # 5. mark-already-contacted marks last_contacted_at & INITIAL_SENT without adding a fake bot message
    f_workmate = (
        await client.post(
            "/api/forwarders",
            json={
                "company_name": "Workmate Prior Chat Cargo",
                "website_url": "https://www.facebook.com/workmateprior",
                "queue_outreach": False,
            },
        )
    ).json()
    mk = await client.post(
        f"/api/forwarders/{f_workmate['id']}/mark-already-contacted",
        json={"reason": "prior_article_by_you", "fb_thread_id": "999000111", "channel": "facebook"},
    )
    assert mk.status_code == 200
    body = mk.json()
    assert body["state"] == ForwarderState.INITIAL_SENT
    assert body["last_contacted_at"] is not None
    assert body["fb_thread_id"] == "999000111"
    assert len(body["messages"]) == 0
    cc_wm = (await client.get(f"/api/forwarders/{f_workmate['id']}/can-contact")).json()
    assert cc_wm["can_contact"] is False


@pytest.mark.asyncio
async def test_one_shot_blocks_email_auto_reply_and_duplicate_initial_send(one_shot_env):
    client, SessionLocal = one_shot_env

    f = (
        await client.post(
            "/api/forwarders",
            json={
                "company_name": "OneShot Air LCL Express",
                "primary_email": "ops@oneshot-air.example.com",
                "queue_outreach": True,
            },
        )
    ).json()
    fid = f["id"]

    # Initial send succeeds ONCE and schedules NO follow-up timer
    r_send = await client.post(f"/api/forwarders/{fid}/trigger-outreach")
    assert r_send.status_code == 200
    det = (await client.get(f"/api/forwarders/{fid}")).json()
    assert det["next_followup_at"] is None

    # Second initial outreach attempt is hard-blocked
    r_dup = await client.post(f"/api/forwarders/{fid}/trigger-outreach")
    assert r_dup.status_code == 429
    assert "Blocked duplicate outreach" in r_dup.json()["detail"]

    # Inbound reply parses quote cleanly, sends ZERO auto-reply even when auto_respond=true
    r_rep = await client.post(
        f"/api/forwarders/{fid}/paste-reply",
        data={
            "channel": "email",
            "reply_text": "Air rate is 380 PHP/kg (/6000), LCL 6800 PHP/CBM pro-rata, 3-5 days air DDP to Manila.",
            "auto_respond": "true",
        },
    )
    assert r_rep.status_code == 200
    res = r_rep.json()
    assert res["auto_sent_message_id"] is None

    async with SessionLocal() as db:
        fwd = (await db.execute(select(Forwarder).where(Forwarder.id == fid))).scalar_one()
        assert fwd.next_followup_at is None


def test_watchers_exit_cleanly_when_disabled_and_never_open_playwright():
    with (
        patch("fb_messenger_watcher.get_automation_policy", return_value={"one_shot_outreach_only": True, "inbox_watcher_enabled": False}),
        patch("fb_messenger_watcher.sync_playwright", side_effect=AssertionError("Playwright must not launch when watcher disabled")),
    ):
        res_fb = run_fb_watcher("http://127.0.0.1:9222", "http://127.0.0.1:8000", max_replies=10, live=True)
        assert res_fb["status"] == "watcher_disabled_shared_account"
        assert res_fb["messages_drafted_or_sent"] == 0

    with (
        patch("alibaba_watcher.get_automation_policy", return_value={"one_shot_outreach_only": True, "inbox_watcher_enabled": False}),
        patch("alibaba_watcher.sync_playwright", side_effect=AssertionError("Playwright must not launch when watcher disabled")),
    ):
        res_ali = run_alibaba_watcher("http://127.0.0.1:9223", "http://127.0.0.1:8000", max_replies=10, live=True)
        assert res_ali["status"] == "watcher_disabled_shared_account"
        assert res_ali["sent"] == 0


def test_followups_nudges_and_idle_followup_are_disabled_in_one_shot_mode():
    # Alibaba 4h follow-up returns disabled immediately
    with patch("alibaba_chatter.get_automation_policy", return_value={"one_shot_outreach_only": True, "inbox_watcher_enabled": False}):
        res_fup = run_alibaba_followup("http://127.0.0.1:9223", "http://127.0.0.1:8000", live=True)
        assert res_fup["status"] == "disabled_one_shot_mode"
        assert res_fup["sent"] == 0

    # 48h FB nudge returns 0 immediately
    sent_n = run_48h_nudges(
        page=None,
        client=None,
        forwarders=[{"id": 1, "state": "INITIAL_SENT", "fb_thread_id": "123", "last_contacted_at": (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()}],
        state={},
        send_fn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("Must not nudge")),
        log_fn=lambda *a: None,
        save_state_fn=lambda *a: None,
        live=True,
        one_shot_outreach_only=True,
    )
    assert sent_n == 0

    # Idle worker never picks followup_one in one-shot mode (falls through to enrich_one or idle)
    act = decide_idle_action(
        channel="alibaba",
        uncontacted_count=0,
        sent_today=5,
        daily_dm_cap=5,
        harvests_today=3,
        max_harvests_per_day=3,
        last_dm_epoch=0,
        last_harvest_epoch=0,
        now_epoch=100000,
        dm_cooldown_mins=25,
        harvest_cooldown_mins=90,
        min_queue_before_harvest=3,
        followup_eligible_count=5,
        followups_today=0,
        enrich_eligible_count=0,
        one_shot_outreach_only=True,
    )
    assert act == "idle"


def test_live_browser_prior_outbound_detectors_protect_shared_workmate_chats():
    # FB: prior "Message sent ... by You:" detected
    has_fb, why_fb = detect_prior_fb_outbound_from_snapshot(
        articles=["Message sent Monday at 10:15 AM by You: Hi ma'am, how much per kg?"],
        rows=[],
    )
    assert has_fb is True
    assert why_fb == "prior_article_by_you"

    # FB: prior right-aligned row detected
    has_fb_row, why_fb_row = detect_prior_fb_outbound_from_snapshot(
        articles=[],
        rows=[{"text": "Hello, do you ship air cargo?", "is_right": True}],
    )
    assert has_fb_row is True
    assert why_fb_row == "prior_right_bubble"

    # FB: automated welcome greeting from Page (left-aligned only) -> clean!
    has_fb_clean, _ = detect_prior_fb_outbound_from_snapshot(
        articles=["Message sent 1m ago by FastCargo PH: Welcome! How can we help?"],
        rows=[{"text": "Welcome! How can we help?", "is_right": False}],
    )
    assert has_fb_clean is False

    # Alibaba: blind Contact Supplier form rejected when reject_blind_form=True
    mock_page = MagicMock()
    mock_page.url = "https://message.alibaba.com/msgsend/contact.htm?action=contact_action"
    mock_ctx = MagicMock()
    mock_ctx.url = mock_page.url
    mock_box = MagicMock()
    mock_box.get_attribute.return_value = "inquiry-content"
    blocked_form, why_form = has_prior_alibaba_outbound(mock_page, mock_ctx, mock_box, reject_blind_form=True)
    assert blocked_form is True
    assert why_form == "blind_contact_form_no_history"

    # Alibaba: OneTalk with >=1 prior buyer bubble -> blocked!
    ot_page = MagicMock()
    ot_page.url = "https://message.alibaba.com/message/messenger.htm"
    ot_ctx = MagicMock()
    ot_ctx.url = ot_page.url
    ot_ctx.evaluate.return_value = 2
    ot_box = MagicMock()
    ot_box.get_attribute.return_value = "chat-input"
    blocked_ot, why_ot = has_prior_alibaba_outbound(ot_page, ot_ctx, ot_box, reject_blind_form=True)
    assert blocked_ot is True
    assert why_ot == "prior_outbound_bubbles(2)"

    # Alibaba: clean OneTalk chat with 0 buyer bubbles -> allowed!
    ot_ctx.evaluate.return_value = 0
    blocked_clean, why_clean = has_prior_alibaba_outbound(ot_page, ot_ctx, ot_box, reject_blind_form=True)
    assert blocked_clean is False
    assert why_clean == "clean_empty_chat"


def test_one_shot_air_lcl_opener_variants_pass_all_gates_and_ban_fcl():
    for v in STAGE1_DM_VARIANTS:
        low = v.lower()
        assert "fcl" not in low and "20ft" not in low and "40ft" not in low
        assert "air" in low and "lcl" in low
        ok, why = validate_outbound_reply(v, "Test Forwarder", "")
        assert ok, f"Variant failed validate_outbound_reply: {why} -> {v}"
        rev_ok, rev_issues = deterministic_review(v, "", channel="facebook")
        assert rev_ok, f"Variant failed deterministic_review: {rev_issues} -> {v}"


def test_passive_sidebar_blocklist_sync_matches_without_clicking(tmp_path):
    st_file = tmp_path / "fb_state.json"
    res = match_and_sync_sidebar_entries(
        entries=[
            {"thread_id": "777888999", "label": "Workmate Freight Co"},
            {"thread_id": "111222333", "label": "Unknown Friend Chat"},
        ],
        forwarders=[
            {"id": 42, "company_name": "Workmate Freight Co", "last_contacted_at": None, "fb_thread_id": None, "fb_page_id": None},
        ],
        channel="facebook",
        api_base="http://127.0.0.1:8000",
        state_path=st_file,
        live=False,
    )
    assert res["sidebar_entries"] == 2
    assert res["matched_uncontacted_in_db"] == 1
    assert res["new_known_keys"] == 4
