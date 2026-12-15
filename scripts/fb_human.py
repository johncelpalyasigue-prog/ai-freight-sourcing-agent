"""
Human Facebook Behavior, Curved Bézier Mouse Navigation, Inertial Scrolling,
Freight Page Relevance Verifier, Welcome/Away Bot Detector, and Warm-Up Daily Cap Ramp
(0 LLM tokens, strictly bounded mission budgets).
Shared across fb_group_harvester.py, fb_auto_chatter.py, fb_messenger_watcher.py, and fb_organic_activity.py.
"""
from __future__ import annotations

import math
import random
import time
from datetime import datetime
from typing import Any

FREIGHT_CORE_WORDS = (
    "freight", "cargo", "logistics", "logistical", "supply chain", "consolidator",
    "forwarder", "forwarding", "shipping", "airfreight", "air freight", "air cargo",
    "sea cargo", "sea freight", "cbm", "lcl", "fcl", "ddp", "door to door", "door-to-door",
    "warehouse", "import", "customs", "container", "shipment", "php/cbm", "php/kg",
    "货代", "海运", "空运", "物流", "双清", "国际", "供应链", "专线", "门到门", "清关", "披索", "立方",
)

CHINA_PH_LANE_WORDS = (
    "china", "philippines", "manila", "cebu", "davao", "cagayan", "visayas", "luzon", "mindanao",
    "guangzhou", "shenzhen", "yiwu", "foshan", "shanghai", "hong kong", "ph", "pinas",
    "中国", "菲律宾", "马尼拉", "宿务", "达沃", "卡加延", "广州", "深圳", "义乌",
)

NON_FREIGHT_RED_FLAGS = (
    "vendas de relógios", "relogios", "watch store", "jewelry", "salon", "restaurant",
    "real estate", "crypto", "forex", "casino", "betting", "hiring now", "job opening",
    "china to pakistan", "china to nigeria", "china to freetown", "china to usa fba",
    "china to europe", "payment assistance", "air china customer service", "+447",
    "desiccant", "silica gel", "moisture absorber", "container dry", "calcium chloride",
    "packaging bag", "carton manufacturer", "led manufacturer", "lighting factory",
    "machinery co", "equipment co", "hardware factory", "plastic factory",
)

AWAY_BOT_SIGNALS = (
    "currently away",
    "we are away",
    "we're away",
    "away right now",
    "automated response",
    "auto-reply",
    "thanks for messaging us. we try to be as responsive as possible",
    "thanks for contacting us! we've received your message",
    "thank you for messaging us. we will get back to you",
    "we received your message and appreciate you reaching out",
    "outside of business hours",
    "office hours are",
)

# Per-page virtual cursor tracker so Bézier moves start from the last real cursor position
_CURSOR_POS: dict[int, tuple[float, float]] = {}


def get_warmup_daily_cap(state: dict[str, Any]) -> int:
    """Progressive account warm-up cap: Days 1-3 -> 5/day, Days 4-7 -> 8/day, Day 8+ -> 12/day."""
    first_str = state.get("first_live_date")
    today_str = datetime.now().strftime("%Y-%m-%d")
    if not first_str:
        state["first_live_date"] = today_str
        return 5
    try:
        first_dt = datetime.strptime(first_str, "%Y-%m-%d")
        today_dt = datetime.strptime(today_str, "%Y-%m-%d")
        days = max(0, (today_dt - first_dt).days)
    except Exception:
        return 5
    if days < 3:
        return 5
    if days < 7:
        return 8
    return 12


def _get_cursor(page) -> tuple[float, float]:
    pos = _CURSOR_POS.get(id(page))
    if pos is None:
        pos = (random.uniform(320, 680), random.uniform(220, 480))
        _CURSOR_POS[id(page)] = pos
    return pos


def human_move_to(page, tx: float, ty: float, steps: int | None = None) -> None:
    """Moves mouse along a natural cubic Bézier curve with ease-in-out velocity & tiny jitter."""
    try:
        sx, sy = _get_cursor(page)
        dist = math.hypot(tx - sx, ty - sy)
        if dist < 3:
            page.mouse.move(tx, ty)
            _CURSOR_POS[id(page)] = (tx, ty)
            return

        if steps is None:
            steps = max(12, min(36, int(dist / random.uniform(22, 38)) + random.randint(4, 9)))

        # Randomized cubic Bézier control points for slight organic arc
        spread = min(140.0, max(24.0, dist * random.uniform(0.14, 0.30)))
        angle = math.atan2(ty - sy, tx - sx)
        perp = angle + (math.pi / 2 if random.random() < 0.5 else -math.pi / 2)
        c1x = sx + (tx - sx) * random.uniform(0.22, 0.42) + math.cos(perp) * random.uniform(0.3, 1.0) * spread
        c1y = sy + (ty - sy) * random.uniform(0.22, 0.42) + math.sin(perp) * random.uniform(0.3, 1.0) * spread
        c2x = sx + (tx - sx) * random.uniform(0.58, 0.82) + math.cos(perp) * random.uniform(-0.4, 0.7) * spread
        c2y = sy + (ty - sy) * random.uniform(0.58, 0.82) + math.sin(perp) * random.uniform(-0.4, 0.7) * spread

        for i in range(1, steps + 1):
            t_lin = i / steps
            # Smoothstep ease-in-out
            t = t_lin * t_lin * (3.0 - 2.0 * t_lin)
            u = 1.0 - t
            x = (u**3) * sx + 3 * (u**2) * t * c1x + 3 * u * (t**2) * c2x + (t**3) * tx
            y = (u**3) * sy + 3 * (u**2) * t * c1y + 3 * u * (t**2) * c2y + (t**3) * ty
            if i < steps:
                x += random.uniform(-1.2, 1.2)
                y += random.uniform(-1.2, 1.2)
            page.mouse.move(x, y)
            # Faster in middle, slightly slower at start/arrival
            delay_ms = random.randint(7, 16) if 0.2 < t_lin < 0.85 else random.randint(14, 28)
            page.wait_for_timeout(delay_ms)

        _CURSOR_POS[id(page)] = (tx, ty)
    except Exception:
        pass


def human_click_point(page, tx: float, ty: float) -> bool:
    """Moves cursor along a Bézier curve to (tx, ty), hovers briefly, then presses & releases."""
    try:
        human_move_to(page, tx, ty)
        page.wait_for_timeout(random.randint(110, 260))
        page.mouse.down()
        page.wait_for_timeout(random.randint(55, 125))
        page.mouse.up()
        return True
    except Exception:
        return False


def human_click_locator(page, locator, timeout_ms: int = 4500) -> bool:
    """Scrolls a visible locator into view, arcs the mouse to an off-center point inside it, and clicks."""
    try:
        locator.wait_for(state="visible", timeout=timeout_ms)
        try:
            locator.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
        box = locator.bounding_box(timeout=2000)
        if not box or box["width"] < 6 or box["height"] < 6:
            return False
        tx = box["x"] + box["width"] * random.uniform(0.28, 0.72)
        ty = box["y"] + box["height"] * random.uniform(0.28, 0.72)
        return human_click_point(page, tx, ty)
    except Exception:
        return False


def human_idle(page, min_s: float = 2.0, max_s: float = 5.5) -> None:
    """Natural reading/watching pause with subtle small cursor drift instead of a dead-frozen pointer."""
    total_ms = int(random.uniform(min_s, max_s) * 1000)
    elapsed = 0
    while elapsed < total_ms:
        chunk = min(total_ms - elapsed, random.randint(900, 2200))
        page.wait_for_timeout(chunk)
        elapsed += chunk
        if elapsed < total_ms and random.random() < 0.55:
            sx, sy = _get_cursor(page)
            nx = max(120.0, min(1150.0, sx + random.uniform(-45, 45)))
            ny = max(110.0, min(680.0, sy + random.uniform(-35, 35)))
            human_move_to(page, nx, ny, steps=random.randint(6, 12))


def human_scroll(page, steps: int = 2, allow_scrollback: bool = True) -> None:
    """Ease-out inertial mouse-wheel scroll with variable reading pauses & occasional upward re-read."""
    for _ in range(steps):
        try:
            total_delta = random.randint(340, 740)
            ticks = random.randint(6, 10)
            weights = [(ticks - i) ** 1.6 for i in range(ticks)]
            w_sum = sum(weights)
            for w in weights:
                step_px = max(12, int(total_delta * (w / w_sum)))
                page.mouse.wheel(0, step_px)
                page.wait_for_timeout(random.randint(24, 58))
            human_idle(page, 1.0, 2.6)
            if allow_scrollback and random.random() < 0.16:
                back = random.randint(90, 210)
                for _ in range(3):
                    page.mouse.wheel(0, -int(back / 3))
                    page.wait_for_timeout(random.randint(30, 65))
                page.wait_for_timeout(random.randint(500, 1200))
        except Exception:
            break


def human_open_messenger_inbox(page) -> bool:
    """
    Navigates to Facebook Messenger naturally via real curved mouse movement & clicks
    (top-right Messenger icon -> 'See all in Messenger') instead of teleporting directly
    to /messages/t/. Falls back to page.goto() ONLY if the navbar icon isn't rendered.
    """
    cur = (page.url or "").lower()
    if "facebook.com/messages/t" in cur:
        return True

    try:
        if "facebook.com" not in cur:
            page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=35000)
            human_idle(page, 1.6, 3.0)

        # 1. Move mouse to top-right Messenger navbar button and click it
        msg_selectors = (
            'div[role="banner"] div[role="button"][aria-label*="Messenger" i]',
            'div[role="banner"] a[aria-label*="Messenger" i]',
            'div[aria-label="Messenger"][role="button"]',
            'a[aria-label="Messenger"]',
        )
        clicked_icon = False
        for sel in msg_selectors:
            loc = page.locator(sel).first
            if loc.count() > 0 and human_click_locator(page, loc, timeout_ms=2500):
                clicked_icon = True
                break

        if clicked_icon:
            page.wait_for_timeout(random.randint(1400, 2400))
            if "/messages/t" in (page.url or "").lower():
                return True
            # 2. ONLY click the exact "See all in Messenger" link (NEVER an individual chat row
            # inside the dropdown, which opens a mini floating chat box over Home Feed!).
            see_all_selectors = (
                'a:has-text("See all in Messenger")',
                'a[href="https://www.facebook.com/messages/t/"]',
                'a[href="/messages/t/"]',
            )
            for sel in see_all_selectors:
                loc = page.locator(sel).last
                if loc.count() > 0 and human_click_locator(page, loc, timeout_ms=3000):
                    try:
                        page.wait_for_url("**/messages/**", timeout=8000)
                    except Exception:
                        page.wait_for_timeout(2000)
                    if "/messages/" in (page.url or "").lower():
                        return True
    except Exception:
        pass

    # Guaranteed full-page /messages/t/ fallback — NEVER stay on Home Feed!
    page.goto("https://www.facebook.com/messages/t/", wait_until="domcontentloaded", timeout=45000)
    return False


def human_open_thread(page, thread_id: str, href: str) -> bool:
    """
    Opens a Messenger thread by moving the mouse over its left-sidebar row and clicking it
    ONLY when already on the full /messages/ page. Guarantees the browser URL ends on
    /messages/t/<...> so Home Feed DOM can NEVER be scraped as a chat thread.
    """
    try:
        cur = (page.url or "").lower()
        if f"/messages/t/{thread_id}" in cur:
            return True
        if "/messages/" in cur:
            row = page.locator(f'a[href*="/messages/t/{thread_id}"]').first
            if row.count() > 0 and human_click_locator(page, row, timeout_ms=3000):
                try:
                    page.wait_for_url(f"**/messages/t/**", timeout=6000)
                except Exception:
                    page.wait_for_timeout(1500)
                if "/messages/t/" in (page.url or "").lower():
                    return True
    except Exception:
        pass
    page.goto(href, wait_until="domcontentloaded", timeout=45000)
    return False


def human_return_home(page, scroll_once: bool = True) -> bool:
    """Clicks Facebook's top-left Home / Logo icon via Bézier mouse movement so Chrome never idles inside Messenger."""
    try:
        cur = (page.url or "").lower()
        if "facebook.com" in cur:
            home_selectors = (
                'div[role="banner"] a[aria-label="Home"]',
                'div[role="banner"] a[aria-label="Facebook"]',
                'a[aria-label="Home"][href="/"]',
                'a[aria-label="Facebook"][href="/"]',
            )
            for sel in home_selectors:
                loc = page.locator(sel).first
                if loc.count() > 0 and human_click_locator(page, loc, timeout_ms=2500):
                    human_idle(page, 1.5, 2.8)
                    if scroll_once:
                        human_scroll(page, steps=1, allow_scrollback=False)
                    return True
    except Exception:
        pass
    try:
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=35000)
        human_idle(page, 1.4, 2.6)
        if scroll_once:
            human_scroll(page, steps=1, allow_scrollback=False)
    except Exception:
        pass
    return False


def human_open_reels(page) -> bool:
    """Navigates from Facebook Home to Reels by moving the mouse to the Reels/Video icon and clicking it."""
    try:
        reels_selectors = (
            'div[role="banner"] a[aria-label*="Reels" i]',
            'div[role="banner"] a[aria-label*="Video" i]',
            'a[href*="/reel/"][role="link"]',
            'a[href*="/reels"]',
            'span:has-text("Reels")',
        )
        for sel in reels_selectors:
            loc = page.locator(sel).first
            if loc.count() > 0 and human_click_locator(page, loc, timeout_ms=2500):
                human_idle(page, 1.8, 3.2)
                if "/reel" in (page.url or "").lower() or "/watch" in (page.url or "").lower():
                    return True
    except Exception:
        pass
    page.goto("https://www.facebook.com/reel/", wait_until="domcontentloaded", timeout=35000)
    human_idle(page, 1.8, 3.0)
    return False


def human_warmup_browse(page) -> None:
    """Bounded 10-18s organic warm-up before starting outreach (never wanders off-mission)."""
    try:
        cur = (page.url or "").lower()
        if "facebook.com" not in cur:
            page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=30000)
            human_idle(page, 2.0, 3.4)
        human_move_to(page, random.uniform(280, 760), random.uniform(220, 520))
        human_scroll(page, steps=random.randint(1, 2))
        human_idle(page, 1.2, 2.4)
    except Exception:
        pass


def human_read_page(page, min_s: float = 4.0, max_s: float = 8.5) -> None:
    """Mimics reading a forwarder's Page Intro and top posts before opening Messenger."""
    try:
        human_move_to(page, random.uniform(340, 760), random.uniform(240, 480))
        human_scroll(page, steps=random.randint(1, 2), allow_scrollback=False)
        # Gently scroll back up toward the Page header & Message button
        for _ in range(4):
            page.mouse.wheel(0, -random.randint(90, 150))
            page.wait_for_timeout(random.randint(30, 70))
        human_idle(page, min(min_s * 0.4, 2.0), min(max_s * 0.45, 3.2))
    except Exception:
        pass


def human_type(page, text: str) -> None:
    """
    Types a message with natural human keystroke cadence instead of 0ms bulk clipboard paste.
    Handles ASCII character-by-character with micro-pauses, Shift+Enter for newlines,
    and chunked pauses for non-ASCII / Chinese / emoji characters.
    """
    clean = (text or "").strip()
    if not clean:
        return

    for idx, ch in enumerate(clean):
        if ch == "\n":
            page.keyboard.down("Shift")
            page.keyboard.press("Enter")
            page.keyboard.up("Shift")
            page.wait_for_timeout(random.randint(180, 360))
            continue

        if ord(ch) < 128:
            page.keyboard.type(ch, delay=0)
            if ch in ".?!":
                page.wait_for_timeout(random.randint(190, 380))
            elif ch in ",;:":
                page.wait_for_timeout(random.randint(110, 230))
            elif ch == " ":
                page.wait_for_timeout(random.randint(35, 95))
            else:
                page.wait_for_timeout(random.randint(24, 72))
        else:
            page.keyboard.insert_text(ch)
            page.wait_for_timeout(random.randint(45, 110))

        if idx > 15 and idx % 45 == 0 and random.random() < 0.35:
            page.wait_for_timeout(random.randint(280, 620))


def human_between_dm_break(page, min_s: int = 45, max_s: int = 115) -> int:
    """Randomized anti-spam break with light scrolling & gentle cursor motion."""
    wait_s = random.randint(min_s, max_s)
    end_ts = time.time() + wait_s
    while time.time() < end_ts:
        remaining = end_ts - time.time()
        chunk = min(remaining, random.uniform(12.0, 24.0))
        if chunk <= 0:
            break
        time.sleep(chunk)
        if end_ts - time.time() > 8:
            try:
                human_scroll(page, steps=1, allow_scrollback=False)
            except Exception:
                pass
    return wait_s


def detect_service_modes(text: str) -> str:
    """Tags a lead's advertised capabilities ('air,lcl,fcl', 'air', 'sea', etc.)."""
    low = (text or "").lower()
    modes: list[str] = []
    if any(k in low for k in ("airfreight", "air freight", "air cargo", "air & sea", "air/sea", "空运", "/kg", "per kg")):
        modes.append("air")
    if any(k in low for k in ("lcl", "cbm", "sea cargo", "sea freight", "海运", "散货")):
        modes.append("lcl")
    if any(k in low for k in ("fcl", "20ft", "40ft", "40hq", "整柜")):
        modes.append("fcl")
    return ",".join(modes) if modes else ""


def verify_freight_page(page, company_name: str) -> tuple[bool, str, str]:
    """
    Inspects an open Facebook Page's Intro/About/Posts BEFORE messaging to prevent
    messaging irrelevant lookalike pages (e.g., watch stores, non-freight businesses, scams).
    Returns (is_valid, reason, detected_service_modes).
    """
    try:
        main = page.locator('div[role="main"]').first
        text = (main.inner_text(timeout=5000) if main.count() > 0 else page.inner_text("body"))[:5000]
    except Exception:
        return True, "unreadable_allow_cautious", ""

    low = f"{company_name} {text}".lower()
    for bad in NON_FREIGHT_RED_FLAGS:
        if bad in low:
            return False, f"rejected_red_flag:{bad}", ""

    freight_hits = sum(1 for kw in FREIGHT_CORE_WORDS if kw in low)
    lane_hits = sum(1 for kw in CHINA_PH_LANE_WORDS if kw in low)
    modes = detect_service_modes(low)

    if freight_hits == 0:
        return False, "rejected_not_freight_business", ""
    if freight_hits == 1 and lane_hits == 0:
        return False, "rejected_weak_freight_no_china_ph_lane", ""
    return True, f"verified_freight(f={freight_hits},lane={lane_hits})", modes


def detect_automated_bot_reply(last_text: str) -> str | None:
    """Detects Facebook Page automated Away/Welcome bot replies so we never loop with a bot."""
    low = (last_text or "").strip().lower()
    if not low:
        return None
    for sig in AWAY_BOT_SIGNALS:
        if sig in low:
            return "away_auto_reply"
    return None
