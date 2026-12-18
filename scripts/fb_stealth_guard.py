"""
Facebook Stealth Guard — account-health circuit breaker for shared-account automation.

Detects login/checkpoint/restriction walls (URL + body markers) and:
  1. Logs `[STEALTH_GUARD] <reason> url=...`
  2. Writes `data/fb_paused.flag` so scheduler/workers skip Facebook (1h -> 4h -> 12h backoff)
  3. Sends a Telegram alert through the existing endpoint
  4. Returns a stop reason so the worker exits cleanly; never retries through a wall.

Kill switch: FREIGHT_FB_STEALTH_GUARD=0 (default on).
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from fb_safety import FB_PAUSE_FLAG_FILE, send_telegram_alert
from runtime_paths import DATA_DIR

STEALTH_STATE_FILE = DATA_DIR / "fb_stealth_guard_state.json"

HEALTH_URL_MARKERS = (
    "/login",
    "/checkpoint",
    "/recover",
    "/suspended",
    "/disabled",
)

# Phrase markers are matched case-insensitively against a bounded body prefix.
HEALTH_TEXT_MARKERS = (
    "temporarily blocked",
    "we limit how often",
    "try again later",
    "unusual activity",
    "confirm your identity",
    "security check",
    "you're restricted",
    "you’re restricted",
    "your account has been locked",
    "action blocked",
    "account locked",
    "suspicious activity",
    "you're temporarily restricted",
    "you’re temporarily restricted",
)

COOLDOWN_HOURS_BY_STRIKE = (1, 4, 12)


def stealth_guard_enabled() -> bool:
    return os.environ.get("FREIGHT_FB_STEALTH_GUARD", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _log(log_fn: Callable[[str], None] | None, msg: str) -> None:
    if log_fn is not None:
        try:
            log_fn(msg)
            return
        except Exception:
            pass
    print(msg, flush=True)


def check_page_health(page, *, force: bool = False) -> str | None:
    """Read-only health check. Returns reason string if FB shows a login/checkpoint/restriction wall."""
    if not force and not stealth_guard_enabled():
        return None
    url = ""
    try:
        url = str(page.url or "")
    except Exception:
        url = ""
    low_url = url.lower()
    for marker in HEALTH_URL_MARKERS:
        if marker in low_url:
            return f"url:{marker}"

    body_low = ""
    try:
        try:
            body = page.inner_text("body", timeout=2500) or ""
        except TypeError:
            body = page.inner_text("body") or ""
        body_low = str(body)[:8000].lower()
    except Exception:
        body_low = ""
    for phrase in HEALTH_TEXT_MARKERS:
        if phrase in body_low:
            return f"text:{phrase}"
    return None


def _load_state() -> dict[str, Any]:
    try:
        if STEALTH_STATE_FILE.exists():
            data = json.loads(STEALTH_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"strikes": 0}


def _save_state(state: dict[str, Any]) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STEALTH_STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(STEALTH_STATE_FILE)
    except Exception:
        pass


def cooldown_hours_for_strike(strike: int) -> int:
    idx = max(0, min(len(COOLDOWN_HOURS_BY_STRIKE) - 1, int(strike) - 1))
    return COOLDOWN_HOURS_BY_STRIKE[idx]


def trigger_stealth_pause(
    reason: str,
    url: str = "",
    api_base: str | None = None,
    job: str = "facebook",
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Writes fb_paused.flag with escalating cooldown, logs, sends Telegram alert, returns details."""
    state = _load_state()
    strikes = int(state.get("strikes") or 0) + 1
    hours = cooldown_hours_for_strike(strikes)
    now = datetime.now(timezone.utc)
    cooldown_until = now + timedelta(hours=hours)
    state.update(
        {
            "strikes": strikes,
            "last_reason": reason,
            "last_url": url,
            "last_job": job,
            "triggered_at": now.isoformat(),
            "cooldown_hours": hours,
            "cooldown_until": cooldown_until.isoformat(),
        }
    )
    _save_state(state)

    try:
        FB_PAUSE_FLAG_FILE.parent.mkdir(parents=True, exist_ok=True)
        FB_PAUSE_FLAG_FILE.write_text(
            json.dumps(
                {
                    "reason": reason,
                    "url": url,
                    "job": job,
                    "cooldown_hours": hours,
                    "cooldown_until": cooldown_until.isoformat(),
                    "triggered_at": now.isoformat(),
                },
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
    except Exception:
        pass

    _log(log_fn, f"[STEALTH_GUARD] {reason} url={url} job={job} cooldown={hours}h until={cooldown_until.isoformat()}")
    if api_base:
        try:
            send_telegram_alert(
                api_base,
                f"FACEBOOK STEALTH GUARD — PAUSED ({hours}h)",
                f"Detected: {reason}\nURL: {url}\nJob: {job}\nCooldown until: {cooldown_until.isoformat()}\n"
                f"FB automation paused via fb_paused.flag. Check Chrome manually before resuming.",
            )
        except Exception:
            pass
    return {
        "triggered": True,
        "reason": reason,
        "job": job,
        "url": url,
        "strike": strikes,
        "cooldown_hours": hours,
        "cooldown_until": cooldown_until.isoformat(),
    }


def guard_page(
    page,
    api_base: str | None = None,
    job: str = "facebook",
    log_fn: Callable[[str], None] | None = None,
) -> str | None:
    """Checks page health; on detection triggers pause + alert and returns the reason, else None."""
    reason = check_page_health(page)
    if not reason:
        return None
    try:
        url = str(page.url or "")
    except Exception:
        url = ""
    trigger_stealth_pause(reason, url=url, api_base=api_base, job=job, log_fn=log_fn)
    return reason
