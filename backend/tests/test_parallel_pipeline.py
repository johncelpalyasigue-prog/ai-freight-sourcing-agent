"""Unit tests for the Parallel Alibaba Scraper (:9224) <-> READY_TO_CHAT <-> Chat (:9223) Pipeline."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import alibaba_harvester  # noqa: E402
import alibaba_ip_safety  # noqa: E402
import alibaba_lock  # noqa: E402
import scraper_lock  # noqa: E402
from alibaba_chatter import is_predraft_fresh  # noqa: E402
from alibaba_prevetter import compute_prevet_plan  # noqa: E402


def test_scraper_and_alibaba_chat_locks_are_100_percent_concurrent(tmp_path, monkeypatch):
    """Holding alibaba_browser_lock (:9223) must NEVER block scraper_browser_lock (:9224) and vice versa."""
    monkeypatch.setattr(alibaba_lock, "LOCK_FILE", tmp_path / "alibaba_browser.lock")
    monkeypatch.setattr(scraper_lock, "LOCK_FILE", tmp_path / "scraper_browser.lock")

    with alibaba_lock.alibaba_browser_lock("alibaba_watcher") as ali_ok:
        assert ali_ok is True
        with scraper_lock.scraper_browser_lock("alibaba_prevetter") as scr_ok:
            assert scr_ok is True
            assert alibaba_lock.current_alibaba_lock_owner()["job"] == "alibaba_watcher"
            assert scraper_lock.current_scraper_lock_owner()["job"] == "alibaba_prevetter"
            # Second scraper acquisition while first holds scraper lock must fail cleanly
            with scraper_lock.scraper_browser_lock("alibaba_harvester") as scr_dup:
                assert scr_dup is False

    assert alibaba_lock.current_alibaba_lock_owner() is None
    assert scraper_lock.current_scraper_lock_owner() is None


def test_isolated_scraper_state_never_overwrites_chat_state(tmp_path, monkeypatch):
    """Scraper :9224 writes only to alibaba_scraper_state.json; :9223 chat state stays intact."""
    chat_state_file = tmp_path / "alibaba_freight_state.json"
    scr_state_file = tmp_path / "alibaba_scraper_state.json"
    monkeypatch.setattr(alibaba_harvester, "STATE_FILE", chat_state_file)
    monkeypatch.setattr(alibaba_harvester, "SCRAPER_STATE_FILE", scr_state_file)

    alibaba_harvester.save_state({"daily_sent": {"2026-12-17": 7}, "contacted_ids": [10, 11], "pause_until": None})
    alibaba_harvester.save_scraper_state({"known_keys": ["shop1"], "scraper_pause_until": "2099-01-01T00:00:00+00:00"})

    reloaded_chat = alibaba_harvester.load_state()
    reloaded_scr = alibaba_harvester.load_scraper_state()
    assert reloaded_chat["daily_sent"]["2026-12-17"] == 7
    assert reloaded_chat["contacted_ids"] == [10, 11]
    assert reloaded_chat["pause_until"] is None
    assert reloaded_scr["scraper_pause_until"] == "2099-01-01T00:00:00+00:00"


def test_prevet_buffer_math_air_balance_and_caps():
    # 1. Buffer < 10 and Air < 5 -> triggers harvest + prioritizes unvetted Air leads first
    fwds = [
        {"id": 1, "company_name": "LCL Co 1", "website_url": "https://a.en.alibaba.com/company_profile.html", "service_modes": "lcl", "ready_to_chat": True, "state": "DISCOVERED"},
        {"id": 2, "company_name": "LCL Co 2", "website_url": "https://b.en.alibaba.com/company_profile.html", "service_modes": "lcl", "ready_to_chat": False, "state": "DISCOVERED"},
        {"id": 3, "company_name": "Air Express PH Co", "website_url": "https://c.en.alibaba.com/company_profile.html", "service_modes": "air,lcl", "ready_to_chat": False, "state": "DISCOVERED"},
        {"id": 4, "company_name": "Dead No Button Co", "website_url": "https://d.en.alibaba.com/company_profile.html", "service_modes": "air", "ready_to_chat": False, "chat_button_verified": False, "state": "DISCOVERED"},
    ]
    plan = compute_prevet_plan(fwds, buffer_min=10, buffer_max=30, air_min=5, max_prep=5)
    assert plan["ready_all"] == 1
    assert plan["ready_air"] == 0
    assert plan["needs_air"] is True
    assert plan["need_harvest"] is True
    # Dead No Button Co must be excluded, and Air Express PH Co must come first!
    cand_ids = [c["id"] for c in plan["candidates"]]
    assert 4 not in cand_ids
    assert cand_ids[0] == 3

    # 2. Buffer full (>= 30) -> prep_quota == 0 and need_harvest == False (0 tokens, 0 clicks)
    full_fwds = [
        {
            "id": 100 + i,
            "company_name": f"Verified Freight {i}",
            "website_url": f"https://s{i}.en.alibaba.com/company_profile.html",
            "service_modes": "air,lcl" if i % 2 == 0 else "lcl",
            "ready_to_chat": True,
            "state": "DISCOVERED",
        }
        for i in range(30)
    ]
    full_fwds.append(
        {"id": 999, "company_name": "Extra Unvetted Co", "website_url": "https://x.en.alibaba.com/company_profile.html", "service_modes": "air", "ready_to_chat": False, "state": "DISCOVERED"}
    )
    full_plan = compute_prevet_plan(full_fwds, buffer_min=10, buffer_max=30, air_min=5, max_prep=5)
    assert full_plan["prep_quota"] == 0
    assert full_plan["need_harvest"] is False
    assert full_plan["candidates"] == []


def test_predraft_24h_freshness_ttl():
    now = datetime.now(timezone.utc)
    fresh_ts = (now - timedelta(hours=3)).isoformat()
    stale_ts = (now - timedelta(hours=30)).isoformat()
    assert is_predraft_fresh(fresh_ts, max_age_hours=24.0) is True
    assert is_predraft_fresh(stale_ts, max_age_hours=24.0) is False
    assert is_predraft_fresh("bad-timestamp", max_age_hours=24.0) is False


def test_shared_ip_gate_cooldown_and_graduated_scraper_pause(tmp_path, monkeypatch):
    """A slider hit on :9224 must cool down the shared IP and graduate 2h -> 4h -> 6h."""
    gate_file = tmp_path / "alibaba_ip_gate.json"
    monkeypatch.setattr(alibaba_ip_safety, "GATE_FILE", gate_file)
    t0 = datetime(2026, 12, 17, 8, 6, 0, tzinfo=timezone.utc)

    info1 = alibaba_ip_safety.record_gate_hit(
        "scraper", 9224, "alibaba_prevetter", "slider", "5th storefront #136", now=t0
    )
    assert info1["pause_hours"] == 2.0
    assert info1["pause_until"] == (t0 + timedelta(hours=2)).isoformat()
    assert info1["shared_cooldown_until"] == (t0 + timedelta(minutes=20)).isoformat()

    active, until = alibaba_ip_safety.get_shared_cooldown(now=t0 + timedelta(minutes=5))
    assert active is True and until == info1["shared_cooldown_until"]
    # Chat :9223 navigating 2 minutes later would be blocked by the shared-IP cooldown
    active_2m, _ = alibaba_ip_safety.get_shared_cooldown(now=t0 + timedelta(minutes=2))
    assert active_2m is True
    active_after, _ = alibaba_ip_safety.get_shared_cooldown(now=t0 + timedelta(minutes=21))
    assert active_after is False

    info2 = alibaba_ip_safety.record_gate_hit(
        "scraper", 9224, "alibaba_prevetter", "slider", "repeat", now=t0 + timedelta(hours=3)
    )
    info3 = alibaba_ip_safety.record_gate_hit(
        "scraper", 9224, "alibaba_prevetter", "slider", "third", now=t0 + timedelta(hours=8)
    )
    info4 = alibaba_ip_safety.record_gate_hit(
        "scraper", 9224, "alibaba_prevetter", "slider", "fourth", now=t0 + timedelta(hours=10)
    )
    assert [info2["pause_hours"], info3["pause_hours"], info4["pause_hours"]] == [4.0, 6.0, 6.0]


def test_chat_slider_pause_is_graduated_not_12h_but_login_is_12h(tmp_path, monkeypatch):
    monkeypatch.setattr(alibaba_ip_safety, "GATE_FILE", tmp_path / "alibaba_ip_gate.json")
    t0 = datetime(2026, 12, 17, 8, 8, 0, tzinfo=timezone.utc)

    c1 = alibaba_ip_safety.record_gate_hit("chat", 9223, "alibaba_followup", "slider", "followup #93", now=t0)
    c2 = alibaba_ip_safety.record_gate_hit("chat", 9223, "alibaba_watcher", "slider", "watcher", now=t0 + timedelta(hours=3))
    c3 = alibaba_ip_safety.record_gate_hit("chat", 9223, "alibaba_watcher", "slider", "watcher", now=t0 + timedelta(hours=8))
    assert [c1["pause_hours"], c2["pause_hours"], c3["pause_hours"]] == [2.0, 4.0, 8.0]

    c4 = alibaba_ip_safety.record_gate_hit("chat", 9223, "alibaba_watcher", "login", "sign in to continue", now=t0 + timedelta(hours=17))
    assert c4["pause_hours"] == 12.0
    assert alibaba_ip_safety.compute_pause_hours([], "chat", "login") == 12.0
    assert alibaba_ip_safety.compute_pause_hours([], "chat", "slider") == 2.0
    # Guest scraper has no login; a login redirect is treated as a graduated verification gate.
    assert alibaba_ip_safety.compute_pause_hours([], "scraper", "login") == 2.0


def test_gate_signal_detects_drag_the_slider_and_alert_never_claims_chat_unaffected(tmp_path, monkeypatch):
    monkeypatch.setattr(alibaba_ip_safety, "GATE_FILE", tmp_path / "alibaba_ip_gate.json")

    class _DummyPage:
        url = "https://www.alibaba.com/trade/search"

        def inner_text(self, _sel):
            return "Please drag the slider to verify"

    assert alibaba_ip_safety.classify_alibaba_gate_signal("https://www.alibaba.com/x", "Please drag the slider to verify") == "slider"
    assert alibaba_ip_safety.classify_alibaba_gate_signal("https://login.alibaba.com/", "") == "login"
    assert alibaba_ip_safety.classify_alibaba_gate_signal("https://www.alibaba.com/", "Sign in to continue") == "login"
    assert alibaba_ip_safety.classify_alibaba_gate_signal("https://x.en.alibaba.com/company_profile.html", "Verified Supplier 5 yrs") == ""
    assert alibaba_harvester.detect_alibaba_gate_kind(_DummyPage()) == "slider"
    assert alibaba_harvester.detect_alibaba_gate(_DummyPage()) is True

    alerts: list[tuple[str, str, str]] = []
    state: dict = {}
    info = alibaba_ip_safety.apply_gate_pause_to_state(
        state,
        source="scraper",
        port=9224,
        job="alibaba_prevetter",
        kind="slider",
        detail="5th storefront",
        pause_key="scraper_pause_until",
        alert_fn=lambda api, title, detail: alerts.append((api, title, detail)) or True,
        api_base="http://127.0.0.1:8000",
        now=datetime(2026, 12, 17, 8, 6, 0, tzinfo=timezone.utc),
    )
    assert state["scraper_pause_until"] == info["pause_until"]
    assert len(alerts) == 1
    title, detail = alerts[0][1], alerts[0][2]
    assert ":9223" in title
    assert "unaffected" not in detail.lower()
    assert info["shared_cooldown_until"] in detail


def test_shared_ip_cooldown_short_circuits_all_workers_without_browser(tmp_path, monkeypatch):
    gate_file = tmp_path / "alibaba_ip_gate.json"
    monkeypatch.setattr(alibaba_ip_safety, "GATE_FILE", gate_file)
    now = datetime.now(timezone.utc)
    alibaba_ip_safety.record_gate_hit("scraper", 9224, "alibaba_prevetter", "slider", "test", now=now)

    import alibaba_chatter
    import alibaba_harvester
    import alibaba_prevetter
    import alibaba_watcher

    # Keep test runs out of the live production log.
    for mod in (alibaba_chatter, alibaba_harvester, alibaba_prevetter, alibaba_watcher):
        monkeypatch.setattr(mod, "LIVE_LOG_FILE", tmp_path / f"{mod.__name__}.log")

    monkeypatch.setattr(alibaba_chatter, "is_automation_paused", lambda *a, **k: (False, ""))
    monkeypatch.setattr(alibaba_chatter, "get_automation_policy", lambda *a, **k: {"one_shot_outreach_only": False, "inbox_watcher_enabled": False})

    # Chatter
    monkeypatch.setattr(alibaba_chatter, "load_state", lambda: {"daily_sent": {}, "contacted_ids": []})
    rc = alibaba_chatter.run_chatter("http://127.0.0.1:9223", "http://127.0.0.1:8000", 3, live=True)
    assert rc["status"] == "shared_ip_cooldown" and rc["sent"] == 0

    # Follow-up and enrich previously ignored pause_until too
    monkeypatch.setattr(alibaba_chatter, "load_state", lambda: {"pause_until": None, "nudged_ids": [], "needs_human": []})
    rf = alibaba_chatter.run_alibaba_followup("http://127.0.0.1:9223", "http://127.0.0.1:8000", live=True)
    assert rf["status"] == "shared_ip_cooldown" and rf["sent"] == 0

    monkeypatch.setattr(alibaba_chatter, "load_state", lambda: {"pause_until": None, "enriched_ids": []})
    re_ = alibaba_chatter.run_alibaba_enrich("http://127.0.0.1:9223", "http://127.0.0.1:8000", live=True)
    assert re_["status"] == "shared_ip_cooldown" and re_["enriched"] == 0

    # Watcher
    monkeypatch.setattr(alibaba_watcher, "get_automation_policy", lambda *a, **k: {"inbox_watcher_enabled": True, "one_shot_outreach_only": True})
    monkeypatch.setattr(alibaba_watcher, "is_automation_paused", lambda *a, **k: (False, ""))
    monkeypatch.setattr(alibaba_watcher, "load_state", lambda: {})
    rw = alibaba_watcher.run_watcher("http://127.0.0.1:9223", "http://127.0.0.1:8000", 20, live=True)
    assert rw["status"] == "shared_ip_cooldown" and rw["processed"] == 0 and rw["sent"] == 0

    # Pre-vetter and harvester
    monkeypatch.setattr(alibaba_prevetter, "is_automation_paused", lambda *a, **k: (False, ""))
    monkeypatch.setattr(alibaba_prevetter, "load_scraper_state", lambda: {})
    rp = alibaba_prevetter.run_prevetter(live=True)
    assert rp["status"] == "shared_ip_cooldown" and rp["prepped"] == 0

    monkeypatch.setattr(alibaba_harvester, "is_automation_paused", lambda *a, **k: (False, ""))
    monkeypatch.setattr(alibaba_harvester, "load_scraper_state", lambda: {})
    rh = alibaba_harvester.run_harvester("http://127.0.0.1:9224", "http://127.0.0.1:8000", ["China to Philippines DDP air freight"], 4, dry_run=False)
    assert rh["status"] == "shared_ip_cooldown" and rh["saved"] == 0

    # After the 20-min shared cooldown expires, follow-up still honors its own pause_until
    gate_file.unlink()
    future = (now + timedelta(hours=2)).isoformat()
    monkeypatch.setattr(alibaba_chatter, "load_state", lambda: {"pause_until": future, "nudged_ids": [], "needs_human": []})
    rf2 = alibaba_chatter.run_alibaba_followup("http://127.0.0.1:9223", "http://127.0.0.1:8000", live=True)
    assert rf2["status"] == "paused_gate" and rf2["sent"] == 0


def test_prevet_shared_ip_caps_and_pacing_are_conservative():
    assert alibaba_ip_safety.PREVET_MAX_PER_TICK <= 3
    assert alibaba_ip_safety.PREVET_PACING_SECONDS[0] >= 8.0
    assert alibaba_ip_safety.SHARED_COOLDOWN_MINUTES >= 15
