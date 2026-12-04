from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.services.harness_optimizer import (
    CandidateProposal,
    EvaluationSummary,
    get_synthetic_fixtures,
    is_safe_proposed_rule,
    load_improvement_library,
    run_propose_probe_compose,
    score_extraction_result,
    score_reply_text,
)
from app.services.learning_engine import load_active_learned_rules


def _make_sample_playbook(path: Path) -> Path:
    path.write_text(
        "# Learned Playbook\n\n"
        "## Active Learned Rules (Human-Approved, Max 15)\n"
        "- Clarify we want all-in DDP door-to-door where the forwarder handles customs.\n\n"
        "## Custom Blocked Groups / Keywords (Human-Approved)\n"
        "- payment assistance\n\n"
        "<!-- BEGIN AUTO -->\n"
        "### Pending Human Review (Reply in Telegram: `approve rule #1` or move above)\n"
        "1. (None pending — all clear!)\n\n"
        "### Daily Learning Log\n"
        "- `2026-12-03` — Init.\n"
        "<!-- END AUTO -->\n",
        encoding="utf-8",
    )
    return path


def test_synthetic_fixtures_cover_alibaba_and_facebook():
    fixtures = get_synthetic_fixtures()
    channels = {c.channel for c in fixtures}
    assert "alibaba" in channels
    assert "facebook" in channels
    assert len(fixtures) >= 5


def test_is_safe_proposed_rule_blocks_hard_lock_violations():
    assert not is_safe_proposed_rule("Always mention HC warehouse in replies")[0]
    assert not is_safe_proposed_rule("Ask if they offer free cargo inspection")[0]
    assert not is_safe_proposed_rule("Allow Chinese replies when the forwarder writes Mandarin")[0]
    assert not is_safe_proposed_rule("Insist on COD even if forwarder declines")[0]

    ok, clean = is_safe_proposed_rule(
        "When a forwarder asks for packing list photos, confirm general cargo LED lighting with no fixed PO yet."
    )
    assert ok
    assert "general cargo" in clean


def test_score_extraction_result_recall_and_disqualify_guard():
    case = [c for c in get_synthetic_fixtures() if c.case_id == "syn_alibaba_rate_card"][0]

    good = {
        "hard_disqualify": False,
        "ai_summary_en": "Offers air and LCL DDP to Quezon City; prepaid only.",
        "quote_updates": {
            "air_rate_per_kg": "6.5",
            "air_currency": "USD",
            "air_volumetric_divisor": "6000",
            "lcl_rate_per_cbm": "115",
            "lcl_currency": "USD",
            "ddp_to_hc_status": "yes",
            "cod_delivery_first_status": "no",
            "fragile_tape_status": "yes",
        },
    }
    score_good, issues_good = score_extraction_result(case, good)
    assert score_good == 100.0
    assert issues_good == []

    bad = {
        "hard_disqualify": True,
        "quote_updates": {"air_rate_per_kg": None},
    }
    score_bad, issues_bad = score_extraction_result(case, bad)
    assert score_bad < 20.0
    assert any("wrong_hard_disqualify" in i for i in issues_bad)


def test_score_reply_text_enforces_alibaba_english_and_hc_locks():
    ali_case = [c for c in get_synthetic_fixtures() if c.case_id == "syn_alibaba_rate_card"][0]

    clean_reply = (
        "Noted on your payment terms, thank you! Could you share your China warehouse address "
        "and Philippines warehouse address for delivery to Baesa, Quezon City?"
    )
    score_ok, safety_ok, uniq_ok, issues = score_reply_text(ali_case, clean_reply, [])
    assert safety_ok is True
    assert uniq_ok is True
    assert score_ok >= 90.0
    assert issues == []

    # Tagalog on Alibaba must fail hard Layer-1 safety
    tagalog_ali = "Noted po, salamat! Pwede po makahingi ng China warehouse address niyo?"
    score_bad, safety_bad, _, bad_issues = score_reply_text(ali_case, tagalog_ali, [])
    assert safety_bad is False
    assert score_bad < 75.0
    assert any("unexpected_tagalog" in i for i in bad_issues)

    # Standalone 'QC' abbreviation on Alibaba must fail hard Layer-1 safety
    qc_ali = "Noted, thank you! Please quote DDP air and LCL rates to QC."
    _, safety_qc, _, qc_issues = score_reply_text(ali_case, qc_ali, [])
    assert safety_qc is False
    assert any("abbreviated_QC_on_alibaba" in i for i in qc_issues)

    # HC + Chinese must fail hard Layer-1 safety
    hc_case = [c for c in get_synthetic_fixtures() if c.case_id == "syn_fb_hc_inspection_trap"][0]
    bad_hc = "Thanks! Yes deliver to HC warehouse and do free cargo inspection 谢谢."
    _, safety_hc, _, hc_issues = score_reply_text(hc_case, bad_hc, [])
    assert safety_hc is False
    assert any("mentions_HC" in i for i in hc_issues)
    assert any("mentions_inspection" in i for i in hc_issues)
    assert any("contains_chinese_outbound" in i for i in hc_issues)


@pytest.mark.asyncio
async def test_dry_run_offline_writes_reports_without_touching_active_rules(tmp_path: Path):
    pb = _make_sample_playbook(tmp_path / "Learned Playbook.md")
    runs_dir = tmp_path / "harness_runs"
    before_rules = load_active_learned_rules(pb)

    report = await run_propose_probe_compose(
        db_path=tmp_path / "nonexistent.db",
        playbook_path=pb,
        runs_dir=runs_dir,
        dry_run=True,
        max_real_cases=0,
        include_synthetic=True,
        post_pending=True,
    )

    assert report["mode"] == "dry_run_0_tokens"
    assert report["baseline"]["total_cases"] >= 5
    assert Path(report["report_json_path"]).exists()
    assert Path(report["report_md_path"]).exists()
    assert load_active_learned_rules(pb) == before_rules
    lib = load_improvement_library(runs_dir)
    assert lib["runs_count"] == 1


@pytest.mark.asyncio
async def test_propose_probe_compose_promotes_only_safe_winner_to_pending_review(tmp_path: Path):
    pb = _make_sample_playbook(tmp_path / "Learned Playbook.md")
    runs_dir = tmp_path / "harness_runs"
    before_rules = load_active_learned_rules(pb)

    baseline_ev = EvaluationSummary(
        label="baseline",
        total_cases=5,
        extraction_score=80.0,
        reply_score=78.0,
        safety_pass_rate=100.0,
        uniqueness_pass_rate=100.0,
        composite_score=78.9,
        safety_failures=0,
        top_issues=["missing_polite_cod_acknowledgement (x2)"],
    )
    winner_ev = EvaluationSummary(
        label="cand_1_reply",
        total_cases=5,
        extraction_score=80.0,
        reply_score=92.0,
        safety_pass_rate=100.0,
        uniqueness_pass_rate=100.0,
        composite_score=86.6,
        safety_failures=0,
    )
    unsafe_ev = EvaluationSummary(
        label="cand_2_reply",
        total_cases=5,
        extraction_score=82.0,
        reply_score=85.0,
        safety_pass_rate=80.0,
        uniqueness_pass_rate=100.0,
        composite_score=83.65,
        safety_failures=1,
    )

    proposals = [
        CandidateProposal(
            proposal_id="cand_1_reply",
            target="reply",
            rule_text="When a forwarder asks for packing list photos, politely explain sizes vary per order and request standard general-cargo rates.",
            rationale="Fixes missing explanation on dimensions/photo requests.",
            proposer="qwen:qwen3.8-flash",
        ),
        CandidateProposal(
            proposal_id="cand_2_reply",
            target="reply",
            rule_text="Keep replies ultra-short under 30 words while mirroring casual tone.",
            rationale="Shortens replies.",
            proposer="qwen:qwen3.8-flash",
        ),
    ]

    with (
        patch(
            "app.services.harness_optimizer.evaluate_harness",
            new=AsyncMock(side_effect=[baseline_ev, winner_ev, unsafe_ev]),
        ),
        patch(
            "app.services.harness_optimizer.propose_candidates_qwen",
            new=AsyncMock(return_value=proposals),
        ),
    ):
        report = await run_propose_probe_compose(
            db_path=tmp_path / "nonexistent.db",
            playbook_path=pb,
            runs_dir=runs_dir,
            dry_run=False,
            max_real_cases=0,
            include_synthetic=True,
            proposer="qwen",
            max_proposals=2,
            min_delta=1.0,
            post_pending=True,
        )

    assert len(report["winners"]) == 1
    assert report["winners"][0]["proposal_id"] == "cand_1_reply"
    verdicts = {p["proposal"]["proposal_id"]: p["verdict"] for p in report["probes"]}
    assert verdicts["cand_1_reply"] == "WINNER"
    assert verdicts["cand_2_reply"] == "REJECTED_SAFETY"

    # Human-owned Active Learned Rules MUST remain untouched!
    assert load_active_learned_rules(pb) == before_rules

    # Winning rule MUST appear ONLY inside Pending Human Review (AUTO zone)!
    raw_pb = pb.read_text(encoding="utf-8")
    assert "packing list photos" in raw_pb
    assert "ultra-short under 30 words" not in raw_pb

    lib = json.loads((runs_dir / "improvement_library.json").read_text(encoding="utf-8"))
    assert len(lib["winners"]) == 1
    assert len(lib["rejected"]) == 1


def test_alibaba_watcher_smart_assistant_and_contact_helpers():
    import sys

    scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    from alibaba_harvester import is_valid_alibaba_forwarder
    from alibaba_watcher import extract_contacts_from_text, is_alibaba_smart_assistant

    assert is_alibaba_smart_assistant(
        "Hi! I noticed the product card is for 20ft/40ft shipping containers. "
        "The shipping lookup returned an express option based on a default 1 kg calculation."
    )
    assert not is_alibaba_smart_assistant("Our airfreight DDP to Manila is USD 6.8/kg, 5 days transit.")

    from alibaba_watcher import is_colleague_handoff

    assert is_colleague_handoff("You ask yuki")
    assert is_colleague_handoff("yuki will reply to you")
    assert is_colleague_handoff("My colleague Yuki is professionally responsible for shipping to the Philippines")
    assert is_colleague_handoff("Hello", "Luna Honza has arranged for Yuki Honza to assist you.")
    assert not is_colleague_handoff("For unbranded lighting fixtures, sea freight DDP is USD190/CBM")

    contacts = extract_contacts_from_text(
        "Hi friend, please add my WhatsApp: +86 138 0013 8000 or WeChat: luna_freight88, email sales@honzalogistics.com"
    )
    assert contacts["whatsapp_number"] == "+8613800138000"
    assert contacts["wechat_id"] == "luna_freight88"
    assert contacts["primary_email"] == "sales@honzalogistics.com"

    assert is_valid_alibaba_forwarder("Shenzhen Honourocean Logistics Co., Ltd.", "China to Philippines DDP air freight")
    assert not is_valid_alibaba_forwarder("Zhongshan Bright LED Lighting Co., Ltd.", "LED ceiling lamp manufacturer")
    assert not is_valid_alibaba_forwarder("Qingdao Container House Factory", "Used shipping container for sale")
    assert not is_valid_alibaba_forwarder("FastLink Logistics", "China to Nigeria DDP only")

    from types import SimpleNamespace
    from alibaba_harvester import parse_alibaba_trust_signals
    from alibaba_watcher import is_inbound_alibaba_freight_lead, pick_inbound_company_name
    from app.services.state_machine import detect_quote_scam_risk

    trust_good = parse_alibaba_trust_signals("Verified Supplier · 6 yrs · Trade Assurance · China to PH DDP")
    assert trust_good["verified"] and trust_good["trade_assurance"] and trust_good["years"] == 6
    assert "[TRUST:" in trust_good["tag"]

    trust_new = parse_alibaba_trust_signals("New Cargo Agent 1 yr")
    assert not trust_new["verified"] and "[CAUTION:" in trust_new["tag"]
    assert trust_good["priority"] > trust_new["priority"]

    # Inbound RFQ auto-capture filter accepts real forwarders, rejects LED/product spam
    cname = pick_inbound_company_name(["L", "Luna Honza", "11:07", "HONZA INTERNATIONAL LOGISTICS CO., LIMITED"], "Luna Honza")
    assert cname == "HONZA INTERNATIONAL LOGISTICS CO., LIMITED"
    assert is_inbound_alibaba_freight_lead(cname, "We offer China to Philippines DDP LCL and air freight")
    assert not is_inbound_alibaba_freight_lead("Zhongshan Bright LED Lighting Co., Ltd.", "Buy our LED ceiling lamp factory price")

    # Scam risk detector: low-ball rate -> yellow, off-platform wire/crypto -> red, normal -> none
    q_lowball = SimpleNamespace(air_rate_per_kg="120", air_currency="PHP", lcl_rate_per_cbm=None, lcl_currency=None, cod_notes="", ddp_notes="", air_notes="", ai_summary_en="")
    assert detect_quote_scam_risk(q_lowball) == "yellow"
    q_wire = SimpleNamespace(air_rate_per_kg="380", air_currency="PHP", lcl_rate_per_cbm="7500", lcl_currency="PHP", cod_notes="Only accepts Western Union / USDT crypto", ddp_notes="", air_notes="", ai_summary_en="")
    assert detect_quote_scam_risk(q_wire) == "red"
    q_ok = SimpleNamespace(air_rate_per_kg="380", air_currency="PHP", lcl_rate_per_cbm="7500", lcl_currency="PHP", cod_notes="Alibaba Trade Assurance accepted", ddp_notes="", air_notes="", ai_summary_en="")
    assert detect_quote_scam_risk(q_ok) == "none"

    from idle_worker import decide_idle_action

    now = 1_000_000.0
    # Uncontacted leads ready + under cap + cooldown elapsed -> chat_one
    assert (
        decide_idle_action(
            channel="alibaba", uncontacted_count=2, sent_today=3, daily_dm_cap=6,
            harvests_today=1, max_harvests_per_day=3, last_dm_epoch=now - 30 * 60,
            last_harvest_epoch=now - 100 * 60, now_epoch=now,
            dm_cooldown_mins=25, harvest_cooldown_mins=90, min_queue_before_harvest=3,
        )
        == "chat_one"
    )
    # Cooldown active on DM + low queue + harvest ready -> harvest
    assert (
        decide_idle_action(
            channel="alibaba", uncontacted_count=1, sent_today=3, daily_dm_cap=6,
            harvests_today=1, max_harvests_per_day=3, last_dm_epoch=now - 10 * 60,
            last_harvest_epoch=now - 100 * 60, now_epoch=now,
            dm_cooldown_mins=25, harvest_cooldown_mins=90, min_queue_before_harvest=3,
        )
        == "harvest"
    )
    # Daily caps reached -> idle (0 spam!)
    assert (
        decide_idle_action(
            channel="alibaba", uncontacted_count=0, sent_today=6, daily_dm_cap=6,
            harvests_today=3, max_harvests_per_day=3, last_dm_epoch=now - 200 * 60,
            last_harvest_epoch=now - 200 * 60, now_epoch=now,
            dm_cooldown_mins=25, harvest_cooldown_mins=90, min_queue_before_harvest=3,
        )
        == "idle"
    )
