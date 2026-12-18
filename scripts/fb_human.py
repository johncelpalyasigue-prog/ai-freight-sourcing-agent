"""
Human Facebook Behavior, Curved Bézier Mouse Navigation, Inertial Scrolling,
Freight Page Relevance Verifier, Welcome/Away Bot Detector, and Warm-Up Daily Cap Ramp
(0 LLM tokens, strictly bounded mission budgets).
Shared across fb_group_harvester.py, fb_auto_chatter.py, fb_messenger_watcher.py, and fb_organic_activity.py.
"""
from __future__ import annotations

import math
import os
import random
import re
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
    "duty free", "duty-free", "airport departure", "international departure",
    "ferragamo", "菲拉格慕", "免税", "出发大厅", "travel guide", "travel for dummies",
    "filipinos in china", "expat", "sewing machine", "visa agency", "hotel booking",
    "boutique", "cosmetics store", "perfume store",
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
    """Progressive account warm-up cap (bypassed when disable_warmup/daily_cap_override is set; safe default 20/day for FB)."""
    if state.get("disable_warmup") or state.get("daily_cap_override") or os.environ.get("FREIGHT_DISABLE_WARMUP") == "1":
        env_cap = os.environ.get("FREIGHT_FB_DAILY_CAP")
        default_cap = int(env_cap) if (env_cap and env_cap.isdigit()) else 20
        return int(state.get("daily_cap_override") or default_cap)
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


def human_click_selector(page, selector: str, timeout_ms: int = 4500) -> bool:
    """Trusted CDP click on the first visible match: Bézier hover, settle, mouse press/release (never JS .click())."""
    try:
        loc = page.locator(selector).first
        return human_click_locator(page, loc, timeout_ms=timeout_ms)
    except Exception:
        return False


def human_key(page, key: str, hold_ms: int | None = None) -> bool:
    """Trusted keyboard press with a human down/up hold (60-140 ms default)."""
    try:
        page.keyboard.down(key)
        page.wait_for_timeout(hold_ms if hold_ms is not None else random.randint(60, 140))
        page.keyboard.up(key)
        return True
    except Exception:
        return False


def human_escape(page) -> bool:
    return human_key(page, "Escape")


def human_wheel_scroll(page, clicks: int = 3, direction: int = 1) -> None:
    """Short decaying mouse-wheel burst with micro-pauses (bounded, no full-page jump)."""
    try:
        base = random.randint(120, 240)
        sign = 1 if direction >= 0 else -1
        for i in range(max(1, int(clicks))):
            delta = max(18, int(base * (0.72 ** i))) * sign
            page.mouse.wheel(0, delta)
            page.wait_for_timeout(random.randint(45, 110))
    except Exception:
        pass


def human_dwell(page, min_s: float = 2.0, max_s: float = 5.0) -> None:
    """Reading dwell scaled to content, with subtle cursor drift via human_idle."""
    human_idle(page, min_s, max_s)


def human_goto(
    page,
    url: str,
    reason: str = "",
    wait_until: str = "domcontentloaded",
    timeout: int = 40000,
) -> bool:
    """Pre-navigation human pause + settle for direct URL entries (use in-app clicks first when feasible)."""
    try:
        page.wait_for_timeout(random.randint(550, 1500))
        if random.random() < 0.35:
            human_wheel_scroll(page, clicks=random.randint(1, 2), direction=1)
        page.goto(url, wait_until=wait_until, timeout=timeout)
        page.wait_for_timeout(random.randint(1200, 2800))
        return True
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


_AIR_MARKER_RE = re.compile(
    r"(?:\bair\b|\bairfreight\b|(?:php\s*)?/\s*kg\b|\bper\s*kg\b|空运|空派|航空)",
    re.IGNORECASE,
)
_LCL_MARKER_RE = re.compile(
    r"(?:\blcl\b|\bless\s+than\s+container\b|\bconsolidat(?:ion|ed|e)\b|\bcbm\b|拼箱|散货)",
    re.IGNORECASE,
)
_FCL_MARKER_RE = re.compile(
    r"(?:\bfcl\b|\b(?:20|40)\s*(?:ft|feet|gp|hq|hc)\b|\b(?:20|40)\s*['′]|整柜|货柜|20尺|40尺)",
    re.IGNORECASE,
)
_NEG_AIR_RE = re.compile(
    r"(?:\b(?:no|not|without|never|don'?t|do not|doesn'?t|does not|excluding|except)\s+"
    r"(?:air|airfreight|air\s+freight|air\s+cargo|air\s+express)\b"
    r"|(?:不|无|没有|不做|不接|不含)\s*(?:空运|空派|航空))",
    re.IGNORECASE,
)
_NEG_LCL_RE = re.compile(
    r"(?:\b(?:no|not|without|never|don'?t|do not|doesn'?t|does not|excluding|except)\s+"
    r"(?:lcl|less\s+than\s+container|consolidation|cbm)\b"
    r"|(?:不|无|没有|不做|不接|不含)\s*(?:拼箱|散货))",
    re.IGNORECASE,
)
_NEG_FCL_RE = re.compile(
    r"(?:\b(?:no|not|without|never|don'?t|do not|doesn'?t|does not|excluding|except)\s+"
    r"(?:fcl|20\s*(?:ft|gp|'|尺)|40\s*(?:ft|gp|hq|hc|'|尺)|containers?)\b"
    r"|(?:不|无|没有|不做|不接|不含)\s*(?:整柜|20尺|40尺|货柜))",
    re.IGNORECASE,
)


def _fb_include_fcl_enabled() -> bool:
    return os.environ.get("FREIGHT_FB_INCLUDE_FCL", "1").strip().lower() not in ("0", "false", "no", "off")


def detect_service_modes(text: str, include_fcl: bool = True) -> str:
    """Explicit-marker Air/LCL/FCL detector. Returns '' when no explicit marker matches (never guesses)."""
    raw = text or ""
    modes: list[str] = []
    if _AIR_MARKER_RE.search(_NEG_AIR_RE.sub(" ", raw)):
        modes.append("air")
    if _LCL_MARKER_RE.search(_NEG_LCL_RE.sub(" ", raw)):
        modes.append("lcl")
    if include_fcl and _FCL_MARKER_RE.search(_NEG_FCL_RE.sub(" ", raw)):
        modes.append("fcl")
    return ",".join(modes)


def detect_fb_service_modes(text: str) -> str:
    """Facebook channel detector: Air + LCL + FCL with negation guards (FREIGHT_FB_INCLUDE_FCL, default on)."""
    return detect_service_modes(text, include_fcl=_fb_include_fcl_enabled())


def detect_air_lcl_modes(text: str) -> str:
    """Air Freight + LCL Sea Freight ONLY mode detector (strictly strips FCL) — Alibaba/legacy callers."""
    return detect_service_modes(text, include_fcl=False)


def probe_fb_reachability(page) -> dict[str, bool]:
    """Read-only DOM probe: does the open FB Page expose a Message button/link or existing Messenger thread?"""
    try:
        data = page.evaluate(
            """() => {
              const main = document.querySelector('div[role="main"]') || document.body;
              const out = { has_message_button: false, reachable_via_messenger: false, existing_thread: false };
              const url = (location.href || '').toLowerCase();
              out.existing_thread = url.indexOf('/messages/t/') !== -1;
              if (!main) return out;
              const els = Array.from(main.querySelectorAll('div[role="button"], a[role="button"], a[href]')).slice(0, 160);
              for (const el of els) {
                const label = ((el.getAttribute('aria-label') || el.innerText || '').trim()).split('\\n')[0].toLowerCase();
                const href = (el.getAttribute('href') || '').toLowerCase();
                if (href.indexOf('/messages/t/') !== -1 || href.indexOf('m.me/') !== -1) out.has_message_button = true;
                if (!label || label.length > 42) continue;
                if (label === 'message' || label === 'send message' || label === 'messenger' || label.indexOf('message ') === 0) {
                  out.has_message_button = true;
                }
              }
              out.reachable_via_messenger = out.has_message_button || out.existing_thread;
              return out;
            }"""
        ) or {}
        return {
            "has_message_button": bool(data.get("has_message_button")),
            "reachable_via_messenger": bool(data.get("reachable_via_messenger")),
            "existing_thread": bool(data.get("existing_thread")),
        }
    except Exception:
        return {"has_message_button": False, "reachable_via_messenger": False, "existing_thread": False}


_REL_AGE_RE = re.compile(r"\b(\d{1,3})\s*(m|min|mins|h|hr|hrs|d|day|days|w|wk|wks|mo|mos|month|months|y|yr|yrs|year|years)\b", re.I)
_MONTH_DATE_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:,?\s*(\d{4}))?\b",
    re.I,
)
_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def parse_fb_post_age_days(snippet: str, now: datetime | None = None) -> int | None:
    """
    Parses Facebook relative timestamps ('2d', '3w', '4y', 'Yesterday') or explicit dates
    ('January 12, 2024', 'October 5') into age in days. Returns the FRESHEST (smallest) age found,
    or None if no reliable post timestamp is present.
    """
    ref = now or datetime.now()
    txt = (snippet or "").strip()
    if not txt:
        return None
    ages: list[int] = []
    low = txt.lower()
    if any(tok in low for tok in ("just now", "yesterday", "today")):
        ages.append(1)

    for m in _REL_AGE_RE.finditer(txt):
        num = int(m.group(1))
        unit = m.group(2).lower()
        if unit in ("m", "min", "mins", "h", "hr", "hrs"):
            ages.append(0)
        elif unit in ("d", "day", "days") and num <= 90:
            ages.append(num)
        elif unit in ("w", "wk", "wks") and num <= 52:
            ages.append(num * 7)
        elif unit in ("mo", "mos", "month", "months") and num <= 60:
            ages.append(num * 30)
        elif unit in ("y", "yr", "yrs", "year", "years") and num <= 15:
            ages.append(num * 365)

    for m in _MONTH_DATE_RE.finditer(txt):
        mon = _MONTH_MAP.get(m.group(1)[:3].lower())
        day = int(m.group(2))
        yr_str = m.group(3)
        if not mon or day < 1 or day > 31:
            continue
        yr = int(yr_str) if yr_str else ref.year
        try:
            dt = datetime(yr, mon, day)
            # If no year specified and date is slightly in the future, assume previous year
            if not yr_str and (dt - ref).days > 7:
                dt = datetime(ref.year - 1, mon, day)
            diff = (ref - dt).days
            if 0 <= diff <= 3650:
                ages.append(diff)
        except ValueError:
            continue

    return min(ages) if ages else None


def check_fb_page_activity(page, max_age_days: int = 90) -> tuple[bool, str]:
    """
    Inspects the newest visible post timestamps on an open Facebook Business Page.
    Returns (is_active, reason). Skips dead pages whose freshest visible post is older than max_age_days.
    """
    try:
        stamps = page.evaluate(
            """() => {
              const main = document.querySelector('div[role="main"]') || document.body;
              const arts = Array.from(main.querySelectorAll('div[role="article"]')).slice(0, 4);
              const out = [];
              for (const a of arts) {
                const links = Array.from(a.querySelectorAll('a[href*="/posts/"], a[href*="/permalink/"], a[href*="/photos/"], a[aria-label]')).slice(0, 6);
                for (const l of links) {
                  const t = (l.getAttribute('aria-label') || l.innerText || '').trim();
                  if (t && t.length <= 40) out.push(t);
                }
                const head = (a.innerText || '').split('\\n').slice(0, 5).join(' ');
                if (head) out.push(head.slice(0, 120));
              }
              return out;
            }"""
        ) or []
    except Exception:
        return True, "activity_unreadable_allow"

    if not stamps:
        return True, "no_visible_post_stamps_allow"

    freshest: int | None = None
    for s in stamps:
        age = parse_fb_post_age_days(str(s))
        if age is not None and (freshest is None or age < freshest):
            freshest = age

    if freshest is None:
        return True, "no_parsed_date_allow"
    if freshest > max_age_days:
        return False, f"stale_inactive_page(newest_post={freshest}d>{max_age_days}d)"
    return True, f"active_page(newest_post={freshest}d)"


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
    modes = detect_fb_service_modes(low)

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


# ---------------------------------------------------------------------------
# L2 focused-human discovery helpers (search UI typing, pacing, session shape)
# ---------------------------------------------------------------------------

_SEARCH_FALLBACK_URLS = {
    "pages": "https://www.facebook.com/search/pages/?{qs}",
    "groups": "https://www.facebook.com/search/groups/?{qs}",
    "posts": "https://www.facebook.com/search/posts/?{qs}",
}


def human_search_facebook(page, query: str, surface: str = "pages") -> bool:
    """
    L2: types the query into Facebook's visible search box with human_type + trusted Enter.
    Falls back to the direct surface search URL ONLY if the UI input is missing/unusable.
    Returns True when UI-typed search succeeded, False when the URL fallback was used.
    FILL: verify live — search input selectors on the current FB Chrome profile.
    """
    q = (query or "").strip()
    if not q:
        return False
    try:
        if "facebook.com" not in (page.url or "").lower():
            page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=35000)
            human_idle(page, 1.2, 2.4)
        search_selectors = (
            'div[role="banner"] input[aria-label*="Search" i]',
            'div[role="banner"] input[placeholder*="Search" i]',
            'input[placeholder*="Search Facebook" i]',
            'input[type="search"]',
            'input[name="q"]',
        )
        for sel in search_selectors:
            try:
                loc = page.locator(sel).first
                if loc.count() <= 0 or not loc.is_visible():
                    continue
                if not human_click_locator(page, loc, timeout_ms=2500):
                    continue
                page.wait_for_timeout(random.randint(250, 550))
                human_type(page, q)
                page.wait_for_timeout(random.randint(350, 800))
                human_key(page, "Enter")
                try:
                    page.wait_for_url("**/search/**", timeout=9000)
                except Exception:
                    page.wait_for_timeout(1500)
                cur = (page.url or "").lower()
                if "/search/" in cur:
                    human_idle(page, 1.0, 2.2)
                    return True
            except Exception:
                continue
    except Exception:
        pass
    try:
        from urllib.parse import urlencode

        qs = urlencode({"q": q})
        url = _SEARCH_FALLBACK_URLS.get(surface, _SEARCH_FALLBACK_URLS["pages"]).format(qs=qs)
        human_goto(page, url, reason=f"search_fallback_{surface}")
    except Exception:
        pass
    return False


class HumanSessionPacer:
    """
    L2 session shape: bounded UI actions, occasional 8-25s micro-breaks, short 30-90s
    breathers every 4-6 pageviews, and a random 4-12 minute session ceiling.
    Never clicks likes/comments/follows/joins/Messenger; pacing only.
    """

    def __init__(
        self,
        max_actions: int = 30,
        session_min_s: float = 240.0,
        session_max_s: float = 720.0,
        log_fn=None,
    ):
        self.max_actions = int(max_actions)
        self.actions = 0
        self.views = 0
        self.session_min_s = float(session_min_s)
        self.session_max_s = float(session_max_s)
        self.session_limit_s = random.uniform(self.session_min_s, self.session_max_s)
        self.started_at = time.monotonic()
        self._next_break = random.randint(4, 6)
        self.log_fn = log_fn

    def can_act(self) -> bool:
        if self.actions >= self.max_actions:
            return False
        return (time.monotonic() - self.started_at) < self.session_limit_s

    def note_action(self) -> None:
        self.actions += 1

    def elapsed_s(self) -> float:
        return time.monotonic() - self.started_at

    def after_page(self, page) -> None:
        """Call after finishing a Page/result view: micro-break chance + periodic short breather."""
        self.views += 1
        try:
            if self.views >= self._next_break:
                wait_s = random.uniform(30.0, 90.0)
                if self.log_fn:
                    try:
                        self.log_fn(f"  [PACING] short human break {wait_s:.0f}s after {self.views} pageviews.")
                    except Exception:
                        pass
                human_idle(page, wait_s, wait_s + 1.0)
                self.views = 0
                self._next_break = random.randint(4, 6)
            elif random.random() < 0.10:
                wait_s = random.uniform(8.0, 25.0)
                if self.log_fn:
                    try:
                        self.log_fn(f"  [PACING] micro-break {wait_s:.0f}s.")
                    except Exception:
                        pass
                human_idle(page, wait_s, wait_s + 0.5)
        except Exception:
            pass
