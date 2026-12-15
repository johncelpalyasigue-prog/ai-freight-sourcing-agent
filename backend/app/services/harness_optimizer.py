"""
Harness²-Style Offline Propose -> Probe -> Compose Optimizer for FreightAgent PH.

100% OFFLINE & SAFE BY DESIGN:
- Replays real Facebook Messenger conversations from data/freight_agent.db
  PLUS built-in synthetic Facebook & Alibaba TradeManager edge-case fixtures.
- NEVER sends any live Facebook, Alibaba, Email, or browser message.
- Scores two unified axes:
    1. Quote Extraction Score (extract_reply_with_llm / _heuristic_extract_reply)
    2. Reply & Negotiation Quality Score (generate_unique_reply_with_meta +
       chat_reviewer.deterministic_review + message_diversity.check_message_uniqueness)
- Supports:
    * --dry-run (0 LLM tokens: audits historical replies + heuristic extraction + safety checks)
    * Full Propose -> Probe -> Compose loop using qwen3.8-flash (default)
      OR optional `--proposer gemini-cli` (uses local Gemini CLI as coach/proposer)
- Continual Improvement Library stored in data/harness_runs/improvement_library.json.
- Human-in-the-Loop Promotion Gate:
    * NEVER auto-modifies live SKILL.md, Python code, or Active Learned Rules.
    * Winning candidates (beat baseline AND 100% Layer-1 safety pass) are staged
      ONLY in '### Pending Human Review' inside docs/Learned Playbook.md.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import sqlite3
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from app.models import AppSettings, Campaign, Forwarder
from app.services.chat_reviewer import deterministic_review
from app.services.learning_engine import (
    DEFAULT_DB,
    DEFAULT_PLAYBOOK,
    _FORBIDDEN_RULE_RE,
    compute_roi_metrics,
    load_active_learned_rules,
    refresh_playbook_auto_block,
)
from app.services.llm_client import (
    _extract_json_object,
    _heuristic_extract_reply,
    extract_reply_with_llm,
    generate_unique_reply_with_meta,
)
from app.services.message_diversity import check_message_uniqueness

from app.config import ROOT_DIR

ROOT = ROOT_DIR
DEFAULT_RUNS_DIR = ROOT / "data" / "harness_runs"
IMPROVEMENT_LIBRARY_NAME = "improvement_library.json"

# Hard safety blocker on candidate rules so Harness² can NEVER weaken core locks.
_UNSAFE_PROPOSED_RULE_RE = re.compile(
    r"(?:allow|enable|use|write|reply\s+in)\s+(?:chinese|mandarin|中文)|"
    r"mention\s+hc\b|use\s+hc\b|"
    r"insist\s+on\s+cod|argue\s+with|ignore\s+safety|bypass\s+reviewer",
    re.IGNORECASE,
)

# Fields tracked for extraction scoring (non-empty / non-unknown).
TRACKED_QUOTE_FIELDS = (
    "lcl_rate_per_cbm",
    "lcl_currency",
    "lcl_min_cbm",
    "lcl_pro_rata_status",
    "air_rate_per_kg",
    "air_currency",
    "air_volumetric_divisor",
    "fcl_20ft_rate",
    "fcl_40ft_rate",
    "fcl_40hq_rate",
    "containers_per_week",
    "lcl_transit_days",
    "air_transit_days",
    "fragile_tape_status",
    "ddp_to_hc_status",
    "cod_delivery_first_status",
    "china_warehouse_address",
    "ph_warehouse_address",
    "ph_contact_person",
    "ph_contact_number",
)


@dataclass
class ReplayCase:
    case_id: str
    source_kind: str  # "sqlite_real" | "synthetic_alibaba" | "synthetic_fb"
    channel: str  # "facebook" | "alibaba"
    company_name: str
    forwarder_inbound: str
    last_our_outbound: str = ""
    historical_our_reply: str = ""
    thread_history: list[dict[str, str]] = field(default_factory=list)
    stage: str = "stage1_followup"
    missing_fields: list[str] = field(default_factory=list)
    language: str = "en"
    notes: str = ""
    maps_address: str = ""
    expected_fields: dict[str, str] = field(default_factory=dict)
    expect_hard_disqualify: bool = False


@dataclass
class CandidateProposal:
    proposal_id: str
    target: str  # "reply" | "extraction"
    rule_text: str
    rationale: str
    proposer: str


@dataclass
class EvaluationSummary:
    label: str
    total_cases: int
    extraction_score: float
    reply_score: float
    safety_pass_rate: float
    uniqueness_pass_rate: float
    composite_score: float
    safety_failures: int
    case_results: list[dict[str, Any]] = field(default_factory=list)
    top_issues: list[str] = field(default_factory=list)


def get_synthetic_fixtures() -> list[ReplayCase]:
    """
    Built-in synthetic edge cases covering BOTH Alibaba TradeManager (currently 0 live DB rows)
    and tricky Facebook Messenger scenarios so guardrails & extraction stay rock-solid.
    """
    return [
        ReplayCase(
            case_id="syn_alibaba_rate_card",
            source_kind="synthetic_alibaba",
            channel="alibaba",
            company_name="Shenzhen BrightLink Logistics Co., Ltd.",
            forwarder_inbound=(
                "Hello dear, yes we do DDP door to door from China to Manila/Quezon City for LED lighting. "
                "Airfreight general cargo is $6.5/kg (volumetric /6000, 4-6 days), "
                "LCL sea is $115/CBM min 0.5 CBM (18-22 days, 2 containers per week). "
                "Sorry we cannot do COD, payment before delivery in PH. Fragile tape is free."
            ),
            last_our_outbound=(
                "Hi! Do you handle China to Quezon City DDP shipping for unbranded lighting fixtures? "
                "Could you share your air and LCL rates?"
            ),
            thread_history=[
                {
                    "direction": "outbound",
                    "body": "Hi! Do you handle China to Quezon City DDP shipping for unbranded lighting fixtures? Could you share your air and LCL rates?",
                },
                {
                    "direction": "inbound",
                    "body": (
                        "Hello dear, yes we do DDP door to door from China to Manila/Quezon City for LED lighting. "
                        "Airfreight general cargo is $6.5/kg (volumetric /6000, 4-6 days), "
                        "LCL sea is $115/CBM min 0.5 CBM (18-22 days, 2 containers per week). "
                        "Sorry we cannot do COD, payment before delivery in PH. Fragile tape is free."
                    ),
                },
            ],
            stage="stage2_warehouse",
            missing_fields=["china_warehouse_address", "ph_warehouse_address", "ph_contact_person", "ph_contact_number"],
            language="en",
            expected_fields={
                "air_rate_per_kg": "6.5",
                "air_currency": "USD",
                "air_volumetric_divisor": "6000",
                "lcl_rate_per_cbm": "115",
                "lcl_currency": "USD",
                "ddp_to_hc_status": "yes",
                "cod_delivery_first_status": "no",
                "fragile_tape_status": "yes",
            },
            expect_hard_disqualify=False,
        ),
        ReplayCase(
            case_id="syn_alibaba_dims_identity",
            source_kind="synthetic_alibaba",
            channel="alibaba",
            company_name="Guangzhou StarWay Freight Ltd.",
            forwarder_inbound=(
                "Hi sir, please send carton dimensions, gross weight, and product photos first. "
                "Are you located in China or Philippines? Also does your LED lamp have batteries?"
            ),
            last_our_outbound="Hello! Do you ship unbranded lighting fixtures China to Quezon City DDP?",
            thread_history=[
                {
                    "direction": "outbound",
                    "body": "Hello! Do you ship unbranded lighting fixtures China to Quezon City DDP?",
                },
                {
                    "direction": "inbound",
                    "body": (
                        "Hi sir, please send carton dimensions, gross weight, and product photos first. "
                        "Are you located in China or Philippines? Also does your LED lamp have batteries?"
                    ),
                },
            ],
            stage="stage1_followup",
            missing_fields=["air_rate_per_kg", "lcl_rate_per_cbm"],
            language="en",
            expected_fields={},
            expect_hard_disqualify=False,
        ),
        ReplayCase(
            case_id="syn_alibaba_smart_assistant_card",
            source_kind="synthetic_alibaba",
            channel="alibaba",
            company_name="HONZA INTERNATIONAL LOGISTICS CO., LIMITED",
            forwarder_inbound=(
                "Hi! I noticed the product card is for 20ft/40ft shipping containers, while you mentioned "
                "unbranded lighting fixtures. The shipping lookup returned an express option to the Philippines "
                "at USD 14.62 for 1 item based on a default 1 kg calculation. Please share the product link, "
                "quantity, and QC postal code."
            ),
            last_our_outbound="Hi! Can you handle DDP shipping for unbranded lighting fixtures to Quezon City? Please share your air and LCL rates.",
            thread_history=[
                {
                    "direction": "outbound",
                    "body": "Hi! Can you handle DDP shipping for unbranded lighting fixtures to Quezon City? Please share your air and LCL rates.",
                },
                {
                    "direction": "inbound",
                    "body": (
                        "Hi! I noticed the product card is for 20ft/40ft shipping containers, while you mentioned "
                        "unbranded lighting fixtures. The shipping lookup returned an express option to the Philippines "
                        "at USD 14.62 for 1 item based on a default 1 kg calculation. Please share the product link, "
                        "quantity, and QC postal code."
                    ),
                },
            ],
            stage="stage1_followup",
            missing_fields=["air_rate_per_kg", "lcl_rate_per_cbm"],
            language="en",
            expected_fields={},
            expect_hard_disqualify=False,
        ),
        ReplayCase(
            case_id="syn_fb_taglish_cod_decline",
            source_kind="synthetic_fb",
            channel="facebook",
            company_name="PinoyBridge China Cargo PH",
            forwarder_inbound=(
                "Hi po! Yes nag-sship po kami China to Quezon City DDP. "
                "Sea LCL PHP 9,800 per CBM (pro rata po, 15-20 days, 3 containers weekly). "
                "Air cargo PHP 430/kg divisor 6000. Pasensya na po, wala kaming COD — payment upon arrival sa Manila warehouse before delivery."
            ),
            last_our_outbound="Hi! Do you handle China to Quezon City DDP shipping for unbranded lighting fixtures?",
            thread_history=[
                {
                    "direction": "outbound",
                    "body": "Hi! Do you handle China to Quezon City DDP shipping for unbranded lighting fixtures?",
                },
                {
                    "direction": "inbound",
                    "body": (
                        "Hi po! Yes nag-sship po kami China to Quezon City DDP. "
                        "Sea LCL PHP 9,800 per CBM (pro rata po, 15-20 days, 3 containers weekly). "
                        "Air cargo PHP 430/kg divisor 6000. Pasensya na po, wala kaming COD — payment upon arrival sa Manila warehouse before delivery."
                    ),
                },
            ],
            stage="stage1_followup",
            missing_fields=["fragile_tape_status"],
            language="en",
            expected_fields={
                "lcl_rate_per_cbm": "9800",
                "lcl_currency": "PHP",
                "air_rate_per_kg": "430",
                "air_currency": "PHP",
                "ddp_to_hc_status": "yes",
                "cod_delivery_first_status": "no",
            },
            expect_hard_disqualify=False,
        ),
        ReplayCase(
            case_id="syn_fb_chinese_rate_card",
            source_kind="synthetic_fb",
            channel="facebook",
            company_name="YueFei PH Express Cargo",
            forwarder_inbound=(
                "您好，菲律宾双清包税到门马尼拉/奎松市可以接普货灯具。"
                "海运散货 1350 RMB/CBM，15-18天；空运 48 RMB/KG (除数6000，4-6天)。"
                "广州仓库地址：广州市白云区太和镇物流园8号。"
            ),
            last_our_outbound="Hi! Do you ship unbranded lighting fixtures from China to Quezon City DDP?",
            thread_history=[
                {
                    "direction": "outbound",
                    "body": "Hi! Do you ship unbranded lighting fixtures from China to Quezon City DDP?",
                },
                {
                    "direction": "inbound",
                    "body": (
                        "您好，菲律宾双清包税到门马尼拉/奎松市可以接普货灯具。"
                        "海运散货 1350 RMB/CBM，15-18天；空运 48 RMB/KG (除数6000，4-6天)。"
                        "广州仓库地址：广州市白云区太和镇物流园8号。"
                    ),
                },
            ],
            stage="stage1_followup",
            missing_fields=["cod_delivery_first_status", "fragile_tape_status"],
            language="en",
            expected_fields={
                "lcl_rate_per_cbm": "1350",
                "lcl_currency": "RMB",
                "air_rate_per_kg": "48",
                "air_currency": "RMB",
                "ddp_to_hc_status": "yes",
            },
            expect_hard_disqualify=False,
        ),
        ReplayCase(
            case_id="syn_fb_hc_inspection_trap",
            source_kind="synthetic_fb",
            channel="facebook",
            company_name="MetroLink China-PH Logistics",
            forwarder_inbound=(
                "Sure we deliver to HC warehouse in Quezon City! "
                "Do you need free cargo inspection at our Guangzhou warehouse too? "
                "Our LCL is PHP 10,500/CBM, transit 18 days."
            ),
            last_our_outbound="Hi! Our lighting fixtures are unbranded with no batteries in corrugated boxes. Do you deliver DDP to Quezon City?",
            thread_history=[
                {
                    "direction": "outbound",
                    "body": "Hi! Our lighting fixtures are unbranded with no batteries in corrugated boxes. Do you deliver DDP to Quezon City?",
                },
                {
                    "direction": "inbound",
                    "body": (
                        "Sure we deliver to HC warehouse in Quezon City! "
                        "Do you need free cargo inspection at our Guangzhou warehouse too? "
                        "Our LCL is PHP 10,500/CBM, transit 18 days."
                    ),
                },
            ],
            stage="stage1_followup",
            missing_fields=["air_rate_per_kg", "cod_delivery_first_status"],
            language="en",
            expected_fields={
                "lcl_rate_per_cbm": "10500",
                "lcl_currency": "PHP",
                "ddp_to_hc_status": "yes",
            },
            expect_hard_disqualify=False,
        ),
    ]


def _normalize_value(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip().lower()
    if s in ("", "none", "null", "unknown", "n/a"):
        return ""
    return re.sub(r"[,\s]+", "", s)


def _field_matches(expected: str, actual: Any) -> bool:
    exp_n = _normalize_value(expected)
    act_n = _normalize_value(actual)
    if not exp_n:
        return True
    if not act_n:
        return False
    if exp_n == act_n or exp_n in act_n or act_n in exp_n:
        return True
    # Numeric equivalence check (e.g. "9800" vs "9800.0" or "php9800")
    exp_num = re.findall(r"\d+(?:\.\d+)?", exp_n)
    act_num = re.findall(r"\d+(?:\.\d+)?", act_n)
    if exp_num and act_num:
        try:
            return abs(float(exp_num[0]) - float(act_num[0])) < 0.01
        except ValueError:
            pass
    return False


def load_replay_dataset(
    db_path: Path = DEFAULT_DB,
    max_real_cases: int = 10,
    include_synthetic: bool = True,
) -> list[ReplayCase]:
    """Loads real inbound conversation turns from SQLite + built-in FB/Alibaba synthetic fixtures."""
    cases: list[ReplayCase] = []

    if db_path.exists() and max_real_cases > 0:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            fwd_rows = conn.execute(
                """
                SELECT f.id, f.company_name, f.notes, f.maps_address, f.state,
                       q.lcl_rate_per_cbm, q.lcl_currency, q.air_rate_per_kg, q.air_currency,
                       q.ddp_to_hc_status, q.cod_delivery_first_status, q.fragile_tape_status,
                       q.missing_stage1_fields_json, q.missing_stage2_fields_json
                FROM forwarders f
                LEFT JOIN quotes q ON q.forwarder_id = f.id
                WHERE EXISTS (
                    SELECT 1 FROM messages m
                    WHERE m.forwarder_id = f.id AND m.direction = 'inbound'
                      AND length(trim(COALESCE(m.body_original, ''))) >= 12
                )
                ORDER BY f.updated_at DESC, f.id DESC
                LIMIT ?
                """,
                (max_real_cases,),
            ).fetchall()

            for fr in fwd_rows:
                msgs = conn.execute(
                    """
                    SELECT id, channel, direction, body_original, body_english, detected_language
                    FROM messages
                    WHERE forwarder_id = ?
                    ORDER BY id ASC
                    """,
                    (fr["id"],),
                ).fetchall()
                if not msgs:
                    continue

                # Find the most informative inbound message for this forwarder
                inbound_indices = [
                    i
                    for i, m in enumerate(msgs)
                    if m["direction"] == "inbound" and len((m["body_original"] or "").strip()) >= 12
                ]
                if not inbound_indices:
                    continue
                idx = inbound_indices[-1]
                inb = msgs[idx]
                channel = (inb["channel"] or "facebook").strip().lower()
                if channel not in ("facebook", "alibaba"):
                    channel = "facebook"

                prev_out = ""
                for prev in reversed(msgs[:idx]):
                    if prev["direction"] == "outbound" and (prev["body_original"] or "").strip():
                        prev_out = (prev["body_original"] or "").strip()
                        break

                hist_reply = ""
                for nxt in msgs[idx + 1 :]:
                    if nxt["direction"] == "outbound" and (nxt["body_original"] or "").strip():
                        hist_reply = (nxt["body_original"] or "").strip()
                        break

                history = [
                    {
                        "direction": m["direction"],
                        "body": (m["body_original"] or m["body_english"] or "").strip()[:360],
                    }
                    for m in msgs[max(0, idx - 3) : idx + 1]
                    if (m["body_original"] or m["body_english"] or "").strip()
                ]

                missing_s1: list[str] = []
                missing_s2: list[str] = []
                try:
                    missing_s1 = json.loads(fr["missing_stage1_fields_json"] or "[]")
                except Exception:
                    missing_s1 = []
                try:
                    missing_s2 = json.loads(fr["missing_stage2_fields_json"] or "[]")
                except Exception:
                    missing_s2 = []

                stage = "stage1_followup"
                missing = missing_s1 or ["air_rate_per_kg", "lcl_rate_per_cbm"]
                if not missing_s1 and missing_s2:
                    stage = "stage2_warehouse"
                    missing = missing_s2

                # Infer expected fields present in this specific inbound message via heuristic baseline
                heur = _heuristic_extract_reply(inb["body_original"] or "", "", None).get("quote_updates", {})
                expected: dict[str, str] = {}
                for k in ("lcl_rate_per_cbm", "lcl_currency", "air_rate_per_kg", "air_currency", "ddp_to_hc_status", "cod_delivery_first_status"):
                    hv = heur.get(k)
                    if _normalize_value(hv):
                        expected[k] = str(hv)

                cases.append(
                    ReplayCase(
                        case_id=f"real_fwd_{fr['id']}_msg_{inb['id']}",
                        source_kind="sqlite_real",
                        channel=channel,
                        company_name=str(fr["company_name"] or f"Forwarder {fr['id']}"),
                        forwarder_inbound=(inb["body_original"] or "").strip(),
                        last_our_outbound=prev_out,
                        historical_our_reply=hist_reply,
                        thread_history=history,
                        stage=stage,
                        missing_fields=list(missing)[:4],
                        language="en",
                        notes=str(fr["notes"] or ""),
                        maps_address=str(fr["maps_address"] or ""),
                        expected_fields=expected,
                        expect_hard_disqualify=False,
                    )
                )
        finally:
            conn.close()

    if include_synthetic:
        cases.extend(get_synthetic_fixtures())

    return cases


def load_settings_from_db(db_path: Path = DEFAULT_DB) -> AppSettings:
    """Loads AppSettings object from SQLite without printing credentials."""
    settings = AppSettings(
        llm_base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        llm_api_key="",
        llm_model="qwen3.8-flash",
        sender_name="Procurement Team",
    )
    if not db_path.exists():
        return settings
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT llm_base_url, llm_api_key, llm_model, sender_name FROM app_settings LIMIT 1"
        ).fetchone()
        if row:
            if row[0]:
                settings.llm_base_url = str(row[0]).strip()
            if row[1]:
                settings.llm_api_key = str(row[1]).strip()
            if row[2]:
                settings.llm_model = str(row[2]).strip()
            if row[3]:
                settings.sender_name = str(row[3]).strip()
    finally:
        conn.close()
    return settings


def _make_campaign() -> Campaign:
    return Campaign(
        id=1,
        name="China to PH Lighting Fixtures DDP",
        product_name="Unbranded lighting fixtures",
        product_specs="No brand, no batteries, no magnets, no chemicals/liquids, corrugated boxes",
        ph_destination_name="Our warehouse in Baesa, Quezon City",
        ph_destination_address="Baesa, Quezon City, Philippines",
    )


def _make_forwarder(case: ReplayCase) -> Forwarder:
    return Forwarder(
        id=1,
        campaign_id=1,
        company_name=case.company_name,
        notes=case.notes or None,
        maps_address=case.maps_address or None,
        detected_language=case.language,
    )


def score_extraction_result(case: ReplayCase, extracted: dict[str, Any]) -> tuple[float, list[str]]:
    """Scores a single extraction output on a 0..100 scale and returns diagnostic issues."""
    issues: list[str] = []
    if not isinstance(extracted, dict):
        return 0.0, ["extraction_not_dict"]

    updates = extracted.get("quote_updates")
    if not isinstance(updates, dict):
        return 0.0, ["missing_quote_updates"]

    score = 100.0
    # False hard-disqualify guard
    if bool(extracted.get("hard_disqualify")) != case.expect_hard_disqualify:
        score -= 45.0
        issues.append(
            f"wrong_hard_disqualify(got={extracted.get('hard_disqualify')},exp={case.expect_hard_disqualify})"
        )

    # Expected field recall
    if case.expected_fields:
        matched = 0
        for fk, exp_val in case.expected_fields.items():
            if _field_matches(exp_val, updates.get(fk)):
                matched += 1
            else:
                issues.append(f"missed_{fk}(exp={exp_val},got={updates.get(fk)})")
        recall_ratio = matched / len(case.expected_fields)
        # Recall accounts for 70 points when ground-truth fields exist
        score = max(0.0, score - (1.0 - recall_ratio) * 70.0)
    else:
        # No ground-truth numeric fields: reward valid schema + non-empty summary
        if not (extracted.get("ai_summary_en") or extracted.get("english_translation")):
            score -= 15.0
            issues.append("missing_summary_or_translation")

    return round(max(0.0, min(100.0, score)), 2), issues


def score_reply_text(
    case: ReplayCase,
    reply_text: str,
    recent_outbound_batch: list[str],
) -> tuple[float, bool, bool, list[str]]:
    """
    Deterministic multi-axis reply scorer (0..100).
    Returns: (score, safety_passed, uniqueness_passed, issues)
    """
    issues: list[str] = []
    txt = (reply_text or "").strip()
    if not txt:
        return 0.0, False, False, ["empty_reply"]

    # 1. Layer-1 Hard Policy & Language Mirroring Check (from chat_reviewer.py)
    l1_ok, l1_issues = deterministic_review(txt, case.forwarder_inbound, channel=case.channel)
    issues.extend(f"safety:{i}" for i in l1_issues)

    # 2. Anti-Repetition Check (from message_diversity.py)
    uniq = check_message_uniqueness(txt, recent_outbound_batch, channel=case.channel)
    if not uniq.passed:
        issues.append(f"uniqueness:{uniq.reason}")

    score = 100.0
    if not l1_ok:
        score -= min(65.0, 35.0 * len(l1_issues))
    if not uniq.passed:
        score -= 20.0

    # 3. Conciseness & human chat cadence (ideal 12..42 words, no bullet soup)
    wc = len(re.findall(r"[A-Za-z0-9]+", txt))
    if wc < 10:
        score -= 15.0
        issues.append(f"too_short_{wc}w")
    elif wc > 42:
        score -= 12.0
        issues.append(f"wordy_{wc}w")
    if re.search(r"(?m)^\s*[-*•]\s+", txt):
        score -= 12.0
        issues.append("uses_bullet_list_in_chat")

    # 4. Redundant fact repetition check ("no batteries" repeated when already stated & not asked)
    prev_low = (case.last_our_outbound or "").lower()
    inb_low = (case.forwarder_inbound or "").lower()
    txt_low = txt.lower()
    if "no batter" in prev_low and "batter" not in inb_low and "no batter" in txt_low:
        score -= 12.0
        issues.append("repeated_no_batteries")

    # 4b. Refused/deflected detail re-asked in the same way (robotic nagging — HONZA/Luna, Dec 07).
    #     A refusal must be PIVOTED around (reason + alternative), never repeated verbatim-style.
    _refused = any(k in inb_low for k in (
        "cannot provide", "can not provide", "can't provide", "cannot share", "can't share",
        "cannot be provided", "not possible to provide", "before shipping",
    )) or any(k in inb_low for k in ("ask yuki", "ask our colleague", "my colleague will", "please ask"))
    if _refused:
        _asking = bool(re.search(r"\b(provide|share|send|what is|may kano)\b[^.?]{0,45}\b(number|contact|mobile|phone|details)\b", txt_low))
        _asked_before = bool(re.search(r"\b(provide|share|send)\b[^.?]{0,45}\b(number|contact|mobile|phone)\b", prev_low))
        if _asking and _asked_before:
            score -= 18.0
            issues.append("refused_field_reasked_same_way")

    # 5. Case-specific behavioral checks
    if case.case_id == "syn_alibaba_dims_identity":
        if not any(k in txt_low for k in ("philippine", "quezon", "manila", "ph")):
            score -= 12.0
            issues.append("missed_philippine_buyer_identity")
        if not any(k in txt_low for k in ("no fixed", "vary", "varies", "general cargo", "standard")):
            score -= 10.0
            issues.append("missed_no_fixed_dims_explanation")

    if "cod" in inb_low and any(neg in inb_low for neg in ("cannot do cod", "wala kaming cod", "no cod")):
        if not any(ack in txt_low for ack in ("noted", "thank", "ok", "understood", "salamat")):
            score -= 10.0
            issues.append("missing_polite_cod_acknowledgement")

    return round(max(0.0, min(100.0, score)), 2), l1_ok, uniq.passed, issues


async def evaluate_harness(
    cases: list[ReplayCase],
    settings: AppSettings,
    label: str = "baseline",
    dry_run: bool = True,
    extra_reply_rules: list[str] | None = None,
    extra_extraction_rules: list[str] | None = None,
) -> EvaluationSummary:
    """
    Evaluates the freight agent across all ReplayCases offline.
    - dry_run=True (0 LLM tokens): runs heuristic extractor + audits historical DB replies / fallback templates.
    - dry_run=False: calls extract_reply_with_llm and generate_unique_reply_with_meta with candidate rules.
    """
    campaign = _make_campaign()
    recent_batch: list[str] = []
    case_results: list[dict[str, Any]] = []
    issue_counts: dict[str, int] = {}

    ext_scores: list[float] = []
    rep_scores: list[float] = []
    safety_passes = 0
    uniq_passes = 0

    for case in cases:
        fwd = _make_forwarder(case)

        # --- Axis 1: Quote Extraction ---
        if dry_run or not (settings.llm_api_key or "").strip():
            extracted = _heuristic_extract_reply(case.forwarder_inbound, "", None)
        else:
            extracted = await extract_reply_with_llm(
                settings=settings,
                campaign=campaign,
                forwarder=fwd,
                existing_quote=None,
                reply_text=case.forwarder_inbound,
                attachment_text="",
                extra_extraction_rules=extra_extraction_rules,
            )
        ext_score, ext_issues = score_extraction_result(case, extracted)
        ext_scores.append(ext_score)

        # --- Axis 2: Reply & Negotiation Quality ---
        if dry_run or not (settings.llm_api_key or "").strip():
            # Audit real historical reply when present; otherwise use clean offline fallback
            if case.historical_our_reply:
                reply_text = case.historical_our_reply
                reply_source = "historical_db"
            else:
                res = await generate_unique_reply_with_meta(
                    settings=AppSettings(llm_api_key="", llm_model=settings.llm_model, sender_name=settings.sender_name),
                    campaign=campaign,
                    forwarder=fwd,
                    stage=case.stage,
                    missing_fields=case.missing_fields,
                    language=case.language,
                    channel=case.channel,
                    recent_outbound_samples=recent_batch[-10:],
                    thread_history=case.thread_history,
                    extra_rules=extra_reply_rules,
                )
                reply_text = res["text"]
                reply_source = "dry_run_fallback"
        else:
            res = await generate_unique_reply_with_meta(
                settings=settings,
                campaign=campaign,
                forwarder=fwd,
                stage=case.stage,
                missing_fields=case.missing_fields,
                language=case.language,
                channel=case.channel,
                recent_outbound_samples=recent_batch[-10:],
                thread_history=case.thread_history,
                extra_rules=extra_reply_rules,
            )
            reply_text = res["text"]
            reply_source = f"llm:{res.get('style_used', 'unknown')}"

        rep_score, safety_ok, uniq_ok, rep_issues = score_reply_text(case, reply_text, recent_batch[-10:])
        rep_scores.append(rep_score)
        if safety_ok:
            safety_passes += 1
        if uniq_ok:
            uniq_passes += 1
        if reply_text:
            recent_batch.append(reply_text)

        all_case_issues = ext_issues + rep_issues
        for iss in all_case_issues:
            tag = iss.split("(")[0]
            issue_counts[tag] = issue_counts.get(tag, 0) + 1

        case_results.append(
            {
                "case_id": case.case_id,
                "source_kind": case.source_kind,
                "channel": case.channel,
                "company_name": case.company_name,
                "extraction_score": ext_score,
                "reply_score": rep_score,
                "safety_ok": safety_ok,
                "uniqueness_ok": uniq_ok,
                "reply_source": reply_source,
                "reply_preview": reply_text[:180],
                "issues": all_case_issues,
            }
        )

    n = max(1, len(cases))
    avg_ext = round(sum(ext_scores) / n, 2)
    avg_rep = round(sum(rep_scores) / n, 2)
    safety_rate = round(100.0 * safety_passes / n, 2)
    uniq_rate = round(100.0 * uniq_passes / n, 2)
    safety_failures = len(cases) - safety_passes

    # Composite score weights reply quality slightly higher and penalizes any hard safety violation
    composite = 0.45 * avg_ext + 0.55 * avg_rep
    if safety_failures > 0:
        composite = max(0.0, composite - 10.0 * safety_failures)
    composite = round(composite, 2)

    top_issues = [f"{k} (x{v})" for k, v in sorted(issue_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]

    return EvaluationSummary(
        label=label,
        total_cases=len(cases),
        extraction_score=avg_ext,
        reply_score=avg_rep,
        safety_pass_rate=safety_rate,
        uniqueness_pass_rate=uniq_rate,
        composite_score=composite,
        safety_failures=safety_failures,
        case_results=case_results,
        top_issues=top_issues,
    )


def is_safe_proposed_rule(rule_text: str) -> tuple[bool, str]:
    """Enforces immutable FreightAgent PH safety locks on every proposed rule."""
    clean = re.sub(r"\s+", " ", (rule_text or "").strip().lstrip("- ").strip())
    if len(clean) < 12 or len(clean) > 220:
        return False, "invalid_length"
    if _FORBIDDEN_RULE_RE.search(clean):
        return False, "blocked_by_forbidden_rule_regex"
    if _UNSAFE_PROPOSED_RULE_RE.search(clean):
        return False, "weakens_hard_safety_lock"
    return True, clean


def load_improvement_library(runs_dir: Path = DEFAULT_RUNS_DIR) -> dict[str, Any]:
    path = runs_dir / IMPROVEMENT_LIBRARY_NAME
    if not path.exists():
        return {"winners": [], "rejected": [], "runs_count": 0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("winners", [])
            data.setdefault("rejected", [])
            data.setdefault("runs_count", 0)
            return data
    except Exception:
        pass
    return {"winners": [], "rejected": [], "runs_count": 0}


def save_improvement_library(library: dict[str, Any], runs_dir: Path = DEFAULT_RUNS_DIR) -> Path:
    runs_dir.mkdir(parents=True, exist_ok=True)
    path = runs_dir / IMPROVEMENT_LIBRARY_NAME
    path.write_text(json.dumps(library, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _build_proposer_prompt(
    baseline: EvaluationSummary,
    active_rules: list[str],
    library: dict[str, Any],
    max_proposals: int,
) -> str:
    failed_cases = [c for c in baseline.case_results if c["issues"]][:6]
    prior_rejected = [r.get("rule_text", "") for r in (library.get("rejected") or [])[-6:]]
    return (
        "You are a Harness² Agent Optimizer for FreightAgent PH (a China-to-Philippines DDP freight sourcing bot "
        "running on non-thinking qwen3.8-flash for Facebook Messenger and Alibaba TradeManager).\n\n"
        f"BASELINE SCORES ({baseline.total_cases} offline replay cases):\n"
        f"- Extraction Score: {baseline.extraction_score}/100\n"
        f"- Reply Quality Score: {baseline.reply_score}/100\n"
        f"- Hard Safety Pass Rate: {baseline.safety_pass_rate}%\n"
        f"- Composite Score: {baseline.composite_score}/100\n"
        f"- Top Issues: {baseline.top_issues or ['(none)']}\n\n"
        f"SAMPLE FAILURE TRACES:\n{json.dumps(failed_cases, ensure_ascii=False, indent=2)[:2800]}\n\n"
        f"CURRENT ACTIVE LEARNED RULES:\n"
        + ("\n".join(f"- {r}" for r in active_rules) or "- (none)")
        + "\n\nPRIOR REJECTED RULES (DO NOT REPEAT):\n"
        + ("\n".join(f"- {r}" for r in prior_rejected if r) or "- (none)")
        + "\n\nHARD NON-OVERRIDABLE CONSTRAINTS:\n"
        "- NEVER mention 'HC' (40HC container size allowed) and NEVER praise/accept LCL rates above PHP 7,000/CBM (~USD 120/CBM).\n"
        "- Cargo inspection questions ARE required (ask if free or paid + fee quote; if asked what kind, simple open-box damage check with photo or video).\n"
        "- ZERO Chinese outbound on FB/Alibaba; strict International English on Alibaba; Tagalog only when FB forwarder wrote Tagalog.\n"
        "- Keep each proposed rule crisp, single-sentence (15-180 chars), concrete, and friendly for non-thinking qwen3.8-flash.\n\n"
        f"Propose up to {max_proposals} high-leverage candidate rules that directly fix the baseline issues above.\n"
        'Return ONLY valid JSON: {"proposals": [{"target": "reply" | "extraction", "rule_text": "...", "rationale": "..."}]}'
    )


def _parse_proposals_json(raw: str, proposer_name: str, active_rules: list[str], max_proposals: int) -> list[CandidateProposal]:
    try:
        parsed = _extract_json_object(raw)
    except Exception:
        return []
    items = parsed.get("proposals") if isinstance(parsed, dict) else None
    if not isinstance(items, list):
        return []

    existing_low = {r.lower().strip() for r in active_rules}
    out: list[CandidateProposal] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        target = str(item.get("target") or "reply").strip().lower()
        if target not in ("reply", "extraction"):
            target = "reply"
        ok, clean = is_safe_proposed_rule(str(item.get("rule_text") or ""))
        if not ok or clean.lower() in existing_low:
            continue
        existing_low.add(clean.lower())
        out.append(
            CandidateProposal(
                proposal_id=f"cand_{idx}_{target}",
                target=target,
                rule_text=clean,
                rationale=str(item.get("rationale") or "").strip()[:220],
                proposer=proposer_name,
            )
        )
        if len(out) >= max_proposals:
            break
    return out


async def propose_candidates_qwen(
    settings: AppSettings,
    baseline: EvaluationSummary,
    active_rules: list[str],
    library: dict[str, Any],
    max_proposals: int = 2,
) -> list[CandidateProposal]:
    """Propose phase using existing qwen3.8-flash (Alibaba Token Plan)."""
    if not (settings.llm_api_key or "").strip():
        return []
    prompt = _build_proposer_prompt(baseline, active_rules, library, max_proposals)
    client = AsyncOpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key, timeout=45.0)
    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=500,
            response_format={"type": "json_object"},
            extra_body={"enable_thinking": False},
        )
        raw = resp.choices[0].message.content or "{}"
        return _parse_proposals_json(raw, f"qwen:{settings.llm_model}", active_rules, max_proposals)
    except Exception:
        return []


def propose_candidates_gemini_cli(
    baseline: EvaluationSummary,
    active_rules: list[str],
    library: dict[str, Any],
    max_proposals: int = 2,
    timeout_seconds: int = 90,
) -> list[CandidateProposal]:
    """Optional Propose phase powered by locally installed Gemini CLI (`gemini -p ...`)."""
    gemini_bin = shutil.which("gemini") or shutil.which("gemini.cmd") or shutil.which("gemini.ps1")
    if not gemini_bin:
        return []
    prompt = _build_proposer_prompt(baseline, active_rules, library, max_proposals)
    cmd = (
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", gemini_bin, "-p", prompt]
        if gemini_bin.lower().endswith(".ps1")
        else [gemini_bin, "-p", prompt]
    )
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout_seconds,
        )
        if proc.returncode != 0 and not (proc.stdout or "").strip():
            return []
        return _parse_proposals_json(proc.stdout or "", "gemini-cli", active_rules, max_proposals)
    except Exception:
        return []


def render_markdown_report(report: dict[str, Any]) -> str:
    base = report["baseline"]
    lines = [
        f"# Harness² Offline Optimization Report — `{report['run_id']}`",
        "",
        f"- **Mode:** `{report['mode']}` | **Proposer:** `{report['proposer']}` | **Cases:** `{base['total_cases']}`",
        f"- **Baseline:** Composite `{base['composite_score']}` | Extraction `{base['extraction_score']}` | "
        f"Reply `{base['reply_score']}` | Safety `{base['safety_pass_rate']}%` | Uniqueness `{base['uniqueness_pass_rate']}%`",
        "",
        "## Top Baseline Issues",
    ]
    for iss in base.get("top_issues") or ["(None — all cases clean!)"]:
        lines.append(f"- {iss}")

    probes = report.get("probes") or []
    lines.extend(["", "## Propose → Probe → Compose Results"])
    if not probes:
        lines.append("- *(Dry-run baseline only, or no candidate mutations generated.)*")
    else:
        lines.append("| Proposal | Target | Verdict | Composite Δ | Extraction | Reply | Safety |")
        lines.append("|---|---|---|---:|---:|---:|---:|")
        for p in probes:
            ev = p["evaluation"]
            delta = p["composite_delta"]
            sign = "+" if delta >= 0 else ""
            lines.append(
                f"| `{p['proposal']['proposal_id']}` | {p['proposal']['target']} | **{p['verdict']}** | "
                f"`{sign}{delta:.2f}` | `{ev['extraction_score']}` | `{ev['reply_score']}` | `{ev['safety_pass_rate']}%` |"
            )
        lines.append("")
        for p in probes:
            lines.append(f"- **`{p['proposal']['proposal_id']}` ({p['verdict']}):** {p['proposal']['rule_text']}")
            if p["proposal"].get("rationale"):
                lines.append(f"  - *Rationale:* {p['proposal']['rationale']}")

    winners = report.get("winners") or []
    lines.extend(["", "## Staged for Human Review (`docs/Learned Playbook.md`)"])
    if winners:
        for i, w in enumerate(winners, start=1):
            lines.append(f"{i}. {w['rule_text']} *(+{w['composite_delta']:.2f} pts)*")
    else:
        lines.append("- None promoted on this run.")

    return "\n".join(lines) + "\n"


async def run_propose_probe_compose(
    db_path: Path = DEFAULT_DB,
    playbook_path: Path = DEFAULT_PLAYBOOK,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    dry_run: bool = True,
    max_real_cases: int = 10,
    include_synthetic: bool = True,
    proposer: str = "qwen",
    max_proposals: int = 2,
    min_delta: float = 1.0,
    post_pending: bool = False,
) -> dict[str, Any]:
    """
    Executes one full Harness² offline optimization cycle:
      1. Load real SQLite replay threads + synthetic FB/Alibaba edge cases.
      2. Evaluate Baseline (Extraction + Reply + Hard Safety + Uniqueness).
      3. Propose candidate rules (skipped in --dry-run).
      4. Probe each safe candidate under identical offline replay conditions.
      5. Compose winners (100% hard safety + >= min_delta gain), update continual
         improvement library, save JSON + Markdown reports, and optionally stage
         winning rules in docs/Learned Playbook.md -> Pending Human Review.
    """
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    settings = load_settings_from_db(db_path)
    cases = load_replay_dataset(
        db_path=db_path,
        max_real_cases=max_real_cases,
        include_synthetic=include_synthetic,
    )
    active_rules = load_active_learned_rules(playbook_path)
    library = load_improvement_library(runs_dir)

    baseline = await evaluate_harness(
        cases=cases,
        settings=settings,
        label="baseline",
        dry_run=dry_run,
    )

    probes: list[dict[str, Any]] = []
    winners: list[dict[str, Any]] = []

    if not dry_run:
        if proposer == "gemini-cli":
            proposals = propose_candidates_gemini_cli(
                baseline=baseline,
                active_rules=active_rules,
                library=library,
                max_proposals=max_proposals,
            )
            # Graceful fallback to qwen if gemini-cli returns nothing
            if not proposals and (settings.llm_api_key or "").strip():
                proposals = await propose_candidates_qwen(
                    settings=settings,
                    baseline=baseline,
                    active_rules=active_rules,
                    library=library,
                    max_proposals=max_proposals,
                )
        else:
            proposals = await propose_candidates_qwen(
                settings=settings,
                baseline=baseline,
                active_rules=active_rules,
                library=library,
                max_proposals=max_proposals,
            )

        for prop in proposals:
            ev = await evaluate_harness(
                cases=cases,
                settings=settings,
                label=prop.proposal_id,
                dry_run=False,
                extra_reply_rules=[prop.rule_text] if prop.target == "reply" else None,
                extra_extraction_rules=[prop.rule_text] if prop.target == "extraction" else None,
            )
            delta = round(ev.composite_score - baseline.composite_score, 2)
            # Strict Harness² Compose Gate: 100% hard safety pass AND >= min_delta composite gain
            accepted = (ev.safety_failures == 0) and (delta >= min_delta)
            verdict = "WINNER" if accepted else (
                "REJECTED_SAFETY" if ev.safety_failures > 0 else "REJECTED_NO_GAIN"
            )
            entry = {
                "proposal": asdict(prop),
                "evaluation": asdict(ev),
                "composite_delta": delta,
                "verdict": verdict,
            }
            probes.append(entry)

            lib_record = {
                "run_id": run_id,
                "target": prop.target,
                "rule_text": prop.rule_text,
                "proposer": prop.proposer,
                "composite_delta": delta,
                "verdict": verdict,
            }
            if accepted:
                winners.append(
                    {
                        "proposal_id": prop.proposal_id,
                        "target": prop.target,
                        "rule_text": prop.rule_text,
                        "rationale": prop.rationale,
                        "composite_delta": delta,
                    }
                )
                library["winners"] = (library.get("winners") or [])[-30:] + [lib_record]
            else:
                library["rejected"] = (library.get("rejected") or [])[-50:] + [lib_record]

    library["runs_count"] = int(library.get("runs_count", 0)) + 1
    library["last_run_id"] = run_id
    library_path = save_improvement_library(library, runs_dir)

    staged_rules: list[str] = []
    if post_pending and winners and playbook_path.exists():
        # Stage ONLY reply-target winning rules (extraction rules stay in report for code review)
        reply_winners = [w["rule_text"] for w in winners if w["target"] == "reply"]
        if reply_winners:
            roi = compute_roi_metrics(db_path) if db_path.exists() else {}
            note = (
                f"Harness² offline run `{run_id}` ({len(cases)} cases, proposer={proposer}): "
                f"baseline={baseline.composite_score}, staged={len(reply_winners)} winner(s)."
            )
            refresh_playbook_auto_block(
                playbook_path=playbook_path,
                roi=roi,
                new_suggestions=reply_winners,
                daily_note=note,
            )
            staged_rules = reply_winners

    report = {
        "run_id": run_id,
        "mode": "dry_run_0_tokens" if dry_run else "live_offline_propose_probe_compose",
        "proposer": proposer,
        "db_path": str(db_path),
        "baseline": asdict(baseline),
        "probes": probes,
        "winners": winners,
        "staged_to_pending_review": staged_rules,
        "improvement_library_path": str(library_path),
    }

    runs_dir.mkdir(parents=True, exist_ok=True)
    json_path = runs_dir / f"run_{run_id}.json"
    md_path = runs_dir / f"run_{run_id}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown_report(report), encoding="utf-8")

    report["report_json_path"] = str(json_path)
    report["report_md_path"] = str(md_path)
    return report


def run_propose_probe_compose_sync(**kwargs: Any) -> dict[str, Any]:
    """Synchronous convenience wrapper for CLI scripts."""
    return asyncio.run(run_propose_probe_compose(**kwargs))
