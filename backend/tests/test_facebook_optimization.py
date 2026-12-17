"""Unit tests for Facebook Human-Grade Air & LCL Optimization (Workstreams A-D)."""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from fb_contacts import extract_posted_rate_snippet, parse_contacts_from_text_and_links  # noqa: E402
from fb_group_harvester import (  # noqa: E402
    FREIGHT_KEYWORDS,
    build_fb_ad_library_url,
    build_fb_search_posts_url,
    is_blocked_group,
    is_valid_fb_freight_page_name,
)
from fb_human import (  # noqa: E402
    detect_air_lcl_modes,
    get_warmup_daily_cap,
    parse_fb_post_age_days,
)
from fb_messenger_watcher import (  # noqa: E402
    record_dead_thread_strike,
    run_fb_presend_critic,
    send_fb_telegram_mirror,
)
from fb_safety import is_irrelevant_fb_page  # noqa: E402


def test_air_lcl_only_and_offtopic_page_group_blocking():
    # FCL must be stripped from harvester keywords & Air+LCL detector
    assert "fcl" not in FREIGHT_KEYWORDS
    assert "20ft" not in FREIGHT_KEYWORDS
    assert "40ft" not in FREIGHT_KEYWORDS
    assert detect_air_lcl_modes("China to PH Airfreight & LCL Sea Cargo 40HQ FCL") == "air,lcl"
    assert detect_air_lcl_modes("40HQ FCL container only") == ""

    # Duty-free airport store & travel/sewing junk MUST be blocked!
    assert not is_valid_fb_freight_page_name("菲拉格慕(广州机场国际出发大厅)", "https://www.facebook.com/ferragamo.gz")
    assert not is_valid_fb_freight_page_name("CDFG Guangzhou Airport Duty Free Store", "https://www.facebook.com/cdfg")
    assert is_irrelevant_fb_page("菲拉格慕(广州机场国际出发大厅)", "https://www.facebook.com/ferragamo.gz")
    assert is_irrelevant_fb_page("CDFG Guangzhou Airport Duty Free Store", "https://www.facebook.com/cdfg")
    assert is_blocked_group("Guangzhou Travel Guide", "https://www.facebook.com/groups/123")
    assert is_blocked_group("China Travel for Dummies (PH)", "https://www.facebook.com/groups/456")
    assert is_blocked_group("Filipinos in China", "https://www.facebook.com/groups/789")
    assert is_blocked_group("MURANG SEWING MACHINE Philippines", "https://www.facebook.com/groups/999")

    # Genuine China->PH Air+LCL forwarders MUST pass!
    assert is_valid_fb_freight_page_name("CargoBoss Philippines Air & Sea Cargo", "https://www.facebook.com/cargobossph")
    assert is_valid_fb_freight_page_name("Guangzhou Direct Air Cargo to Manila", "https://www.facebook.com/gzairph")
    assert not is_blocked_group("China to Philippines Importer", "https://www.facebook.com/groups/552215355718485/")


def test_four_source_urls_and_dead_page_age_parser():
    sp_url = build_fb_search_posts_url("Guangzhou to Manila PHP/CBM")
    assert sp_url.startswith("https://www.facebook.com/search/posts/?")
    assert "Guangzhou" in sp_url

    ad_url = build_fb_ad_library_url("China to Philippines cargo DDP")
    assert ad_url.startswith("https://www.facebook.com/ads/library/?")
    assert "active_status=active" in ad_url
    assert "country=PH" in ad_url

    ref = datetime(2026, 12, 17, 15, 0)
    assert parse_fb_post_age_days("Posted 3d ago", now=ref) == 3
    assert parse_fb_post_age_days("2w", now=ref) == 14
    assert parse_fb_post_age_days("November 20, 2026", now=ref) == 27
    assert parse_fb_post_age_days("January 5, 2025", now=ref) > 90
    assert parse_fb_post_age_days("2y", now=ref) == 730


def test_deep_contacts_and_posted_rate_extraction():
    post_text = """
    China to Manila All-In DDP Cargo!
    Air Freight: PHP 360/kg (3-5 days)
    Sea Cargo LCL: PHP 6,800/CBM all-in Manila
    WhatsApp/Viber: 0917-142-8953
    Email: sales@directphcargo.com
    """
    contacts = parse_contacts_from_text_and_links(
        post_text,
        links=["https://l.facebook.com/l.php?u=https%3A%2F%2Fwa.me%2F639171428953"],
    )
    assert contacts["whatsapp_number"] == "+639171428953"
    assert contacts["viber_number"] == "+639171428953"
    assert contacts["primary_email"] == "sales@directphcargo.com"

    snippet = extract_posted_rate_snippet(post_text)
    assert snippet is not None
    assert "PHP 360/kg" in snippet
    assert "PHP 6,800/CBM" in snippet

    assert extract_posted_rate_snippet("Happy New Year from our logistics family!") is None


def test_dead_thread_two_strike_retirement():
    st: dict = {}
    retired1, cnt1 = record_dead_thread_strike(st, "115234508201529", max_strikes=2)
    assert retired1 is False
    assert cnt1 == 1
    assert "115234508201529" not in st.get("retired_dead_threads", [])

    retired2, cnt2 = record_dead_thread_strike(st, "115234508201529", max_strikes=2)
    assert retired2 is True
    assert cnt2 == 2
    assert "115234508201529" in st["retired_dead_threads"]


def test_fb_presend_critic_pass_and_auto_hold(monkeypatch):
    mock_client = MagicMock()
    resp_ok = MagicMock()
    resp_ok.status_code = 200
    resp_ok.json.return_value = {
        "passed": True,
        "text": "Thanks! Is PHP 6,800/CBM 100% all-in DDP to Baesa, Quezon City with no hidden port fees?",
        "issues": [],
    }
    mock_client.post.return_value = resp_ok

    ok, txt, reason = run_fb_presend_critic(
        mock_client, 42, "Draft reply", "PHP 6800/cbm", last_outbound=""
    )
    assert ok is True
    assert "all-in DDP" in txt
    assert reason == "ok"

    resp_hold = MagicMock()
    resp_hold.status_code = 200
    resp_hold.json.return_value = {
        "passed": False,
        "text": "Bad draft",
        "issues": ["mentions_HC", "accepted_above_target_price"],
    }
    mock_client.post.return_value = resp_hold
    ok2, _txt2, reason2 = run_fb_presend_critic(
        mock_client, 42, "Sounds fair to HC!", "PHP 9500/cbm"
    )
    assert ok2 is False
    assert "mentions_HC" in reason2

    sent_payloads: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        "fb_messenger_watcher.send_telegram_alert",
        lambda api, title, detail: sent_payloads.append((api, title, detail)) or True,
    )
    assert send_fb_telegram_mirror("http://127.0.0.1:8000", "BH Logistic PH", "PHP 6,800/CBM", "Thank you! Is it all-in DDP?")
    assert len(sent_payloads) == 1
    assert "FB Messenger Reply — BH Logistic PH" in sent_payloads[0][1]
    assert 'Supplier: "PHP 6,800/CBM"' in sent_payloads[0][2]
    assert 'Bot: "Thank you! Is it all-in DDP?"' in sent_payloads[0][2]


def test_fb_safe_daily_cap_20_when_warmup_disabled(monkeypatch):
    monkeypatch.setenv("FREIGHT_DISABLE_WARMUP", "1")
    monkeypatch.delenv("FREIGHT_FB_DAILY_CAP", raising=False)
    assert get_warmup_daily_cap({}) == 20
    monkeypatch.setenv("FREIGHT_FB_DAILY_CAP", "18")
    assert get_warmup_daily_cap({}) == 18
    assert get_warmup_daily_cap({"daily_cap_override": 25}) == 25
    monkeypatch.delenv("FREIGHT_DISABLE_WARMUP", raising=False)
    assert os.environ.get("FREIGHT_DISABLE_WARMUP") is None
