"""
Permanent Facebook Messenger Reply Watcher & Safe Step-4 Chatter (CDP 127.0.0.1:9222)
Walks facebook.com/messages/t/ (never messenger.com), reads new replies keyed by numeric
/t/<thread_id>, feeds replies to FreightAgent PH (Qwen 3.8 Flash), and in --live mode
replies for missing Stage 1 info or Step 4 China/PH warehouse details with strict rate limits.
"""
import argparse
import hashlib
import json
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright
from fb_contacts import parse_contacts_from_text_and_links
from fb_lock import current_lock_owner, fb_browser_lock
from fb_human import (
    detect_automated_bot_reply,
    human_click_locator,
    human_escape,
    human_goto,
    human_open_messenger_inbox,
    human_open_thread,
    human_return_home,
    human_type,
)
import fb_stealth_guard
from fb_nudge import run_48h_nudges
from fb_safety import (
    close_floating_chat_popups,
    detect_needs_human_escalation,
    get_automation_policy,
    is_ack_or_checking_only,
    is_automation_paused,
    is_checking_hold_tail,
    send_telegram_alert,
    validate_outbound_reply,
    verify_messenger_recipient,
)
from flight_recorder import record_flight_event, reset_channel_streak

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
STATE_FILE = DATA_DIR / "fb_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "fb_harvester_live.log"

STAGE2_STEP4_VARIANTS = [
    "Thank you for sharing your rates! To include you in our comparison sheet, could you also share your China warehouse address, Philippines warehouse address, and PH contact person & mobile number?",
    "Thanks for the quote! Could you also send your China warehouse address and Philippines warehouse address + contact person and number so we can complete your profile for our Manila warehouse shipments?",
]

CHECKPOINT_SIGNALS = (
    "checkpoint", "temporarily blocked", "account locked", "confirm your identity",
    "suspicious activity", "log in to continue",
)


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [WATCHER] {msg}"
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
    return {"known_keys": [], "thread_last_hash": {}, "daily_sent": {}, "account_pause_until": None}


def save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def dismiss_modals(page) -> None:
    """Trusted-CDP dismiss of login/notification modals; falls back to Escape, never JS .click()."""
    clicked = False
    try:
        selectors = (
            'div[role="dialog"] div[role="button"]:has-text("Dismiss")',
            'div[role="dialog"] div[role="button"]:has-text("Not Now")',
            'div[role="dialog"] div[role="button"]:has-text("Not now")',
            'div[role="dialog"] button:has-text("Dismiss")',
            'div[role="dialog"] div[role="button"][aria-label*="Dismiss" i]',
            'div[role="dialog"] div[role="button"][aria-label*="Not now" i]',
        )
        for sel in selectors:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                if human_click_locator(page, loc, timeout_ms=1500):
                    clicked = True
                    page.wait_for_timeout(random.randint(300, 700))
                    break
    except Exception:
        clicked = False
    if not clicked:
        try:
            if page.locator('div[role="dialog"]').count() > 0:
                human_escape(page)
                page.wait_for_timeout(random.randint(250, 600))
        except Exception:
            pass


OUR_OUTBOUND_MARKERS = (
    "we are sourcing a china-to-ph",
    "looking for a china-to-ph",
    "unbranded lighting fixtures",
    "hc warehouse (ph)",
    "hc warehouse shipments",
    "to include you in our comparison sheet",
    "could you also share your china warehouse address",
    "could you also send your china warehouse address",
)


def extract_thread_messages(page) -> dict[str, Any]:
    """
    Extracts ONLY actual message bubbles from the FULL Messenger conversation pane
    (/messages/t/...). HARD ABORTS if the page URL is not /messages/t/ or if Home Feed
    chrome ('Create story', 'What's on your mind') is detected — prevents reading Stories/Feed!
    """
    return page.evaluate(r"""() => {
      if (!window.location.pathname.toLowerCase().includes('/messages/t/')) {
        return { messages: [], last_text: '', last_is_ours: true, transcript: '', wrong_page: true, header: '' };
      }
      // Facebook SPA keeps hidden 0x0 Home Feed div[role="main"] first in DOM — ALWAYS pick the VISIBLE main!
      const mains = Array.from(document.querySelectorAll('div[role="main"]'));
      const main = mains.find(m => {
        const r = m.getBoundingClientRect();
        return r.width > 250 && r.height > 200;
      }) || mains[mains.length - 1];
      if (!main) return { messages: [], last_text: '', last_is_ours: true, transcript: '', wrong_page: true, header: '' };
      const mainLow = (main.innerText || '').slice(0, 600).toLowerCase();
      if (mainLow.includes('create story') || mainLow.includes("what's on your mind")) {
        return { messages: [], last_text: '', last_is_ours: true, transcript: '', wrong_page: true, header: '' };
      }
      const headerEl = main.querySelector('h1, h2, a[role="link"] span');
      const headerTxt = (headerEl ? headerEl.innerText : '').trim();

      const grids = Array.from(main.querySelectorAll('div[role="grid"]'));
      const grid = grids.find(g => {
        const r = g.getBoundingClientRect();
        return r.width > 250 && r.height > 120;
      }) || main;
      const gridRect = grid.getBoundingClientRect();
      const items = [];

      // Method 1 (Gold Standard): Messenger's accessible div[role="article"] nodes carry exact
      // "Message sent <time> by You: <preview>" vs "Message sent <time> by <Sender>: <preview>".
      // IMPORTANT: The accessible label truncates long messages (~130 chars), so we use it for
      // 100% accurate sender ownership and read the FULL untruncated text from visible div[dir="auto"]!
      const articles = Array.from(main.querySelectorAll('div[role="article"]'));
      const seenArt = new Set();
      for (const art of articles) {
        const raw = (art.innerText || '').trim();
        if (!raw || raw.length < 4) continue;
        const low = raw.toLowerCase();
        if (low.includes('create story') || low.includes("what's on your mind")) continue;
        const m = raw.match(/Message sent\s+.+?\s+by\s+([^:]+):\s*([\s\S]+)/i);
        if (m) {
          const sender = (m[1] || '').trim().toLowerCase();
          let body = (m[2] || '').replace(/\s+/g, ' ').trim();
          const isOurs = sender === 'you';

          // Walk up 0..4 container levels to find the FULL visible div[dir="auto"] bubble matching this article
          const prefix20 = body.slice(0, 20).toLowerCase();
          let bestFull = body;
          let scope = art;
          for (let lvl = 0; lvl < 5 && scope && scope !== main; lvl++) {
            const cands = Array.from(scope.querySelectorAll('div[dir="auto"], span[dir="auto"]'));
            let matchedThisLevel = false;
            for (const el of cands) {
              const r = el.getBoundingClientRect();
              if (r.width < 30 || r.height < 12) continue;
              const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
              if (!t || t.length <= bestFull.length) continue;
              const tl = t.toLowerCase();
              if (tl.startsWith('enter, message sent') || tl.includes('message sent ')) continue;
              if (tl === 'you sent' || tl === 'sent' || tl === 'seen' || tl === 'delivered') continue;
              if (prefix20.length >= 8 && tl.includes(prefix20)) {
                bestFull = t;
                matchedThisLevel = true;
              }
            }
            if (matchedThisLevel) break;
            scope = scope.parentElement;
          }
          body = bestFull;

          if (body && !seenArt.has(sender + '|' + body)) {
            seenArt.add(sender + '|' + body);
            items.push({ text: body, is_ours: isOurs });
          }
          continue;
        }
        // Image-only article without text body
        const img = art.querySelector('img[src]');
        if (img && (img.naturalWidth || 0) >= 250 && (img.naturalHeight || 0) >= 200) {
          const r = img.getBoundingClientRect();
          const isImgOurs = gridRect.width > 220 && (r.left + r.width / 2) > gridRect.left + gridRect.width * 0.56;
          items.push({ text: '(Image attachment)', is_ours: isImgOurs });
        }
      }

      // Method 2 (Fallback): classic div[role="row"] bubbles when div[role="article"] isn't rendered
      if (items.length === 0) {
        const rows = Array.from(grid.querySelectorAll('div[role="row"]'));
        for (const row of rows) {
          const txt = (row.innerText || '').trim();
          const low = txt.toLowerCase();
          if (low.indexOf('create story') !== -1 || low.indexOf("what's on your mind") !== -1) continue;
          if (low.indexOf('on facebook?') !== -1 || (low.indexOf('followers') !== -1 && low.indexOf('follow') !== -1)) continue;
          if (!txt || txt.length < 2) {
            const img = row.querySelector('img[src]');
            if (img && (img.naturalWidth || 0) >= 250 && (img.naturalHeight || 0) >= 200) {
              const r = img.getBoundingClientRect();
              const isImgOurs = gridRect.width > 220 && (r.left + r.width / 2) > gridRect.left + gridRect.width * 0.56;
              items.push({ text: '(Image attachment)', is_ours: isImgOurs });
            }
            continue;
          }
          if (low === 'enter' || low === 'sent' || low === 'seen' || low === 'delivered') continue;

          let isOurs = low.startsWith('you sent') || low.indexOf('\nyou sent') !== -1;
          if (!isOurs && gridRect.width > 220) {
            const bubble = row.querySelector('div[dir="auto"]') || row.querySelector('span[dir="auto"]');
            if (bubble) {
              const bRect = bubble.getBoundingClientRect();
              const bCenter = bRect.left + bRect.width / 2;
              if (bRect.width > 0 && bCenter > gridRect.left + gridRect.width * 0.54) {
                isOurs = true;
              }
            }
          }

          const lines = txt.split('\n').map(s => s.trim()).filter(Boolean);
          const body = lines.filter(l => {
            const ll = l.toLowerCase();
            return ll !== 'you sent' && ll !== 'sent' && ll !== 'seen' && ll !== 'delivered' && ll !== 'reply';
          }).join(' ').trim();
          if (!body) continue;
          items.push({ text: body, is_ours: isOurs });
        }
      }

      const recent = items.slice(-14);
      const last = recent.length > 0 ? recent[recent.length - 1] : null;
      return {
        messages: recent,
        last_text: last ? last.text : '',
        last_is_ours: last ? last.is_ours : true,
        transcript: recent.map(m => (m.is_ours ? '[US] ' : '[FORWARDER] ') + m.text).join('\n'),
        wrong_page: false,
        header: headerTxt
      };
    }""")


def extract_inbound_media(page) -> list[dict[str, str]]:
    """Finds large inbound rate-card images (>=250x200) or PDF/Excel links, excluding Page Follow banner cards and our own bubbles."""
    try:
        return page.evaluate(r"""() => {
          const mains = Array.from(document.querySelectorAll('div[role="main"]'));
          const main = mains.find(m => { const r = m.getBoundingClientRect(); return r.width > 250 && r.height > 200; }) || mains[mains.length - 1];
          if (!main) return [];
          const grids = Array.from(main.querySelectorAll('div[role="grid"]'));
          const grid = grids.find(g => { const r = g.getBoundingClientRect(); return r.width > 250 && r.height > 120; }) || main;
          const gridRect = grid.getBoundingClientRect();
          const out = [];
          const seen = new Set();

          for (const img of grid.querySelectorAll('img[src]')) {
            const src = img.src || '';
            if (!src || src.indexOf('data:') === 0 || seen.has(src)) continue;
            if ((img.naturalWidth || 0) < 250 || (img.naturalHeight || 0) < 200) continue;
            // Skip Facebook Page 'Follow ... on Facebook?' / 'people follow this' banner/profile cards
            const row = img.closest('div[role="article"], div[role="row"]') || img.parentElement;
            const rowTxt = (row ? row.innerText : '').toLowerCase();
            if (rowTxt.indexOf('followers') !== -1 || rowTxt.indexOf('people follow') !== -1 || rowTxt.indexOf('on facebook?') !== -1 || rowTxt.indexOf('\nfollow') !== -1) continue;
            // Skip right-aligned (our own) images
            const r = img.getBoundingClientRect();
            if (gridRect.width > 220 && (r.left + r.width / 2) > gridRect.left + gridRect.width * 0.56) continue;
            seen.add(src);
            out.push({ kind: 'image', url: src, filename: 'messenger_rate_card.jpg' });
          }
          for (const a of grid.querySelectorAll('a[href]')) {
            const href = a.href || '';
            const txt = (a.innerText || '').trim();
            const low = (href + ' ' + txt).toLowerCase();
            if ((low.indexOf('.pdf') !== -1 || low.indexOf('.xlsx') !== -1 || low.indexOf('.xls') !== -1) && !seen.has(href)) {
              seen.add(href);
              const fname = txt && txt.length < 80 ? txt : 'messenger_rate_card.pdf';
              out.push({ kind: 'doc', url: href, filename: fname });
            }
          }
          return out.slice(-3);
        }""") or []
    except Exception:
        return []


def record_dead_thread_strike(state: dict[str, Any], tid: str, max_strikes: int = 2) -> tuple[bool, int]:
    """
    Tracks consecutive 'Facebook user' (header_not_hydrated) failures per thread_id.
    After `max_strikes` hits, permanently retires the dead thread so it stops looping every 3 minutes.
    Returns (is_retired, strike_count).
    """
    strikes = state.setdefault("dead_thread_strikes", {})
    retired = state.setdefault("retired_dead_threads", [])
    key = str(tid).strip()
    if not key:
        return False, 0
    cnt = int(strikes.get(key, 0)) + 1
    strikes[key] = cnt
    if cnt >= max_strikes:
        if key not in retired:
            retired.append(key)
        return True, cnt
    return False, cnt


def run_fb_presend_critic(
    client: httpx.Client,
    fid: int,
    draft_text: str,
    inbound_text: str,
    last_outbound: str = "",
) -> tuple[bool, str, str]:
    """
    2nd-Pass Pre-Send AI Critic via POST /api/forwarders/{fid}/review-draft (parity with Alibaba).
    Returns (approved, final_text, reason).
    """
    try:
        r = client.post(
            f"/api/forwarders/{fid}/review-draft",
            json={
                "draft": draft_text,
                "latest_inbound": (inbound_text or "")[:800],
                "last_outbound": (last_outbound or "")[:400],
                "channel": "facebook",
            },
            timeout=30.0,
        )
        if r.status_code == 200:
            rj = r.json()
            passed = bool(rj.get("passed", True))
            final_txt = (rj.get("text") or draft_text).strip()
            issues = rj.get("issues") or []
            reason = ", ".join(str(x) for x in issues) if issues else "ok"
            return passed, final_txt, reason
    except Exception as exc:
        log_live(f"  [CRITIC_UNAVAILABLE] Proceeding with Layer-1 safety gate ({exc})")
    return True, draft_text, "critic_fallback_pass"


def send_fb_telegram_mirror(api_base: str, company_name: str, inbound_text: str, sent_reply: str) -> bool:
    """Real-time Telegram transcript mirror ('Supplier -> Bot') for every live FB Messenger reply."""
    inb_snip = re.sub(r"\s+", " ", (inbound_text or "").strip())[:240]
    bot_snip = re.sub(r"\s+", " ", (sent_reply or "").strip())[:280]
    return send_telegram_alert(
        api_base,
        f"FB Messenger Reply — {company_name}",
        f'Supplier: "{inb_snip}"\nBot: "{bot_snip}"',
    )


def sanitize_outbound(text: str) -> str:
    """HARD RULE: our warehouse must NEVER be called 'HC'/'HC Warehouse' in outbound FB
    messages. Leaks came from stored ddp_notes + campaign defaults (2026-12-03 YDL/KingLogistics).
    '40HC' container sizes are unaffected (no word boundary after a digit)."""
    if not text:
        return text
    out = re.sub(r"HC Warehouse", "our warehouse in Baesa, Quezon City", text, flags=re.IGNORECASE)
    out = re.sub(r"\bHC\b", "Baesa", out)
    return out


def send_messenger_reply(page, text: str, expected_company: str = "", expected_tid: str = "") -> bool:
    """
    Clears leftover draft, verifies URL + active chat header inside div[role='main'],
    types message with human keystroke cadence, and sends via Enter.
    """
    close_floating_chat_popups(page)
    if "/messages/t/" not in (page.url or "").lower():
        log_live(f"[ABORT_SEND_SAFETY] Refusing to type outside /messages/t/ (url={page.url})")
        return False
    if expected_company:
        ok_rec, rec_reason = verify_messenger_recipient(page, expected_company, expected_tid)
        if not ok_rec:
            log_live(f"[ABORT_SEND_SAFETY] Recipient header check failed ({rec_reason}) — NOT sending!")
            return False
    text = sanitize_outbound(text)
    # STRICTLY inside VISIBLE div[role="main"] ONLY — never hit hidden 0x0 SPA Home Feed or floating popups!
    box = page.locator('div[role="main"]:visible div[role="textbox"][contenteditable="true"]').last
    try:
        box.wait_for(state="visible", timeout=10000)
    except Exception:
        return False
    if not human_click_locator(page, box, timeout_ms=4000):
        page.wait_for_timeout(random.randint(250, 550))
        if not human_click_locator(page, box, timeout_ms=3000):
            log_live("[click_failed] Messenger composer click missed — skipping send.")
            return False
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(350)
    human_type(page, text)
    page.wait_for_timeout(random.randint(450, 900))
    page.keyboard.press("Enter")
    page.wait_for_timeout(1600)
    return True


def run_watcher(cdp_url: str, api_base: str, max_replies: int, live: bool) -> dict[str, Any]:
    run_id = f"fbwatch-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    policy = get_automation_policy(api_base)
    one_shot_only = bool(policy.get("one_shot_outreach_only", True))
    if not policy.get("inbox_watcher_enabled", False):
        log_live("[SHARED-ACCOUNT SAFE] FB Inbox Watcher is OFF (protects workmate chats & unread badges).")
        return {"run_id": run_id, "status": "watcher_disabled_shared_account", "messages_drafted_or_sent": 0}
    paused, p_src = is_automation_paused(api_base, channel="facebook")
    if paused and live:
        log_live(f"Global Pause active ({p_src}). Skipping live watcher run.")
        return {"run_id": run_id, "status": "paused_global", "messages_drafted_or_sent": 0}
    state = load_state()
    state.setdefault("thread_last_hash", {})
    state.setdefault("thread_reply_counts", {})
    state.setdefault("last_outbound_by_thread", {})
    state.setdefault("seen_media_urls", [])
    state.setdefault("daily_sent", {})
    state.setdefault("dead_thread_strikes", {})
    state.setdefault("retired_dead_threads", [])

    pause_until = state.get("account_pause_until")
    if pause_until:
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
                log_live(f"Account paused until {pause_until}. Skipping run.")
                return {"run_id": run_id, "status": "paused_cooldown", "checkpoint_hit": True}
        except Exception:
            pass

    today_key = datetime.now().strftime("%Y-%m-%d")
    sent_today = int(state["daily_sent"].get(today_key, 0))
    if live and sent_today >= max_replies:
        log_live(f"Daily FB reply cap reached ({sent_today}/{max_replies}). Skipping.")
        return {"run_id": run_id, "status": "daily_cap_reached", "messages_drafted_or_sent": 0}

    client = httpx.Client(base_url=api_base, timeout=60.0, trust_env=False)
    forwarders = client.get("/api/forwarders?limit=1000").json()
    fwd_by_name = {f["company_name"].strip().lower(): f for f in forwarders}
    fwd_by_tid: dict[str, dict[str, Any]] = {}
    for f in forwarders:
        if f.get("fb_thread_id"):
            fwd_by_tid[str(f["fb_thread_id"])] = f
        if f.get("fb_page_id"):
            fwd_by_tid[str(f["fb_page_id"])] = f

    replies_processed = 0
    messages_sent = 0
    checkpoint_hit = False
    stealth_triggered = False
    findings: list[str] = []
    scan_stats = {
        "total_threads": 0,
        "matched_db": 0,
        "skipped_quiet": 0,
        "dead_retired": 0,
        "replied": 0,
        "held_by_critic": 0,
    }

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        via_mouse = human_open_messenger_inbox(page)
        if "/messages/" not in (page.url or "").lower():
            if not human_goto(page, "https://www.facebook.com/messages/t/", reason="watcher_inbox_fallback"):
                log_live("[ABORT_SAFETY] Could not open Messenger inbox via UI or fallback — exiting cleanly.")
                checkpoint_hit = True
                via_mouse = False
            else:
                via_mouse = False
        if checkpoint_hit:
            log_live("  [WATCHER] Navigation failed — skipping inbox scan.")
        else:
            closed_popups = close_floating_chat_popups(page)
            log_live(f"Opened Messenger inbox (via_mouse_click={via_mouse}, closed_popups={closed_popups}, url={(page.url or '')[:55]}) ...")
            dismiss_modals(page)
            # Wait up to 18s for Messenger's React sidebar to hydrate (prevents 'Found 0 recent Messenger threads')
            try:
                page.locator('a[href*="/messages/t/"]').first.wait_for(state="visible", timeout=18000)
                page.wait_for_timeout(1200)
            except Exception:
                page.wait_for_timeout(3000)
            dismiss_modals(page)
            guard_reason = fb_stealth_guard.guard_page(
                page, api_base=api_base, job="fb_messenger_watcher", log_fn=log_live
            )
            if guard_reason:
                stealth_triggered = True
                checkpoint_hit = True

        if not checkpoint_hit:
            body_low = (page.inner_text("body") or "")[:1500].lower()
        else:
            body_low = ""
        if checkpoint_hit or any(sig in body_low for sig in CHECKPOINT_SIGNALS):
            checkpoint_hit = True
        else:
            def _scrape_sidebar_threads() -> list[dict[str, str]]:
                return page.evaluate(r"""() => {
                  const out = [];
                  const seen = new Set();
                  for (const a of document.querySelectorAll('a[href]')) {
                    const h = a.href || '';
                    const idx = h.indexOf('/messages/t/');
                    if (idx === -1) continue;
                    const rest = h.slice(idx + 12).split('/')[0].split('?')[0];
                    if (!rest || seen.has(rest)) continue;
                    seen.add(rest);
                    const lines = (a.innerText || '').trim().split('\n').map(s => s.trim()).filter(Boolean);
                    const label = lines[0] || '';
                    const preview = lines.slice(1).join(' ');
                    out.push({ thread_id: rest, href: h.split('?')[0], label, preview });
                  }
                  return out.slice(0, 20);
                }""") or []

            # Scale-ready: click Messenger's left-sidebar "Unread" pill (x < 360) FIRST so 50+ chats never bury a reply!
            unread_threads: list[dict[str, str]] = []
            try:
                unread_rect = page.evaluate("""() => {
                  for (const el of document.querySelectorAll('div[role="tab"], div[role="button"], a[role="tab"], span')) {
                    const txt = (el.innerText || '').trim().toLowerCase();
                    if (txt !== 'unread') continue;
                    const r = el.getBoundingClientRect();
                    if (r.left >= 0 && r.left < 340 && r.top > 80 && r.top < 320 && r.width > 20 && r.height > 14) {
                      return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
                    }
                  }
                  return null;
                }""")
                if unread_rect:
                    from fb_human import human_click_point
                    human_click_point(page, unread_rect["x"], unread_rect["y"])
                    page.wait_for_timeout(1600)
                    unread_threads = _scrape_sidebar_threads()
                    all_rect = page.evaluate("""() => {
                      for (const el of document.querySelectorAll('div[role="tab"], div[role="button"], a[role="tab"], span')) {
                        const txt = (el.innerText || '').trim().toLowerCase();
                        if (txt !== 'all') continue;
                        const r = el.getBoundingClientRect();
                        if (r.left >= 0 && r.left < 340 && r.top > 80 && r.top < 320 && r.width > 12 && r.height > 14) {
                          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
                        }
                      }
                      return null;
                    }""")
                    if all_rect:
                        human_click_point(page, all_rect["x"], all_rect["y"])
                        page.wait_for_timeout(1200)
            except Exception:
                pass

            threads: list[dict[str, str]] = []
            seen_tids: set[str] = set()
            for t in (unread_threads + _scrape_sidebar_threads()):
                if str(t["thread_id"]) not in seen_tids:
                    seen_tids.add(str(t["thread_id"]))
                    threads.append(t)

            # Direct-thread safety net: ensure all recently contacted FB forwarders with saved thread/page IDs are ALWAYS checked!
            retired_tids = set(str(x) for x in (state.get("retired_dead_threads") or []))
            for f in forwarders:
                if f.get("state") in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "DISQUALIFIED", "DISQUALIFIED_HARD"):
                    continue
                if f.get("fb_outreach_status") == "DEAD_FB_ACCOUNT":
                    continue
                if not f.get("last_contacted_at") and f.get("state") not in ("INITIAL_SENT", "PARTIAL_QUOTE_FOLLOWUP", "REQUESTING_WAREHOUSE_DETAILS"):
                    continue
                saved_tid = str(f.get("fb_thread_id") or f.get("fb_page_id") or "").strip()
                if saved_tid and saved_tid not in seen_tids and saved_tid not in retired_tids:
                    seen_tids.add(saved_tid)
                    threads.append({
                        "thread_id": saved_tid,
                        "href": f"https://www.facebook.com/messages/t/{saved_tid}",
                        "label": f.get("company_name") or "",
                        "preview": "",
                    })

            scan_stats["total_threads"] = len(threads)
            log_live(f"Found {len(threads)} Messenger threads to inspect (unread={len(unread_threads)} + inbox + direct IDs, retired_dead={len(retired_tids)}).")
            inspected_fwd_ids: set[int] = set()
            for th in threads or []:
                if checkpoint_hit:
                    break
                if live and (sent_today + messages_sent) >= max_replies:
                    break
                tid = str(th["thread_id"]).strip()
                if tid in retired_tids:
                    continue
                label = (th.get("label") or "").strip()
                preview = (th.get("preview") or "").strip().lower()

                # STRICT ALLOWLIST MATCHING: ONLY exact saved fb_thread_id / fb_page_id OR exact full company name
                # of a forwarder we actually contacted (NEVER fuzzy substring match — protects personal FB friends!).
                matched = fwd_by_tid.get(str(tid))
                if not matched and len(label) >= 8:
                    cand = fwd_by_name.get(label.lower())
                    if cand and (cand.get("last_contacted_at") or cand.get("state") in ("INITIAL_SENT", "PARTIAL_QUOTE_FOLLOWUP", "REQUESTING_WAREHOUSE_DETAILS", "COMPLETE_QUALIFIED", "COMPLETE_FLAGGED")):
                        matched = cand
                if not matched:
                    continue
                if matched["id"] in inspected_fwd_ids:
                    continue
                inspected_fwd_ids.add(matched["id"])
                scan_stats["matched_db"] += 1

                # Skip forwarders already escalated to a human agent
                if matched["id"] in set(state.get("needs_human_forwarders") or []):
                    log_live(f"Skipping {matched['company_name']} (id={matched['id']}): flagged [NEEDS_HUMAN].")
                    continue

                # Dual-ID sync: keep fb_page_id intact while updating fb_thread_id to the real inbox thread ID!
                if str(tid).isdigit() and str(matched.get("fb_thread_id") or "") != str(tid):
                    try:
                        patch_ids = {"fb_thread_id": str(tid)}
                        if not matched.get("fb_page_id") and matched.get("fb_thread_id"):
                            patch_ids["fb_page_id"] = str(matched["fb_thread_id"])
                        client.patch(f"/api/forwarders/{matched['id']}", json=patch_ids)
                        matched["fb_thread_id"] = str(tid)
                    except Exception:
                        pass

                # Quick pre-check: if sidebar preview explicitly starts with "You:", we sent the last message!
                if preview.startswith("you:"):
                    scan_stats["skipped_quiet"] += 1
                    log_live(f"Skipping {matched['company_name']} (thread={tid}): waiting for their reply (last msg is ours).")
                    continue

                human_open_thread(page, tid, th["href"])
                if "/messages/t/" not in (page.url or "").lower():
                    log_live(f"[ABORT_SAFETY] Refusing to read {matched['company_name']}: browser not on /messages/t/ (url={page.url})")
                    continue
                try:
                    page.locator('div[role="main"]:visible div[role="article"], div[role="main"]:visible div[role="row"]').first.wait_for(state="visible", timeout=12000)
                    page.wait_for_timeout(1500)
                except Exception:
                    page.wait_for_timeout(3500)
                dismiss_modals(page)
                close_floating_chat_popups(page)
                guard_reason = fb_stealth_guard.guard_page(
                    page, api_base=api_base, job="fb_messenger_watcher", log_fn=log_live
                )
                if guard_reason:
                    stealth_triggered = True
                    checkpoint_hit = True
                    break

                ok_rec, rec_reason = verify_messenger_recipient(page, matched["company_name"], tid)
                if not ok_rec:
                    if rec_reason.startswith("header_not_hydrated"):
                        retired_now, strike_cnt = record_dead_thread_strike(state, tid, max_strikes=2)
                        save_state(state)
                        if retired_now:
                            retired_tids.add(tid)
                            scan_stats["dead_retired"] += 1
                            log_live(f"[RETIRED DEAD THREAD] {matched['company_name']} (thread={tid}): {rec_reason} x{strike_cnt} — retiring permanently.")
                            try:
                                client.patch(
                                    f"/api/forwarders/{matched['id']}",
                                    json={
                                        "fb_outreach_status": "DEAD_FB_ACCOUNT",
                                        "fb_outreach_reason": f"Retired dead Messenger thread after {strike_cnt}x {rec_reason}",
                                    },
                                )
                            except Exception:
                                pass
                        else:
                            log_live(f"[ABORT_SAFETY] Skipping {matched['company_name']} (thread={tid}): {rec_reason} (strike {strike_cnt}/2)")
                    else:
                        log_live(f"[ABORT_SAFETY] Skipping {matched['company_name']} (thread={tid}): {rec_reason}")
                    continue
                elif tid in (state.get("dead_thread_strikes") or {}):
                    state["dead_thread_strikes"].pop(tid, None)
                    save_state(state)

                extracted = extract_thread_messages(page)
                if extracted.get("wrong_page"):
                    log_live(f"[ABORT_SAFETY] Home Feed / non-Messenger DOM detected on {matched['company_name']} — skipping!")
                    continue
                # Cross-verify EVERY bubble against our stored SQLite outbound messages for this forwarder
                known_outbounds: list[str] = []
                try:
                    fdet = client.get(f"/api/forwarders/{matched['id']}").json()
                    known_outbounds = [
                        (m.get("body_original") or "").strip().lower()
                        for m in (fdet.get("messages") or [])
                        if m.get("direction") == "outbound" and (m.get("body_original") or "").strip()
                    ]
                except Exception:
                    pass
                prev_out = (state["last_outbound_by_thread"].get(tid) or "").strip().lower()
                prev_out_fwd = (state.setdefault("last_outbound_by_forwarder", {}).get(str(matched["id"])) or "").strip().lower()
                if prev_out:
                    known_outbounds.append(prev_out)
                if prev_out_fwd:
                    known_outbounds.append(prev_out_fwd)

                msgs_list = extracted.get("messages") or []
                for m in msgs_list:
                    ml = (m.get("text") or "").strip().lower()
                    if not m.get("is_ours") and ml:
                        if any(marker in ml for marker in OUR_OUTBOUND_MARKERS) or any(
                            len(ob) >= 18 and (ob[:45] in ml or ml[:45] in ob) for ob in known_outbounds
                        ):
                            m["is_ours"] = True

                last_item = msgs_list[-1] if msgs_list else None
                last_text = (last_item["text"] if last_item else "").strip()
                media_items = extract_inbound_media(page)
                seen_media = set(state.get("seen_media_urls") or [])
                new_media = [m for m in media_items if m["url"] not in seen_media]

                if (not last_text or len(last_text) < 2) and not new_media:
                    continue

                is_our_msg = bool(last_item["is_ours"]) if last_item else True
                if is_our_msg:
                    scan_stats["skipped_quiet"] += 1
                    state["thread_last_hash"][tid] = f"v3:{len(last_text)}:{last_text[-140:]}:media=0"
                    save_state(state)
                    log_live(f"Skipping {matched['company_name']} (thread={tid}): latest bubble is our own message.")
                    continue

                # Automated Away-Message Bot Detector (never loop against a Page auto-away responder!)
                bot_kind = detect_automated_bot_reply(last_text)
                if bot_kind and not new_media:
                    scan_stats["skipped_quiet"] += 1
                    sig_away = f"away:{len(last_text)}:{last_text[-80:]}"
                    if state["thread_last_hash"].get(tid) != sig_away:
                        state["thread_last_hash"][tid] = sig_away
                        save_state(state)
                        log_live(f"[AUTO_AWAY_DETECTED] {matched['company_name']} (thread={tid}): waiting for human agent.")
                    continue

                sig = f"v3:{len(last_text)}:{last_text[-140:]}:media={len(new_media)}"
                if state["thread_last_hash"].get(tid) == sig and not new_media:
                    scan_stats["skipped_quiet"] += 1
                    continue

                if not new_media and is_ack_or_checking_only(last_text):
                    scan_stats["skipped_quiet"] += 1
                    state["thread_last_hash"][tid] = sig
                    save_state(state)
                    log_live(f"[WAIT_CHECKING] {matched['company_name']} (thread={tid}): ack/checking hold ({last_text[:70]!r}) — waiting patiently.")
                    continue

                log_live(
                    f"NEW REPLY from {matched['company_name']} (thread={tid}, media={len(new_media)}): {last_text[:130]}"
                )

                # Download first new rate-card photo / PDF (deduped by SHA-256 so rotating FB CDN tokens never re-parse same photo)
                files_param = None
                seen_hashes = set(state.get("seen_media_hashes") or [])
                if new_media:
                    m_item = new_media[-1]
                    try:
                        mresp = page.context.request.get(m_item["url"], timeout=25000)
                        if mresp.ok:
                            raw_bytes = mresp.body()
                            bhash = hashlib.sha256(raw_bytes).hexdigest()[:16]
                            seen_media.add(m_item["url"])
                            state["seen_media_urls"] = list(seen_media)[-200:]
                            if bhash not in seen_hashes:
                                seen_hashes.add(bhash)
                                state["seen_media_hashes"] = list(seen_hashes)[-200:]
                                ctype = (mresp.headers.get("content-type") or "").lower()
                                fname = m_item["filename"]
                                if "png" in ctype and not fname.endswith(".png"):
                                    fname = "messenger_rate_card.png"
                                elif "pdf" in ctype and not fname.endswith(".pdf"):
                                    fname = "messenger_rate_card.pdf"
                                files_param = {"attachment": (fname, raw_bytes, ctype or "application/octet-stream")}
                                log_live(f"  Downloaded new Messenger {m_item['kind']} attachment ({len(raw_bytes)} bytes) for parsing!")
                    except Exception as exc:
                        log_live(f"  Media download warning: {exc}")

                # Push ONLY the forwarder's LATEST inbound burst (since our last outbound message) so Qwen answers their exact question!
                latest_burst: list[str] = []
                for m in reversed(extracted.get("messages", [])):
                    if m.get("is_ours"):
                        break
                    latest_burst.append(m["text"])
                latest_burst.reverse()
                inbound_only = "\n".join(latest_burst)[-1500:] or last_text or "(Rate card image attached)"

                # Zero-waste contact extraction from inbound Messenger replies (WhatsApp / Viber / Phone / Email / WeChat)
                try:
                    inb_contacts = parse_contacts_from_text_and_links(inbound_only)
                    cpatch: dict[str, Any] = {}
                    for ck in ("whatsapp_number", "viber_number", "primary_email", "wechat_id"):
                        if inb_contacts.get(ck) and not matched.get(ck):
                            cpatch[ck] = inb_contacts[ck]
                    if inb_contacts.get("phone_numbers"):
                        cpatch["phone_numbers"] = inb_contacts["phone_numbers"]
                    if cpatch:
                        client.patch(f"/api/forwarders/{matched['id']}", json=cpatch)
                        matched.update(cpatch)
                        log_live(f"  [INBOUND CONTACTS CAPTURED] {matched['company_name']}: {cpatch}")
                except Exception:
                    pass

                # Human Escalation Check: never auto-reply to angry/bot/call/legal/off-topic messages!
                esc_reason = detect_needs_human_escalation(inbound_only)
                if esc_reason:
                    nh = set(state.get("needs_human_forwarders") or [])
                    nh.add(matched["id"])
                    state["needs_human_forwarders"] = sorted(nh)
                    state["thread_last_hash"][tid] = sig
                    save_state(state)
                    log_live(f"[NEEDS_HUMAN] {matched['company_name']} ({esc_reason}): {inbound_only[:120]}")
                    findings.append(f"[NEEDS_HUMAN] {matched['company_name']} ({esc_reason}): {inbound_only[:100]}")
                    send_telegram_alert(
                        api_base,
                        f"Kailangan ng Human Reply (Facebook) — {matched['company_name']}",
                        f"Bakit: Humingi ng human attention ({esc_reason}).\n"
                        f"Huling sabi nila: \"{inbound_only[:260]}\"\n"
                        f"Huminto muna ang bot dito — pakisilip na lang sa Messenger.",
                    )
                    continue

                try:
                    pr = client.post(
                        f"/api/forwarders/{matched['id']}/paste-reply",
                        data={"channel": "facebook", "reply_text": inbound_only, "auto_respond": "false"},
                        files=files_param,
                    )
                except Exception as exc:
                    # Backend blip/restart (WinError 10054/10061): skip thread, hash NOT saved, retries next run.
                    log_live(f"Paste-reply API blip for {matched['company_name']} (thread={tid}): {exc!r} — retrying next run.")
                    continue
                if pr.status_code != 200:
                    continue
                res = pr.json()
                replies_processed += 1
                if live:
                    state["thread_last_hash"][tid] = sig
                    save_state(state)
                new_state = res.get("state")
                log_live(
                    f"Parsed reply for {matched['company_name']} (thread={tid}): state={new_state} score={res.get('compliance_score')}"
                )
                last_fb_bubble = latest_burst[-1] if latest_burst else last_text
                if not new_media and is_checking_hold_tail(last_fb_bubble):
                    log_live(f"[WAIT_CHECKING_TAIL] {matched['company_name']} (thread={tid}): parsed facts, pausing reply on hold ({last_fb_bubble[:70]!r}).")
                    continue

                # Strict one-shot outreach mode: parse inbound reply silently, NEVER send a 2nd message!
                if one_shot_only:
                    log_live(f"[ONE-SHOT READ-ONLY] Parsed reply from {matched['company_name']} (state={new_state}) — zero outbound reply sent.")
                    findings.append(f"[READ-ONLY PARSED] {matched['company_name']} ({new_state})")
                    continue

                # Agentic contextual reply via Qwen 3.8 Flash for BOTH Partial Follow-up AND Step 4 Warehouse Details!
                thread_replies_so_far = int(state["thread_reply_counts"].get(tid, 0))
                if new_state in ("PARTIAL_QUOTE_FOLLOWUP", "REQUESTING_WAREHOUSE_DETAILS") and thread_replies_so_far < 10:
                    reply_msg = None
                    try:
                        dr = client.post(f"/api/forwarders/{matched['id']}/assisted-draft?channel=facebook")
                        if dr.status_code == 200:
                            dj = dr.json()
                            reply_msg = (dj.get("message_text") or "").strip()
                            log_live(
                                f"  Drafted reply (style={dj.get('style_used')}, sim={dj.get('similarity_score')}, attempts={dj.get('attempts')})"
                            )
                    except Exception as exc:
                        log_live(f"Assisted-draft error for {matched['company_name']}: {exc}")

                    if not reply_msg and new_state == "REQUESTING_WAREHOUSE_DETAILS":
                        reply_msg = random.choice(STAGE2_STEP4_VARIANTS)

                    if reply_msg:
                        # Hard filter: drop "subject:" headers if an email-style header leaked.
                        reply_msg = "\n".join(
                            ln for ln in reply_msg.splitlines()
                            if not ln.strip().lower().startswith("subject:")
                        ).strip()[:1200]
                        reply_msg = sanitize_outbound(reply_msg)
                        ok_out, out_reason = validate_outbound_reply(reply_msg, matched["company_name"], inbound_only)
                        if not ok_out:
                            log_live(f"[BLOCKED_BY_SANITY_GATE] {matched['company_name']} ({out_reason}): {reply_msg[:100]}")
                            findings.append(f"[BLOCKED] {matched['company_name']}: {out_reason}")
                            send_telegram_alert(
                                api_base,
                                f"Pinigil ng Bot ang Reply (Facebook) — {matched['company_name']}",
                                f"Hindi muna pinadala dahil may safety flag ({out_reason}).\n"
                                f"Draft sana: \"{reply_msg[:220]}\"",
                            )
                            continue

                        # 2nd-Pass Pre-Send AI Critic + Auto-Hold (full parity with Alibaba watcher!)
                        last_out_prev = state["last_outbound_by_thread"].get(tid) or ""
                        critic_ok, critic_text, critic_reason = run_fb_presend_critic(
                            client,
                            matched["id"],
                            reply_msg,
                            inbound_only,
                            last_outbound=last_out_prev,
                        )
                        if not critic_ok:
                            scan_stats["held_by_critic"] += 1
                            nh = set(state.get("needs_human_forwarders") or [])
                            nh.add(matched["id"])
                            state["needs_human_forwarders"] = sorted(nh)
                            save_state(state)
                            log_live(f"[CRITIC HOLD] {matched['company_name']} ({critic_reason}): {reply_msg[:110]}")
                            findings.append(f"[CRITIC HOLD] {matched['company_name']}: {critic_reason}")
                            if live:
                                record_flight_event(
                                    channel="facebook",
                                    job="fb_messenger_watcher",
                                    event="critic_hold",
                                    detail=f"Critic held FB reply ({critic_reason}): {reply_msg[:180]}",
                                    page=page,
                                    forwarder_id=matched["id"],
                                    company_name=matched["company_name"],
                                    url=page.url,
                                    api_base=api_base,
                                )
                            send_telegram_alert(
                                api_base,
                                f"CRITIC HOLD (Facebook) — {matched['company_name']}",
                                f"Bakit pinigil: {critic_reason}\n"
                                f'Supplier: "{inbound_only[:220]}"\n'
                                f'Blocked Draft: "{reply_msg[:220]}"\n'
                                f"Pakisilip sa Messenger kung gusto mong i-reply manually.",
                            )
                            continue

                        reply_msg = sanitize_outbound(critic_text)
                        ok_out2, out_reason2 = validate_outbound_reply(reply_msg, matched["company_name"], inbound_only)
                        if not ok_out2:
                            log_live(f"[BLOCKED_POST_CRITIC] {matched['company_name']} ({out_reason2}): {reply_msg[:100]}")
                            continue

                        if live:
                            if send_messenger_reply(page, reply_msg, expected_company=matched["company_name"], expected_tid=tid):
                                reset_channel_streak("facebook")
                                messages_sent += 1
                                scan_stats["replied"] += 1
                                state["daily_sent"][today_key] = sent_today + messages_sent
                                state["thread_reply_counts"][tid] = thread_replies_so_far + 1
                                state["last_outbound_by_thread"][tid] = reply_msg
                                state.setdefault("last_outbound_by_forwarder", {})[str(matched["id"])] = reply_msg
                                save_state(state)
                                try:
                                    client.post(
                                        f"/api/forwarders/{matched['id']}/mark-assisted-sent",
                                        data={"channel": "facebook", "body": reply_msg},
                                    )
                                except Exception:
                                    pass
                                send_fb_telegram_mirror(api_base, matched["company_name"], inbound_only, reply_msg)
                                log_live(f"[SENT LIVE REPLY] to {matched['company_name']} ({new_state}): {reply_msg[:110]}...")
                                findings.append(f"[LIVE REPLY] {matched['company_name']} ({new_state})")
                                time.sleep(random.randint(25, 55))
                            else:
                                log_live(f"Could not find Messenger composer to reply to {matched['company_name']}.")
                                record_flight_event(
                                    channel="facebook",
                                    job="fb_messenger_watcher",
                                    event="no_composer",
                                    detail=f"Could not find Messenger composer for {matched['company_name']} (thread={tid})",
                                    page=page,
                                    forwarder_id=matched["id"],
                                    company_name=matched["company_name"],
                                    url=page.url,
                                    api_base=api_base,
                                )
                        else:
                            log_live(f"[DRY-RUN REPLY READY] {matched['company_name']} ({new_state}): {reply_msg[:110]}...")
                            findings.append(f"[DRY-RUN {new_state}] {matched['company_name']}: {reply_msg[:120]}")
                elif new_state in ("PARTIAL_QUOTE_FOLLOWUP", "REQUESTING_WAREHOUSE_DETAILS") and thread_replies_so_far >= 10:
                    alerted = set(state.get("max_turns_alerted") or [])
                    if matched["id"] not in alerted:
                        alerted.add(matched["id"])
                        state["max_turns_alerted"] = sorted(alerted)
                        save_state(state)
                        log_live(f"[MAX_TURNS — NEEDS_HUMAN] {matched['company_name']} reached 10 auto-replies ({new_state}).")
                        findings.append(f"[MAX_TURNS] {matched['company_name']} ({new_state})")
                        send_telegram_alert(
                            api_base,
                            f"Kailangan ng Human Reply (Facebook) — {matched['company_name']}",
                            f"Bakit: Umabot na sa 10 palitan ng chat kaya huminto muna ang bot.\n"
                            f"Huling sabi nila: \"{inbound_only[:240]}\"\n"
                            f"Pakisilip na lang sa Messenger o Dashboard kung gusto mong ituloy.",
                        )
                elif new_state in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED"):
                    thanked = set(state.get("completed_thanked_forwarders") or [])
                    if matched["id"] not in thanked:
                        inb_low = (inbound_only or "").lower()
                        used_tagalog = any(
                            cue in inb_low for cue in (" po", "po?", "po!", "salamat", "magkano", "pwede", "kayo", "opo")
                        )
                        closing_opts = (
                            [
                                "Thank you po! Noted na lahat ng rates at warehouse details niyo—ire-review po namin with our team and we'll get back to you soon!",
                                "Salamat po! Complete na po ang details on our end—we'll review with our team and message you back soon!",
                            ]
                            if used_tagalog
                            else [
                                "Thank you so much! We've noted all your rates and warehouse details—our team will review and get back to you soon.",
                                "Got all the details, thank you! We'll review with our team and reach out once ready to book.",
                            ]
                        )
                        closing_msg = random.choice(closing_opts)
                        if live:
                            if send_messenger_reply(page, closing_msg, expected_company=matched["company_name"], expected_tid=tid):
                                messages_sent += 1
                                thanked.add(matched["id"])
                                state["completed_thanked_forwarders"] = sorted(thanked)
                                state["daily_sent"][today_key] = sent_today + messages_sent
                                state["last_outbound_by_thread"][tid] = closing_msg
                                state.setdefault("last_outbound_by_forwarder", {})[str(matched["id"])] = closing_msg
                                save_state(state)
                                try:
                                    client.post(
                                        f"/api/forwarders/{matched['id']}/mark-assisted-sent",
                                        data={"channel": "facebook", "body": closing_msg},
                                    )
                                except Exception:
                                    pass
                                log_live(f"[SENT POLITE CLOSING] to {matched['company_name']} ({new_state}): {closing_msg}")
                                findings.append(f"[CLOSING SENT] {matched['company_name']} ({new_state})")
                        else:
                            log_live(f"[DRY-RUN CLOSING] {matched['company_name']}: {closing_msg}")

        if not one_shot_only and not checkpoint_hit and (not live or (sent_today + messages_sent) < max_replies):
            nudges_sent = run_48h_nudges(
                page=page,
                client=client,
                forwarders=forwarders,
                state=state,
                send_fn=send_messenger_reply,
                log_fn=log_live,
                save_state_fn=save_state,
                live=live,
                max_nudges=min(2, max(1, max_replies - messages_sent)),
                one_shot_outreach_only=one_shot_only,
            )
            if nudges_sent:
                messages_sent += nudges_sent
                state["daily_sent"][today_key] = sent_today + messages_sent
                save_state(state)
                findings.append(f"Sent {nudges_sent} polite 48h nudge(s).")

        log_live(
            f"Scan summary: {scan_stats['total_threads']} threads -> {scan_stats['matched_db']} matched DB, "
            f"{scan_stats['skipped_quiet']} skipped (ours/away/checking), {scan_stats['dead_retired']} dead retired, "
            f"{scan_stats['replied']} replied, {scan_stats['held_by_critic']} held by critic."
        )

        if checkpoint_hit:
            record_flight_event(
                channel="facebook",
                job="fb_messenger_watcher",
                event="checkpoint",
                detail="Facebook checkpoint/login wall detected in Messenger watcher",
                page=page,
                url=page.url,
                api_base=api_base,
            )
        else:
            human_return_home(page, scroll_once=True)
            log_live("Returned Chrome to Facebook Home Feed (not parked inside Messenger).")

    if checkpoint_hit:
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        state["account_pause_until"] = pause_dt
        save_state(state)
        log_live(f"CHECKPOINT HIT — paused until {pause_dt}")
        if not stealth_triggered:
            send_telegram_alert(
                api_base,
                "Facebook — Kailangan ng Manual Check (Naka-Pause 24h)",
                "May lumabas na verification/login screen sa Facebook Chrome kaya nag-pause muna ang bot para safe ang account mo. Pakisilip ang Facebook Chrome window.",
            )

    report = {
        "run_id": run_id,
        "mode": "inbox_watch",
        "dry_run": not live,
        "forwarders_saved": replies_processed,
        "messages_drafted_or_sent": messages_sent,
        "checkpoint_hit": checkpoint_hit,
        "findings": findings or [f"Processed {replies_processed} Messenger replies ({messages_sent} sent)."],
        "status": "checkpoint_paused" if checkpoint_hit else "completed",
    }
    try:
        client.post("/api/discovery/fb-subagent-report", json=report)
    finally:
        client.close()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Facebook Messenger Reply Watcher for FreightAgent PH")
    parser.add_argument("--cdp", default="http://127.0.0.1:9222")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--max-replies", type=int, default=5)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    with fb_browser_lock("fb_messenger_watcher", wait_seconds=10) as acquired:
        if not acquired:
            owner = current_lock_owner() or {}
            log_live(f"Skipped: Chrome CDP is currently busy with '{owner.get('job', 'another job')}' (PID {owner.get('pid')}).")
            return
        run_watcher(args.cdp, args.api, args.max_replies, args.live)


if __name__ == "__main__":
    main()
