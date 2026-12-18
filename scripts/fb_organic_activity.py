"""
Zero-AI-Cost Organic Facebook Activity Runner (CDP 127.0.0.1:9222).
Runs pure Playwright + Bézier mouse & inertial scroll physics (0 LLM tokens):
  1. Clicks Home Feed via curved mouse path -> scrolls 3-5 posts with reading pauses.
  2. Clicks Reels icon -> watches 1-2 Reels (muted, 12-22s each) -> ArrowDown / Next.
  3. Clicks back to Home Feed so Chrome rests naturally instead of idling in Messenger.
Strictly read-only: NEVER likes, comments, shares, adds friends, or clicks ads.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from fb_human import (
    human_click_locator,
    human_idle,
    human_open_reels,
    human_return_home,
    human_scroll,
)
from fb_lock import current_lock_owner, fb_browser_lock
from fb_safety import is_automation_paused
import fb_stealth_guard

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
STATE_FILE = DATA_DIR / "fb_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "fb_harvester_live.log"

CHECKPOINT_SIGNALS = (
    "checkpoint", "temporarily blocked", "account locked", "confirm your identity",
    "suspicious activity", "log in to continue", "you're temporarily restricted",
)


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [ORGANIC] {msg}"
    print(line, flush=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"account_pause_until": None}


def save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def detect_checkpoint(page) -> bool:
    try:
        url_low = (page.url or "").lower()
        if "checkpoint" in url_low or "/login" in url_low:
            return True
        body_snip = (page.inner_text("body") or "")[:1500].lower()
        return any(sig in body_snip for sig in CHECKPOINT_SIGNALS)
    except Exception:
        return False


def mute_videos(page) -> None:
    """Keeps office audio quiet while watching Reels without interfering with playback."""
    try:
        page.evaluate("""() => {
          for (const v of document.querySelectorAll('video')) {
            try { v.muted = true; } catch (_) {}
          }
        }""")
    except Exception:
        pass


def run_organic_session(
    cdp_url: str,
    fast_test: bool = False,
    api_base: str = "http://127.0.0.1:8000",
) -> dict[str, Any]:
    paused, p_src = is_automation_paused(channel="facebook")
    if paused and not fast_test:
        log_live(f"Global Pause active ({p_src}). Skipping organic session.")
        return {"status": "paused_global"}
    state = load_state()
    pause_until = state.get("account_pause_until")
    if pause_until:
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
                log_live(f"Account paused until {pause_until}. Skipping organic session.")
                return {"status": "paused_cooldown"}
        except Exception:
            pass

    feed_scrolls = 2 if fast_test else random.randint(3, 5)
    reels_count = 1 if fast_test else random.randint(1, 2)
    reel_min_s, reel_max_s = (5.0, 7.0) if fast_test else (12.0, 22.0)

    checkpoint_hit = False
    stealth_triggered = False
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        log_live(f"Starting read-only organic session (feed_scrolls={feed_scrolls}, reels={reels_count}) ...")
        human_return_home(page, scroll_once=False)
        guard_reason = fb_stealth_guard.guard_page(
            page, api_base=api_base, job="fb_organic_activity", log_fn=log_live
        )
        if guard_reason:
            stealth_triggered = True
            checkpoint_hit = True
        elif detect_checkpoint(page):
            checkpoint_hit = True
        else:
            # 1. Browse News Feed passively with inertial scroll & reading pauses
            for i in range(feed_scrolls):
                human_scroll(page, steps=1, allow_scrollback=True)
                human_idle(page, 1.8 if fast_test else 3.2, 3.0 if fast_test else 6.8)
                guard_reason = fb_stealth_guard.guard_page(
                    page, api_base=api_base, job="fb_organic_activity", log_fn=log_live
                )
                if guard_reason:
                    stealth_triggered = True
                    checkpoint_hit = True
                    break
                if detect_checkpoint(page):
                    checkpoint_hit = True
                    break

        if not checkpoint_hit:
            # 2. Navigate to Reels via real mouse click and watch 1-2 muted Reels
            clicked_reels = human_open_reels(page)
            log_live(f"Opened Reels (via_ui_click={clicked_reels}, url={(page.url or '')[:60]}).")
            guard_reason = fb_stealth_guard.guard_page(
                page, api_base=api_base, job="fb_organic_activity", log_fn=log_live
            )
            if guard_reason:
                stealth_triggered = True
                checkpoint_hit = True
            for idx in range(reels_count if not checkpoint_hit else 0):
                if detect_checkpoint(page):
                    checkpoint_hit = True
                    break
                mute_videos(page)
                watch_s = random.uniform(reel_min_s, reel_max_s)
                log_live(f"  Watching Reel {idx + 1}/{reels_count} for {watch_s:.1f}s (muted, read-only) ...")
                human_idle(page, watch_s * 0.9, watch_s)
                guard_reason = fb_stealth_guard.guard_page(
                    page, api_base=api_base, job="fb_organic_activity", log_fn=log_live
                )
                if guard_reason:
                    stealth_triggered = True
                    checkpoint_hit = True
                    break
                if idx + 1 < reels_count:
                    next_btn = page.locator('div[aria-label*="Next card" i], div[aria-label*="Next video" i]').first
                    if next_btn.count() > 0 and human_click_locator(page, next_btn, timeout_ms=2000):
                        page.wait_for_timeout(random.randint(900, 1600))
                    else:
                        page.keyboard.press("ArrowDown")
                        page.wait_for_timeout(random.randint(1000, 1800))

        if not checkpoint_hit:
            # 3. Click back to Home Feed so Chrome rests naturally on News Feed
            human_return_home(page, scroll_once=True)
            log_live("Returned to Facebook Home Feed cleanly (0 LLM tokens used).")

    if checkpoint_hit:
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        state["account_pause_until"] = pause_dt
        save_state(state)
        log_live(f"CHECKPOINT HIT during organic browse — paused 24h until {pause_dt}")
        return {
            "status": "checkpoint_paused",
            "checkpoint_hit": True,
            "stealth_guard": stealth_triggered,
        }

    return {"status": "completed", "feed_scrolls": feed_scrolls, "reels_watched": reels_count}


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-AI Organic Facebook Activity (Feed + Reels)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9222")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--jitter", action="store_true", help="Random 30-420s startup delay for natural cron rhythm")
    parser.add_argument("--fast-test", action="store_true", help="Short smoke-test session (~25s total)")
    args = parser.parse_args()

    if args.jitter and not args.fast_test:
        delay_s = random.randint(30, 420)
        log_live(f"Jitter delay: waiting {delay_s}s before organic session ...")
        time.sleep(delay_s)

    with fb_browser_lock("fb_organic_activity", wait_seconds=5) as acquired:
        if not acquired:
            owner = current_lock_owner() or {}
            log_live(f"Skipped: Chrome CDP is busy with '{owner.get('job', 'another job')}' (PID {owner.get('pid')}).")
            return
        run_organic_session(args.cdp, fast_test=args.fast_test, api_base=args.api)


if __name__ == "__main__":
    main()
