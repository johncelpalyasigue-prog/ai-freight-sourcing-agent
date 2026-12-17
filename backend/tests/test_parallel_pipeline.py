"""Unit tests for the Parallel Alibaba Scraper (:9224) <-> READY_TO_CHAT <-> Chat (:9223) Pipeline."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import alibaba_harvester  # noqa: E402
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
