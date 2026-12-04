"""
Real Human Alibaba Behavior Layer (0 LLM tokens, bounded mission budgets).
Reuses curved Bézier mouse trajectories, inertial scrolling, and variable-cadence
typing from fb_human.py so Alibaba harvesting, profile reading, chatting, and inbox
watching look and feel indistinguishable from a real B2B buyer:

1. human_alibaba_search(page, query)      -> Opens alibaba.com, clicks search bar via
                                             Bézier curve, human-types query + Enter,
                                             scrolls results & hovers cards (no URL teleport!).
2. human_read_supplier_profile(page)      -> Smoothly reads Company Profile / Verified badge /
                                             reviews for 6-12s before clicking 'Chat now'.
3. human_read_inbound_dwell(page, text)   -> Proportional reading pause (2.5-6.5s) based on
                                             message length + subtle cursor drift before replying.
4. human_alibaba_between_dm_break(page)   -> Natural light scrolling & mouse drift during
                                             35-75s spacing between supplier DMs (never frozen!).
5. human_click_in_frame(page, locator)    -> Curved Bézier mouse move into frame/page element
                                             bounding box before clicking.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx

from fb_human import human_click_locator, human_idle, human_move_to, human_scroll, human_type


def human_click_in_frame(page, locator, timeout_ms: int = 4000) -> bool:
    """Moves mouse along a curved Bézier path to a locator (works across main page & iframes) and clicks."""
    try:
        locator.scroll_into_view_if_needed(timeout=timeout_ms)
        box = locator.bounding_box(timeout=timeout_ms)
        if box and box.get("width", 0) > 2 and box.get("height", 0) > 2:
            tx = box["x"] + box["width"] * random.uniform(0.28, 0.72)
            ty = box["y"] + box["height"] * random.uniform(0.28, 0.72)
            human_move_to(page, tx, ty)
            page.wait_for_timeout(random.randint(90, 240))
            page.mouse.click(tx, ty, delay=random.randint(40, 110))
            return True
        locator.click(timeout=timeout_ms)
        return True
    except Exception:
        try:
            locator.click(force=True, timeout=timeout_ms)
            return True
        except Exception:
            return False


def human_alibaba_search(page, query: str) -> bool:
    """
    Performs a genuine human search from Alibaba's search bar instead of teleporting directly
    to /trade/search?SearchText=... Falls back gracefully to direct URL only if search input is missing.
    """
    cur = (page.url or "").lower()
    if "alibaba.com" not in cur or "message.alibaba.com" in cur:
        page.goto("https://www.alibaba.com/", wait_until="domcontentloaded", timeout=45000)
        human_idle(page, 2.0, 3.8)

    search_sel = (
        'input[name="SearchText"], input.search-bar-input, input[placeholder*="What are you looking for" i], '
        'input[placeholder*="Search" i], textarea[placeholder*="looking for" i]'
    )
    try:
        sb = page.locator(search_sel).first
        if sb.count() > 0 and sb.is_visible():
            human_click_in_frame(page, sb, timeout_ms=4000)
            page.wait_for_timeout(random.randint(200, 480))
            # Clear existing text like a real user (Ctrl+A -> Backspace)
            page.keyboard.press("Control+A")
            page.wait_for_timeout(random.randint(80, 180))
            page.keyboard.press("Backspace")
            page.wait_for_timeout(random.randint(150, 320))
            human_type(page, query)
            page.wait_for_timeout(random.randint(350, 750))
            page.keyboard.press("Enter")
            try:
                page.wait_for_load_state("domcontentloaded", timeout=25000)
            except Exception:
                pass
            human_idle(page, 2.5, 4.5)
            return True
    except Exception:
        pass
    return False


def human_browse_search_results(page, steps: int = 3) -> None:
    """Smoothly scrolls Alibaba search results, hovers 1-2 supplier cards, and does a small scroll-back."""
    human_scroll(page, steps=steps, allow_scrollback=True)
    try:
        cards = page.locator('a[href*=".en.alibaba.com"], a[href*="company_profile.html"]')
        cnt = min(cards.count(), 6)
        if cnt > 0:
            picks = random.sample(range(cnt), k=min(2, cnt))
            for idx in picks:
                try:
                    box = cards.nth(idx).bounding_box(timeout=1500)
                    if box and box.get("y", 0) > 60 and box.get("y", 0) < 760:
                        human_move_to(
                            page,
                            box["x"] + box["width"] * random.uniform(0.3, 0.7),
                            box["y"] + box["height"] * random.uniform(0.3, 0.7),
                        )
                        page.wait_for_timeout(random.randint(550, 1400))
                except Exception:
                    continue
    except Exception:
        pass


def human_read_supplier_profile(page, min_s: float = 6.0, max_s: float = 11.5) -> None:
    """Reads a supplier's Alibaba Company Profile naturally (6-11.5s) before clicking Chat now."""
    start = time.time()
    target = random.uniform(min_s, max_s)
    human_idle(page, 1.5, 2.8)
    human_scroll(page, steps=random.randint(2, 3), allow_scrollback=True)
    # Scroll back up toward the header / Chat now button so it's naturally in view
    try:
        page.mouse.wheel(0, -random.randint(260, 520))
        page.wait_for_timeout(random.randint(450, 950))
    except Exception:
        pass
    rem = target - (time.time() - start)
    if rem > 0.5:
        human_idle(page, min(rem, 1.0), min(rem + 0.4, 3.5))


def human_read_inbound_dwell(page, inbound_text: str) -> None:
    """Proportional human reading pause (2.2-6.0s) based on supplier message length before replying."""
    words = len((inbound_text or "").split())
    # ~3.5 words/sec realistic quick B2B skim, bounded [2.2s, 6.0s]
    base_s = max(2.2, min(6.0, 1.6 + words * 0.08))
    jitter_s = random.uniform(0.85, 1.18)
    dwell = base_s * jitter_s
    human_idle(page, dwell * 0.9, dwell * 1.05)


def human_alibaba_between_dm_break(page, min_s: float = 35.0, max_s: float = 72.0) -> None:
    """Replaces dead frozen sleeps between Alibaba DMs with light human scrolling & subtle mouse drift."""
    total = random.uniform(min_s, max_s)
    deadline = time.time() + total
    actions = 0
    while time.time() < deadline:
        rem = deadline - time.time()
        if rem <= 2.5:
            time.sleep(max(0.2, rem))
            break
        if actions < 2 and random.random() < 0.55:
            try:
                dy = random.randint(140, 340) * (1 if actions == 0 else -1)
                page.mouse.wheel(0, dy)
                human_move_to(page, random.uniform(280, 960), random.uniform(190, 560))
            except Exception:
                pass
            actions += 1
        chunk = min(rem, random.uniform(7.0, 16.0))
        time.sleep(chunk)


def recover_wedged_cdp_tabs(
    cdp_url: str,
    fresh_url: str = "https://message.alibaba.com/",
    log_fn: Callable[[str], None] | None = None,
) -> bool:
    """
    Unfreezes a wedged Chrome CDP tab renderer (e.g., hung Alibaba Messenger page
    causing Playwright connect_over_cdp 30s timeout) by opening a fresh tab via
    browser-level CDP Target.createTarget (preserving all cookies/login) and closing
    the unresponsive page target(s).
    """
    try:
        import websockets
    except Exception:
        return False

    base = cdp_url.rstrip("/")
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as c:
            ver = c.get(f"{base}/json/version").json()
            tabs = c.get(f"{base}/json/list").json()
        bws_url = ver.get("webSocketDebuggerUrl")
        if not bws_url:
            return False
        old_page_ids = [t["id"] for t in tabs if t.get("type") == "page" and t.get("id")]

        async def _swap() -> bool:
            async with websockets.connect(bws_url, open_timeout=5) as ws:
                await ws.send(json.dumps({"id": 1, "method": "Target.createTarget", "params": {"url": fresh_url}}))
                res = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                new_id = (res.get("result") or {}).get("targetId")
                if not new_id:
                    return False
                cmd_id = 2
                for oid in old_page_ids:
                    if oid == new_id:
                        continue
                    await ws.send(json.dumps({"id": cmd_id, "method": "Target.closeTarget", "params": {"targetId": oid}}))
                    try:
                        await asyncio.wait_for(ws.recv(), timeout=4)
                    except Exception:
                        pass
                    cmd_id += 1
                return True

        ok = asyncio.run(_swap())
        if ok:
            if log_fn:
                log_fn(f"Auto-recovered frozen browser tab on {base} (opened fresh {fresh_url}).")
            time.sleep(2.5)
        return ok
    except Exception as exc:
        if log_fn:
            log_fn(f"Browser tab auto-recovery failed: {exc}")
        return False


def connect_over_cdp_with_recovery(
    playwright_obj: Any,
    cdp_url: str,
    *,
    fresh_url: str = "https://message.alibaba.com/",
    timeout_ms: int = 25000,
    log_fn: Callable[[str], None] | None = None,
):
    """Connects Playwright to Chrome CDP, auto-recovering once if a renderer tab is frozen."""
    try:
        return playwright_obj.chromium.connect_over_cdp(cdp_url, timeout=timeout_ms)
    except Exception as first_err:
        if "timeout" not in str(first_err).lower():
            raise
        if log_fn:
            log_fn(f"Chrome tab on {cdp_url} froze ({timeout_ms}ms timeout) — auto-unfreezing tab...")
        if recover_wedged_cdp_tabs(cdp_url, fresh_url=fresh_url, log_fn=log_fn):
            return playwright_obj.chromium.connect_over_cdp(cdp_url, timeout=timeout_ms)
        raise


def get_alibaba_warmup_daily_cap(state: dict[str, Any]) -> int:
    """
    Gradual anti-bot daily warm-up cap for Alibaba cold outreach:
      - Day 1 (0–1 active days): 6 / day
      - Day 2–3 (2–3 active days): 8 / day
      - Day 4+ (>= 4 active days): 12 / day
    Automatically drops back to 6 / day if a verification/CAPTCHA gate occurred within the last 72h.
    """
    last_gate = state.get("last_gate_hit_at")
    if last_gate:
        try:
            gate_dt = datetime.fromisoformat(last_gate)
            if gate_dt.tzinfo is None:
                gate_dt = gate_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - gate_dt < timedelta(days=3):
                return 6
        except Exception:
            pass

    daily_sent = state.get("daily_sent") or {}
    active_days = sum(1 for v in daily_sent.values() if int(v or 0) > 0)
    if active_days <= 1:
        return 6
    if active_days <= 3:
        return 8
    return 12
