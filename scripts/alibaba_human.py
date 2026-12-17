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
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import httpx

from fb_contacts import parse_contacts_from_text_and_links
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
    import threading

    base = cdp_url.rstrip("/")
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as c:
            ver = c.get(f"{base}/json/version").json()
            tabs = c.get(f"{base}/json/list").json()
        bws_url = ver.get("webSocketDebuggerUrl")
        if not bws_url:
            return False
        old_page_ids = [t["id"] for t in tabs if t.get("type") == "page" and t.get("id")]

        ok = False
        try:
            from websockets.sync.client import connect as ws_sync_connect
        except Exception:
            ws_sync_connect = None

        if ws_sync_connect is not None:
            def _recv_id(ws, target_id: int, timeout_s: float = 5.0) -> dict[str, Any]:
                deadline = time.time() + timeout_s
                while time.time() < deadline:
                    raw = ws.recv(timeout=max(0.2, deadline - time.time()))
                    msg = json.loads(raw)
                    if msg.get("id") == target_id:
                        return msg
                return {}

            with ws_sync_connect(bws_url, open_timeout=5, close_timeout=2) as ws:
                ws.send(json.dumps({"id": 1, "method": "Target.createTarget", "params": {"url": fresh_url}}))
                res = _recv_id(ws, 1, 5.0)
                new_id = (res.get("result") or {}).get("targetId")
                if not new_id:
                    return False
                cmd_id = 2
                for oid in old_page_ids:
                    if oid == new_id:
                        continue
                    ws.send(json.dumps({"id": cmd_id, "method": "Target.closeTarget", "params": {"targetId": oid}}))
                    try:
                        _recv_id(ws, cmd_id, 4.0)
                    except Exception:
                        pass
                    cmd_id += 1
                ok = True
        else:
            import websockets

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

            # Run on a dedicated worker thread because Playwright's sync API holds an active event loop on this thread.
            box: dict[str, Any] = {"ok": False, "err": None}

            def _runner() -> None:
                try:
                    box["ok"] = asyncio.run(_swap())
                except Exception as exc:
                    box["err"] = exc

            t = threading.Thread(target=_runner, daemon=True)
            t.start()
            t.join(timeout=15.0)
            if box["err"] is not None:
                raise box["err"]
            ok = bool(box["ok"])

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
    Daily cap for Alibaba cold outreach (bypassed when disable_warmup/daily_cap_override is set).
    """
    if state.get("disable_warmup") or state.get("daily_cap_override") or os.environ.get("FREIGHT_DISABLE_WARMUP") == "1":
        return int(state.get("daily_cap_override") or 30)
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


ALIBABA_CONTACT_BUTTON_SELECTORS = (
    'button:has-text("Chat now")',
    'a:has-text("Chat now")',
    'button:has-text("Chat Now")',
    'a:has-text("Chat Now")',
    'a[href*="onetalk.alibaba.com"]',
    '[data-role*="chat" i]',
    '[class*="chat-now" i]',
    'button:has-text("Contact supplier")',
    'a:has-text("Contact supplier")',
    'button:has-text("Contact Supplier")',
    'a:has-text("Contact Supplier")',
    'button:has-text("Send Inquiry")',
    'a:has-text("Send Inquiry")',
)
_ALI_SHOP_RE = re.compile(r"^(https?://[a-z0-9\-]+\.en\.alibaba\.com)", re.IGNORECASE)


def build_alibaba_store_urls(url: str | None) -> tuple[str | None, str | None]:
    """Returns (storefront_root_url, contactinfo_url) for any *.en.alibaba.com supplier URL."""
    m = _ALI_SHOP_RE.match((url or "").strip())
    if not m:
        return None, None
    base = m.group(1).rstrip("/")
    return f"{base}/", f"{base}/contactinfo.html"


def scrape_alibaba_store_contacts(
    page: Any,
    store_url: str | None,
    *,
    check_contactinfo: bool = True,
    detect_gate_fn: Callable[[Any], bool] | None = None,
) -> dict[str, Any]:
    """
    Deep contact extractor for Alibaba storefronts (0 LLM tokens):
    Reads current page (company_profile.html) + optionally /contactinfo.html using fb_contacts.py
    to capture WhatsApp, Viber, Phone (+63/+86), WeChat, and Email.
    """
    def _read_dom(pg) -> tuple[str, list[str]]:
        try:
            res = pg.evaluate(
                """() => {
                  const text = (document.body ? document.body.innerText : '') || '';
                  const links = Array.from(document.querySelectorAll('a[href]')).map(a => a.href || '').filter(Boolean);
                  return { text: text.slice(0, 14000), links: links.slice(0, 120) };
                }"""
            ) or {}
            return str(res.get("text") or ""), list(res.get("links") or [])
        except Exception:
            return "", []

    txt1, links1 = _read_dom(page)
    merged = parse_contacts_from_text_and_links(txt1, links1)

    if check_contactinfo and not (merged.get("whatsapp_number") and merged.get("viber_number")):
        _, contact_url = build_alibaba_store_urls(store_url or getattr(page, "url", None))
        if contact_url and contact_url.lower() not in (getattr(page, "url", "") or "").lower():
            orig_url = getattr(page, "url", None)
            gate_seen = False
            try:
                page.goto(contact_url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1600)
                if detect_gate_fn and detect_gate_fn(page):
                    # Stay on the gate page so caller can pause immediately (never re-navigate a flagged IP)
                    gate_seen = True
                else:
                    txt2, links2 = _read_dom(page)
                    extra = parse_contacts_from_text_and_links(txt2, links2)
                    for k in ("primary_email", "whatsapp_number", "viber_number", "wechat_id"):
                        if extra.get(k) and not merged.get(k):
                            merged[k] = extra[k]
                    if extra.get("phone_numbers"):
                        existing = list(merged.get("phone_numbers") or [])
                        for p in extra["phone_numbers"]:
                            if p not in existing:
                                existing.append(p)
                        merged["phone_numbers"] = existing[:5]
            except Exception:
                pass
            finally:
                if orig_url and orig_url != contact_url and not gate_seen:
                    try:
                        page.goto(orig_url, wait_until="domcontentloaded", timeout=25000)
                        page.wait_for_timeout(900)
                    except Exception:
                        pass
    return merged
ALIBABA_COMPOSER_SELECTORS = (
    "textarea.send-textarea",
    "textarea#inquiry-content",
    "textarea",
    'div[contenteditable="true"]',
)
ALIBABA_SEND_SELECTORS = (
    "button.send-tool-button",
    'input[type="submit"][value*="Send" i]',
    'input[type="submit"]',
    'button[type="submit"]',
    'button:has-text("Send")',
)


def find_visible_locator(ctx_or_page: Any, selectors: tuple[str, ...] | list[str], max_candidates: int = 8) -> Any:
    """Returns the first visible Playwright locator matching any selector in priority order."""
    for sel in selectors:
        try:
            loc = ctx_or_page.locator(sel)
            count = min(int(loc.count()), max_candidates)
        except Exception:
            continue
        for idx in range(count):
            cand = loc.nth(idx)
            try:
                if cand.is_visible():
                    return cand
            except Exception:
                continue
    return None


def _find_alibaba_composer(target_page: Any, wait_seconds: float = 12.0) -> tuple[Any, Any]:
    """Locates the active OneTalk/Message Center iframe composer or Inquiry form textarea."""
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        for fr in getattr(target_page, "frames", ()) or ():
            furl = (getattr(fr, "url", None) or "").lower()
            if "store-proxy" in furl:
                continue
            if any(k in furl for k in ("onetalk.alibaba.com", "message.alibaba.com")):
                box = find_visible_locator(fr, ALIBABA_COMPOSER_SELECTORS)
                if box is not None:
                    return fr, box
        box_main = find_visible_locator(target_page, ALIBABA_COMPOSER_SELECTORS)
        if box_main is not None:
            return target_page, box_main
        target_page.wait_for_timeout(450)
    return None, None


def open_alibaba_supplier_composer(
    ctx: Any,
    page: Any,
    detect_gate_fn: Callable[[Any], bool],
    *,
    wait_seconds: float = 18.0,
) -> tuple[Any, Any, Any, str]:
    """
    Opens a supplier's chat/inquiry composer, preferring real-time 'Chat now' (OneTalk)
    over DOM-earlier 'Contact supplier' inquiry links. If company_profile.html has no working
    button/composer, falls back once to the storefront root (https://<shop>.en.alibaba.com/).
    Returns (target_page, composer_ctx, box, status) where status is one of:
    'ready', 'no_button', 'gate_hit', 'no_composer'.
    """
    def _attempt_click_and_find(pg) -> tuple[Any, Any, Any, str]:
        chat_btn = find_visible_locator(pg, ALIBABA_CONTACT_BUTTON_SELECTORS)
        if chat_btn is None:
            return pg, None, None, "no_button"

        prev_tab_count = len(ctx.pages)
        if not human_click_locator(pg, chat_btn, timeout_ms=4000):
            try:
                chat_btn.click(timeout=4000)
            except Exception:
                return pg, None, None, "no_composer"
        human_idle(pg, 2.5, 4.5)

        t_page = ctx.pages[-1] if len(ctx.pages) > prev_tab_count else pg
        if t_page is not pg:
            try:
                t_page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
        if detect_gate_fn(t_page):
            return t_page, None, None, "gate_hit"

        c_ctx, bx = _find_alibaba_composer(t_page, wait_seconds=wait_seconds)
        if bx is None or c_ctx is None:
            return t_page, None, None, "no_composer"
        return t_page, c_ctx, bx, "ready"

    target_page, composer_ctx, box, status = _attempt_click_and_find(page)
    if status in ("ready", "gate_hit"):
        return target_page, composer_ctx, box, status

    # Clean up failed popup tab before trying storefront root fallback
    if target_page is not page:
        try:
            target_page.close()
        except Exception:
            pass

    root_url, _ = build_alibaba_store_urls(getattr(page, "url", None))
    if root_url and root_url.rstrip("/") != (getattr(page, "url", "") or "").rstrip("/"):
        try:
            page.goto(root_url, wait_until="domcontentloaded", timeout=30000)
            human_idle(page, 1.8, 3.2)
            if detect_gate_fn(page):
                return page, None, None, "gate_hit"
            return _attempt_click_and_find(page)
        except Exception:
            pass

    return page, None, None, status


def _read_composer_text(box: Any) -> str:
    try:
        val = box.evaluate("el => el.isContentEditable ? (el.innerText || '') : (el.value || '')")
        return str(val or "").strip()
    except Exception:
        return ""


def _count_right_bubbles(composer_ctx: Any) -> int:
    try:
        return int(composer_ctx.locator(".message-item-wrapper.item-right").count())
    except Exception:
        return 0


def is_alibaba_inquiry_form(target_page: Any, composer_ctx: Any, box: Any) -> bool:
    """True when Alibaba opened the blind Contact Supplier inquiry form (no visible chat history)."""
    ctx_url = (getattr(composer_ctx, "url", None) or getattr(target_page, "url", None) or "").lower()
    try:
        box_id = (box.get_attribute("id") or "").lower()
    except Exception:
        box_id = ""
    return ("msgsend/contact" in ctx_url) or (box_id == "inquiry-content")


def count_alibaba_outbound_bubbles(composer_ctx: Any) -> int:
    """Counts real buyer outbound bubbles in OneTalk chat, ignoring auto-attached product card previews."""
    try:
        return int(
            composer_ctx.evaluate(
                """() => {
                  const nodes = Array.from(document.querySelectorAll('.message-item-wrapper.item-right'));
                  let count = 0;
                  for (const n of nodes) {
                    const cls = (n.className || '').toString().toLowerCase();
                    if (cls.includes('card')) continue;
                    const r = n.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0) continue;
                    const txt = (n.innerText || '').trim();
                    const hasImg = Boolean(n.querySelector('img'));
                    if (txt.length >= 2 || hasImg) count++;
                  }
                  return count;
                }"""
            )
            or 0
        )
    except Exception:
        return _count_right_bubbles(composer_ctx)


def has_prior_alibaba_outbound(
    target_page: Any,
    composer_ctx: Any,
    box: Any,
    *,
    reject_blind_form: bool = True,
) -> tuple[bool, str]:
    """
    LIVE BROWSER WORKMATE-SAFE GUARD for Alibaba:
    - If Alibaba opened a blind Contact Supplier form (no chat history visible) and reject_blind_form=True,
      blocks sending so we never blindly message a supplier the workmate already contacted.
    - Otherwise checks OneTalk chat history for ANY existing outbound buyer bubble (.item-right).
    """
    if is_alibaba_inquiry_form(target_page, composer_ctx, box):
        if reject_blind_form:
            return True, "blind_contact_form_no_history"
        return False, "inquiry_form_allowed"
    prior_cnt = count_alibaba_outbound_bubbles(composer_ctx)
    if prior_cnt > 0:
        return True, f"prior_outbound_bubbles({prior_cnt})"
    return False, "clean_empty_chat"


def _is_alibaba_send_confirmed(
    target_page: Any,
    composer_ctx: Any,
    box: Any,
    msg_text: str,
    *,
    is_inquiry_form: bool,
    before_url: str,
    before_right_count: int,
) -> bool:
    """Confirms the typed outbound message actually left the composer or rendered as sent."""
    try:
        if target_page.is_closed():
            return False
    except Exception:
        pass

    if is_inquiry_form:
        try:
            cur_url = (target_page.url or "").lower()
            if cur_url and cur_url != before_url.lower() and "msgsend/contact.htm" not in cur_url:
                return True
        except Exception:
            pass
        try:
            body_low = (composer_ctx.locator("body").inner_text(timeout=1500) or "").lower()
            if any(
                cue in body_low
                for cue in ("sent successfully", "inquiry has been sent", "message has been sent", "successfully sent")
            ):
                return True
        except Exception:
            pass
        try:
            if box.count() == 0 or not box.is_visible():
                cur_url = (target_page.url or "").lower()
                return "msgsend/contact.htm" not in cur_url
        except Exception:
            return False
        return _read_composer_text(box) == ""

    after_right = _count_right_bubbles(composer_ctx)
    if after_right > before_right_count:
        return True
    snippet = " ".join((msg_text or "").split())[:28].lower()
    if snippet:
        try:
            rights = composer_ctx.locator(".message-item-wrapper.item-right")
            cnt = int(rights.count())
            if cnt > 0:
                last_txt = " ".join((rights.nth(cnt - 1).inner_text(timeout=1200) or "").split()).lower()
                if snippet in last_txt:
                    return True
        except Exception:
            pass
    return _read_composer_text(box) == ""


def send_alibaba_composer_message(
    target_page: Any,
    composer_ctx: Any,
    box: Any,
    msg_text: str,
    human_type_fn: Callable[[Any, str], None],
    log_fn: Callable[[str], None] | None = None,
) -> bool:
    """
    Focuses *box*, types *msg_text*, clicks Send (supporting both OneTalk <button> and
    Contact Supplier <input type="submit">), and verifies delivery before returning True.
    """
    ctx_url = (getattr(composer_ctx, "url", None) or getattr(target_page, "url", None) or "").lower()
    try:
        box_id = (box.get_attribute("id") or "").lower()
    except Exception:
        box_id = ""
    is_inquiry_form = ("msgsend/contact" in ctx_url) or (box_id == "inquiry-content")
    before_url = str(getattr(target_page, "url", "") or "")
    before_right = _count_right_bubbles(composer_ctx)

    if not human_click_in_frame(target_page, box, timeout_ms=4000):
        try:
            box.click(timeout=3000)
        except Exception:
            return False

    human_type_fn(target_page, msg_text)
    if not _read_composer_text(box):
        # Fallback focus + type when mouse click didn't activate the iframe field.
        try:
            box.click(force=True, timeout=3000)
            human_type_fn(target_page, msg_text)
        except Exception:
            return False
    if not _read_composer_text(box):
        if log_fn:
            log_fn("  [SEND_ABORT] Text did not enter Alibaba composer field.")
        return False

    target_page.wait_for_timeout(random.randint(750, 1550))
    send_btn = find_visible_locator(composer_ctx, ALIBABA_SEND_SELECTORS)
    if send_btn is not None:
        if not human_click_in_frame(target_page, send_btn, timeout_ms=4000):
            try:
                send_btn.click(timeout=3000)
            except Exception:
                pass
    elif not is_inquiry_form:
        target_page.keyboard.press("Enter")
    else:
        if log_fn:
            log_fn("  [SEND_ABORT] No visible submit button found on Contact Supplier form.")
        return False

    target_page.wait_for_timeout(1800)
    if _is_alibaba_send_confirmed(
        target_page,
        composer_ctx,
        box,
        msg_text,
        is_inquiry_form=is_inquiry_form,
        before_url=before_url,
        before_right_count=before_right,
    ):
        return True

    # Single verified retry using direct DOM click (or Enter on OneTalk chat).
    send_btn_retry = find_visible_locator(composer_ctx, ALIBABA_SEND_SELECTORS)
    if send_btn_retry is not None:
        try:
            send_btn_retry.click(force=True, timeout=3000)
        except Exception:
            pass
    elif not is_inquiry_form:
        target_page.keyboard.press("Enter")
    target_page.wait_for_timeout(1800)

    confirmed = _is_alibaba_send_confirmed(
        target_page,
        composer_ctx,
        box,
        msg_text,
        is_inquiry_form=is_inquiry_form,
        before_url=before_url,
        before_right_count=before_right,
    )
    if not confirmed and log_fn:
        log_fn("  [SEND_NOT_CONFIRMED] Alibaba message still unsubmitted after Send click — skipping sent mark.")
    return confirmed
