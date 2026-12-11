import sys
from pathlib import Path

from app.services.attachments import ALLOWED_EXTENSIONS
from app.services.message_diversity import (
    check_message_uniqueness,
    pick_recipe,
    trigram_jaccard,
)

# Make scripts/ importable for testing fb_human pure helpers
SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fb_human import detect_automated_bot_reply, detect_service_modes, get_warmup_daily_cap


def test_inspection_and_skill_driven_pricing_allowed_while_templates_rejected():
    # Cargo inspection service & fee questions ARE allowed (open-box damage photo/video)
    r_insp = check_message_uniqueness(
        "Do you offer cargo inspection at your China warehouse, and is it free or with a fee?",
        [],
        channel="facebook",
    )
    assert r_insp.passed

    # Pricing tone is skill/context-driven (so cheap <= PHP 7,000 quotes are never false-blocked by Python regex)
    r_cheap = check_message_uniqueness(
        "6,500 PHP/CBM is a good price. Do you also offer cargo inspection at your China warehouse?",
        [],
        channel="facebook",
    )
    assert r_cheap.passed

    r2 = check_message_uniqueness(
        "Dear KingLogistics Team, Thank you for your previous message regarding lighting.",
        [],
        channel="facebook",
    )
    assert not r2.passed
    assert "banned" in r2.reason

    # Must NEVER mention "HC" or "HC Warehouse", while allowing "40HC" container size!
    r3 = check_message_uniqueness(
        "Hi po! Can you deliver China to HC Warehouse in Metro Manila via DDP?",
        [],
        channel="facebook",
    )
    assert not r3.passed
    assert "hc_warehouse_name" in r3.reason

    r4 = check_message_uniqueness(
        "Hi po! Pwede makahingi ng 40HC FCL at airfreight rates China to our Metro Manila warehouse DDP?",
        [],
        channel="facebook",
    )
    assert r4.passed


def test_similarity_gate_rejects_repetitive_openers_and_phrasing():
    prev = [
        "Hi po! Tanong lang if nagshi-ship kayo ng unbranded lighting fixtures China to HC Warehouse Manila DDP? Magkano po airfreight per kg at LCL per CBM?"
    ]
    # Identical opening 4 words -> rejected
    same_open = (
        "Hi po! Tanong lang po sa rates niyo for sea cargo and FCL 20ft container from Guangzhou to Manila."
    )
    r_open = check_message_uniqueness(same_open, prev, channel="facebook")
    assert not r_open.passed
    assert r_open.reason == "opening_4_word_collision"

    # Very similar phrasing -> rejected
    near_dup = (
        "Hello po! Tanong lang if nagshi-ship kayo ng unbranded lighting fixtures China to HC Warehouse Manila DDP? Magkano po airfreight per kg at LCL per CBM rates?"
    )
    r_dup = check_message_uniqueness(near_dup, prev, channel="facebook")
    assert not r_dup.passed

    # Truly distinct phrasing -> accepted
    fresh = (
        "Good afternoon! Do you handle DDP air cargo and sea LCL for non-hazmat lighting fixtures from Guangzhou to Metro Manila? Could you send your per-kg and CBM rates?"
    )
    r_ok = check_message_uniqueness(fresh, prev, channel="facebook")
    assert r_ok.passed
    tri, _ = trigram_jaccard(fresh, prev[0])
    assert tri < 0.32


def test_recipe_rotation_avoids_immediate_repeats():
    # Msg #1 (empty recent_inbound): ALWAYS English-only recipes even if 'Philippines' is in the name!
    ids_en = [pick_recipe(f"YC Philippines Logistics {i}", allow_taglish=True, recent_inbound="")["id"] for i in range(3)]
    assert len(set(ids_en)) == 3
    for rid in ids_en:
        assert "taglish" not in rid and rid != "ph_english_casual"
    # When forwarder themselves wrote Tagalog -> full Taglish/PH pool rotates across 4 distinct styles!
    ids_tl = [
        pick_recipe(f"Forwarder {i} Philippines", allow_taglish=True, recent_inbound="Yes po, magkano po cargo niyo?")["id"]
        for i in range(4)
    ]
    assert len(set(ids_tl)) == 4


def test_human_helpers_and_image_attachment_support():
    assert detect_automated_bot_reply("Thanks for messaging us. We are currently away right now.") == "away_auto_reply"
    assert detect_automated_bot_reply("Airfreight 420/kg, LCL 7500/cbm") is None
    assert "air" in detect_service_modes("China to PH Airfreight & LCL Sea Cargo 40HQ")
    assert "lcl" in detect_service_modes("China to PH Airfreight & LCL Sea Cargo 40HQ")
    assert "fcl" in detect_service_modes("China to PH Airfreight & LCL Sea Cargo 40HQ")

    from datetime import datetime, timedelta
    today = datetime.now()
    assert get_warmup_daily_cap({"first_live_date": today.strftime("%Y-%m-%d")}) == 5
    assert get_warmup_daily_cap({"first_live_date": (today - timedelta(days=4)).strftime("%Y-%m-%d")}) == 8
    assert get_warmup_daily_cap({"first_live_date": (today - timedelta(days=10)).strftime("%Y-%m-%d")}) == 12

    for ext in (".png", ".jpg", ".jpeg", ".webp", ".pdf", ".xlsx"):
        assert ext in ALLOWED_EXTENSIONS
