"""
Obsidian-Native 4-Loop Learning Engine for FreightAgent PH (Tuned for qwen3.8-flash).
- Reads human-approved rules from docs/Learned Playbook.md (OUTSIDE <!-- BEGIN/END AUTO -->).
- Computes 0-token pure-math ROI stats (FB Group conversion + Opener Style reply rates) from SQLite.
- Surgically refreshes ONLY <!-- BEGIN AUTO --> ... <!-- END AUTO --> (never touches human text!).
- Supports approve_pending_rule() & add_active_rule() for both Obsidian edits and Telegram/Hermes commands.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import BUNDLE_DIR, DATA_DIR, ROOT_DIR

ROOT = ROOT_DIR
DEFAULT_PLAYBOOK = (
    (ROOT_DIR / "docs" / "Learned Playbook.md")
    if (ROOT_DIR / "docs" / "Learned Playbook.md").exists()
    else (BUNDLE_DIR / "docs" / "Learned Playbook.md")
)
DEFAULT_DB = DATA_DIR / "freight_agent.db"
STYLE_WEIGHTS_FILE = DATA_DIR / "style_weights.json"

AUTO_BEGIN = "<!-- BEGIN AUTO -->"
AUTO_END = "<!-- END AUTO -->"
_AUTO_BEGIN_LINE_RE = re.compile(r"(?m)^<!-- BEGIN AUTO -->\s*$")
_AUTO_END_LINE_RE = re.compile(r"(?m)^<!-- END AUTO -->\s*$")
MAX_ACTIVE_RULES = 15


def _split_auto_zones(raw: str) -> tuple[str, str, str]:
    """Splits playbook strictly on standalone-line AUTO_BEGIN / AUTO_END markers (never inline backtick mentions)."""
    mb = _AUTO_BEGIN_LINE_RE.search(raw)
    if not mb:
        return raw, "", ""
    me = _AUTO_END_LINE_RE.search(raw, mb.end())
    if not me:
        return raw[: mb.start()], raw[mb.end() :], ""
    return raw[: mb.start()], raw[mb.end() : me.start()], raw[me.end() :]

_FORBIDDEN_RULE_RE = re.compile(
    r"(?<![0-9a-z])hc(?![0-9a-z])",
    re.IGNORECASE,
)


def _extract_section_bullets(text: str, heading_prefix: str) -> list[str]:
    """Extracts bullet items ('- ...') under a specific markdown heading until the next '##' heading."""
    lines = (text or "").splitlines()
    in_sec = False
    bullets: list[str] = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            if in_sec:
                break
            if s.lower().startswith(heading_prefix.lower()):
                in_sec = True
            continue
        if in_sec and s.startswith("- "):
            val = s[2:].strip()
            if val and not val.startswith("("):
                bullets.append(val)
    return bullets


def load_active_learned_rules(playbook_path: Path = DEFAULT_PLAYBOOK) -> list[str]:
    """Loads up to 15 human-approved rules from docs/Learned Playbook.md (safety-filtered)."""
    if not playbook_path.exists():
        return []
    try:
        raw = playbook_path.read_text(encoding="utf-8")
    except Exception:
        return []
    # Only read OUTSIDE the AUTO block so pending/unapproved suggestions NEVER leak into live prompts!
    before_auto, _, _ = _split_auto_zones(raw)
    bullets = _extract_section_bullets(before_auto, "## Active Learned Rules")
    safe = [b for b in bullets if not _FORBIDDEN_RULE_RE.search(b)]
    return safe[:MAX_ACTIVE_RULES]


def load_custom_blocked_terms(playbook_path: Path = DEFAULT_PLAYBOOK) -> list[str]:
    """Loads custom blocked FB groups/keywords from docs/Learned Playbook.md."""
    if not playbook_path.exists():
        return []
    try:
        raw = playbook_path.read_text(encoding="utf-8")
    except Exception:
        return []
    before_auto, _, _ = _split_auto_zones(raw)
    return [b.lower() for b in _extract_section_bullets(before_auto, "## Custom Blocked Groups")]


def compute_roi_metrics(
    db_path: Path = DEFAULT_DB,
    log_path: Path | None = None,
    style_weights_path: Path | None = STYLE_WEIGHTS_FILE,
) -> dict[str, Any]:
    """0-token pure SQLite math: computes source/FB-group ROI and opener style reply rates."""
    if not db_path.exists():
        return {"groups": [], "styles": {}, "style_weights": {}, "totals": {}}

    conn = sqlite3.connect(db_path)
    try:
        fwds = conn.execute(
            """
            SELECT f.id, f.company_name, f.source, f.state, f.notes,
                   f.last_contacted_at, f.last_reply_at,
                   q.air_rate_per_kg, q.lcl_rate_per_cbm, q.compliance_score
            FROM forwarders f
            LEFT JOIN quotes q ON q.forwarder_id = f.id
            """
        ).fetchall()
    finally:
        conn.close()

    group_stats: dict[str, dict[str, int]] = {}
    totals = {"active": 0, "disqualified": 0, "contacted": 0, "replied": 0, "quoted_air": 0, "quoted_lcl": 0}

    for fid, cname, src, st, notes, lcon, lrep, air, lcl, score in fwds:
        if st in ("DISQUALIFIED_HARD", "DISQUALIFIED"):
            totals["disqualified"] += 1
        else:
            totals["active"] += 1
        if lcon:
            totals["contacted"] += 1
        if lrep:
            totals["replied"] += 1
        if air:
            totals["quoted_air"] += 1
        if lcl:
            totals["quoted_lcl"] += 1

        # Bucket by FB Group / FB Page Search / Source
        bucket = src or "unknown"
        n_str = notes or ""
        m_grp = re.search(r"FB Group:\s*([^|]+)", n_str)
        m_pg = re.search(r"FB Page Search:\s*([^|]+)", n_str)
        if m_grp:
            bucket = f"FB Group: {m_grp.group(1).strip()[:45]}"
        elif m_pg:
            bucket = f"FB Page Search: {m_pg.group(1).strip()[:40]}"
        elif src == "alibaba":
            bucket = "Alibaba (:9223)"
        elif src == "facebook":
            bucket = "Facebook Direct/Manual"

        g = group_stats.setdefault(bucket, {"leads": 0, "contacted": 0, "replied": 0, "quoted": 0, "rejected": 0})
        g["leads"] += 1
        if lcon:
            g["contacted"] += 1
        if lrep:
            g["replied"] += 1
        if air or lcl:
            g["quoted"] += 1
        if st in ("DISQUALIFIED_HARD", "DISQUALIFIED"):
            g["rejected"] += 1

    ranked_groups = sorted(
        [{"source": k, **v} for k, v in group_stats.items()],
        key=lambda x: (x["quoted"], x["replied"], -x["rejected"], x["leads"]),
        reverse=True,
    )

    # Opener style reply-rate stats from data/fb_harvester_live.log (0 tokens!)
    style_stats: dict[str, dict[str, int]] = {}
    lp = log_path if log_path is not None else (ROOT / "data" / "fb_harvester_live.log")
    if lp.exists():
        try:
            replied_names = {
                (r[1] or "").strip().lower() for r in fwds if r[6] is not None and r[1]
            }
            for ln in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = re.search(r"Drafted unique msg for (.+?) \(style=([a-z0-9_]+),", ln)
                if m:
                    cname_l = m.group(1).strip().lower()
                    st_id = m.group(2).strip()
                    slot = style_stats.setdefault(st_id, {"sent": 0, "replied": 0})
                    slot["sent"] += 1
                    if cname_l in replied_names:
                        slot["replied"] += 1
        except Exception:
            pass

    # Compute 80/20 style weights for message_diversity.py (minimum base weight 1.0 for exploration)
    style_weights: dict[str, float] = {}
    for st_id, d in style_stats.items():
        rate = (d["replied"] / d["sent"]) if d["sent"] > 0 else 0.0
        style_weights[st_id] = round(1.0 + 3.0 * rate, 2)

    if style_weights and style_weights_path is not None:
        style_weights_path.parent.mkdir(parents=True, exist_ok=True)
        style_weights_path.write_text(json.dumps(style_weights, indent=2), encoding="utf-8")

    return {"groups": ranked_groups, "styles": style_stats, "style_weights": style_weights, "totals": totals}


def _parse_existing_pending(raw: str) -> list[str]:
    _, auto_part, _ = _split_auto_zones(raw)
    if not auto_part:
        return []
    out: list[str] = []
    in_p = False
    for ln in auto_part.splitlines():
        s = ln.strip()
        if s.startswith("### "):
            in_p = s.lower().startswith("### pending human review")
            continue
        if in_p and re.match(r"^\d+\.\s+", s):
            item = re.sub(r"^\d+\.\s+", "", s).strip()
            if item and not item.lower().startswith("(none"):
                out.append(item)
    return out


def refresh_playbook_auto_block(
    playbook_path: Path = DEFAULT_PLAYBOOK,
    roi: dict[str, Any] | None = None,
    new_suggestions: list[str] | None = None,
    daily_note: str = "",
) -> list[str]:
    """Surgically replaces ONLY <!-- BEGIN AUTO --> ... <!-- END AUTO --> in docs/Learned Playbook.md."""
    if not playbook_path.exists():
        raise FileNotFoundError(f"Playbook not found: {playbook_path}")
    raw = playbook_path.read_text(encoding="utf-8")
    if not _AUTO_BEGIN_LINE_RE.search(raw) or not _AUTO_END_LINE_RE.search(raw):
        raw = raw.rstrip() + f"\n\n{AUTO_BEGIN}\n{AUTO_END}\n"

    existing_pending = _parse_existing_pending(raw)
    merged_pending = list(existing_pending)
    for sug in (new_suggestions or []):
        clean = (sug or "").strip()
        if clean and not _FORBIDDEN_RULE_RE.search(clean) and clean.lower() not in {p.lower() for p in merged_pending}:
            merged_pending.append(clean)
    merged_pending = merged_pending[:10]

    # Preserve up to 13 previous daily log lines (replace same-day line cleanly)
    today_str = datetime.now().strftime("%Y-%m-%d")
    prev_logs: list[str] = []
    before, auto_old, after = _split_auto_zones(raw)
    if auto_old:
        in_log = False
        for ln in auto_old.splitlines():
            s = ln.strip()
            if s.startswith("### "):
                in_log = s.lower().startswith("### daily learning log")
                continue
            if in_log and s.startswith("- ") and not s.startswith(f"- `{today_str}`"):
                prev_logs.append(s)
    if daily_note:
        prev_logs.append(f"- `{today_str}` — {daily_note}")
    prev_logs = prev_logs[-14:]

    roi = roi or {}
    totals = roi.get("totals") or {}
    groups = roi.get("groups") or []
    styles = roi.get("styles") or {}

    lines = [
        AUTO_BEGIN,
        f"## Live ROI & Pending Human Review *(Auto-updated `{datetime.now().strftime('%Y-%m-%d %H:%M')}`)*",
        "",
        f"**Pipeline Totals:** Active `{totals.get('active', 0)}` | Contacted `{totals.get('contacted', 0)}` | "
        f"Replied `{totals.get('replied', 0)}` | Air Quotes `{totals.get('quoted_air', 0)}` | "
        f"LCL Quotes `{totals.get('quoted_lcl', 0)}` | Quarantined `{totals.get('disqualified', 0)}`",
        "",
        "### Source & FB Group ROI (0-Token SQLite Math)",
        "| Source / FB Group | Leads | Contacted | Replied | Quoted | Rejected |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for g in groups[:10]:
        lines.append(
            f"| {g['source']} | {g['leads']} | {g['contacted']} | {g['replied']} | {g['quoted']} | {g['rejected']} |"
        )
    if not groups:
        lines.append("| *(no data yet)* | 0 | 0 | 0 | 0 | 0 |")

    lines.extend(["", "### Opener Style A/B Performance (80/20 Auto-Weighted)"])
    if styles:
        for st_id, d in styles.items():
            pct = int(round(100 * d["replied"] / d["sent"])) if d["sent"] else 0
            lines.append(f"- `{st_id}`: `{d['replied']}/{d['sent']}` replied (`{pct}%`)")
    else:
        lines.append("- *(waiting for more live openers to compute reply rates)*")

    lines.extend(["", "### Pending Human Review (Reply in Telegram: `approve rule #1` or move above)"])
    if merged_pending:
        for i, item in enumerate(merged_pending, start=1):
            lines.append(f"{i}. {item}")
    else:
        lines.append("1. (None pending — all clear!)")

    lines.extend(["", "### Daily Learning Log"])
    lines.extend(prev_logs or [f"- `{today_str}` — Initialized 4-Loop Obsidian Learning Playbook."])
    lines.append(AUTO_END)

    playbook_path.write_text(before + "\n".join(lines) + after, encoding="utf-8")
    return merged_pending


def add_active_rule(rule_text: str, playbook_path: Path = DEFAULT_PLAYBOOK) -> tuple[bool, str]:
    """Appends a human-approved rule under '## Active Learned Rules' (enforces safety + max 15 cap)."""
    clean = re.sub(r"\s+", " ", (rule_text or "").strip().lstrip("- ").strip())
    if len(clean) < 8:
        return False, "Rule too short."
    if _FORBIDDEN_RULE_RE.search(clean):
        return False, "Rejected by hard safety lock (mentions HC or cargo inspection)."
    existing = load_active_learned_rules(playbook_path)
    if any(clean.lower() == r.lower() for r in existing):
        return False, "Rule already exists in Active Learned Rules."
    if len(existing) >= MAX_ACTIVE_RULES:
        return False, f"Active Learned Rules cap ({MAX_ACTIVE_RULES}) reached — prune an old rule in Obsidian first."

    raw = playbook_path.read_text(encoding="utf-8")
    target = "## Custom Blocked Groups"
    if target not in raw:
        return False, "Missing '## Custom Blocked Groups' anchor in Learned Playbook.md."
    updated = raw.replace(target, f"- {clean}\n\n{target}", 1)
    playbook_path.write_text(updated, encoding="utf-8")
    return True, clean


def approve_pending_rule(index_1based: int, playbook_path: Path = DEFAULT_PLAYBOOK) -> tuple[bool, str]:
    """Moves numbered item #N from Pending Human Review -> Active Learned Rules cleanly."""
    raw = playbook_path.read_text(encoding="utf-8")
    pending = _parse_existing_pending(raw)
    if index_1based < 1 or index_1based > len(pending):
        return False, f"Invalid rule index #{index_1based} (available: 1..{len(pending)})."
    chosen = pending.pop(index_1based - 1)
    ok, msg = add_active_rule(chosen, playbook_path)
    if not ok:
        return False, msg
    # Remove approved item from Pending list inside AUTO block
    raw2 = playbook_path.read_text(encoding="utf-8")
    before, auto_part, after = _split_auto_zones(raw2)
    new_auto_lines = []
    in_p = False
    for ln in auto_part.splitlines():
        s = ln.strip()
        if s.startswith("### "):
            if s.lower().startswith("### pending human review"):
                in_p = True
                new_auto_lines.append(ln)
                if pending:
                    for i, item in enumerate(pending, start=1):
                        new_auto_lines.append(f"{i}. {item}")
                else:
                    new_auto_lines.append("1. (None pending — all clear!)")
                continue
            in_p = False
        if not in_p:
            new_auto_lines.append(ln)
    playbook_path.write_text(before + AUTO_BEGIN + "\n".join(new_auto_lines) + "\n" + AUTO_END + after, encoding="utf-8")
    return True, chosen


def add_custom_blocked_term(term: str, playbook_path: Path = DEFAULT_PLAYBOOK) -> tuple[bool, str]:
    """Appends a custom blocked FB group or keyword under '## Custom Blocked Groups / Keywords'."""
    clean = re.sub(r"\s+", " ", (term or "").strip().lstrip("- ").strip())
    if len(clean) < 3:
        return False, "Blocked term too short."
    existing = load_custom_blocked_terms(playbook_path)
    if clean.lower() in existing:
        return False, f"'{clean}' is already in Custom Blocked Groups / Keywords."
    raw = playbook_path.read_text(encoding="utf-8")
    mb = _AUTO_BEGIN_LINE_RE.search(raw)
    if not mb:
        return False, "Missing AUTO_BEGIN marker in Learned Playbook.md."
    updated = raw[: mb.start()] + f"- {clean}\n\n" + raw[mb.start() :]
    playbook_path.write_text(updated, encoding="utf-8")
    return True, clean
