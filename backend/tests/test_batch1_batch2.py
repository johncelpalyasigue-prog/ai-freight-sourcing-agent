"""Unit tests for Batch 1 (Kill-Switch, Clean 2-Tab Excel, Evidence) & Batch 2 (Harvester Filter, Alibaba Channel)."""
import io
import sys
from pathlib import Path
from types import SimpleNamespace
import openpyxl

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from app.services.exporter import EXPORT_COLUMNS, generate_excel_bytes  # noqa: E402
from app.services.message_diversity import check_message_uniqueness  # noqa: E402
from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner  # noqa: E402
from fb_safety import is_automation_paused, is_irrelevant_fb_page  # noqa: E402


def test_airline_and_wrong_country_harvester_filter():
    assert is_irrelevant_fb_page("China Airlines 中華航空", "https://www.facebook.com/chinaairlinesmalaysia")
    assert is_irrelevant_fb_page("DNP Shipping Co.,Ltd.", "https://www.facebook.com/dnpshippingVietNam")
    assert is_irrelevant_fb_page("Fast Cargo China to Nigeria", "https://www.facebook.com/fastnigeria")
    assert not is_irrelevant_fb_page("YC Philippines Logistics", "https://www.facebook.com/profile.php?id=61565799461171")
    assert not is_irrelevant_fb_page("BH Logistic Philippines", "https://www.facebook.com/profile.php?id=61594101150602")


def test_global_pause_kill_switch_flag(tmp_path: Path):
    flag = tmp_path / "automation_paused.flag"
    paused, _ = is_automation_paused(api_base=None, flag_path=flag)
    assert not paused
    flag.write_text("paused\n", encoding="utf-8")
    paused2, src = is_automation_paused(api_base=None, flag_path=flag)
    assert paused2 and src == "local_pause_flag"


def test_alibaba_lock_isolated_acquisition(tmp_path: Path, monkeypatch):
    import alibaba_lock

    monkeypatch.setattr(alibaba_lock, "LOCK_FILE", tmp_path / "alibaba_browser.lock")
    with alibaba_browser_lock("unit_test_alibaba", wait_seconds=1) as acquired:
        assert acquired
        owner = current_alibaba_lock_owner()
        assert owner is not None and owner["job"] == "unit_test_alibaba"
    assert current_alibaba_lock_owner() is None


def test_excel_two_tabs_evidence_inspection_and_lcl_target():
    assert "Cargo Inspection" in EXPORT_COLUMNS
    assert "LCL vs 7K Target" in EXPORT_COLUMNS
    assert "DDP to Baesa QC" in EXPORT_COLUMNS
    assert "Quote Evidence / Source" in EXPORT_COLUMNS
    assert "Platform" in EXPORT_COLUMNS

    q_active = SimpleNamespace(
        compliance_score=47,
        flags_json='{"ddp":"green","cod":"yellow","lcl_price_target":"yellow","free_inspection":"paid"}',
        lcl_rate_per_cbm="7500",
        lcl_currency="PHP",
        lcl_min_cbm="0.5",
        lcl_pro_rata_status="yes",
        air_rate_per_kg="400",
        air_volumetric_divisor="6000",
        fcl_20ft_rate=None,
        fcl_40ft_rate=None,
        fcl_40hq_rate=None,
        containers_per_week="2",
        lcl_transit_days="12-15",
        air_transit_days="3-5",
        free_inspection_status="paid",
        free_inspection_notes="RMB 20/box",
        fragile_tape_status="yes",
        ddp_to_hc_status="yes",
        cod_delivery_first_status="no",
        china_warehouse_address="Guangzhou Baiyun",
        china_contact_person="Mr Lin",
        china_contact_number="13800138000",
        ph_warehouse_address="Quezon City",
        ph_contact_person="Ana",
        ph_contact_number="09171234567",
        ai_summary_en="Reliable air and LCL forwarder.",
    )
    msg_in = SimpleNamespace(
        direction="inbound",
        body_english="Airfreight PHP 400/kg and LCL PHP 7500/CBM",
        body_original="Airfreight PHP 400/kg and LCL PHP 7500/CBM",
        attachments_json='[{"filename":"rate_card.jpg"}]',
    )
    fwd_active = SimpleNamespace(
        company_name="BH Logistic Philippines",
        source="facebook",
        state="COMPLETE_FLAGGED",
        google_rating=None,
        google_reviews_count=None,
        maps_address=None,
        primary_email=None,
        phone_numbers_json=None,
        whatsapp_number="09171234567",
        wechat_id=None,
        telegram_handle=None,
        website_url="https://www.facebook.com/profile.php?id=61594101150602",
        quote=q_active,
        messages=[msg_in],
    )
    fwd_junk = SimpleNamespace(
        company_name="China",
        source="serper",
        state="DISQUALIFIED_HARD",
        google_rating=None,
        google_reviews_count=None,
        maps_address=None,
        primary_email=None,
        phone_numbers_json=None,
        whatsapp_number=None,
        wechat_id=None,
        telegram_handle=None,
        website_url="https://example.com/blog",
        quote=None,
        messages=[],
    )

    raw = generate_excel_bytes([fwd_active, fwd_junk])
    wb = openpyxl.load_workbook(io.BytesIO(raw))
    assert wb.sheetnames == [
        "Executive Overview",
        "Active Forwarder Comparison",
        "Contacts Ready (WA & Viber)",
        "Excluded or Disqualified",
    ]
    ws_active = wb["Active Forwarder Comparison"]
    ws_contacts = wb["Contacts Ready (WA & Viber)"]
    ws_excl = wb["Excluded or Disqualified"]
    assert ws_active.max_row == 4
    assert ws_contacts.max_row == 4
    assert ws_excl.max_row == 4
    assert ws_active.cell(4, 1).value == "BH Logistic Philippines"
    assert ws_excl.cell(4, 1).value == "China"
    ev_col = EXPORT_COLUMNS.index("Quote Evidence / Source") + 1
    ev_val = ws_active.cell(4, ev_col).value
    assert "rate_card.jpg" in ev_val and "PHP 400/kg" in ev_val
    insp_col = EXPORT_COLUMNS.index("Cargo Inspection") + 1
    assert "Paid" in ws_active.cell(4, insp_col).value and "RMB 20/box" in ws_active.cell(4, insp_col).value
    tgt_col = EXPORT_COLUMNS.index("LCL vs 7K Target") + 1
    assert "Negotiate" in ws_active.cell(4, tgt_col).value


def test_alibaba_channel_diversity_gate():
    bad_hc = check_message_uniqueness("Ship DDP to HC Warehouse in Manila please.", [], channel="alibaba")
    assert not bad_hc.passed
    bad_dear = check_message_uniqueness("Dear Supplier Team, please quote airfreight to Manila.", [], channel="alibaba")
    assert not bad_dear.passed
    ok = check_message_uniqueness(
        "Hello! Do you ship unbranded lighting fixtures DDP from China to Baesa, Quezon City? What is your airfreight rate per kg?",
        [],
        channel="alibaba",
    )
    assert ok.passed


def test_alibaba_warmup_followup_enrich_and_ack_guard():
    import sys
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    from alibaba_chatter import is_alibaba_followup_eligible
    from alibaba_human import get_alibaba_warmup_daily_cap
    from fb_safety import is_ack_or_checking_only
    from idle_worker import decide_idle_action

    # Warm-up scaling: Day 1 -> 6, Day 2-3 -> 8, Day 4+ -> 12, recent gate -> 6
    assert get_alibaba_warmup_daily_cap({"daily_sent": {"2026-12-04": 6}}) == 6
    assert get_alibaba_warmup_daily_cap({"daily_sent": {"2026-12-03": 5, "2026-12-04": 6}}) == 8
    assert get_alibaba_warmup_daily_cap({"daily_sent": {"d1": 6, "d2": 8, "d3": 8, "d4": 8}}) == 12
    assert get_alibaba_warmup_daily_cap({
        "daily_sent": {"d1": 6, "d2": 8, "d3": 8, "d4": 8},
        "last_gate_hit_at": datetime.now(timezone.utc).isoformat(),
    }) == 6

    # 4h follow-up eligibility
    now_utc = datetime.now(timezone.utc)
    silent_5h = {
        "id": 57,
        "state": "INITIAL_SENT",
        "last_reply_at": None,
        "website_url": "https://chenxingda.en.alibaba.com/company_profile.html",
        "last_contacted_at": (now_utc - timedelta(hours=5)).isoformat(),
    }
    assert is_alibaba_followup_eligible(silent_5h, set(), now_utc=now_utc, min_hours=4.0) is True
    assert is_alibaba_followup_eligible(silent_5h, {57}, now_utc=now_utc, min_hours=4.0) is False

    # Idle worker priority: legacy multi-turn picks followup_one; default one-shot skips followup_one -> enrich_one
    act_fup = decide_idle_action(
        channel="alibaba", uncontacted_count=4, sent_today=6, daily_dm_cap=6,
        harvests_today=1, max_harvests_per_day=3, last_dm_epoch=0, last_harvest_epoch=0,
        now_epoch=10000, dm_cooldown_mins=25, harvest_cooldown_mins=90, min_queue_before_harvest=3,
        followup_eligible_count=1, followups_today=0, enrich_eligible_count=3, enriches_today=0,
        one_shot_outreach_only=False,
    )
    assert act_fup == "followup_one"

    act_fup_oneshot = decide_idle_action(
        channel="alibaba", uncontacted_count=4, sent_today=6, daily_dm_cap=6,
        harvests_today=1, max_harvests_per_day=3, last_dm_epoch=0, last_harvest_epoch=0,
        now_epoch=10000, dm_cooldown_mins=25, harvest_cooldown_mins=90, min_queue_before_harvest=3,
        followup_eligible_count=1, followups_today=0, enrich_eligible_count=3, enriches_today=0,
    )
    assert act_fup_oneshot == "enrich_one"

    act_enr = decide_idle_action(
        channel="alibaba", uncontacted_count=4, sent_today=6, daily_dm_cap=6,
        harvests_today=1, max_harvests_per_day=3, last_dm_epoch=0, last_harvest_epoch=0,
        now_epoch=10000, dm_cooldown_mins=25, harvest_cooldown_mins=90, min_queue_before_harvest=3,
        followup_eligible_count=0, followups_today=0, enrich_eligible_count=3, enriches_today=0,
    )
    assert act_enr == "enrich_one"

    # Ack / checking patience guard
    assert is_ack_or_checking_only("👍") is True
    assert is_ack_or_checking_only("Okay, understood. I will confirm and reply to you") is True
    assert is_ack_or_checking_only("Our LCL rate is USD 190/CBM") is False
    assert is_ack_or_checking_only("What product is it?") is False

    # Balanced rotating PH-only FB query bank: Air + LCL + FCL, no stale pairs.
    from fb_group_harvester import ROTATING_PH_QUERY_PAIRS, pick_rotating_fb_queries
    st_rot: dict = {}
    seen_pairs = [tuple(pick_rotating_fb_queries(st_rot)) for _ in range(len(ROTATING_PH_QUERY_PAIRS))]
    assert len(set(seen_pairs)) == len(ROTATING_PH_QUERY_PAIRS)
    joined_all = " ".join(a + " " + b for a, b in seen_pairs).lower()
    assert "fcl" in joined_all and "lcl" in joined_all and "air" in joined_all
    assert "整柜" in joined_all and "拼箱" in joined_all
    for air_q, sea_q in seen_pairs:
        assert any(k in (air_q + sea_q).lower() for k in ("manila", "philippines", "菲律宾", "马尼拉"))


def test_lcl_7k_target_flag_and_required_inspection_stage1():
    from app.services.state_machine import compute_quote_score_and_flags, evaluate_lcl_vs_target

    def _q(**kw):
        defaults = dict(
            ddp_to_hc_status="yes",
            lcl_rate_per_cbm=None,
            lcl_currency=None,
            lcl_pro_rata_status="unknown",
            air_rate_per_kg=None,
            air_currency=None,
            air_volumetric_divisor=None,
            containers_per_week=None,
            lcl_transit_days=None,
            air_transit_days=None,
            free_inspection_status="unknown",
            fragile_tape_status="unknown",
            cod_delivery_first_status="unknown",
            china_warehouse_address=None,
            ph_warehouse_address=None,
            ph_contact_person=None,
            ph_contact_number=None,
            cod_notes=None,
            ddp_notes=None,
            air_notes=None,
            ai_summary_en=None,
        )
        defaults.update(kw)
        return SimpleNamespace(**defaults)

    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="6700", lcl_currency="PHP"))[0] == "green"
    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="7000", lcl_currency="PHP"))[0] == "green"
    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="7500", lcl_currency="PHP"))[0] == "yellow"
    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="180", lcl_currency="USD"))[0] == "red"
    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="120", lcl_currency="USD"))[0] == "green"
    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="820", lcl_currency="RMB"))[0] == "green"
    assert evaluate_lcl_vs_target(_q(lcl_rate_per_cbm="200 (1-5cbm), 180 (5-10cbm)", lcl_currency="USD"))[0] == "red"

    _, flags, missing_s1, _ = compute_quote_score_and_flags(
        _q(lcl_rate_per_cbm="180", lcl_currency="USD", free_inspection_status="unknown")
    )
    assert flags["lcl_price_target"] == "red"
    assert flags["free_inspection"] == "missing"
    assert "free_inspection_status" in missing_s1

    _, flags_paid, missing_paid, _ = compute_quote_score_and_flags(
        _q(lcl_rate_per_cbm="6800", lcl_currency="PHP", free_inspection_status="paid")
    )
    assert flags_paid["lcl_price_target"] == "green"
    assert flags_paid["free_inspection"] == "yellow"
    assert "free_inspection_status" not in missing_paid


def test_independent_channel_pause_flags_and_telegram_commands(tmp_path: Path, monkeypatch):
    master = tmp_path / "automation_paused.flag"
    fb_flag = tmp_path / "fb_paused.flag"
    ali_flag = tmp_path / "alibaba_paused.flag"

    # Both enabled by default
    assert not is_automation_paused(api_base=None, flag_path=master, channel="facebook")[0]
    assert not is_automation_paused(api_base=None, flag_path=master, channel="alibaba")[0]

    # FB-only mode (alibaba_paused.flag present)
    ali_flag.write_text("alibaba_paused\n", encoding="utf-8")
    assert not is_automation_paused(api_base=None, flag_path=master, channel="facebook")[0]
    ali_p, ali_src = is_automation_paused(api_base=None, flag_path=master, channel="alibaba")
    assert ali_p and ali_src == "local_alibaba_pause_flag"

    # Alibaba-only mode (fb_paused.flag present, alibaba cleared)
    ali_flag.unlink()
    fb_flag.write_text("fb_paused\n", encoding="utf-8")
    fb_p, fb_src = is_automation_paused(api_base=None, flag_path=master, channel="facebook")
    assert fb_p and fb_src == "local_fb_pause_flag"
    assert not is_automation_paused(api_base=None, flag_path=master, channel="alibaba")[0]

    # Master pause overrides both
    master.write_text("paused\n", encoding="utf-8")
    assert is_automation_paused(api_base=None, flag_path=master, channel="facebook")[0]
    assert is_automation_paused(api_base=None, flag_path=master, channel="alibaba")[0]

    # Telegram command routing for fb_only / alibaba_only / taobao lang / both / pause fb / pause alibaba
    import cloud_scheduler

    calls: list[dict] = []
    monkeypatch.setattr(cloud_scheduler, "_post_channel_mode", lambda payload: calls.append(payload))

    assert "Facebook Agent ONLY" in cloud_scheduler._handle_telegram_text("fb lang muna")
    assert "Alibaba Agent ONLY" in cloud_scheduler._handle_telegram_text("taobao lang")
    assert "Parehong Facebook at Alibaba" in cloud_scheduler._handle_telegram_text("run both")
    assert "PAUSE muna ang Facebook" in cloud_scheduler._handle_telegram_text("pause fb")
    assert "PAUSE muna ang Alibaba" in cloud_scheduler._handle_telegram_text("pause alibaba")
    assert "ON na ulit ang Facebook" in cloud_scheduler._handle_telegram_text("resume fb")
    assert "ON na ulit ang Alibaba" in cloud_scheduler._handle_telegram_text("resume taobao")
    assert calls == [
        {"mode": "fb_only"},
        {"mode": "alibaba_only"},
        {"mode": "both"},
        {"fb_enabled": False},
        {"alibaba_enabled": False},
        {"fb_enabled": True},
        {"alibaba_enabled": True},
    ]


def test_watchdog_skips_disabled_channel_chrome(monkeypatch):
    import health_watchdog

    monkeypatch.setattr(health_watchdog, "check_backend", lambda: True)
    monkeypatch.setattr(health_watchdog, "ALIBABA_PROFILE_DIR", Path(__file__).parent)
    monkeypatch.setattr(health_watchdog, "active_checkpoint_pause", lambda: None)
    monkeypatch.setattr(health_watchdog, "active_alibaba_pause", lambda: None)

    checked_ports: list[str] = []

    def fake_cdp(url: str = "http://127.0.0.1:9222") -> bool:
        checked_ports.append(url)
        return True

    monkeypatch.setattr(health_watchdog, "check_chrome_cdp", fake_cdp)

    # FB-only mode: should ONLY probe :9222, NEVER :9223
    def fake_paused_fb_only(api_base=None, channel=None):
        if channel == "alibaba":
            return True, "local_alibaba_pause_flag"
        return False, ""

    monkeypatch.setattr(health_watchdog, "is_automation_paused", fake_paused_fb_only)
    st_fb = health_watchdog.run_watchdog(check_only=True)
    assert st_fb["fb_enabled"] is True and st_fb["alibaba_enabled"] is False
    assert checked_ports == ["http://127.0.0.1:9222"]

    # Alibaba-only mode: should probe Alibaba Chat :9223 & Scraper :9224, NEVER FB :9222
    checked_ports.clear()

    def fake_paused_ali_only(api_base=None, channel=None):
        if channel == "facebook":
            return True, "local_fb_pause_flag"
        return False, ""

    monkeypatch.setattr(health_watchdog, "is_automation_paused", fake_paused_ali_only)
    st_ali = health_watchdog.run_watchdog(check_only=True)
    assert st_ali["fb_enabled"] is False and st_ali["alibaba_enabled"] is True
    assert checked_ports == ["http://127.0.0.1:9223", "http://127.0.0.1:9224"]
