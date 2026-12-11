---
name: learning-ops
description: Manage Obsidian Learned Playbook rules, pending rule approvals, custom blocked FB groups, and daily 6PM ROI learning digests.
---

# Learning Ops (Obsidian + Telegram Rule Bridge)

Single source of truth: `docs/Learned Playbook.md` (human-approved rules live OUTSIDE `<!-- BEGIN AUTO -->`; ROI stats & `Pending Human Review` live INSIDE).

## Instant Boss Commands (Run via Shell)
Use `.\backend\.venv\Scripts\python.exe scripts\daily_learning_digest.py`:
- **Approve Pending Rule #N** (e.g. user says `"approve rule #1"`):
  `.\backend\.venv\Scripts\python.exe scripts\daily_learning_digest.py --approve 1`
- **Add New Active Rule** (e.g. `"add rule: always ask if volumetric divisor is 5000 or 6000"`):
  `.\backend\.venv\Scripts\python.exe scripts\daily_learning_digest.py --add-rule "<rule text>"`
- **Block FB Group / Keyword** (e.g. `"block group: Fake Cargo PH"`):
  `.\backend\.venv\Scripts\python.exe scripts\daily_learning_digest.py --add-block "<term>"`
- **Refresh ROI + Playbook Now (Dry Run, 0 Telegram spam):**
  `.\backend\.venv\Scripts\python.exe scripts\daily_learning_digest.py --dry-run --skip-llm`
- **Offline Harness² Baseline Audit (0 tokens, real FB SQLite + synthetic Alibaba/FB fixtures):**
  `.\backend\.venv\Scripts\python.exe scripts\harness_optimizer.py --dry-run`
- **Offline Harness² Propose→Probe→Compose Optimizer (qwen3.8-flash default, or `--proposer gemini-cli`):**
  `.\backend\.venv\Scripts\python.exe scripts\harness_optimizer.py --max-cases 8 --post-pending`
  *(Winning rules go ONLY to `Pending Human Review` — approve with `--approve 1`!)*

## Rules
- Never auto-approve pending suggestions without user confirmation.
- Every approved rule takes effect **live on the next reply** (no backend restart needed).
- Hard Python locks cover only technical/security invariants (`No HC`, allow `40HC`, ZERO Chinese outbound on FB/Alibaba). Business & negotiation rules (`<= PHP 7,000/CBM` target, cargo inspection service/fee & open-box photo/video FAQ) live in Skills + `docs/Learned Playbook.md` so they stay context-aware and editable.
