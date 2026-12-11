"""
Permanent Facebook Auto-Chatter for Harvested Leads (CDP 127.0.0.1:9222 -> FreightAgent PH :8000)
Takes uncontacted Facebook forwarders from FreightAgent PH, opens their post/profile on the
logged-in Chrome CDP browser, sends a rotated Stage-1 inquiry via Messenger (or Comment fallback),
logs the sent message to FreightAgent PH, and strictly enforces daily caps + checkpoint auto-brake.
"""
import argparse
import json
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright
from fb_lock import current_lock_owner, fb_browser_lock
from fb_human import (
    get_warmup_daily_cap,
    human_between_dm_break,
    human_click_locator,
    human_click_point,
    human_read_page,
    human_return_home,
    human_type,
    human_warmup_browse,
    verify_freight_page,
)
from fb_safety import (
    close_floating_chat_popups,
    is_automation_paused,
    is_junk_company_name,
    send_telegram_alert,
    validate_outbound_reply,
    verify_messenger_recipient,
)

THREAD_ID_RE = re.compile(r"/messages/t/(\d+)")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PH_PHONE_RE = re.compile(r"(?:\+?63[\s\-]?9\d{2}[\s\-]?\d{3}[\s\-]?\d{4}|09\d{2}[\s\-]?\d{3}[\s\-]?\d{4})")
WECHAT_RE = re.compile(r"(?:wechat|wx|vx|微信)[:：\s]*([A-Za-z0-9_\-]{4,30})", re.IGNORECASE)
PROFILE_ID_RE = re.compile(r"profile\.php\?id=(\d+)")

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
STATE_FILE = DATA_DIR / "fb_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "fb_harvester_live.log"

STAGE1_DM_VARIANTS = [
    (
        "Hi po! We're looking for a China-to-PH airfreight, LCL, and FCL DDP forwarder for regular shipments "
        "of unbranded lighting fixtures (no batteries, liquids, or chemicals). Our China supplier delivers "
        "to your China warehouse for DDP delivery to our Philippines warehouse. May we ask for your "
        "airfreight rate/kg + volumetric divisor, LCL rate/CBM (pro-rata?), FCL 20ft/40ft if offered, "
        "weekly container schedule & transit days, fragile tape labeling, and if COD (delivery first before payment) is available?"
    ),
    (
        "Hello po! Sourcing a reliable China to Philippines DDP air & sea cargo (LCL/FCL) forwarder — "
        "our China supplier drops off at your China warehouse then DDP delivery to our Manila warehouse. "
        "Cargo is unbranded lighting fixtures (non-hazmat: no chemicals, batteries, or liquids). "
        "Could you share your air weight/volumetric rate, LCL per CBM pro-rata rate, weekly departures & transit days, "
        "fragile sticker/tape handling, and COD payment terms?"
    ),
    (
        "Good day! We regularly import unbranded lighting fixtures (non-hazmat) from China to our Philippines warehouse. "
        "Supplier drops off at your China warehouse; looking for DDP door-to-door airfreight & LCL/FCL rates: "
        "rate/kg (actual vs volumetric), LCL rate/CBM (pro-rata?), containers per week & transit days, "
        "fragile tape labeling, and if delivery-first-before-payment (COD) is possible. Thanks!"
    ),
]

STAGE1_COMMENT_VARIANTS = [
    "Hi po, interested in China to PH airfreight & LCL DDP for unbranded lighting fixtures (non-hazmat). May we get your rate/kg, CBM pro-rata rate, transit days, and fragile tape details? Please PM rate card po.",
    "Hello po! Looking for China to PH DDP airfreight/LCL/FCL for unbranded lighting fixtures (no battery/liquid). Pwede po makahingi ng rate per kg/CBM, transit days, at fragile tape handling? Thanks po!",
]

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
    try:
        page.evaluate("""() => {
          for (const btn of document.querySelectorAll('div[role="button"], button')) {
            const t = (btn.innerText || '').trim().toLowerCase();
            if (t === 'dismiss' || t === 'not now') btn.click();
          }
        }""")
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

    if claim_fn:
        claim_fn()

    if not human_click_locator(page, box, timeout_ms=4000):
        box.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(300)
    human_type(page, message_text)
    page.wait_for_timeout(random.randint(450, 850))
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    return True, "messenger_sent"


def try_send_via_direct_thread(
    page, page_id: str, message_text: str, live: bool, claim_fn=None, expected_company: str = ""
) -> tuple[bool, str]:
    """Fallback: opens https://www.facebook.com/messages/t/<page_id> directly (works even when Page header hides Message)."""
    thread_url = f"https://www.facebook.com/messages/t/{page_id}"
    page.goto(thread_url, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(2500)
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

    if not live:
        return True, "dry_run_direct_thread_ready"

    if claim_fn:
        claim_fn()

    if not human_click_locator(page, box, timeout_ms=4000):
        box.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(300)
    human_type(page, message_text)
    page.wait_for_timeout(random.randint(450, 850))
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    return True, "messenger_direct_sent"


def try_comment_on_post(page, comment_text: str, live: bool, claim_fn=None) -> tuple[bool, str]:
    """Fallback: leaves a polite Stage-1 inquiry comment on a specific FB Group post permalink."""
    box = page.locator('div[role="main"] div[role="textbox"][contenteditable="true"]').first
    if box.count() == 0:
        btn = page.locator('div[role="main"] div[role="button"]:has-text("Comment")').first
        if btn.count() > 0 and live:
            btn.click()
            page.wait_for_timeout(1500)
        box = page.locator('div[role="main"] div[role="textbox"][contenteditable="true"]').first
    if box.count() == 0:
        return False, "no_comment_box"

    if not live:
        return True, "dry_run_comment_ready"

    if claim_fn:
        claim_fn()

    box.click()
    page.wait_for_timeout(600)
    human_type(page, comment_text)
    page.wait_for_timeout(random.randint(450, 800))
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    return True, "comment_sent"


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
        qs = str(httpx.QueryParams({"q": search_q}))
        search_url = f"https://www.facebook.com/search/pages/?{qs}"
        page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3200)
        dismiss_modals(page)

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

    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?sort_by=recent&limit=200").json()

    # Pick uncontacted Facebook/local leads, prioritizing Airfreight-capable leads FIRST!
    contacted_ids = set(state["contacted_forwarder_ids"]) | set(state.get("skipped_no_message_ids") or [])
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
            eligible.append(f)

    def _air_priority(f: dict[str, Any]) -> tuple[int, int]:
        modes = (f.get("service_modes") or "").lower()
        blob = f"{f.get('company_name', '')} {f.get('notes', '')}".lower()
        has_air = ("air" in modes) or ("airfreight" in blob) or ("air freight" in blob) or ("air cargo" in blob)
        has_fb_id = bool(f.get("fb_page_id") or ("profile.php?id=" in (f.get("website_url") or "").lower()))
        return (0 if has_air else 1, 0 if has_fb_id else 1)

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
    findings: list[str] = []
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        # Bounded organic human warm-up browse before opening targets
        if live:
            log_live("Running bounded human Facebook warm-up browse (12-18s)...")
            human_warmup_browse(page)

        for idx, fwd in enumerate(targets):
            if sent_count >= max_dms:
                break
            if live and (sent_today + sent_count) >= daily_cap:
                log_live(f"Reached warm-up daily DM cap ({daily_cap}) for today. Stopping cleanly.")
                break

            fid = fwd["id"]
            cname = fwd["company_name"]
            url = (fwd.get("website_url") or "").strip()

            # DB-backed cross-channel duplicate guard (even if state JSON was reset)
            try:
                cc = client.get(f"/api/forwarders/{fid}/can-contact")
                if cc.status_code == 200 and not cc.json().get("can_contact", True):
                    reason = cc.json().get("reason", "duplicate")
                    log_live(f"  [DUPLICATE GUARD] Skipping {cname} (#{fid}): {reason}")
                    findings.append(f"Skipped {cname}: {reason}")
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
            cmt_text = STAGE1_COMMENT_VARIANTS[idx % len(STAGE1_COMMENT_VARIANTS)]

            log_live(f"[{idx + 1}/{len(targets)}] Targeting {cname}: {url or '(blank URL — will search FB Pages)'}")
            try:
                # If URL is blank or only a generic group root (no /posts/), resolve the forwarder's actual FB Page first!
                is_group_root = (not url) or (
                    ("/groups/" in url.lower()) and ("/posts/" not in url.lower()) and ("/permalink/" not in url.lower())
                )
                if is_group_root:
                    log_live(f"  Searching Facebook Pages for '{cname}'...")
                    resolved = resolve_company_fb_page(page, cname)
                    if resolved:
                        log_live(f"  Resolved FB Page: {resolved}")
                        url = resolved
                        try:
                            client.patch(f"/api/forwarders/{fid}", json={"website_url": resolved})
                        except Exception:
                            pass
                    elif not url:
                        log_live(f"  [SKIP] {cname}: could not find a matching Facebook Page.")
                        findings.append(f"Skipped {cname}: no_fb_page_found")
                        continue

                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(3000)
                dismiss_modals(page)

                if detect_checkpoint(page):
                    checkpoint_hit = True
                    break

                # Human-like dwell & read of Page Intro/Posts BEFORE deciding to message
                human_read_page(page, min_s=4.0, max_s=8.0)

                # Mandatory Freight Page Relevance Verification (prevents messaging watch stores / non-freight lookalikes!)
                if "/groups/" not in url.lower():
                    is_freight, verify_reason, detected_modes = verify_freight_page(page, cname)
                    if not is_freight:
                        log_live(f"  [REJECTED LOOKALIKE] {cname}: {verify_reason} — will NOT message!")
                        try:
                            client.patch(f"/api/forwarders/{fid}", json={"fb_verified_freight": False})
                        except Exception:
                            pass
                        findings.append(f"Rejected irrelevant page {cname}: {verify_reason}")
                        continue
                    log_live(f"  Verified China-PH freight page ({verify_reason}, modes={detected_modes or 'general'})")
                else:
                    detected_modes = ""

                # Auto-scrape any visible Email / WhatsApp / WeChat + numeric page_id from Page Intro!
                scraped = scrape_page_contacts(page)
                resolved_page_id = extract_page_numeric_id(page, url) or fwd.get("fb_page_id")
                patch_payload: dict[str, Any] = {}
                if scraped.get("primary_email") and not fwd.get("primary_email"):
                    patch_payload["primary_email"] = scraped["primary_email"]
                if scraped.get("whatsapp_number") and not fwd.get("whatsapp_number"):
                    patch_payload["whatsapp_number"] = scraped["whatsapp_number"]
                if scraped.get("wechat_id") and not fwd.get("wechat_id"):
                    patch_payload["wechat_id"] = scraped["wechat_id"]
                if resolved_page_id and not fwd.get("fb_page_id"):
                    patch_payload["fb_page_id"] = resolved_page_id
                if detected_modes and not fwd.get("service_modes"):
                    patch_payload["service_modes"] = detected_modes
                if "/groups/" not in url.lower() and fwd.get("fb_verified_freight") is None:
                    patch_payload["fb_verified_freight"] = True
                if patch_payload:
                    try:
                        client.patch(f"/api/forwarders/{fid}", json=patch_payload)
                        log_live(f"  Updated FB profile metadata: {patch_payload}")
                    except Exception:
                        pass

                def _claim_now() -> None:
                    if live and fid not in state["contacted_forwarder_ids"]:
                        state["contacted_forwarder_ids"].append(fid)
                        save_state(state)

                ok_out, out_reason = validate_outbound_reply(dm_text, cname, "")
                if not ok_out:
                    log_live(f"  [BLOCKED_BY_SANITY_GATE] {cname}: {out_reason} — skipping DM.")
                    findings.append(f"Blocked {cname}: {out_reason}")
                    continue

                # 1. Try real profile Message button inside div[role="main"] first
                ok, detail = try_send_messenger_from_page(page, dm_text, live=live, claim_fn=_claim_now)
                used_text = dm_text

                # 2. Fallback: direct Messenger thread URL facebook.com/messages/t/<page_id>
                if not ok and ("/groups/" not in url.lower()):
                    if resolved_page_id:
                        log_live(f"  No header Message button — trying direct thread messages/t/{resolved_page_id}...")
                        ok, detail = try_send_via_direct_thread(
                            page, resolved_page_id, dm_text, live=live, claim_fn=_claim_now, expected_company=cname
                        )
                        used_text = dm_text
                        if detect_checkpoint(page):
                            checkpoint_hit = True
                            break

                # 3. Only fallback to commenting if it's an actual specific post permalink (never comment randomly on group feed!)
                if not ok and ("/posts/" in url.lower() or "/permalink/" in url.lower()):
                    ok, detail = try_comment_on_post(page, cmt_text, live=live, claim_fn=_claim_now)
                    used_text = cmt_text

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
                        state["daily_dms"][today_key] = sent_today + sent_count
                        save_state(state)
                        client.post(
                            f"/api/forwarders/{fid}/mark-assisted-sent",
                            data={"channel": "facebook", "body": used_text},
                        )
                        log_live(f"  [SENT LIVE] {cname} ({detail}, thread={thread_id}) -> marked INITIAL_SENT!")
                        if idx < len(targets) - 1:
                            log_live("  Taking active human break (45-115s) before next forwarder...")
                            wait_s = human_between_dm_break(page, 45, 115)
                            log_live(f"  Break complete ({wait_s}s).")
                    else:
                        log_live(f"  [DRY-RUN READY] {cname} ({detail}, style={draft_style}, sim={draft_sim:.2f})")
                        findings.append(f"[DRY-RUN] {cname}: ready via {detail} (style={draft_style})")
                else:
                    log_live(f"  [SKIP] {cname}: could not find Message/Comment box ({detail})")
                    findings.append(f"Skipped {cname}: {detail}")
                    if live and detail in ("no_profile_message_button", "messenger_composer_not_found"):
                        sk = state.setdefault("skipped_no_message_ids", [])
                        if fid not in sk:
                            sk.append(fid)
                            save_state(state)
                            log_live(f"  Marked #{fid} {cname} in skipped_no_message_ids so next run moves to other FB leads.")
            except Exception as exc:
                errors.append(f"{cname}: {exc}")
                log_live(f"  [ERROR] {cname}: {exc}")

        if not checkpoint_hit:
            human_return_home(page, scroll_once=True)
            log_live("Returned Chrome to Facebook Home Feed cleanly.")

    if checkpoint_hit:
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        state["account_pause_until"] = pause_dt
        save_state(state)
        log_live(f"CHECKPOINT DETECTED — paused account for 24h until {pause_dt}")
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
