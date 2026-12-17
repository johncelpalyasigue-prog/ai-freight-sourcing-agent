"""
Shared-IP Alibaba safety gate for :9224 (Scraper/Pre-Vetter) + :9223 (Logged-in Chat/Watcher).

Both Alibaba Chrome profiles share ONE public internet IP. When Alibaba shows a slider CAPTCHA
(or login wall) on one port, the IP is flagged for the other port too. Previously:
- :9224 hit the slider and paused only itself for 2h while claiming :9223 was "unaffected".
- :9223 then navigated to a storefront 2 minutes later, hit the same slider, and imposed a
  12h channel-wide pause that blocked chat/follow-up/enrich/watcher.

This module centralizes:
1. Gate signal classification (slider/rate-limit vs login wall).
2. A shared-IP cooldown file (data/alibaba_ip_gate.json): ANY gate hit on either port puts
   BOTH ports into a short SHARED_COOLDOWN_MINUTES quiet window so the other port never walks
   straight into the same slider.
3. Graduated pause policy: slider hits pause 2h -> 4h -> 6h on :9224 and 2h -> 4h -> 8h on
   :9223 (never the old 12h lockout for a mere slider). Login walls still pause :9223 for 12h
   with a manual verification alert.
4. Gentle shared-IP pre-vetter pacing constants (max 3 storefront visits per tick, 8-15s gaps).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from runtime_paths import DATA_DIR

GATE_FILE = DATA_DIR / "alibaba_ip_gate.json"

# Cross-port quiet window after ANY Alibaba verification gate.
SHARED_COOLDOWN_MINUTES = 20

# Gentle shared-IP pacing for the parallel pre-vetter (:9224).
PREVET_MAX_PER_TICK = 3
PREVET_PACING_SECONDS = (8.0, 15.0)

# Graduated pause schedules (hours) for slider/verification gates.
SCRAPER_SLIDER_HOURS = (2.0, 4.0, 6.0)
CHAT_SLIDER_HOURS = (2.0, 4.0, 8.0)
CHAT_LOGIN_PAUSE_HOURS = 12.0
RECENT_HIT_WINDOW_HOURS = 24.0

LOGIN_URL_SIGNALS = ("login.alibaba", "passport.alibaba")
LOGIN_TEXT_SIGNALS = (
    "sign in to continue",
    "please sign in",
    "please log in",
    "login required",
    "session expired",
)
SLIDER_URL_SIGNALS = ("punish", "captcha")
SLIDER_TEXT_SIGNALS = (
    "slide to verify",
    "please slide",
    "drag the slider",
    "slider to verify",
    "security verification",
    "unusual traffic",
    "verify you are human",
    "punish",
    "baxia-dialog",
    "captcha",
)
# Backwards-compatible union used by detect_alibaba_gate().
CAPTCHA_SIGNALS = SLIDER_TEXT_SIGNALS + LOGIN_TEXT_SIGNALS


def classify_alibaba_gate_signal(url: str | None, text: str | None) -> str:
    """
    Returns:
    - "login"  when the page is an Alibaba sign-in/passport wall (needs manual login)
    - "slider" when the page is a slider CAPTCHA / rate-limit / punish page
    - ""       when no gate signal is present
    """
    u = (url or "").lower()
    low = (text or "").lower()
    if any(k in u for k in LOGIN_URL_SIGNALS) or any(sig in low for sig in LOGIN_TEXT_SIGNALS):
        return "login"
    if any(k in u for k in SLIDER_URL_SIGNALS) or any(sig in low for sig in SLIDER_TEXT_SIGNALS):
        return "slider"
    return ""


def _parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def load_gate_state() -> dict[str, Any]:
    if GATE_FILE.exists():
        try:
            data = json.loads(GATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {
        "shared_cooldown_until": None,
        "last_gate_hit_at": None,
        "last_gate_source": None,
        "last_gate_port": None,
        "last_gate_kind": None,
        "recent_hits": [],
    }


def save_gate_state(state: dict[str, Any]) -> None:
    GATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = GATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(GATE_FILE)


def get_shared_cooldown(now: datetime | None = None) -> tuple[bool, str]:
    """Returns (active, cooldown_until_iso) for the shared-IP Alibaba quiet window."""
    state = load_gate_state()
    until_raw = state.get("shared_cooldown_until")
    until_dt = _parse_iso(until_raw)
    ref = now or datetime.now(timezone.utc)
    if until_dt and ref < until_dt:
        return True, until_dt.isoformat()
    return False, ""


def _prune_recent_hits(hits: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    cutoff = now - timedelta(hours=RECENT_HIT_WINDOW_HOURS)
    kept: list[dict[str, Any]] = []
    for hit in hits or []:
        at_dt = _parse_iso(hit.get("at"))
        if at_dt and at_dt >= cutoff and at_dt <= now + timedelta(minutes=5):
            kept.append(hit)
    return kept


def compute_pause_hours(
    prior_hits: list[dict[str, Any]] | None,
    source: str,
    kind: str = "slider",
    now: datetime | None = None,
) -> float:
    """
    Graduated pause (hours) for a gate hit:
    - Chat (:9223) login wall -> 12h (manual verification required).
    - Slider/verification gates -> 2h first, then 4h, then 6h (scraper) / 8h (chat) cap.
    """
    src = "scraper" if source == "scraper" else "chat"
    k = "login" if kind == "login" else "slider"
    if src == "chat" and k == "login":
        return CHAT_LOGIN_PAUSE_HOURS
    schedule = SCRAPER_SLIDER_HOURS if src == "scraper" else CHAT_SLIDER_HOURS
    ref = now or datetime.now(timezone.utc)
    recent_same_source = _prune_recent_hits(list(prior_hits or []), ref)
    prior_count = sum(1 for h in recent_same_source if (h.get("source") or "chat") == src)
    idx = min(prior_count, len(schedule) - 1)
    return float(schedule[idx])


def record_gate_hit(
    source: str,
    port: int,
    job: str,
    kind: str = "slider",
    detail: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Records a gate hit into the shared-IP gate file, sets the cross-port quiet window, and
    returns the computed per-port pause + shared cooldown timestamps.
    """
    src = "scraper" if source == "scraper" else "chat"
    k = "login" if kind == "login" else "slider"
    ref = now or datetime.now(timezone.utc)
    state = load_gate_state()
    prior_hits = _prune_recent_hits(list(state.get("recent_hits") or []), ref)
    pause_hours = compute_pause_hours(prior_hits, src, k, now=ref)
    pause_until = (ref + timedelta(hours=pause_hours)).isoformat()
    shared_until = (ref + timedelta(minutes=SHARED_COOLDOWN_MINUTES)).isoformat()
    hit_entry = {
        "at": ref.isoformat(),
        "source": src,
        "port": int(port),
        "job": job,
        "kind": k,
        "detail": (detail or "")[:240],
    }
    prior_hits.append(hit_entry)
    state.update(
        {
            "shared_cooldown_until": shared_until,
            "last_gate_hit_at": ref.isoformat(),
            "last_gate_source": src,
            "last_gate_port": int(port),
            "last_gate_kind": k,
            "recent_hits": prior_hits[-40:],
        }
    )
    save_gate_state(state)
    return {
        "source": src,
        "port": int(port),
        "job": job,
        "kind": k,
        "pause_hours": pause_hours,
        "pause_until": pause_until,
        "shared_cooldown_until": shared_until,
        "hit_at": ref.isoformat(),
    }


def build_gate_alert(source: str, port: int, job: str, kind: str, info: dict[str, Any]) -> tuple[str, str]:
    """Builds an accurate Telegram alert that NEVER claims the other Alibaba port is unaffected."""
    src = "scraper" if source == "scraper" else "chat"
    k = "login" if kind == "login" else "slider"
    hours_lbl = f"{float(info.get('pause_hours') or 2):g}h"
    pause_until = info.get("pause_until")
    shared_until = info.get("shared_cooldown_until")
    gate_lbl = "login wall" if k == "login" else "slider CAPTCHA"
    if src == "scraper":
        title = f"Alibaba Scraper (:9224) Paused {hours_lbl} — Chat (:9223) Shared-IP Cooldown"
        detail = (
            f"Pre-Vetter (:9224) hit a {gate_lbl} ({job}) and paused until {pause_until}. "
            f"Both Alibaba profiles share one IP, so Chat/Watcher (:9223) is ALSO cooling down until {shared_until} "
            f"to avoid triggering the same gate. Check unread Alibaba chats manually if needed."
        )
        return title[:160], detail[:900]

    if k == "login":
        title = "ALIBABA VERIFICATION / LOGIN NEEDED"
        detail = (
            f"Alibaba Chat/Watcher (:9223) hit a login wall ({job}) and paused {hours_lbl} until {pause_until}. "
            f"Scraper (:9224) is also cooling down until {shared_until}. "
            f"Please verify/login manually in launch_alibaba_browser.bat and check unread Alibaba messages."
        )
        return title[:160], detail[:900]

    title = f"Alibaba Chat (:9223) Paused {hours_lbl} — Slider CAPTCHA (Shared IP)"
    detail = (
        f"{job} on :9223 hit a slider CAPTCHA and paused until {pause_until}. "
        f"Scraper (:9224) is also cooling down until {shared_until} so it won't re-trigger the slider. "
        f"This is a graduated slider cool-down (not a 12h lockout). Check unread Alibaba messages manually if needed."
    )
    return title[:160], detail[:900]


def apply_gate_pause_to_state(
    state: dict[str, Any],
    *,
    source: str,
    port: int,
    job: str,
    kind: str = "slider",
    detail: str = "",
    pause_key: str = "pause_until",
    alert_fn: Callable[[str, str, str], bool] | None = None,
    api_base: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Records the shared-IP gate hit, updates the channel state pause, and sends the alert."""
    info = record_gate_hit(source=source, port=port, job=job, kind=kind, detail=detail, now=now)
    state[pause_key] = info["pause_until"]
    if pause_key == "pause_until":
        state["last_gate_hit_at"] = info["hit_at"]
    title, body = build_gate_alert(source, port, job, info["kind"], info)
    info["alert_title"] = title
    info["alert_detail"] = body
    if alert_fn:
        try:
            alert_fn(api_base, title, body)
        except Exception:
            pass
    return info
