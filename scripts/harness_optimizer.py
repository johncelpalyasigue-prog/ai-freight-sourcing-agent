"""
Standalone CLI for the FreightAgent PH Harness²-Style Offline Optimizer.

100% OFFLINE — NEVER touches Facebook Messenger, Alibaba Chrome, or Email.
Replays real SQLite forwarder conversations + built-in FB & Alibaba edge-case fixtures,
scores Quote Extraction + Reply Quality + Hard Safety Locks, runs optional
Propose -> Probe -> Compose optimization, and stages winning rules ONLY into
'### Pending Human Review' in docs/Learned Playbook.md.

Usage examples:
  # 0-token offline baseline audit (real FB SQLite + synthetic Alibaba/FB fixtures)
  .\\backend\\.venv\\Scripts\\python.exe scripts\\harness_optimizer.py --dry-run

  # Live offline Propose -> Probe -> Compose using existing qwen3.8-flash (Alibaba Token Plan)
  .\\backend\\.venv\\Scripts\\python.exe scripts\\harness_optimizer.py --max-cases 8 --post-pending

  # Use locally installed Gemini CLI as the Coach/Proposer while probing qwen3.8-flash
  .\\backend\\.venv\\Scripts\\python.exe scripts\\harness_optimizer.py --proposer gemini-cli --max-cases 8 --post-pending
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.harness_optimizer import (  # noqa: E402
    DEFAULT_RUNS_DIR,
    run_propose_probe_compose_sync,
)
from app.services.learning_engine import DEFAULT_DB, DEFAULT_PLAYBOOK  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="FreightAgent PH Offline Harness² Optimizer (Propose -> Probe -> Compose)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="0-token baseline audit (heuristic extraction + historical/fallback reply safety & diversity checks)",
    )
    parser.add_argument(
        "--max-cases",
        type=int,
        default=10,
        help="Max real SQLite forwarder threads to replay (default: 10)",
    )
    parser.add_argument(
        "--no-synthetic",
        action="store_true",
        help="Exclude built-in synthetic Alibaba & Facebook edge-case fixtures",
    )
    parser.add_argument(
        "--proposer",
        choices=["qwen", "gemini-cli"],
        default="qwen",
        help="Proposer/coach backend for generating candidate rules (default: qwen)",
    )
    parser.add_argument(
        "--max-proposals",
        type=int,
        default=2,
        help="Max candidate mutations to probe per run (default: 2)",
    )
    parser.add_argument(
        "--min-delta",
        type=float,
        default=1.0,
        help="Minimum composite score gain required to promote a candidate (default: 1.0)",
    )
    parser.add_argument(
        "--post-pending",
        action="store_true",
        help="Stage winning reply rules into '### Pending Human Review' in docs/Learned Playbook.md (never auto-live)",
    )
    parser.add_argument(
        "--db",
        type=str,
        default=str(DEFAULT_DB),
        help="Path to SQLite database (default: data/freight_agent.db)",
    )
    parser.add_argument(
        "--playbook",
        type=str,
        default=str(DEFAULT_PLAYBOOK),
        help="Path to Learned Playbook markdown file",
    )
    parser.add_argument(
        "--runs-dir",
        type=str,
        default=str(DEFAULT_RUNS_DIR),
        help="Directory for JSON/Markdown reports and continual improvement library",
    )
    args = parser.parse_args()

    report = run_propose_probe_compose_sync(
        db_path=Path(args.db),
        playbook_path=Path(args.playbook),
        runs_dir=Path(args.runs_dir),
        dry_run=args.dry_run,
        max_real_cases=max(0, args.max_cases),
        include_synthetic=not args.no_synthetic,
        proposer=args.proposer,
        max_proposals=max(1, min(5, args.max_proposals)),
        min_delta=args.min_delta,
        post_pending=args.post_pending,
    )

    base = report["baseline"]
    print("=" * 68)
    print(f"[HARNESS2] Run ID      : {report['run_id']} ({report['mode']})")
    print(f"[HARNESS2] Proposer    : {report['proposer']} | Cases: {base['total_cases']}")
    print(
        f"[HARNESS2] Baseline    : Composite={base['composite_score']}/100 | "
        f"Extraction={base['extraction_score']} | Reply={base['reply_score']} | "
        f"Safety={base['safety_pass_rate']}% | Uniqueness={base['uniqueness_pass_rate']}%"
    )
    if base.get("top_issues"):
        print(f"[HARNESS2] Top Issues  : {', '.join(base['top_issues'][:6])}")

    for p in report.get("probes") or []:
        ev = p["evaluation"]
        sign = "+" if p["composite_delta"] >= 0 else ""
        print(
            f"[HARNESS2] Probe {p['proposal']['proposal_id']}: {p['verdict']} "
            f"(delta={sign}{p['composite_delta']}, safety={ev['safety_pass_rate']}%) -> {p['proposal']['rule_text']}"
        )

    staged = report.get("staged_to_pending_review") or []
    if staged:
        print(f"[HARNESS2] Staged {len(staged)} winning rule(s) to docs/Learned Playbook.md -> Pending Human Review:")
        for i, r in enumerate(staged, start=1):
            print(f"  {i}. {r}")
    else:
        print("[HARNESS2] Staged rules: 0 (human-owned Active Learned Rules untouched)")

    print(f"[HARNESS2] Report MD   : {report['report_md_path']}")
    print(f"[HARNESS2] Report JSON : {report['report_json_path']}")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
