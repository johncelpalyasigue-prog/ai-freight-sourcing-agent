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
    PAGE_NAME_FREIGHT_COMPOUNDS,
    ROTATING_PH_QUERY_PAIRS,
    build_balanced_query_bank,
    build_fb_ad_library_url,
    build_fb_search_posts_url,
    is_blocked_group,
    is_valid_fb_freight_page_name,
    queries_for_source,
)
from fb_human import (  # noqa: E402
    detect_air_lcl_modes,
    detect_fb_service_modes,
    get_warmup_daily_cap,
    parse_fb_post_age_days,
    probe_fb_reachability,
)
from fb_messenger_watcher import (  # noqa: E402
    record_dead_thread_strike,
    run_fb_presend_critic,
    send_fb_telegram_mirror,
)
from fb_safety import is_irrelevant_fb_page  # noqa: E402


def test_fb_fcl_acl_mode_detection_truth_table(monkeypatch):
    # Phase 1: Facebook keeps all three modes; FCL markers are first-class.
    monkeypatch.setenv("FREIGHT_FB_INCLUDE_FCL", "1")
    for kw in ("fcl", "20ft", "40ft", "40hq", "40hc", "container"):
        assert kw in FREIGHT_KEYWORDS
    for kw in ("fcl", "container", "整柜", "货柜", "20尺", "40尺"):
        assert kw in PAGE_NAME_FREIGHT_COMPOUNDS

    assert detect_fb_service_modes("China to PH Airfreight & LCL Sea Cargo") == "air,lcl"
    assert detect_fb_service_modes("FCL 20ft/40ft/40HQ container shipping China to Manila") == "fcl"
    assert detect_fb_service_modes("Air + LCL + FCL") == "air,lcl,fcl"
    assert detect_fb_service_modes("FCL only, no LCL") == "fcl"
    assert detect_fb_service_modes("LCL only consolidation") == "lcl"
    assert detect_fb_service_modes("No FCL — Air and LCL only") == "air,lcl"
    assert detect_fb_service_modes("Airfreight PHP25/kg, LCL PHP6700/CBM, 40HQ FCL") == "air,lcl,fcl"
    assert detect_fb_service_modes("空运 拼箱 整柜 中国到菲律宾") == "air,lcl,fcl"
    assert detect_fb_service_modes("20尺 40尺 货柜 海运") == "fcl"
    assert detect_fb_service_modes("中国到菲律宾 空运 拼箱") == "air,lcl"
    assert detect_fb_service_modes("General cargo shipping company") == ""

    # Alibaba stays strictly Air + LCL via detect_air_lcl_modes.
    assert detect_air_lcl_modes("China to PH Airfreight & LCL Sea Cargo 40HQ FCL") == "air,lcl"
    assert detect_air_lcl_modes("40HQ FCL container only") == ""

    # Feature flag off restores Air+LCL-only on Facebook.
    monkeypatch.setenv("FREIGHT_FB_INCLUDE_FCL", "0")
    assert detect_fb_service_modes("Air + LCL + FCL") == "air,lcl"

    # FCL-only container page must pass freight vetting and survive junk filters.
    assert is_valid_fb_freight_page_name(
        "Manila Container FCL Forwarder 20ft 40HQ", "https://www.facebook.com/manilafcl"
    )
    assert not is_irrelevant_fb_page(
        "Manila Container FCL Forwarder 20ft 40HQ", "https://www.facebook.com/manilafcl"
    )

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


def test_balanced_query_bank_and_source_fanout():
    assert len(ROTATING_PH_QUERY_PAIRS) >= 10
    bank = build_balanced_query_bank(list(ROTATING_PH_QUERY_PAIRS[0]), rotation_idx=0)
    assert 6 <= len(bank) <= 12 and len(bank) % 2 == 0
    low = " ".join(bank).lower()
    assert "fcl" in low and "lcl" in low
    assert any("整柜" in q for q in bank)
    # Every source gets a pair rotation; over 6 runs every source sees FCL and LCL queries.
    for src_idx in range(4):
        seen = [q for r in range(6) for q in queries_for_source(bank, src_idx, rotation=r, count=2)]
        assert len(seen) >= 6
        flat = " ".join(seen).lower()
        assert "fcl" in flat or "整柜" in flat or "货柜" in flat or "40hq" in flat
        assert "lcl" in flat or "拼箱" in flat
    # Different sources get different pairs on the same run (no starvation).
    run_pairs = [tuple(queries_for_source(bank, i, rotation=0, count=2)) for i in range(4)]
    assert len(set(run_pairs)) == 4


def test_probe_fb_reachability_readonly() -> None:
    class _Page:
        def __init__(self, data):
            self._data = data

        def evaluate(self, _script):
            return self._data

    r = probe_fb_reachability(
        _Page({"has_message_button": True, "reachable_via_messenger": True, "existing_thread": False})
    )
    assert r["has_message_button"] is True and r["reachable_via_messenger"] is True
    r2 = probe_fb_reachability(_Page({}))
    assert r2 == {"has_message_button": False, "reachable_via_messenger": False, "existing_thread": False}


def test_channel_conditional_fcl_review_and_llm_policy(monkeypatch):
    from types import SimpleNamespace

    from app.services.chat_reviewer import deterministic_review
    from app.services.llm_client import _heuristic_extract_reply, fb_fcl_policy

    monkeypatch.setenv("FREIGHT_FB_INCLUDE_FCL", "1")
    fb_fcl = SimpleNamespace(service_modes="fcl")
    fb_acl = SimpleNamespace(service_modes="air,lcl")
    fb_all = SimpleNamespace(service_modes="air,lcl,fcl")
    assert fb_fcl_policy("facebook", fb_fcl) == "fcl_only"
    assert fb_fcl_policy("facebook", fb_all) == "air_lcl_fcl"
    assert fb_fcl_policy("facebook", fb_acl) == "air_lcl"
    assert fb_fcl_policy("alibaba", fb_fcl) == "air_lcl"
    monkeypatch.setenv("FREIGHT_FB_INCLUDE_FCL", "0")
    assert fb_fcl_policy("facebook", fb_fcl) == "air_lcl"
    monkeypatch.setenv("FREIGHT_FB_INCLUDE_FCL", "1")

    fb_draft = "Thanks! What are your FCL 20ft and 40ft DDP rates to Baesa, Quezon City?"
    ok, issues = deterministic_review(fb_draft, "Do you handle FCL containers?", channel="facebook", lead_service_modes="fcl")
    assert ok, issues
    ok2, issues2 = deterministic_review(fb_draft, "", channel="facebook", lead_service_modes="air,lcl")
    assert not ok2 and any("fcl" in i for i in issues2)
    ok3, issues3 = deterministic_review(fb_draft, "Do you handle FCL containers?", channel="facebook", lead_service_modes="air,lcl")
    assert ok3, issues3
    ok4, issues4 = deterministic_review(fb_draft, "Do you handle FCL containers?", channel="alibaba", lead_service_modes="fcl")
    assert not ok4 and "fcl_not_allowed_on_alibaba" in issues4

    text = (
        "China to Manila FCL & LCL rates DDP\n"
        "20GP $950\n"
        "40HQ USD 1800/40HQ\n"
        "40GP: PHP 95,000/container\n"
        "LCL PHP 6,800/CBM\n"
        "Air freight PHP 380/kg\n"
    )
    ex = _heuristic_extract_reply(text, "", None)
    q = ex["quote_updates"]
    assert "950" in q.get("fcl_20ft_rate", "")
    assert "1800" in q.get("fcl_40hq_rate", "")
    assert "95,000" in q.get("fcl_40ft_rate", "")
    assert "6,800" in q.get("lcl_rate_per_cbm", "")
    assert "380" in q.get("air_rate_per_kg", "")

    ex2 = _heuristic_extract_reply("40HC $1650 per container", "", None)
    q2 = ex2["quote_updates"]
    # 40HC is a high-cube 40ft container -> maps to the 40HQ rate slot.
    assert "1650" in q2.get("fcl_40hq_rate", "")
    assert "fcl_40ft_rate" not in q2
    assert "fcl_20ft_rate" not in q2


def test_exporter_includes_fcl_columns_and_service_modes():
    import io
    from types import SimpleNamespace

    import openpyxl

    from app.services.exporter import EXPORT_COLUMNS, generate_excel_bytes

    for col in ("Service Modes", "FCL 20ft Rate", "FCL 40ft Rate", "FCL 40HQ Rate", "FCL Free Days", "FCL Notes"):
        assert col in EXPORT_COLUMNS

    q = SimpleNamespace(
        compliance_score=88,
        lcl_currency="PHP", lcl_rate_per_cbm="6800", lcl_min_cbm="0.5", lcl_pro_rata_status="yes",
        air_currency="PHP", air_rate_per_kg="380", air_volumetric_divisor="6000",
        lcl_transit_days="14-18", air_transit_days="3-5",
        fcl_20ft_rate="USD 950/20GP", fcl_40ft_rate="USD 1650/40HC",
        fcl_40hq_rate="USD 1800/40HQ", fcl_demurrage_free_days="7 days",
        fcl_notes="FCL direct vessel", free_inspection_status="yes", free_inspection_notes="Included",
        fragile_tape_status="yes", ddp_to_hc_status="yes", cod_delivery_first_status="yes",
        china_warehouse_address="Baiyun, Guangzhou", china_contact_person="Mei",
        china_contact_number="+8613800001111", ph_warehouse_address="Valenzuela",
        ph_contact_person="Ana", ph_contact_number="+639171112222",
        ai_summary_en="FCL + Air + LCL forwarder.",
        flags_json='{"lcl_price_target":"green","ddp":"green","cod":"green"}',
    )
    fwd = SimpleNamespace(
        company_name="Manila FCL Express", source="manual", state="COMPLETE_QUALIFIED",
        website_url="https://www.facebook.com/manilafclexpress", primary_email="ops@mfcl.ph",
        phone_numbers_json="[]", whatsapp_number="+639171112222", viber_number=None, wechat_id=None,
        fb_page_id="12345", fb_thread_id="12345", fb_outreach_status="SENT_VERIFIED",
        fb_outreach_reason="verified", wa_status=None, service_modes="air,lcl,fcl", notes="",
        quote=q, messages=[],
    )
    wb = openpyxl.load_workbook(io.BytesIO(generate_excel_bytes([fwd])))
    ws = wb["Active Forwarder Comparison"]

    def cell(name: str):
        return ws.cell(4, EXPORT_COLUMNS.index(name) + 1).value

    assert cell("Service Modes") == "air,lcl,fcl"
    assert cell("FCL 20ft Rate") == "USD 950/20GP"
    assert cell("FCL 40ft Rate") == "USD 1650/40HC"
    assert cell("FCL 40HQ Rate") == "USD 1800/40HQ"
    assert cell("FCL Free Days") == "7 days"
    assert cell("FCL Notes") == "FCL direct vessel"
