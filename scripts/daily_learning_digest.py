"""
Daily 6:00 PM All-in-One Obsidian Learning Digest & CLI Bridge for FreightAgent PH.
Tuned strictly for qwen3.8-flash (non-thinking):
  - 0-token pure SQLite ROI refresh (FB Group conversion + 80/20 Opener Style weights).
  - Max 1 single qwen3.8-flash reflection call ONLY when new inbound replies or flagged issues
    occurred today (0 tokens on quiet days!).
  - Suggestions go ONLY into '### Pending Human Review' in docs/Learned Playbook.md
    (NEVER auto-applied to live prompts until human approves in Obsidian or Telegram!).
  - Refreshes compact Hermes MEMORY.md snapshot (zero PII/secrets).
  - Sends Boss 2-tab .xlsx comparison digest + Pending Review summary to Telegram.
  - Also serves as the CLI bridge for Telegram/Hermes approval commands:
      --approve 1 | --add-rule "..." | --add-block "..."
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from runtime_paths import APP_ROOT, IS_FROZEN

ROOT = APP_ROOT
BACKEND_DIR = ROOT / "backend"
if not IS_FROZEN and str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.learning_engine import (  # noqa: E402
    DEFAULT_DB,
    DEFAULT_PLAYBOOK,
    add_active_rule,
    add_custom_blocked_term,
    approve_pending_rule,
    compute_roi_metrics,
    load_active_learned_rules,
    refresh_playbook_auto_block,
)
from fb_safety import is_automation_paused, send_telegram_alert  # noqa: E402
from flight_recorder import append_obsidian_flight_digest  # noqa: E402

LIVE_LOG = ROOT / "data" / "fb_harvester_live.log"
API_BASE = os.environ.get("FREIGHT_API_BASE", "http://127.0.0.1:8000").rstrip("/")
HERMES_MEMORY_DIR = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    / "hermes"
    / "profiles"
    / "freight-automation"
    / "memories"
)


def _fetch_today_activity(db_path: Path = DEFAULT_DB) -> tuple[list[dict[str, str]], list[str]]:
    """Collects today's inbound forwarder replies + flagged log events for single-call reflection."""
    today_prefix = datetime.now().strftime("%Y-%m-%d")
    inbound: list[dict[str, str]] = []
    if db_path.exists():
        conn = sqlite3.connect(db_path)
        try:
            rows = conn.execute(
                """
                SELECT f.company_name, f.state, COALESCE(m.body_english, m.body_original), m.created_at
                FROM messages m
                JOIN forwarders f ON f.id = m.forwarder_id
                WHERE m.direction = 'inbound' AND substr(m.created_at, 1, 10) = ?
                ORDER BY m.id DESC
                LIMIT 12
                """,
                (today_prefix,),
            ).fetchall()
            for cname, st, body, ts in rows:
                inbound.append(
                    {
                        "company": str(cname or "")[:45],
                        "state": str(st or ""),
                        "snippet": re.sub(r"\s+", " ", str(body or ""))[:220],
                    }
                )
        finally:
            conn.close()

    issues: list[str] = []
    if LIVE_LOG.exists():
        try:
            for ln in LIVE_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:]:
                if any(tag in ln for tag in ("[NEEDS_HUMAN]", "[SAFETY]", "[BLOCKED]", "MAX_TURNS")):
                    issues.append(ln.strip()[:200])
        except Exception:
            pass
    return inbound, issues[-8:]


def _fetch_llm_credentials(db_path: Path = DEFAULT_DB) -> tuple[str, str, str]:
    """Reads Qwen API config from app_settings without ever printing credentials."""
    if not db_path.exists():
        return "", "", "qwen3.8-flash"
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT llm_api_key, llm_base_url, llm_model FROM app_settings LIMIT 1"
        ).fetchone()
        if not row:
            return "", "", "qwen3.8-flash"
        key = str(row[0] or "").strip()
        url = str(row[1] or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1").strip().rstrip("/")
        model = str(row[2] or "qwen3.8-flash").strip()
        return key, url, model
    finally:
        conn.close()


def run_single_reflection(
    inbound: list[dict[str, str]],
    issues: list[str],
    existing_rules: list[str],
    db_path: Path = DEFAULT_DB,
) -> list[str]:
    """Runs at most ONE compact qwen3.8-flash (non-thinking) call ONLY when today has real activity."""
    if not inbound and not issues:
        return []
    api_key, base_url, model = _fetch_llm_credentials(db_path)
    if not api_key:
        return []

    prompt = (
        "You are a concise QA analyst for a China-to-Philippines freight forwarder sourcing bot.\n"
        "Review today's inbound forwarder replies and any flagged safety/escalation events.\n"
        "Suggest AT MOST 2 short, concrete, non-duplicate negotiation/FAQ or filtering rules "
        "(<= 22 words each) for human review.\n"
        "STRICT: NEVER suggest mentioning 'HC', 'cargo inspection', or replying in Chinese on Facebook/Alibaba. "
        "If nothing new is worth adding, return {\"suggestions\": []}.\n"
        "Return ONLY valid JSON: {\"suggestions\": [\"...\"]}.\n\n"
        f"Existing Active Rules:\n{json.dumps(existing_rules[:15], ensure_ascii=False)}\n\n"
        f"Today's Inbound Replies ({len(inbound)}):\n{json.dumps(inbound[:8], ensure_ascii=False)}\n\n"
        f"Flagged Events ({len(issues)}):\n{json.dumps(issues[:6], ensure_ascii=False)}"
    )
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "temperature": 0.15,
                    "max_tokens": 220,
                    "extra_body": {"enable_thinking": False},
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            if resp.status_code != 200:
                return []
            content = resp.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", content, re.S)
            data = json.loads(m.group(0) if m else content)
            raw_list = data.get("suggestions") or []
            clean = [
                re.sub(r"\s+", " ", str(s)).strip()
                for s in raw_list
                if isinstance(s, str) and len(s.strip()) >= 10
            ]
            return clean[:2]
    except Exception:
        return []


def sync_hermes_memory_snapshot(roi: dict[str, Any], db_path: Path = DEFAULT_DB) -> None:
    """Writes a compact, zero-PII operational snapshot into Hermes memories/MEMORY.md (~1.2 KB)."""
    try:
        HERMES_MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        top_quotes: list[str] = []
        if db_path.exists():
            conn = sqlite3.connect(db_path)
            try:
                rows = conn.execute(
                    """
                    SELECT f.company_name, f.state, q.air_rate_per_kg, q.lcl_rate_per_cbm, q.compliance_score
                    FROM forwarders f
                    LEFT JOIN quotes q ON q.forwarder_id = f.id
                    WHERE f.state NOT IN ('DISQUALIFIED_HARD', 'DISQUALIFIED')
                      AND (q.air_rate_per_kg IS NOT NULL OR q.lcl_rate_per_cbm IS NOT NULL)
                    ORDER BY COALESCE(q.compliance_score, 0) DESC, f.id ASC
                    LIMIT 6
                    """
                ).fetchall()
                for cname, st, air, lcl, score in rows:
                    parts = []
                    if air:
                        parts.append(f"Air: {str(air)[:35]}")
                    if lcl:
                        parts.append(f"LCL: {str(lcl)[:35]}")
                    top_quotes.append(f"- **{cname}** ({st}, score {score or 0}): " + " | ".join(parts))
            finally:
                conn.close()

        totals = roi.get("totals") or {}
        top_groups = (roi.get("groups") or [])[:4]
        rules = load_active_learned_rules()
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")

        lines = [
            "# FreightAgent PH — Live Operational Memory",
            f"*Last synced: {stamp} (Source of Truth: `docs/Learned Playbook.md`)*",
            "",
            "## Pipeline Snapshot",
            f"- Active: {totals.get('active', 0)} | Contacted: {totals.get('contacted', 0)} | "
            f"Replied: {totals.get('replied', 0)} | Air Quotes: {totals.get('quoted_air', 0)} | "
            f"LCL Quotes: {totals.get('quoted_lcl', 0)} | Quarantined: {totals.get('disqualified', 0)}",
            f"- Active Learned Rules loaded in live prompts: {len(rules)}/15",
            "",
            "## Verified Benchmark Quotes (China -> PH DDP Baesa QC)",
        ]
        lines.extend(top_quotes or ["- (No verified rate quotes yet)"])
        lines.extend(["", "## Top Performing Sources"])
        for g in top_groups:
            lines.append(
                f"- {g['source']}: {g['leads']} leads, {g['replied']} replied, {g['quoted']} quoted"
            )
        lines.extend(
            [
                "",
                "## Hard Non-Overridable Locks",
                "- NEVER mention 'HC' (allow '40HC') or ask about 'cargo inspection'.",
                "- ZERO Chinese outbound on FB Messenger / Alibaba; English-first Msg #1; strict Tagalog mirroring only if forwarder writes Tagalog.",
                "- Always approve/add new rules via `scripts/daily_learning_digest.py` or `docs/Learned Playbook.md`.",
            ]
        )
        (HERMES_MEMORY_DIR / "MEMORY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily 6PM Obsidian Learning Digest & Rule Approval CLI")
    parser.add_argument("--live", action="store_true", help="Send Boss Excel digest + Pending Review alert to Telegram")
    parser.add_argument("--dry-run", action="store_true", help="Update Playbook & MEMORY.md locally without Telegram send")
    parser.add_argument("--skip-llm", action="store_true", help="Skip the 1-call qwen3.8-flash reflection")
    parser.add_argument("--approve", type=int, default=0, help="Approve Pending Human Review item #N into Active Learned Rules")
    parser.add_argument("--add-rule", type=str, default="", help="Add a human-approved rule directly into Active Learned Rules")
    parser.add_argument("--add-block", type=str, default="", help="Add a custom blocked FB group or keyword to Learned Playbook")
    parser.add_argument(
        "--run-harness",
        action="store_true",
        help="Optional (OFF by default): also run offline Harness² Propose->Probe->Compose optimizer and stage winning rules to Pending Human Review",
    )
    parser.add_argument(
        "--harness-proposer",
        choices=["qwen", "gemini-cli"],
        default="qwen",
        help="Proposer model when --run-harness is enabled (default: qwen)",
    )
    args = parser.parse_args()

    # Instant CLI rule-teaching actions (used by Hermes / Telegram boss commands)
    if args.approve > 0:
        ok, msg = approve_pending_rule(args.approve, DEFAULT_PLAYBOOK)
        print(f"{'APPROVED' if ok else 'ERROR'}: {msg}")
        return 0 if ok else 1

    if args.add_rule.strip():
        ok, msg = add_active_rule(args.add_rule.strip(), DEFAULT_PLAYBOOK)
        print(f"{'ADDED_RULE' if ok else 'ERROR'}: {msg}")
        return 0 if ok else 1

    if args.add_block.strip():
        ok, msg = add_custom_blocked_term(args.add_block.strip(), DEFAULT_PLAYBOOK)
        print(f"{'ADDED_BLOCK' if ok else 'ERROR'}: {msg}")
        return 0 if ok else 1

    if args.live and is_automation_paused(API_BASE):
        print("[LEARNING_DIGEST] Automation is PAUSED — skipping 6PM live digest.")
        return 0

    roi = compute_roi_metrics(DEFAULT_DB)
    try:
        append_obsidian_flight_digest()
    except Exception:
        pass
    inbound, issues = _fetch_today_activity(DEFAULT_DB)
    existing_rules = load_active_learned_rules(DEFAULT_PLAYBOOK)

    new_suggestions: list[str] = []
    llm_used = False
    if not args.skip_llm and (inbound or issues):
        new_suggestions = run_single_reflection(inbound, issues, existing_rules, DEFAULT_DB)
        llm_used = True

    harness_note = ""
    if args.run_harness:
        try:
            from app.services.harness_optimizer import run_propose_probe_compose_sync

            # Run 0-token dry-run on quiet days (zero new inbound replies/issues); full Propose->Probe->Compose when active!
            h_dry = bool(args.skip_llm) or (not inbound and not issues)
            h_report = run_propose_probe_compose_sync(
                db_path=DEFAULT_DB,
                playbook_path=DEFAULT_PLAYBOOK,
                dry_run=h_dry,
                max_real_cases=8,
                include_synthetic=True,
                proposer=args.harness_proposer,
                max_proposals=2,
                post_pending=False,
            )
            h_winners = [w["rule_text"] for w in (h_report.get("winners") or []) if w.get("target") == "reply"]
            new_suggestions.extend(h_winners)
            h_base = h_report.get("baseline") or {}
            harness_note = (
                f" | Harness²({args.harness_proposer}): base={h_base.get('composite_score', 0)}, "
                f"winners={len(h_winners)}"
            )
            print(f"[LEARNING_DIGEST] Offline Harness² report saved: {h_report.get('report_md_path')}")
        except Exception as exc:
            print(f"[LEARNING_DIGEST] Harness² run skipped due to error: {exc}")

    totals = roi.get("totals") or {}
    daily_note = (
        f"Active {totals.get('active', 0)}, Replied {totals.get('replied', 0)}, "
        f"Air {totals.get('quoted_air', 0)}, LCL {totals.get('quoted_lcl', 0)} | "
        f"Today inbound={len(inbound)}, flagged={len(issues)}, "
        f"reflection={'1 call' if llm_used else '0 tokens (quiet)'}, "
        f"new_pending={len(new_suggestions)}.{harness_note}"
    )
    pending = refresh_playbook_auto_block(
        playbook_path=DEFAULT_PLAYBOOK,
        roi=roi,
        new_suggestions=new_suggestions,
        daily_note=daily_note,
    )
    sync_hermes_memory_snapshot(roi, DEFAULT_DB)

    print(f"[LEARNING_DIGEST] Playbook & MEMORY.md updated. {daily_note}")
    if pending:
        print(f"[LEARNING_DIGEST] Pending Human Review ({len(pending)}):")
        for idx, p in enumerate(pending, start=1):
            print(f"  {idx}. {p}")

    if args.live and not args.dry_run:
        # 1. Send Boss 2-tab Excel Comparison Digest
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(f"{API_BASE}/api/export/telegram-digest")
                print(f"[LEARNING_DIGEST] Excel Telegram digest HTTP {r.status_code}")
        except Exception as exc:
            print(f"[LEARNING_DIGEST] Excel digest failed: {exc}")

        # 2. If there are Pending Human Review suggestions, send a plain Taglish approval prompt
        if pending:
            lines = [f"{i}. {p}" for i, p in enumerate(pending[:5], start=1)]
            lines.append("\nI-reply lang dito ng 'approve rule #1' kung gusto mong sundin ito ng bot.")
            send_telegram_alert(
                API_BASE,
                "May Bagong Suggestion ang AI (For Approval)",
                "\n".join(lines),
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
