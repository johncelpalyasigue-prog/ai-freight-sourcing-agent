"""Unit tests for scripts/fb_safety.py hard safety gates."""
import sys
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from app.services.chat_reviewer import deterministic_review  # noqa: E402
from fb_safety import (  # noqa: E402
    detect_needs_human_escalation,
    is_junk_company_name,
    validate_outbound_reply,
)


def test_validate_outbound_blocks_chinese_unmirrored_tagalog_and_arguing():
    # ZERO Chinese outbound on FB/Alibaba — even if forwarder wrote Chinese!
    ok, reason = validate_outbound_reply(
        "收到，无电池纸箱包装。请提供中国仓库地址。",
        "YDL International Freight Forwarding Co., Ltd.",
        "你是中国人吗？",
    )
    assert not ok
    assert reason == "forbidden_chinese_outbound"

    # Forwarder wrote English (even with 'Philippines' in name like YC Philippines Logistics) -> Tagalog MUST be blocked!
    ok2, reason2 = validate_outbound_reply(
        "Walang built-in battery po, pure general cargo lang.",
        "YC Philippines Logistics",
        "Does it have a built-in battery?",
    )
    assert not ok2
    assert reason2 == "unexpected_tagalog_without_forwarder_tagalog"

    # Argumentative / wrong-identity phrase -> BLOCKED!
    ok_arg, reason_arg = validate_outbound_reply(
        "I am Chinese buyer. We insist on COD and do not accept prepayment.",
        "YDL International Freight Forwarding Co., Ltd.",
        "We do not accept COD",
    )
    assert not ok_arg
    assert reason_arg == "argumentative_or_wrong_identity"

    # Clean English reply -> PASS!
    ok3, reason3 = validate_outbound_reply(
        "No, we are a Philippine-based buyer in Quezon City. Noted on your payment terms—could you share your PH contact person and number?",
        "YDL International Freight Forwarding Co., Ltd.",
        "你是中国人吗？",
    )
    assert ok3 and reason3 == "ok"

    # Taglish reply allowed ONLY when forwarder themselves wrote Tagalog!
    ok4, reason4 = validate_outbound_reply(
        "Hi po! Corrugated boxes lang, no batteries. Pwede po makahingi ng airfreight rate per kg?",
        "BH Logistic Philippines",
        "Yes po we ship lighting",
    )
    assert ok4 and reason4 == "ok"

    # Layer-1 Chat Reviewer checks match exact rules
    rev_ok, rev_issues = deterministic_review("Walang battery po, general cargo lang.", "Does it have a built-in battery?", channel="facebook")
    assert not rev_ok and "unexpected_tagalog_without_forwarder_tagalog" in rev_issues
    rev_ok2, rev_issues2 = deterministic_review("No batteries, general cargo in corrugated boxes. What is your LCL rate per CBM?", "Does it have a built-in battery?", channel="facebook")
    assert rev_ok2 and not rev_issues2


def test_validate_outbound_blocks_hc_price_praise_and_allows_inspection():
    ok_hc, r_hc = validate_outbound_reply(
        "Please deliver DDP to HC Warehouse.", "CargoBoss Philippines", "Sure"
    )
    assert not ok_hc and r_hc == "forbidden_hc_mention"

    # 40HC container size MUST still be allowed
    ok_40hc, _ = validate_outbound_reply(
        "Do you offer FCL 40HC rates to Baesa, Quezon City?", "CargoBoss Philippines", "Yes"
    )
    assert ok_40hc

    # Cargo inspection questions & open-box photo/video explanation MUST be allowed
    ok_insp, _ = validate_outbound_reply(
        "Do you offer cargo inspection at your China warehouse, and is it free or with a fee?",
        "CargoBoss Philippines",
        "Sure",
    )
    assert ok_insp

    ok_insp_faq, _ = validate_outbound_reply(
        "Just open the box to check if the item is damaged and send photos or a short video if possible.",
        "CargoBoss Philippines",
        "What kind of inspection do you need?",
    )
    assert ok_insp_faq

    # Pricing phrasing is skill/context-driven (not hard-regex-blocked in Python)
    ok_cheap, _ = validate_outbound_reply(
        "6,500 PHP/CBM is a good price. Do you also offer cargo inspection at your China warehouse?",
        "Direct Line Logistics",
        "Our LCL DDP to Manila is PHP 6,500/CBM",
    )
    assert ok_cheap

    ok_story, r_story = validate_outbound_reply(
        "Create story Jayvin Marabut", "CargoBoss Philippines", "Sure"
    )
    assert not ok_story and r_story == "forbidden_artifact_text"


def test_needs_human_escalation_and_junk_names():
    assert detect_needs_human_escalation("Are you a bot?") == "bot_or_ai_question"
    assert detect_needs_human_escalation("Are you a robot?") == "bot_or_ai_question"
    assert detect_needs_human_escalation("You are a robot") == "bot_or_ai_question"
    assert detect_needs_human_escalation("Are you a real person?") == "bot_or_ai_question"
    assert detect_needs_human_escalation("Please stop messaging us") == "stop_or_optout"
    assert detect_needs_human_escalation("Please send your DTI permit and sign a contract") == "legal_or_docs_request"
    assert detect_needs_human_escalation("Create story Cyrus Vince") == "leaked_feed_chrome"
    assert detect_needs_human_escalation("PHP 330 per kg, Guangzhou warehouse") is None

    assert is_junk_company_name("China")
    assert is_junk_company_name("中国")
    assert is_junk_company_name("Shipping from China to Philippines (2026 Guide): Cost, Time & Air/Sea Freight")
    assert not is_junk_company_name("BH Logistic Philippines")
    assert not is_junk_company_name("YDL International Freight Forwarding Co., Ltd.")


def test_alibaba_colleague_handoff_retires_explicit_text_even_without_sibling():
    from alibaba_watcher import should_retire_handoff_thread

    # Explicit rep handoff text ALWAYS retires that rep's thread, even if no sibling is tracked
    retire, reason = should_retire_handoff_thread("Please ask yuki.", "", has_live_sibling=False)
    assert retire is True
    assert reason == "explicit_text_handoff"

    retire2, reason2 = should_retire_handoff_thread(
        "Please ask Yuki about everything\nAre you a robot?",
        "Luna has arranged for Yuki to assist you",
        has_live_sibling=False,
    )
    assert retire2 is True
    assert reason2 == "explicit_text_handoff"

    # Banner-only on the new colleague's single live thread stays OPEN so Yuki can reply
    retire3, reason3 = should_retire_handoff_thread(
        "Hi, I am Yuki. Our LCL DDP rate is USD 120/CBM.",
        "Luna has arranged for Yuki to assist you",
        has_live_sibling=False,
    )
    assert retire3 is False
    assert reason3 == "banner_only_last_live_thread"

    # Banner-only when another live sibling exists retires the old thread
    retire4, reason4 = should_retire_handoff_thread(
        "Okay noted",
        "Luna has arranged for Yuki to assist you",
        has_live_sibling=True,
    )
    assert retire4 is True
    assert reason4 == "banner_handoff_with_sibling"


def test_june_li_already_provided_and_sender_only_emoji_bubble():
    from alibaba_watcher import strip_alibaba_sender_only_lines
    from app.models import Forwarder, Quote
    from app.services.state_machine import _normalize_single_contact_and_arrival_fallback, compute_quote_score_and_flags

    # "It has already been provided above" immediately triggers human escalation
    assert detect_needs_human_escalation("It has already been provided above") == "already_provided_frustration"

    # 1-line sender-only bubble (from emoji-only 😊 or image-only message) MUST strip to empty
    assert strip_alibaba_sender_only_lines(["June Li"], sender_hints=["June Li", "Zjarun Logistics"]) == []
    assert strip_alibaba_sender_only_lines(["June Li", "User recalled a message."], sender_hints=["June Li"]) == []
    assert strip_alibaba_sender_only_lines(["June Li", "You can have Baesa contact me directly"], sender_hints=["June Li"]) == [
        "You can have Baesa contact me directly"
    ]

    # Single point of contact ("You can have Baesa contact me directly") copies CN contact to PH contact + WA
    fwd = Forwarder(company_name="Zjarun Logistics Technology Co., Ltd.")
    q = Quote(
        lcl_rate_per_cbm="136.9",
        lcl_currency="USD",
        lcl_pro_rata_status="yes",
        ddp_to_hc_status="yes",
        china_warehouse_address="Shenzhen and Guangzhou, China",
        china_contact_person="June Li",
        china_contact_number="+86 193 7698 2157",
        ph_warehouse_address="Direct DDP delivery",
    )
    _normalize_single_contact_and_arrival_fallback(q, fwd, "You can have Baesa contact me directly")
    assert q.ph_contact_person == "June Li"
    assert q.ph_contact_number == "+86 193 7698 2157"
    assert fwd.whatsapp_number == "+86 193 7698 2157"
    _, flags, _, missing_s2 = compute_quote_score_and_flags(q)
    assert missing_s2 == []
    assert flags["warehouses"] == "green"

    # Arrival-only local delivery contact fills PH contact so Step 4 stops nagging
    fwd2 = Forwarder(company_name="Shenzhen Yucheng International Transport Co., Ltd")
    q2 = Quote(
        china_warehouse_address="Shenzhen",
        ph_warehouse_address="Manila Hub",
    )
    _normalize_single_contact_and_arrival_fallback(
        q2, fwd2, "The trucking company will contact you only after the goods arrive in Manila."
    )
    assert q2.ph_contact_person == "Local delivery team (assigned on arrival)"
    assert q2.ph_contact_number == "Provided upon arrival"
