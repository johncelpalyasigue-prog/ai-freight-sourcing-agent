"""
24/7 Chrome Flight Recorder for FreightAgent PH (FB :9222, Alibaba :9223, WhatsApp Web).

Zero LLM tokens. Whenever a browser worker hits a failure, selector break, CAPTCHA/gate,
checkpoint, or unhandled exception:
  1. Captures a lightweight PNG screenshot under data/debug_shots/<channel>_<event>_<ts>.png
  2. Appends a structured JSONL trace to data/debug_shots/flight_recorder.jsonl
  3. Tracks consecutive failure streaks per channel in data/debug_shots/streak_state.json
  4. Fires an instant Telegram Critical Alert on >=3 consecutive failures OR any critical gate
     (checkpoint, gate_hit, qr_required, account_warning, websocket_disconnected)
  5. Auto-prunes screenshots older than 7 days to keep disk usage tiny
  6. Supports append_obsidian_flight_digest() to maintain docs/Flight Recorder Log.md
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fb_safety import send_telegram_alert
from runtime_paths import APP_ROOT, DATA_DIR

DEBUG_SHOTS_DIR = DATA_DIR / "debug_shots"
FLIGHT_JSONL = DEBUG_SHOTS_DIR / "flight_recorder.jsonl"
STREAK_STATE_FILE = DEBUG_SHOTS_DIR / "streak_state.json"
OBSIDIAN_FLIGHT_LOG = APP_ROOT / "docs" / "Flight Recorder Log.md"

CRITICAL_EVENTS = {
    "checkpoint",
    "gate_hit",
    "qr_required",
    "account_warning",
    "websocket_disconnected",
    "cdp_offline",
}


def _safe_slug(val: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "_", (val or "event").strip().lower()).strip("_")[:40] or "event"


def _load_streaks(state_path: Path = STREAK_STATE_FILE) -> dict[str, Any]:
    if state_path.exists():
        try:
            d = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {"channels": {}}


def _save_streaks(data: dict[str, Any], state_path: Path = STREAK_STATE_FILE) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(state_path)


def prune_old_screenshots(shots_dir: Path = DEBUG_SHOTS_DIR, retain_days: int = 7) -> int:
    if not shots_dir.exists():
        return 0
    cutoff = time.time() - max(1, int(retain_days)) * 86400
    removed = 0
    for p in shots_dir.glob("*.png"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
                removed += 1
        except Exception:
            pass
    return removed


def reset_channel_streak(channel: str, state_path: Path = STREAK_STATE_FILE) -> None:
    """Call on a successful job/send to clear the channel's consecutive failure counter."""
    ch = _safe_slug(channel)
    st = _load_streaks(state_path)
    ch_map = st.setdefault("channels", {})
    cur = ch_map.get(ch) or {}
    if cur.get("consecutive_errors", 0) != 0:
        cur["consecutive_errors"] = 0
        cur["last_ok_at"] = datetime.now(timezone.utc).isoformat()
        ch_map[ch] = cur
        _save_streaks(st, state_path)


def record_flight_event(
    *,
    channel: str,
    job: str,
    event: str,
    detail: str = "",
    page: Any = None,
    forwarder_id: int | None = None,
    company_name: str | None = None,
    url: str | None = None,
    api_base: str | None = None,
    shots_dir: Path = DEBUG_SHOTS_DIR,
    streak_threshold: int = 3,
    alert_fn=send_telegram_alert,
) -> dict[str, Any]:
    """
    Records a browser failure event with optional live screenshot, tracks consecutive error
    streaks, and triggers a Telegram alert on critical events or >= streak_threshold errors.
    """
    shots_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = shots_dir / "flight_recorder.jsonl"
    streak_path = shots_dir / "streak_state.json"

    ch = _safe_slug(channel)
    ev = _safe_slug(event)
    now_dt = datetime.now(timezone.utc)
    stamp_file = datetime.now().strftime("%Y%m%d_%H%M%S")

    page_url = url or ""
    dom_snippet = ""
    shot_filename: str | None = None

    if page is not None:
        try:
            page_url = page_url or (getattr(page, "url", None) or "")
        except Exception:
            pass
        try:
            raw_txt = page.locator("body").inner_text(timeout=1800) or ""
            dom_snippet = " ".join(raw_txt.split())[:320]
        except Exception:
            pass
        try:
            fid_part = f"_f{forwarder_id}" if forwarder_id else ""
            shot_filename = f"{ch}_{ev}{fid_part}_{stamp_file}.png"
            page.screenshot(path=str(shots_dir / shot_filename), full_page=False)
        except Exception:
            shot_filename = None

    # Update consecutive failure streak
    st = _load_streaks(streak_path)
    ch_map = st.setdefault("channels", {})
    cur = ch_map.get(ch) or {"consecutive_errors": 0, "last_alert_ts": 0.0}
    cur["consecutive_errors"] = int(cur.get("consecutive_errors", 0)) + 1
    cur["last_error_at"] = now_dt.isoformat()
    cur["last_event"] = ev
    streak_now = cur["consecutive_errors"]

    is_critical = ev in CRITICAL_EVENTS
    should_alert = is_critical or (streak_now >= max(1, int(streak_threshold)))
    # Rate-limit non-critical streak alerts to once per 30 mins per channel
    last_alert_ts = float(cur.get("last_alert_ts") or 0.0)
    alert_sent = False
    if should_alert and (is_critical or (time.time() - last_alert_ts) >= 1800):
        target_api = api_base or os.environ.get("FREIGHT_API_BASE") or "http://127.0.0.1:8000"
        title = f"FLIGHT RECORDER ALERT ({ch.upper()}: {ev})"
        body_lines = [
            f"Job: {job} | Streak: {streak_now}",
            f"Lead: #{forwarder_id} {company_name}" if forwarder_id else f"Target: {company_name or 'N/A'}",
            f"Detail: {detail[:260]}",
        ]
        if page_url:
            body_lines.append(f"URL: {page_url[:180]}")
        if shot_filename:
            body_lines.append(f"Screenshot: data/debug_shots/{shot_filename}")
        try:
            alert_sent = bool(alert_fn(target_api, title, "\n".join(body_lines)))
            if alert_sent:
                cur["last_alert_ts"] = time.time()
        except Exception:
            alert_sent = False

    ch_map[ch] = cur
    _save_streaks(st, streak_path)

    entry = {
        "ts": now_dt.isoformat(),
        "channel": ch,
        "job": job,
        "event": ev,
        "forwarder_id": forwarder_id,
        "company_name": company_name,
        "detail": (detail or "")[:400],
        "url": page_url[:300],
        "dom_snippet": dom_snippet,
        "screenshot": shot_filename,
        "streak": streak_now,
        "alert_sent": alert_sent,
    }
    try:
        with jsonl_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass

    prune_old_screenshots(shots_dir=shots_dir, retain_days=7)
    return entry


def load_recent_flight_events(
    jsonl_path: Path = FLIGHT_JSONL,
    hours: int = 24,
    limit: int = 50,
) -> list[dict[str, Any]]:
    if not jsonl_path.exists():
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, int(hours)))
    events: list[dict[str, Any]] = []
    try:
        lines = jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines()[-300:]
        for ln in lines:
            ln = ln.strip()
            if not ln:
                continue
            try:
                obj = json.loads(ln)
                ts_raw = obj.get("ts")
                if ts_raw:
                    dt = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt < cutoff:
                        continue
                events.append(obj)
            except Exception:
                continue
    except Exception:
        return []
    return events[-limit:]


def append_obsidian_flight_digest(
    jsonl_path: Path = FLIGHT_JSONL,
    obsidian_path: Path = OBSIDIAN_FLIGHT_LOG,
    hours: int = 24,
) -> Path:
    """Writes/appends a crisp daily Chrome Flight Recorder summary into docs/Flight Recorder Log.md."""
    events = load_recent_flight_events(jsonl_path=jsonl_path, hours=hours, limit=60)
    today = datetime.now().strftime("%Y-%m-%d")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    if not obsidian_path.exists():
        obsidian_path.parent.mkdir(parents=True, exist_ok=True)
        header = (
            "---\n"
            "title: Flight Recorder Log\n"
            "tags:\n"
            "  - freight-agent\n"
            "  - flight-recorder\n"
            "  - monitoring\n"
            "  - chrome\n"
            "---\n\n"
            "# 24/7 Chrome Flight Recorder Log\n\n"
            "Back to [[How It Works]] · Related: [[Alibaba Air & LCL Optimization Plan]] · [[Learned Playbook]]\n\n"
            "> [!tip] Run `/freight-doctor` anytime to visually inspect the latest failure PNGs under `data/debug_shots/`.\n\n"
        )
        obsidian_path.write_text(header, encoding="utf-8")

    by_ch: dict[str, int] = {}
    by_ev: dict[str, int] = {}
    for e in events:
        by_ch[e.get("channel", "unknown")] = by_ch.get(e.get("channel", "unknown"), 0) + 1
        key = f"{e.get('channel')}:{e.get('event')}"
        by_ev[key] = by_ev.get(key, 0) + 1

    lines = [
        f"## {today} (Updated {now_str} PHT)",
        f"- **Events (last {hours}h):** `{len(events)}` total"
        + (
            " — " + ", ".join(f"`{k}`: {v}" for k, v in sorted(by_ch.items()))
            if by_ch
            else " (Clean run — zero Chrome failures!)"
        ),
    ]
    if by_ev:
        top = sorted(by_ev.items(), key=lambda kv: -kv[1])[:6]
        lines.append("- **Top Failure Codes:** " + ", ".join(f"`{k}` ({v}x)" for k, v in top))
        lines.append("- **Latest Traces:**")
        for e in events[-5:]:
            shot = f" (`data/debug_shots/{e['screenshot']}`)" if e.get("screenshot") else ""
            lead = f" [#{e['forwarder_id']} {e.get('company_name') or ''}]" if e.get("forwarder_id") else ""
            lines.append(
                f"  - `{str(e.get('ts', ''))[11:19]}` **{e.get('channel')}/{e.get('event')}**{lead}: {str(e.get('detail') or '')[:140]}{shot}"
            )
    lines.append("")

    existing = obsidian_path.read_text(encoding="utf-8")
    section_marker = f"## {today} ("
    if section_marker in existing:
        # Replace today's section cleanly
        idx = existing.index(section_marker)
        next_idx = existing.find("\n## ", idx + 4)
        new_block = "\n".join(lines)
        updated = existing[:idx] + new_block + (existing[next_idx:] if next_idx != -1 else "")
        obsidian_path.write_text(updated, encoding="utf-8")
    else:
        with obsidian_path.open("a", encoding="utf-8") as f:
            f.write("\n" + "\n".join(lines))
    return obsidian_path
