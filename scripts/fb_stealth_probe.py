"""
Facebook Stealth Probe — read-only fingerprint + trusted-event diagnostic (manual run, not scheduled).

Connects to the existing Chrome CDP profile on :9222, selects an open non-Messenger Facebook tab,
snapshots the browser fingerprint, installs a temporary capture-phase event recorder, then runs a
bounded dry sequence (2 wheel steps, open one candidate photo if present, close it). Checks page
health before/after and appends one JSON line to data/fb_stealth_probe.jsonl.

Never sends messages, reacts, opens Messenger/inbox, or navigates away from the current surface
except the photo viewer close fallback handled inside fb_media.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import sync_playwright

import fb_media
import fb_stealth_guard
from fb_human import human_dwell, human_wheel_scroll
from fb_safety import FB_PAUSE_FLAG_FILE
from runtime_paths import DATA_DIR

PROBE_OUT_FILE = DATA_DIR / "fb_stealth_probe.jsonl"

_FINGERPRINT_JS = r"""() => {
  const out = {
    webdriver: navigator.webdriver,
    userAgent: navigator.userAgent,
    language: navigator.language,
    languages: Array.from(navigator.languages || []),
    platform: navigator.platform,
    plugins: Array.from(navigator.plugins || []).map(p => p.name).slice(0, 12),
    screen: { width: screen.width, height: screen.height, availWidth: screen.availWidth, availHeight: screen.availHeight },
    window: { outerWidth: window.outerWidth, outerHeight: window.outerHeight, innerWidth: window.innerWidth, innerHeight: window.innerHeight },
    devicePixelRatio: window.devicePixelRatio,
    hasFocus: document.hasFocus(),
    visibilityState: document.visibilityState,
    url: location.href,
  };
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl') || c.getContext('experimental-webgl');
    if (gl) {
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      out.webgl = {
        vendor: dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR),
        renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
      };
    }
  } catch (_) {}
  try {
    out.notificationPermission = (typeof Notification !== 'undefined') ? Notification.permission : 'unavailable';
  } catch (_) {
    out.notificationPermission = 'unknown';
  }
  return out;
}"""

_RECORDER_JS = r"""() => {
  const EVENTS = ['pointermove', 'pointerdown', 'mousemove', 'mousedown', 'mouseup', 'click', 'keydown', 'keyup', 'wheel'];
  window.__fbProbeEvents = [];
  if (window.__fbProbeInstalled) return true;
  window.__fbProbeInstalled = true;
  const rec = (e) => {
    try {
      if (window.__fbProbeEvents.length >= 600) return;
      window.__fbProbeEvents.push({
        type: e.type,
        isTrusted: !!e.isTrusted,
        pointerType: e.pointerType || '',
        x: Math.round((e.clientX || 0) * 10) / 10,
        y: Math.round((e.clientY || 0) * 10) / 10,
        key: e.key || '',
        deltaY: e.deltaY || 0,
        time: Math.round(performance.now() || 0),
      });
    } catch (_) {}
  };
  for (const t of EVENTS) {
    window.addEventListener(t, rec, { capture: true, passive: true });
  }
  return true;
}"""


def _select_fb_page(browser) -> Any | None:
    """Selects an open non-Messenger facebook.com tab; never enters /messages/."""
    candidates: list[Any] = []
    for ctx in browser.contexts:
        for pg in ctx.pages:
            url_low = ""
            try:
                url_low = (pg.url or "").lower()
            except Exception:
                continue
            if "facebook.com" not in url_low:
                continue
            if "/messages/" in url_low or "/messenger" in url_low:
                continue
            candidates.append(pg)
    return candidates[0] if candidates else None


def _summarize_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    types = sorted({str(e.get("type") or "") for e in events if e.get("type")})
    untrusted = [e for e in events if not bool(e.get("isTrusted"))]
    first_click_idx = None
    for i, e in enumerate(events):
        if e.get("type") in ("mousedown", "pointerdown", "click"):
            first_click_idx = i
            break
    pre_click_motion = False
    if first_click_idx is not None:
        pre_click_motion = any(
            e.get("type") in ("pointermove", "mousemove") for e in events[:first_click_idx]
        )
    wheel_events = [e for e in events if e.get("type") == "wheel"]
    key_events = [e for e in events if e.get("type") in ("keydown", "keyup")]
    return {
        "count": len(events),
        "types": types,
        "untrusted_count": len(untrusted),
        "untrusted_sample": untrusted[:5],
        "has_wheel": bool(wheel_events),
        "wheel_count": len(wheel_events),
        "has_key_events": bool(key_events),
        "pre_click_motion": pre_click_motion,
        "first_events": events[:12],
        "last_events": events[-8:],
    }


def run_probe(
    cdp_url: str = "http://127.0.0.1:9222",
    out_file: Path | None = None,
    emit: Callable[[str], None] = print,
) -> dict[str, Any]:
    out_path = out_file or PROBE_OUT_FILE
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        page = _select_fb_page(browser)
        if page is None:
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "ok": False,
                "reason": "no_non_messenger_facebook_tab",
            }
            _append_jsonl(out_path, entry)
            emit(f"[STEALTH_PROBE] ok=False reason={entry['reason']} (open a normal Facebook Page tab first)")
            return entry

        try:
            page.on("console", lambda m: console_errors.append(str(m.text)[:300]) if getattr(m, "type", "") == "error" else None)
        except Exception:
            pass
        try:
            page.on("pageerror", lambda e: page_errors.append(str(e)[:300]))
        except Exception:
            pass

        fingerprint = page.evaluate(_FINGERPRINT_JS) or {}
        pause_before = FB_PAUSE_FLAG_FILE.exists()
        health_before = fb_stealth_guard.check_page_health(page, force=True)

        page.evaluate(_RECORDER_JS)
        human_wheel_scroll(page, clicks=2, direction=1)
        human_dwell(page, 1.0, 2.0)

        photo: dict[str, Any] = {"attempted": False, "reason": "no_candidates"}
        try:
            candidates = fb_media.collect_photo_candidates(page, scope="page", max_candidates=2)
        except Exception:
            candidates = []
        if candidates:
            photo["attempted"] = True
            opened = fb_media.open_photo_human(page, candidates[0], log_fn=lambda m: None)
            photo["ok"] = bool(opened.get("ok"))
            photo["reason"] = str(opened.get("reason") or ("ok" if opened.get("ok") else "open_failed"))
            photo["urls"] = [u for u in (opened.get("urls") or []) if isinstance(u, str)][:2]
            try:
                dlg = page.locator('div[role="dialog"] img').first
                photo["dialog_closed"] = not (dlg.count() > 0 and dlg.is_visible())
            except Exception:
                photo["dialog_closed"] = False

        events = page.evaluate(
            "() => Array.isArray(window.__fbProbeEvents) ? window.__fbProbeEvents.slice(-600) : null"
        )
        recorder_survived = isinstance(events, list)
        event_list: list[dict[str, Any]] = [e for e in (events or []) if isinstance(e, dict)]
        summary = _summarize_events(event_list)

        health_after = fb_stealth_guard.check_page_health(page, force=True)
        pause_after = FB_PAUSE_FLAG_FILE.exists()
        current_url = ""
        try:
            current_url = str(page.url or "")
        except Exception:
            pass

        photo_ok = True
        if photo.get("attempted"):
            photo_ok = bool(photo.get("ok")) and bool(photo.get("dialog_closed"))
        event_checks = {
            "webdriver_false": fingerprint.get("webdriver") is False,
            "events_recorded": len(event_list) > 0 and recorder_survived,
            "all_events_trusted": len(event_list) > 0 and summary["untrusted_count"] == 0,
            "motion_before_click": summary["pre_click_motion"],
            "wheel_present": summary["has_wheel"],
            "photo_cycle_ok": photo_ok,
            "health_clean": health_before is None and health_after is None,
            "no_new_pause_flag": (not pause_after) or pause_before,
            "no_console_errors": len(console_errors) == 0 and len(page_errors) == 0,
        }
        ok = all(event_checks.values())

        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "ok": ok,
            "url": current_url,
            "fingerprint": fingerprint,
            "checks": event_checks,
            "events_summary": summary,
            "photo": photo,
            "health_before": health_before,
            "health_after": health_after,
            "pause_flag_before": pause_before,
            "pause_flag_after": pause_after,
            "console_errors": console_errors[:10],
            "page_errors": page_errors[:10],
        }
        _append_jsonl(out_path, entry)
        emit(
            "[STEALTH_PROBE] "
            f"ok={ok} webdriver={fingerprint.get('webdriver')} events={summary['count']} "
            f"untrusted={summary['untrusted_count']} wheel={summary['has_wheel']} "
            f"motion_before_click={summary['pre_click_motion']} photo={photo.get('ok', 'skipped')} "
            f"health_before={health_before} health_after={health_after} "
            f"console_errors={len(console_errors) + len(page_errors)}"
        )
        emit(f"[STEALTH_PROBE] wrote {out_path}")
        return entry


def _append_jsonl(path: Path, entry: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Facebook stealth probe (fingerprint + trusted events)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9222")
    parser.add_argument("--out", default=None, help="Override JSONL output path")
    args = parser.parse_args()
    entry = run_probe(args.cdp, out_file=Path(args.out) if args.out else None)
    return 0 if entry.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
