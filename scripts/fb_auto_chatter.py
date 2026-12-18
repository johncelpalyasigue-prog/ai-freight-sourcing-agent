"""
Permanent Facebook Auto-Chatter for Harvested Leads (CDP 127.0.0.1:9222 -> FreightAgent PH :8000)
Takes uncontacted Facebook forwarders from FreightAgent PH, opens their post/profile on the
logged-in Chrome CDP browser, sends a rotated Stage-1 inquiry via Messenger (or Comment fallback),
logs the sent message to FreightAgent PH, and strictly enforces daily caps + checkpoint auto-brake.
"""
import argparse
import json
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright
from fb_contacts import format_contact_summary, scrape_fb_page_contacts_deep
from fb_lock import current_lock_owner, fb_browser_lock
import fb_media
import fb_stealth_guard
from fb_human import (
    HumanSessionPacer,
    check_fb_page_activity,
    get_warmup_daily_cap,
    human_between_dm_break,
    human_click_locator,
    human_click_point,
    human_dwell,
    human_escape,
    human_goto,
    human_read_page,
    human_return_home,
    human_scroll,
    human_search_facebook,
    human_type,
    human_warmup_browse,
    verify_freight_page,
)
from fb_safety import (
    close_floating_chat_popups,
    get_automation_policy,
    is_automation_paused,
    is_junk_company_name,
    send_telegram_alert,
    validate_outbound_reply,
    verify_messenger_recipient,
)
from flight_recorder import record_flight_event, reset_channel_streak

THREAD_ID_RE = re.compile(r"/messages/t/(\d+)")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PH_PHONE_RE = re.compile(r"(?:\+?63[\s\-]?9\d{2}[\s\-]?\d{3}[\s\-]?\d{4}|09\d{2}[\s\-]?\d{3}[\s\-]?\d{4})")
WECHAT_RE = re.compile(r"(?:wechat|wx|vx|微信)[:：\s]*([A-Za-z0-9_\-]{4,30})", re.IGNORECASE)
PROFILE_ID_RE = re.compile(r"profile\.php\?id=(\d+)")

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
STATE_FILE = DATA_DIR / "fb_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "fb_harvester_live.log"

STAGE1_DM_VARIANTS = [
    (
        "Hi! We regularly ship unbranded lighting fixtures (general cargo, no batteries/magnets/liquids, corrugated boxes) "
        "from China to Baesa, Quezon City, Metro Manila 1106, Philippines via 100% all-in DDP (supplier delivers to your China warehouse). "
        "Could you share your standard Air Freight rate/kg + volumetric divisor & min kg, LCL sea rate/CBM, transit days, and WhatsApp/Viber?"
    ),
    (
        "Hello! Looking for a China-to-Philippines all-in DDP Air Freight and LCL sea forwarder to Baesa, Quezon City, Metro Manila 1106 "
        "for unbranded lighting fixtures (non-hazmat, no batteries or liquids, corrugated cartons; supplier drops off at your China warehouse). "
        "Could you send your standard Air/kg rate + divisor, LCL/CBM pro-rata rate (no hidden destination fees), transit days, and WhatsApp/Viber?"
    ),
    (
        "Good day! We source China-to-Manila 100% all-in DDP Air Freight and LCL sea cargo for unbranded lighting fixtures "
        "(general cargo, no batteries/liquids, corrugated boxes) delivered to Baesa, Quezon City 1106 after China warehouse drop-off. "
        "May we get your Air rate/kg + volumetric divisor, LCL rate/CBM, transit time, and WhatsApp/Viber?"
    ),
]

# Public post comment fallback is permanently disabled (zero public comment spam to protect FB account health).
STAGE1_COMMENT_VARIANTS: list[str] = []

CHECKPOINT_SIGNALS = (
    "checkpoint", "temporarily blocked", "account locked", "confirm your identity",
    "suspicious activity", "log in to continue", "you're temporarily restricted",
)


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [CHATTER] {msg}"
    print(line, flush=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _inspect_fb_page_obstruction(page, detail: str) -> tuple[str, str]:
    """
    Deterministically classifies WHY a Facebook page could not be messaged
    from live DOM evidence (zero guessing).
    Returns (fb_outreach_status, fb_outreach_reason).
    """
    try:
        body_low = (page.locator("body").inner_text(timeout=2500) or "").lower()
    except Exception:
        body_low = ""

    if any(
        phrase in body_low
        for phrase in (
            "this content isn't available",
            "this page isn't available",
            "the link you followed may be broken",
            "content isn't available right now",
        )
    ):
        return "PAGE_UNAVAILABLE", "Observed FB banner: content/page isn't available"

    for phrase in (
        "you can't message this account",
        "isn't receiving messages",
        "can't reply to this conversation",
        "you can't send messages",
        "not everyone can message this account",
    ):
        if phrase in body_low:
            return "NON_FRIEND_RESTRICTED", f"Observed FB DOM restriction: '{phrase}'"

    observed_ctas: list[str] = []
    try:
        ctas = page.evaluate(
            """() => {
                const main = document.querySelector('div[role="main"]') || document.body;
                const btns = Array.from(main.querySelectorAll('div[role="button"], a[role="button"]')).slice(0, 25);
                const labels = [];
                for (const b of btns) {
                    const t = (b.getAttribute('aria-label') || b.innerText || '').trim();
                    if (t && t.length <= 30 && !labels.includes(t)) labels.push(t);
                }
                return labels;
            }"""
        )
        for lbl in (ctas or []):
            low = lbl.lower()
            if any(k in low for k in ("whatsapp", "add friend", "follow", "call", "email", "contact", "like", "send email")):
                observed_ctas.append(lbl)
    except Exception:
        pass

    if detail in ("direct_thread_closed", "direct_thread_no_composer"):
        return "NON_FRIEND_RESTRICTED", f"Direct Messenger thread composer disabled/closed ({detail})"

    cta_str = ", ".join(observed_ctas[:4]) if observed_ctas else "no Message CTA in page header"
    return "NO_MESSAGE_BUTTON", f"Opened FB page; no Message button found (observed: {cta_str}; detail={detail})"


def _save_fb_proof_screenshot(page, fid: int) -> str | None:
    try:
        runs_dir = DATA_DIR / "fb_runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        out_path = runs_dir / f"fb_proof_{fid}.png"
        page.screenshot(path=str(out_path), full_page=False)
        return str(out_path)
    except Exception:
        return None


def _patch_fb_proof(client: httpx.Client, fid: int, status: str, reason: str) -> None:
    try:
        client.patch(
            f"/api/forwarders/{fid}",
            json={"fb_outreach_status": status, "fb_outreach_reason": reason[:500]},
        )
    except Exception:
        pass


def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"known_keys": [], "contacted_forwarder_ids": [], "daily_dms": {}, "account_pause_until": None}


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


def scrape_page_contacts(page) -> dict[str, str]:
    """Extracts email, PH phone/WhatsApp, and WeChat visible on a forwarder's FB Page Intro/Posts."""
    found: dict[str, str] = {}
    try:
        main = page.locator('div[role="main"]').first
        text = (main.inner_text(timeout=4000) if main.count() > 0 else page.inner_text("body"))[:6000]
    except Exception:
        return found
    emails = [e for e in EMAIL_RE.findall(text) if not e.lower().endswith(("facebook.com", "fb.com", "example.com"))]
    if emails:
        found["primary_email"] = emails[0]
    phones = PH_PHONE_RE.findall(text)
    if phones:
        found["whatsapp_number"] = phones[0].strip()
    wechats = WECHAT_RE.findall(text)
    if wechats:
        found["wechat_id"] = wechats[0].strip()
    return found


def extract_page_numeric_id(page, fb_url: str) -> str | None:
    """Gets numeric Facebook Page/Profile ID from URL or page metadata."""
    m = PROFILE_ID_RE.search(fb_url or "")
    if m:
        return m.group(1)
    try:
        html = page.content()[:180000]
        for pat in (r'"pageID":"(\d{8,20})"', r'"entity_id":"(\d{8,20})"', r'"owning_profile":\{"__typename":"Page","id":"(\d{8,20})"'):
            hit = re.search(pat, html)
            if hit:
                return hit.group(1)
    except Exception:
        pass
    return None


def detect_prior_fb_outbound_from_snapshot(
    articles: list[str],
    rows: list[dict[str, Any]],
) -> tuple[bool, str]:
    """Pure detector for prior outbound Messenger bubbles (bot OR workmate) in an opened chat."""
    for raw in articles or []:
        txt = (raw or "").strip()
        if not txt:
            continue
        low = txt.lower()
        if re.search(r"message sent\s+.+?\s+by\s+you\s*:", low):
            return True, "prior_article_by_you"
        if low.startswith("you sent") or "\nyou sent" in low:
            return True, "prior_you_sent_label"
    for row in rows or []:
        txt = (row.get("text") or "").strip()
        low = txt.lower()
        if not txt or low in ("enter", "sent", "seen", "delivered", "reply"):
            continue
        if low.startswith("you sent") or "\nyou sent" in low:
            return True, "prior_row_you_sent"
        if row.get("is_right") and len(txt) >= 3:
            return True, "prior_right_bubble"
    return False, "clean_empty_chat"


def has_prior_fb_outbound(page, scope: str = "main") -> tuple[bool, str]:
    """
    LIVE BROWSER WORKMATE-SAFE GUARD:
    Inspects the active Messenger thread (popup chat or full /messages/t/ pane) BEFORE typing.
    Returns (True, reason) if ANY prior outbound message from this account exists!
    """
    try:
        snap = page.evaluate(
            """(scopeMode) => {
              let container = null;
              if (scopeMode === 'main') {
                const mains = Array.from(document.querySelectorAll('div[role="main"]'));
                container = mains.find(m => {
                  const r = m.getBoundingClientRect();
                  return r.width > 250 && r.height > 200;
                }) || mains[mains.length - 1];
              } else {
                const boxes = Array.from(document.querySelectorAll('div[role="textbox"][contenteditable="true"]'))
                  .filter(b => {
                    const r = b.getBoundingClientRect();
                    return r.width > 40 && r.height > 12;
                  });
                const activeBox = boxes[boxes.length - 1];
                if (activeBox) {
                  let cur = activeBox.parentElement;
                  for (let i = 0; i < 12 && cur && cur !== document.body; i++) {
                    const r = cur.getBoundingClientRect();
                    if (r.height >= 260 && r.width >= 240 && r.width <= 600) {
                      container = cur;
                    }
                    if (cur.getAttribute('role') === 'dialog') {
                      container = cur;
                      break;
                    }
                    cur = cur.parentElement;
                  }
                }
              }
              if (!container) return { articles: [], rows: [] };
              const cRect = container.getBoundingClientRect();
              const articles = Array.from(container.querySelectorAll('div[role="article"]'))
                .map(a => (a.innerText || '').trim().slice(0, 300))
                .filter(Boolean);
              const rows = [];
              for (const row of container.querySelectorAll('div[role="row"]')) {
                const txt = (row.innerText || '').trim().slice(0, 300);
                if (!txt) continue;
                let isRight = false;
                if (cRect.width > 200) {
                  const bubble = row.querySelector('div[dir="auto"]') || row.querySelector('span[dir="auto"]');
                  if (bubble) {
                    const bRect = bubble.getBoundingClientRect();
                    const bCenter = bRect.left + bRect.width / 2;
                    if (bRect.width > 0 && bCenter > cRect.left + cRect.width * 0.56) {
                      isRight = true;
                    }
                  }
                }
                rows.push({ text: txt, is_right: isRight });
              }
              return { articles: articles.slice(-25), rows: rows.slice(-25) };
            }""",
            scope,
        ) or {}
        return detect_prior_fb_outbound_from_snapshot(snap.get("articles") or [], snap.get("rows") or [])
    except Exception:
        return False, "snapshot_error"


def verify_fb_message_sent(
    composer_text_after: str,
    prior_check_after: tuple[bool, str],
    message_text: str = "",
) -> bool:
    """
    Pure post-send delivery confirmation for Facebook Messenger:
    Confirmed iff the composer textbox cleared (<= 3 chars remaining) OR a new outbound bubble
    is now detected in the thread container. Prevents false INITIAL_SENT marks on stuck drafts!
    """
    rem = re.sub(r"\s+", " ", (composer_text_after or "").strip())
    if not rem or len(rem) <= 3:
        return True
    has_out, _ = prior_check_after
    if has_out:
        msg_prefix = re.sub(r"\s+", " ", (message_text or "").strip()).lower()[:24]
        if not msg_prefix or msg_prefix not in rem.lower():
            return True
    return False


def _read_fb_composer_text(box) -> str:
    try:
        return str(box.evaluate("el => (el.innerText || el.textContent || '')") or "").strip()
    except Exception:
        return ""


def try_send_messenger_from_page(page, message_text: str, live: bool, claim_fn=None) -> tuple[bool, str]:
    """Strictly looks for a real 'Message' button INSIDE div[role='main'] (never top navbar / floating icons)."""
    has_profile_msg_btn = page.evaluate("""() => {
      const main = document.querySelector('div[role="main"]');
      if (!main) return false;
      const btns = main.querySelectorAll('div[role="button"], a[role="button"]');
      for (const b of btns) {
        const txt = (b.innerText || '').trim().toLowerCase();
        const aria = (b.getAttribute('aria-label') || '').trim().toLowerCase();
        if (txt === 'message' || txt === 'send message' || aria === 'message' || aria === 'send message') {
          const rect = b.getBoundingClientRect();
          if (rect.width > 30 && rect.height > 20) return true;
        }
      }
      return false;
    }""")
    if not has_profile_msg_btn:
        return False, "no_profile_message_button"

    if not live:
        return True, "dry_run_profile_message_ready"

    btn_rect = page.evaluate("""() => {
      const main = document.querySelector('div[role="main"]');
      if (!main) return null;
      const btns = main.querySelectorAll('div[role="button"], a[role="button"]');
      for (const b of btns) {
        const txt = (b.innerText || '').trim().toLowerCase();
        const aria = (b.getAttribute('aria-label') || '').trim().toLowerCase();
        if (txt === 'message' || txt === 'send message' || aria === 'message' || aria === 'send message') {
          b.scrollIntoView({ block: 'center', behavior: 'instant' });
          const rect = b.getBoundingClientRect();
          if (rect.width > 30 && rect.height > 20) {
            return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
          }
        }
      }
      return null;
    }""")
    if not btn_rect:
        return False, "no_profile_message_button"
    # Close any open personal mini-chat popups BEFORE clicking Message so ONLY this Page's chat opens!
    close_floating_chat_popups(page)
    tx = btn_rect["x"] + btn_rect["width"] * random.uniform(0.28, 0.72)
    ty = btn_rect["y"] + btn_rect["height"] * random.uniform(0.28, 0.72)
    if not human_click_point(page, tx, ty):
        return False, "no_profile_message_button"

    page.wait_for_timeout(2800)
    dismiss_modals(page)

    box = page.locator('div[role="textbox"][contenteditable="true"]').last
    if box.count() == 0:
        return False, "messenger_composer_not_found"

    # Workmate-safe live browser guard: abort immediately if ANY prior outbound message exists in this chat!
    has_prior, prior_why = has_prior_fb_outbound(page, scope="popup")
    if has_prior:
        close_floating_chat_popups(page)
        return False, f"already_messaged_in_browser:{prior_why}"

    if claim_fn:
        claim_fn()

    if not human_click_locator(page, box, timeout_ms=4000):
        page.wait_for_timeout(random.randint(250, 550))
        if not human_click_locator(page, box, timeout_ms=3000):
            log_live("  [click_failed] composer click missed — skipping.")
            return False, "composer_click_failed"
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(300)
    human_type(page, message_text)
    page.wait_for_timeout(random.randint(450, 850))
    page.keyboard.press("Enter")
    page.wait_for_timeout(1800)
    after_txt = _read_fb_composer_text(box)
    after_prior = has_prior_fb_outbound(page, scope="popup")
    if not verify_fb_message_sent(after_txt, after_prior, message_text):
        page.keyboard.press("Enter")
        page.wait_for_timeout(1800)
        after_txt = _read_fb_composer_text(box)
        after_prior = has_prior_fb_outbound(page, scope="popup")
        if not verify_fb_message_sent(after_txt, after_prior, message_text):
            return False, "messenger_send_not_confirmed"
    return True, "messenger_sent"


def try_send_via_direct_thread(
    page, page_id: str, message_text: str, live: bool, claim_fn=None, expected_company: str = ""
) -> tuple[bool, str]:
    """Fallback: opens https://www.facebook.com/messages/t/<page_id> directly (works even when Page header hides Message)."""
    thread_url = f"https://www.facebook.com/messages/t/{page_id}"
    if not human_goto(page, thread_url, reason="direct_thread"):
        return False, "direct_thread_nav_failed"
    dismiss_modals(page)
    close_floating_chat_popups(page)

    if expected_company:
        ok_rec, rec_reason = verify_messenger_recipient(page, expected_company, page_id)
        if not ok_rec:
            return False, f"recipient_mismatch:{rec_reason}"

    body_low = ""
    try:
        body_low = (page.inner_text("body") or "")[:3000].lower()
    except Exception:
        pass
    blocked_phrases = (
        "you can't reply to this conversation",
        "cannot message this account",
        "isn't receiving messages",
        "this page isn't available",
        "couldn't find",
    )
    if any(p in body_low for p in blocked_phrases):
        return False, "direct_thread_closed"

    # Wait up to 12 seconds for Facebook Messenger React UI to mount the composer STRICTLY inside div[role="main"]
    box = page.locator('div[role="main"] div[role="textbox"][contenteditable="true"]').last
    try:
        box.wait_for(state="visible", timeout=12000)
    except Exception:
        return False, "direct_thread_no_composer"

    # Wait briefly for Messenger thread history to render, then abort if ANY prior outbound bubble exists!
    page.wait_for_timeout(1800)
    has_prior, prior_why = has_prior_fb_outbound(page, scope="main")
    if has_prior:
        return False, f"already_messaged_in_browser:{prior_why}"

    if not live:
        return True, "dry_run_direct_thread_ready"

    if claim_fn:
        claim_fn()

    if not human_click_locator(page, box, timeout_ms=4000):
        page.wait_for_timeout(random.randint(250, 550))
        if not human_click_locator(page, box, timeout_ms=3000):
            log_live("  [click_failed] direct-thread composer click missed — skipping.")
            return False, "composer_click_failed"
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(300)
    human_type(page, message_text)
    page.wait_for_timeout(random.randint(450, 850))
    page.keyboard.press("Enter")
    page.wait_for_timeout(1800)
    after_txt = _read_fb_composer_text(box)
    after_prior = has_prior_fb_outbound(page, scope="main")
    if not verify_fb_message_sent(after_txt, after_prior, message_text):
        page.keyboard.press("Enter")
        page.wait_for_timeout(1800)
        after_txt = _read_fb_composer_text(box)
        after_prior = has_prior_fb_outbound(page, scope="main")
        if not verify_fb_message_sent(after_txt, after_prior, message_text):
            return False, "direct_thread_send_not_confirmed"
    return True, "messenger_direct_sent"


def resolve_company_fb_page(page, company_name: str) -> str | None:
    """Searches Facebook Pages on the logged-in browser with strict multi-word freight disambiguation."""
    if is_junk_company_name(company_name):
        return None
    clean_name = re.sub(r"\s*\([^)]*\)", "", company_name or "").strip() or (company_name or "")
    low = clean_name.lower()
    queries = []
    if not any(w in low for w in ("cargo", "freight", "logistic", "forward", "shipping")):
        queries.append(f"{clean_name} cargo freight Philippines")
    queries.append(clean_name)

    for search_q in queries:
        # L2: type the query into Facebook's visible search box (falls back to search URL only if UI fails).
        human_search_facebook(page, search_q, surface="pages")
        try:
            page.wait_for_timeout(1200)
            human_dwell(page, 1.5, 3.2)
            human_scroll(page, steps=1, allow_scrollback=False)
            dismiss_modals(page)
        except Exception:
            pass

        best_url = page.evaluate("""(targetName) => {
      const stop = new Set(['inc', 'ltd', 'co.', 'corp', 'corporation', 'philippines', 'services', 'logistics', 'cargo', 'freight', 'forwarding', 'international', 'the', 'and']);
      const rawLower = (targetName || '').toLowerCase();
      let clean = '';
      for (const ch of rawLower) {
        clean += ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9')) ? ch : ' ';
      }
      const allWords = clean.split(' ').filter(w => w.length > 2);
      const specific = allWords.filter(w => !stop.has(w));
      const want = specific.length > 0 ? specific : allWords;
      const badPaths = ['/search/', '/groups/', '/posts/', '/photo', '/hashtag/', '/watch/', '/login', '/help/', '/policies/', '/messages/', '/notifications/', '/friends/', '/marketplace/', '/bookmarks/'];
      const links = document.querySelectorAll('a[href]');
      for (const a of links) {
        const raw = a.href || '';
        if (raw.indexOf('facebook.com/') === -1) continue;
        let href = raw;
        if (raw.indexOf('profile.php') !== -1) {
          const amp = raw.indexOf('&');
          href = amp !== -1 ? raw.slice(0, amp) : raw;
        } else {
          href = raw.split('?')[0];
        }
        if (href === 'https://www.facebook.com/' || href === 'https://www.facebook.com') continue;
        if (badPaths.some(p => href.indexOf(p) !== -1)) continue;
        const txt = (a.innerText || '').trim().toLowerCase();
        if (txt.length < 3) continue;
        let matches = 0;
        for (const w of want) {
          if (txt.indexOf(w) !== -1) matches++;
        }
        const needed = want.length >= 2 ? 2 : 1;
        if (matches >= needed) return href;
      }
      return null;
    }""", company_name)
        if best_url:
            return best_url
    return None


def run_chatter(cdp_url: str, api_base: str, max_dms: int, live: bool, jitter: bool = False) -> dict[str, Any]:
    run_id = f"fbchat-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    paused, p_src = is_automation_paused(api_base, channel="facebook")
    if paused and live:
        log_live(f"Global Pause active ({p_src}). Skipping live auto-chatter run.")
        return {"run_id": run_id, "status": "paused_global", "messages_drafted_or_sent": 0}
    if jitter and live:
        j_s = random.randint(15, 75)
        log_live(f"Human startup jitter: waiting {j_s}s before run_id={run_id}...")
        time.sleep(j_s)
    log_live(f"Starting FB Auto-Chatter run_id={run_id} (live={live}, max_dms={max_dms})")

    state = load_state()
    state.setdefault("contacted_forwarder_ids", [])
    state.setdefault("daily_dms", {})

    pause_until = state.get("account_pause_until")
    if pause_until:
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
                log_live(f"Account paused until {pause_until} due to prior checkpoint. Exiting safely.")
                return {"run_id": run_id, "status": "paused_cooldown", "checkpoint_hit": True}
        except Exception:
            pass

    today_key = datetime.now().strftime("%Y-%m-%d")
    sent_today = int(state["daily_dms"].get(today_key, 0))
    daily_cap = get_warmup_daily_cap(state)
    save_state(state)
    if live and sent_today >= daily_cap:
        log_live(f"Warm-up daily FB outreach cap reached ({sent_today}/{daily_cap}).")
        return {"run_id": run_id, "status": "daily_cap_reached", "messages_drafted_or_sent": 0}

    policy = get_automation_policy(api_base)
    one_shot_only = bool(policy.get("one_shot_outreach_only", True))
    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?sort_by=recent&limit=1000").json()

    # Pick uncontacted Facebook/local leads, prioritizing Airfreight-capable leads FIRST!
    contacted_ids = (
        set(state["contacted_forwarder_ids"])
        | set(state.get("skipped_no_message_ids") or [])
        | set(state.get("skipped_unreachable_ids") or [])
    )
    reach_map = state.get("fb_reachability") or {}

    def _reach_state(f: dict[str, Any]) -> bool | None:
        key = (f.get("website_url") or "").strip().lower().split("?")[0].rstrip("/")
        info = reach_map.get(key)
        if not info:
            return None
        return bool(info.get("reachable"))

    eligible = []
    for f in all_fwds:
        if f["id"] in contacted_ids or f.get("last_contacted_at"):
            continue
        if f.get("fb_verified_freight") is False:
            continue
        if f["state"] in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "DISQUALIFIED", "DISQUALIFIED_HARD"):
            continue
        if is_junk_company_name(f.get("company_name") or ""):
            continue
        wurl = (f.get("website_url") or "").strip().lower()
        is_fb = "facebook.com" in wurl
        is_blank_local = (not wurl) and len((f.get("company_name") or "").strip()) >= 4
        if is_fb or is_blank_local:
            # Known no-button Pages do not get DM target slots (WA/Viber contacts stay in WA queue).
            if _reach_state(f) is False:
                continue
            eligible.append(f)

    def _air_priority(f: dict[str, Any]) -> tuple[int, int, int]:
        modes = (f.get("service_modes") or "").lower()
        blob = f"{f.get('company_name', '')} {f.get('notes', '')}".lower()
        has_air = ("air" in modes) or ("airfreight" in blob) or ("air freight" in blob) or ("air cargo" in blob)
        has_fb_id = bool(f.get("fb_page_id") or ("profile.php?id=" in (f.get("website_url") or "").lower()))
        reach = _reach_state(f)
        reach_rank = 0 if reach is True else (2 if reach is False else 1)
        return (reach_rank, 0 if has_air else 1, 0 if has_fb_id else 1)

    eligible.sort(key=_air_priority)
    # Ask Qwen 3.8 Flash AI Lead Judge to prioritize the strongest PH forwarders first (only when >= 2 candidates)
    if len(eligible) >= 2:
        try:
            cand_pool = eligible[:12]
            rr = client.post(
                "/api/discovery/ai-rank-leads",
                json={"channel": "facebook", "candidate_ids": [f["id"] for f in cand_pool], "limit": max_dms + 2},
            )
            if rr.status_code == 200:
                rj = rr.json()
                ranked_ids = rj.get("ranked_ids") or []
                if ranked_ids:
                    by_id = {f["id"]: f for f in eligible}
                    reordered = [by_id[i] for i in ranked_ids if i in by_id]
                    tail = [f for f in eligible if f["id"] not in set(ranked_ids)]
                    eligible = reordered + tail
                    if reordered:
                        log_live(f"[AI-JUDGE] ({rj.get('source')}) Top FB pick: {reordered[0]['company_name']} — {rj.get('top_reason', '')}")
        except Exception:
            pass
    # Allow inspecting up to max_dms + 2 backup targets if an early page has no Message button
    targets = eligible[: max_dms + 2]

    log_live(f"Found {len(targets)} uncontacted Facebook forwarders to engage (warm-up cap {sent_today}/{daily_cap}).")
    if not targets:
        client.close()
        return {"run_id": run_id, "status": "no_targets", "messages_drafted_or_sent": 0}

    sent_count = 0
    checkpoint_hit = False
    stealth_triggered = False
    findings: list[str] = []
    errors: list[str] = []
    pacer = HumanSessionPacer(max_actions=12, session_min_s=240.0, session_max_s=540.0, log_fn=log_live)
    rate_card_stats: dict[str, int] = {
        "rate_card_candidates": 0,
        "photos_opened": 0,
        "rate_cards_downloaded": 0,
        "rate_cards_ocr_ok": 0,
        "rates_parsed": 0,
        "skipped": 0,
    }
    rate_card_budget = fb_media.new_scan_budget()

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        # Respect FREIGHT_DISABLE_WARMUP=1 / disable_warmup (start immediately with zero idle feed browse)
        skip_warmup = bool(state.get("disable_warmup") or os.environ.get("FREIGHT_DISABLE_WARMUP") == "1")
        if live and not skip_warmup:
            log_live("Running bounded human Facebook warm-up browse (12-18s)...")
            human_warmup_browse(page)

        for idx, fwd in enumerate(targets):
            if sent_count >= max_dms:
                break
            if live and (sent_today + sent_count) >= daily_cap:
                log_live(f"Reached daily FB DM cap ({daily_cap}) for today. Stopping cleanly.")
                break
            if not pacer.can_act():
                log_live(
                    f"  [PACING] Action/session budget reached ({pacer.actions} actions, {pacer.elapsed_s():.0f}s) — stopping cleanly."
                )
                break
            pacer.note_action()

            fid = fwd["id"]
            cname = fwd["company_name"]
            url = (fwd.get("website_url") or "").strip()

            # DB-backed cross-channel duplicate guard (retire permanently so #84 never loops!)
            try:
                cc = client.get(f"/api/forwarders/{fid}/can-contact")
                if cc.status_code == 200 and not cc.json().get("can_contact", True):
                    reason = cc.json().get("reason", "duplicate")
                    log_live(f"  [DUPLICATE GUARD — RETIRED] Skipping {cname} (#{fid}): {reason}")
                    findings.append(f"Retired duplicate {cname}: {reason}")
                    _patch_fb_proof(client, fid, "DUPLICATE_SKIPPED", f"Cross-channel duplicate guard: {reason}")
                    if live:
                        unr = state.setdefault("skipped_unreachable_ids", [])
                        if fid not in unr:
                            unr.append(fid)
                            save_state(state)
                    continue
            except Exception:
                pass

            # Generate a freshly paraphrased, similarity-checked 2-step Messenger opener via Qwen 3.8 Flash!
            dm_text = None
            draft_style = "fallback"
            draft_sim = 0.0
            try:
                dr = client.post(f"/api/forwarders/{fid}/assisted-draft?channel=facebook")
                if dr.status_code == 200:
                    dj = dr.json()
                    cand = (dj.get("message_text") or "").strip()
                    if cand and "inspection" not in cand.lower():
                        dm_text = cand[:1100]
                        draft_style = dj.get("style_used") or "qwen"
                        draft_sim = float(dj.get("similarity_score") or 0.0)
                        log_live(
                            f"  Drafted unique msg for {cname} (style={draft_style}, sim={draft_sim:.2f}, attempts={dj.get('attempts')})"
                        )
            except Exception:
                pass
            if not dm_text:
                dm_text = STAGE1_DM_VARIANTS[idx % len(STAGE1_DM_VARIANTS)]

            log_live(f"[{idx + 1}/{len(targets)}] Targeting {cname}: {url or '(blank URL — will search FB Pages)'}")
            try:
                # If URL is blank or only a generic group root (no /posts/), resolve the forwarder's actual FB Page first!
                is_group_root = (not url) or (
                    ("/groups/" in url.lower()) and ("/posts/" not in url.lower()) and ("/permalink/" not in url.lower())
                )
                if is_group_root:
                    log_live(f"  Searching Facebook Pages for '{cname}'...")
                    resolved = resolve_company_fb_page(page, cname)
                    guard_reason = fb_stealth_guard.guard_page(
                        page, api_base=api_base, job="fb_auto_chatter", log_fn=log_live
                    )
                    if guard_reason:
                        stealth_triggered = True
                        checkpoint_hit = True
                        break
                    if resolved:
                        log_live(f"  Resolved FB Page: {resolved}")
                        url = resolved
                        try:
                            client.patch(f"/api/forwarders/{fid}", json={"website_url": resolved})
                        except Exception:
                            pass
                    elif not url:
                        log_live(f"  [SKIP] {cname}: could not find a matching Facebook Page — marking unreachable.")
                        findings.append(f"Skipped {cname}: no_fb_page_found")
                        _patch_fb_proof(client, fid, "NO_FB_PAGE_URL", "No Facebook Page URL on record and FB Page search found no match")
                        if live:
                            unr = state.setdefault("skipped_unreachable_ids", [])
                            if fid not in unr:
                                unr.append(fid)
                                save_state(state)
                        continue

                if not human_goto(page, url, reason="fb_auto_chatter_target"):
                    log_live(f"  [NAV_FAILED] {cname}: could not open {url} — skipping.")
                    errors.append(f"nav failed for {cname}: {url}")
                    continue
                dismiss_modals(page)

                guard_reason = fb_stealth_guard.guard_page(
                    page, api_base=api_base, job="fb_auto_chatter", log_fn=log_live
                )
                if guard_reason:
                    stealth_triggered = True
                    checkpoint_hit = True
                    break
                if detect_checkpoint(page):
                    checkpoint_hit = True
                    break

                # Human-like dwell & read of Page Intro/Posts BEFORE deciding to message
                human_read_page(page, min_s=4.0, max_s=8.0)

                # Mandatory Freight Page Relevance Verification (prevents messaging duty-free / non-PH lookalikes!)
                if "/groups/" not in url.lower():
                    is_freight, verify_reason, detected_modes = verify_freight_page(page, cname)
                    if not is_freight:
                        log_live(f"  [REJECTED LOOKALIKE — DISQUALIFIED_HARD] {cname}: {verify_reason} — retiring permanently!")
                        try:
                            client.patch(
                                f"/api/forwarders/{fid}",
                                json={
                                    "fb_verified_freight": False,
                                    "state": "DISQUALIFIED_HARD",
                                    "fb_outreach_status": "NON_FREIGHT_REJECTED",
                                    "fb_outreach_reason": f"Auto-disqualified lookalike/non-PH page: {verify_reason}",
                                },
                            )
                        except Exception:
                            pass
                        if live:
                            unr = state.setdefault("skipped_unreachable_ids", [])
                            if fid not in unr:
                                unr.append(fid)
                                save_state(state)
                        findings.append(f"Disqualified irrelevant page {cname}: {verify_reason}")
                        continue
                    log_live(f"  Verified China-PH freight page ({verify_reason}, modes={detected_modes or 'general'})")
                else:
                    detected_modes = ""

                # Deep-scrape visible Email / WhatsApp / Viber / Phone (+63/+86) / WeChat + About tab + Pinned/Recent Posts!
                # Runs BEFORE dead-page / Message button check so WA/Viber/Posted Rates are ALWAYS captured!
                scraped = scrape_fb_page_contacts_deep(page, url, check_about_tab=("/groups/" not in url.lower()))
                resolved_page_id = extract_page_numeric_id(page, url) or fwd.get("fb_page_id")
                patch_payload: dict[str, Any] = {}
                if scraped.get("primary_email") and not fwd.get("primary_email"):
                    patch_payload["primary_email"] = scraped["primary_email"]
                if scraped.get("whatsapp_number") and not fwd.get("whatsapp_number"):
                    patch_payload["whatsapp_number"] = scraped["whatsapp_number"]
                if scraped.get("viber_number") and not fwd.get("viber_number"):
                    patch_payload["viber_number"] = scraped["viber_number"]
                if scraped.get("wechat_id") and not fwd.get("wechat_id"):
                    patch_payload["wechat_id"] = scraped["wechat_id"]
                if scraped.get("phone_numbers"):
                    patch_payload["phone_numbers"] = scraped["phone_numbers"]
                if resolved_page_id and not fwd.get("fb_page_id"):
                    patch_payload["fb_page_id"] = resolved_page_id
                if detected_modes and not fwd.get("service_modes"):
                    patch_payload["service_modes"] = detected_modes
                if "/groups/" not in url.lower() and fwd.get("fb_verified_freight") is None:
                    patch_payload["fb_verified_freight"] = True
                merged_contacts = {
                    "whatsapp_number": patch_payload.get("whatsapp_number") or fwd.get("whatsapp_number"),
                    "viber_number": patch_payload.get("viber_number") or fwd.get("viber_number"),
                    "phone_numbers": patch_payload.get("phone_numbers") or fwd.get("phone_numbers") or [],
                    "wechat_id": patch_payload.get("wechat_id") or fwd.get("wechat_id"),
                }
                contact_summary = format_contact_summary(merged_contacts)
                if patch_payload:
                    try:
                        client.patch(f"/api/forwarders/{fid}", json=patch_payload)
                        log_live(f"  Updated FB profile contacts/meta: {patch_payload}")
                    except Exception:
                        pass

                # If pinned/recent posts show public Air/kg or LCL/CBM rates, parse immediately into DB!
                posted_rates = (scraped.get("posted_rate_snippet") or "").strip()
                if posted_rates:
                    try:
                        pr = client.post(
                            f"/api/forwarders/{fid}/paste-reply",
                            data={"channel": "facebook", "reply_text": posted_rates[:2500], "auto_respond": "false"},
                            timeout=35.0,
                        )
                        if pr.status_code == 200:
                            log_live(f"  [POSTED RATES PARSED] Extracted public Page rates for {cname} (state={pr.json().get('state')})")
                    except Exception:
                        pass

                # Public Page/group/post rate-card photos (quote-only scan; never blocks DM send on failure).
                if fb_media.rate_card_scan_enabled():
                    try:
                        low_u = url.lower()
                        if "/groups/" in low_u:
                            rc_scope, rc_kind = "group", "fb_group_photo"
                        elif "/posts/" in low_u or "/permalink/" in low_u or "/photo" in low_u:
                            rc_scope, rc_kind = "post", "fb_post_photo"
                        else:
                            rc_scope, rc_kind = "page", "fb_page_photo"
                        rc_res = fb_media.scan_rate_cards_on_page(
                            page,
                            client,
                            fid,
                            cname,
                            scope=rc_scope,
                            max_photos=4,
                            stats=rate_card_stats,
                            run_budget=rate_card_budget,
                            log_fn=log_live,
                            source_kind=rc_kind,
                            source_url=url,
                            time_budget_s=22.0,
                            page_health=lambda p: fb_stealth_guard.check_page_health(p),
                        )
                        if rc_res.get("reason") == "scan_disabled":
                            log_live(f"  [RATE CARD] {cname} scan skipped: endpoint flag off.")
                        if str(rc_res.get("reason") or "").startswith("stealth_guard:"):
                            guard_reason = fb_stealth_guard.guard_page(
                                page, api_base=api_base, job="fb_auto_chatter", log_fn=log_live
                            )
                            if guard_reason:
                                stealth_triggered = True
                                checkpoint_hit = True
                                break
                    except Exception as exc:
                        log_live(f"  [RATE CARD] {cname} scan error (continuing DM flow): {exc}")

                # Natural micro-break chance / breather every few pageviews (bounded; pacer caps actions).
                pacer.after_page(page)

                # Dead Page / Stale Activity Vetting (>90 days without a post -> skip wasting DM slot)
                if "/groups/" not in url.lower():
                    is_active, act_reason = check_fb_page_activity(page, max_age_days=90)
                    if not is_active:
                        log_live(f"  [SKIP STALE PAGE] {cname}: {act_reason} — skipping DM slot.")
                        _patch_fb_proof(client, fid, "STALE_INACTIVE_PAGE", f"Skipped inactive FB page: {act_reason}")
                        if live:
                            unr = state.setdefault("skipped_unreachable_ids", [])
                            if fid not in unr:
                                unr.append(fid)
                                save_state(state)
                        findings.append(f"Skipped stale page {cname}: {act_reason}")
                        continue

                claimed_this_target = False

                def _claim_now() -> None:
                    nonlocal claimed_this_target
                    claimed_this_target = True
                    if live and fid not in state["contacted_forwarder_ids"]:
                        state["contacted_forwarder_ids"].append(fid)
                        save_state(state)

                def _record_browser_already_contacted(reason_tag: str) -> None:
                    if fid not in state["contacted_forwarder_ids"]:
                        state["contacted_forwarder_ids"].append(fid)
                        save_state(state)
                    _patch_fb_proof(client, fid, "ALREADY_IN_MESSENGER", f"Existing Messenger thread detected ({reason_tag})")
                    try:
                        cur_u = page.url or ""
                        tm_i = THREAD_ID_RE.search(cur_u)
                        client.post(
                            f"/api/forwarders/{fid}/mark-already-contacted",
                            json={
                                "reason": reason_tag,
                                "fb_page_id": resolved_page_id,
                                "fb_thread_id": tm_i.group(1) if tm_i else resolved_page_id,
                                "channel": "facebook",
                            },
                        )
                    except Exception:
                        pass

                ok_out, out_reason = validate_outbound_reply(dm_text, cname, "")
                if not ok_out:
                    log_live(f"  [BLOCKED_BY_SANITY_GATE] {cname}: {out_reason} — skipping DM.")
                    findings.append(f"Blocked {cname}: {out_reason}")
                    continue

                # 1. Try real profile Message button inside div[role="main"] first
                ok, detail = try_send_messenger_from_page(page, dm_text, live=live, claim_fn=_claim_now)
                used_text = dm_text
                if detail.startswith("already_messaged_in_browser"):
                    log_live(f"  [SKIP ALREADY_MESSAGED_IN_BROWSER] {cname}: {detail} — protecting shared account!")
                    findings.append(f"Skipped {cname}: {detail}")
                    _record_browser_already_contacted(detail)
                    continue

                # 2. Fallback: direct Messenger thread URL facebook.com/messages/t/<page_id>
                if not ok and not claimed_this_target and ("/groups/" not in url.lower()):
                    if resolved_page_id:
                        log_live(f"  No header Message button — trying direct thread messages/t/{resolved_page_id}...")
                        ok, detail = try_send_via_direct_thread(
                            page, resolved_page_id, dm_text, live=live, claim_fn=_claim_now, expected_company=cname
                        )
                        used_text = dm_text
                        guard_reason = fb_stealth_guard.guard_page(
                            page, api_base=api_base, job="fb_auto_chatter", log_fn=log_live
                        )
                        if guard_reason:
                            stealth_triggered = True
                            checkpoint_hit = True
                            break
                        if detect_checkpoint(page):
                            checkpoint_hit = True
                            break
                        if detail.startswith("already_messaged_in_browser"):
                            log_live(f"  [SKIP ALREADY_MESSAGED_IN_BROWSER] {cname}: {detail} — protecting shared account!")
                            findings.append(f"Skipped {cname}: {detail}")
                            _record_browser_already_contacted(detail)
                            continue

                # 3. Public post comments permanently disabled (zero spam — WA/Viber handoff handles no-DM pages!)

                if ok:
                    sent_count += 1
                    # Capture exact numeric Messenger thread_id from URL for 100% accurate Watcher matching!
                    cur_url = page.url or ""
                    tm = re.search(r"/messages/t/(\d+)", cur_url)
                    thread_id = tm.group(1) if tm else resolved_page_id
                    if thread_id:
                        try:
                            client.patch(f"/api/forwarders/{fid}", json={"fb_thread_id": thread_id})
                        except Exception:
                            pass

                    if live:
                        reset_channel_streak("facebook")
                        state["daily_dms"][today_key] = sent_today + sent_count
                        save_state(state)
                        _patch_fb_proof(client, fid, "SENT_VERIFIED", f"Verified sent bubble in Messenger DOM ({detail}, thread={thread_id})")
                        client.post(
                            f"/api/forwarders/{fid}/mark-assisted-sent",
                            data={"channel": "facebook", "body": used_text},
                        )
                        c_tag = f" | {contact_summary}" if contact_summary else ""
                        log_live(f"  [SENT LIVE] {cname} ({detail}, thread={thread_id}){c_tag} -> marked INITIAL_SENT!")
                        if idx < len(targets) - 1:
                            log_live("  Taking active human break (45-115s) before next forwarder...")
                            wait_s = human_between_dm_break(page, 45, 115)
                            log_live(f"  Break complete ({wait_s}s).")
                    else:
                        log_live(f"  [DRY-RUN READY] {cname} ({detail}, style={draft_style}, sim={draft_sim:.2f})")
                        findings.append(f"[DRY-RUN] {cname}: ready via {detail} (style={draft_style})")
                else:
                    obs_status, obs_reason = _inspect_fb_page_obstruction(page, detail)
                    proof_shot = _save_fb_proof_screenshot(page, fid) if live else None
                    if merged_contacts.get("whatsapp_number") and obs_status in ("NO_MESSAGE_BUTTON", "NON_FRIEND_RESTRICTED"):
                        obs_reason = (
                            f"Saved {contact_summary} — routed to WhatsApp Web queue | {obs_reason}"
                        )
                        log_live(f"  [WA_HANDOFF_READY] {cname}: {contact_summary} -> queued for WhatsApp Web outreach.")
                    if proof_shot:
                        obs_reason = f"{obs_reason} | proof={Path(proof_shot).name}"
                    _patch_fb_proof(client, fid, obs_status, obs_reason)
                    if live:
                        record_flight_event(
                            channel="facebook",
                            job="fb_auto_chatter",
                            event=obs_status.lower(),
                            detail=obs_reason,
                            page=page,
                            forwarder_id=fid,
                            company_name=cname,
                            url=url,
                            api_base=api_base,
                        )
                    log_live(f"  [SKIP] {cname}: {obs_status} — {obs_reason}")
                    if contact_summary:
                        log_live(f"  [CONTACTS SAVED NO-DM] {cname}: {contact_summary}")
                    findings.append(f"Skipped {cname}: {obs_status} ({detail})")
                    if live and detail in (
                        "no_profile_message_button",
                        "messenger_composer_not_found",
                        "direct_thread_closed",
                        "direct_thread_no_composer",
                        "no_comment_box",
                    ):
                        sk = state.setdefault("skipped_unreachable_ids", [])
                        if fid not in sk:
                            sk.append(fid)
                            save_state(state)
                            log_live(f"  Marked #{fid} {cname} in skipped_unreachable_ids so next run moves to fresh FB leads.")
            except Exception as exc:
                errors.append(f"{cname}: {exc}")
                log_live(f"  [ERROR] {cname}: {exc}")

        if not checkpoint_hit:
            human_return_home(page, scroll_once=True)
            log_live("Returned Chrome to Facebook Home Feed cleanly.")

    if checkpoint_hit:
        record_flight_event(
            channel="facebook",
            job="fb_auto_chatter",
            event="checkpoint",
            detail="Facebook checkpoint/login wall detected — pause engaged",
            api_base=api_base,
        )
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        state["account_pause_until"] = pause_dt
        save_state(state)
        log_live(f"CHECKPOINT DETECTED — paused account until {pause_dt}")
        if not stealth_triggered:
            send_telegram_alert(
                api_base,
                "FACEBOOK CHECKPOINT DETECTED — 24h PAUSE",
                f"Auto-Chatter hit a Facebook checkpoint/login wall. Paused until {pause_dt}. Please verify Chrome manually.",
            )

    report = {
        "run_id": run_id,
        "mode": "fb_auto_chatter",
        "dry_run": not live,
        "forwarders_saved": 0,
        "messages_drafted_or_sent": sent_count,
        "checkpoint_hit": checkpoint_hit,
        "rate_card_stats": rate_card_stats,
        "findings": findings or [f"{'Sent' if live else 'Dry-run verified'} {sent_count} Facebook inquiries."],
        "errors": errors,
        "status": "checkpoint_paused" if checkpoint_hit else "completed",
    }
    try:
        client.post("/api/discovery/fb-subagent-report", json=report)
        log_live(f"FB Auto-Chatter complete! ({sent_count} {'sent' if live else 'dry-run checked'})")
    finally:
        client.close()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Facebook Auto-Chatter for Harvested Freight Leads")
    parser.add_argument("--cdp", default="http://127.0.0.1:9222")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--max-dms", type=int, default=3)
    parser.add_argument("--live", action="store_true", help="Actually send messages/comments (default: dry-run)")
    parser.add_argument("--jitter", action="store_true", help="Add 15-75s human startup jitter (recommended for cron)")
    args = parser.parse_args()
    with fb_browser_lock("fb_auto_chatter", wait_seconds=10) as acquired:
        if not acquired:
            owner = current_lock_owner() or {}
            log_live(f"Skipped: Chrome CDP is currently busy with '{owner.get('job', 'another job')}' (PID {owner.get('pid')}).")
            return
        run_chatter(args.cdp, args.api, args.max_dms, args.live, jitter=args.jitter)


if __name__ == "__main__":
    main()
