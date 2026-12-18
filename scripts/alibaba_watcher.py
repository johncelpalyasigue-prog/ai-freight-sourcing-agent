"""
Dual-Browser Alibaba Message Center Watcher (CDP 127.0.0.1:9223 -> FreightAgent PH :8000).
Full parity with fb_messenger_watcher.py:
- Unread-tab-first scanning + persistent Alibaba `data-cid` thread mapping.
- Downloads supplier image/PDF/Excel rate cards (SHA-256 deduped) and sends them to
  /paste-reply (`attachment`) for Vision OCR / PDF parsing by Qwen 3.8 Flash.
- Alibaba AI Smart Assistant detector & loop guard (1 crisp handoff clarification,
  never ping-pongs with AI auto-responders).
- Auto-captures supplier WhatsApp / WeChat / Email from chat into SQLite.
- Sends crisp pure-English B2B Answer-First / Step-4 replies with validate_outbound_reply,
  needs_human Telegram alerts, and 1-time polite closings.
"""
from __future__ import annotations

import argparse
import hashlib
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright

from alibaba_harvester import (
    detect_alibaba_gate,
    detect_alibaba_gate_kind,
    is_valid_alibaba_forwarder,
    load_state,
    save_state,
)
from alibaba_ip_safety import apply_gate_pause_to_state, get_shared_cooldown
from alibaba_human import (
    ALIBABA_COMPOSER_SELECTORS,
    connect_over_cdp_with_recovery,
    find_visible_locator,
    human_click_in_frame,
    human_read_inbound_dwell,
    send_alibaba_composer_message,
)
from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner
from fb_contacts import parse_contacts_from_text_and_links
from fb_human import human_idle, human_type
from twocaptcha_solver import try_gate_autosolve
from fb_safety import (
    detect_needs_human_escalation,
    get_automation_policy,
    is_ack_or_checking_only,
    is_automation_paused,
    is_checking_hold_tail,
    send_telegram_alert,
    validate_outbound_reply,
)
from flight_recorder import record_flight_event, reset_channel_streak

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
LIVE_LOG_FILE = DATA_DIR / "alibaba_live.log"

_ALIBABA_AI_BOT_CUES = (
    "shipping lookup returned",
    "based on a default 1 kg calculation",
    "this does not establish an air or lcl",
    "i noticed the product card is for",
    "smart assistant",
    "ai assistant",
    "auto-reply",
    "automatic reply",
    "please leave your message and we will get back",
)

_COLLEAGUE_HANDOFF_RE = re.compile(
    r"\b(?:"
    r"my colleague|our colleague|another colleague|"
    r"you ask [a-z]{2,20}|please ask [a-z]{2,20}|ask [a-z]{2,20} directly|"
    r"[a-z]{2,20} will (?:reply|assist|contact|help|quote|follow up)|"
    r"has arranged for .{2,40} to assist you|"
    r"contact with [a-z]{2,25}|reach out to [a-z]{2,25} directly|"
    r"transfer(?:ring|red)? you to|hand(?:ing|ed)? you over to|"
    r"is (?:professionally )?responsible for shipping"
    r")\b",
    re.IGNORECASE,
)
_HAS_RATE_SIGNAL_RE = re.compile(
    r"(?:usd|php|rmb|\$|₱|¥)\s*\d|\d+\s*(?:/kg|/cbm|per\s*kg|per\s*cbm)",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_WA_RE = re.compile(
    r"(?:whatsapp|whats\s*app|wa|tel|phone|mobile|mob)[:：\s]*(\+?\d[\d\s\-]{7,18}\d)",
    re.IGNORECASE,
)
_WECHAT_RE = re.compile(
    r"(?:wechat|we\s*chat|wx|vx|微信)[:：\s]*([A-Za-z0-9_\-+]{4,32})",
    re.IGNORECASE,
)


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [ALIBABA-WATCH] {msg}"
    print(line, flush=True)
    LIVE_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def is_alibaba_smart_assistant(text: str) -> bool:
    """Detects Alibaba TradeManager AI Smart Assistant or auto-responder replies."""
    low = (text or "").lower()
    return any(cue in low for cue in _ALIBABA_AI_BOT_CUES)


def strip_alibaba_sender_only_lines(lines: list[str], sender_hints: list[str] | None = None) -> list[str]:
    """
    Strips the leading Alibaba rep display name from a supplier bubble (e.g. 'June Li')
    even when the bubble contains ONLY an emoji <img> or image attachment (1-line innerText).
    Prevents emoji-only bubbles from being misread as the supplier typing their own name.
    """
    cleaned = [
        ln.strip()
        for ln in (lines or [])
        if ln and ln.strip()
        and not (len(ln.strip()) == 1 and re.match(r"^[A-Za-z]$", ln.strip()))
        and not re.match(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}$", ln.strip())
        and not re.match(r"^(?:unread|read|reply|translate|user recalled a message\.?)$", ln.strip(), re.I)
    ]
    if not cleaned:
        return []
    hint_set = {h.strip().lower() for h in (sender_hints or []) if h and len(h.strip()) >= 2}
    first = cleaned[0]
    if len(cleaned) >= 2 and len(first) <= 36 and not re.search(r"[?.!,:]", first):
        return cleaned[1:]
    if len(cleaned) == 1 and first.lower() in hint_set:
        return []
    return cleaned


def is_colleague_handoff(inbound_text: str, system_banner_text: str = "") -> bool:
    """
    Detects when an Alibaba rep transferred/handed off the buyer to a colleague
    (e.g. 'My colleague Yuki...', 'You ask yuki', 'yuki will reply to you', or
    Alibaba's system banner 'has arranged for X to assist you').
    Never retires a thread if the same message also gives actual shipping rates.
    """
    if system_banner_text and "has arranged for" in system_banner_text.lower() and "assist you" in system_banner_text.lower():
        return True
    txt = (inbound_text or "").strip()
    if not txt:
        return False
    if _HAS_RATE_SIGNAL_RE.search(txt):
        return False
    return bool(_COLLEAGUE_HANDOFF_RE.search(txt))


def should_retire_handoff_thread(
    inbound_text: str,
    system_banner_text: str = "",
    has_live_sibling: bool = False,
) -> tuple[bool, str]:
    """
    Decides whether a colleague-handoff thread should be retired (muted):
    - If the rep's OWN latest message text explicitly tells us to ask a colleague
      (e.g. 'Please ask Yuki about everything' / 'Please ask yuki.'), ALWAYS retire
      this thread immediately — even if no live sibling is tracked yet!
    - If ONLY Alibaba's system transfer banner matched ('has arranged for X to assist you'),
      only retire when another live sibling thread exists for the same forwarder
      (the banner is re-rendered inside the new colleague's thread too).
    """
    text_handoff = is_colleague_handoff(inbound_text, "")
    if text_handoff:
        return True, "explicit_text_handoff"
    banner_handoff = bool(system_banner_text and is_colleague_handoff("", system_banner_text))
    if banner_handoff:
        if has_live_sibling:
            return True, "banner_handoff_with_sibling"
        return False, "banner_only_last_live_thread"
    return False, ""


def pick_inbound_company_name(lines: list[str], data_name: str = "") -> str:
    """Extracts the most likely supplier company name from an Alibaba inbox sidebar item."""
    company_cues = ("co., ltd", "co.,ltd", "limited", "logistics", "freight", "cargo", "shipping", "supply chain", "forward", "express")
    cleaned = [
        ln.strip()
        for ln in (lines or [])
        if ln and len(ln.strip()) >= 5 and not re.match(r"^\d{1,2}:\d{2}$|^\d{4}-\d{2}-\d{2}$", ln.strip())
    ]
    for ln in cleaned:
        low = ln.lower()
        if any(c in low for c in company_cues) and "need translation" not in low:
            return ln[:180]
    if data_name and len(data_name.strip()) >= 5:
        return data_name.strip()[:180]
    return cleaned[0][:180] if cleaned else ""


def is_inbound_alibaba_freight_lead(company_name: str, full_text: str) -> bool:
    """Strict gate for auto-capturing unknown inbound/RFQ Alibaba chats (ignores random LED/product spam)."""
    if not company_name or len(company_name.strip()) < 5:
        return False
    if not is_valid_alibaba_forwarder(company_name, full_text):
        return False
    blob = f"{company_name} {full_text}".lower()
    freight_proof = (
        "logistics", "freight", "forwarder", "forwarding", "cargo", "supply chain",
        "shipping agent", "ddp", "cbm", "airfreight", "air freight", "sea freight", "lcl", "fcl",
    )
    return any(k in blob for k in freight_proof)


def extract_contacts_from_text(text: str) -> dict[str, Any]:
    """Extracts email, E.164 WhatsApp, Viber, Phone, and WeChat ID from supplier chat text."""
    found: dict[str, Any] = {}
    if not text:
        return found
    parsed = parse_contacts_from_text_and_links(text, [])
    for k in ("primary_email", "whatsapp_number", "viber_number", "wechat_id", "phone_numbers"):
        if parsed.get(k):
            found[k] = parsed[k]
    # Fallback regexes for non-standard formatting
    if "primary_email" not in found:
        em = _EMAIL_RE.search(text)
        if em:
            cand = em.group(0).strip()
            if not any(bad in cand.lower() for bad in ("alibaba.com", "example.com", "noreply")):
                found["primary_email"] = cand
    if "whatsapp_number" not in found:
        wa = _WA_RE.search(text)
        if wa:
            num = re.sub(r"[\s\-]+", "", wa.group(1).strip())
            if len(re.sub(r"\D", "", num)) >= 8:
                found["whatsapp_number"] = num
    if "wechat_id" not in found:
        wc = _WECHAT_RE.search(text)
        if wc:
            wid = wc.group(1).strip()
            if wid.lower() not in ("chat", "wechat", "available", "yes", "number"):
                found["wechat_id"] = wid
    return found


def _sync_extracted_contacts(client: httpx.Client, fwd: dict[str, Any], inbound: str) -> None:
    contacts = extract_contacts_from_text(inbound)
    if not contacts:
        return
    patch_payload: dict[str, Any] = {}
    for field_name, val in contacts.items():
        if field_name == "phone_numbers":
            if val:
                patch_payload[field_name] = val
        elif not (fwd.get(field_name) or "").strip():
            patch_payload[field_name] = val
    if not patch_payload:
        return
    try:
        r = client.patch(f"/api/forwarders/{fwd['id']}", json=patch_payload)
        if r.status_code == 200:
            fwd.update(patch_payload)
            log_live(f"  [SAVED CONTACT] #{fwd['id']} {fwd['company_name']}: {patch_payload}")
    except Exception:
        pass


def _download_latest_rate_attachment(
    ctx,
    media_items: list[dict[str, str]],
    seen_hashes: set[str],
) -> tuple[str, bytes, str, str] | None:
    """Downloads the newest unseen image/PDF/Excel attachment using authenticated Alibaba cookies."""
    for item in reversed(media_items or []):
        url = (item.get("url") or "").strip()
        if not url or url.startswith("data:") or "alicdn.com/imgextra" in url.lower():
            continue
        try:
            resp = ctx.request.get(url, timeout=20000)
            if not resp.ok:
                continue
            body = resp.body()
            if not body or len(body) < 1200 or len(body) > 12 * 1024 * 1024:
                continue
            h = hashlib.sha256(body).hexdigest()
            if h in seen_hashes:
                continue
            ctype = (resp.headers.get("content-type") or item.get("ctype") or "image/jpeg").split(";")[0].strip().lower()
            ext = ".jpg"
            if "png" in ctype or ".png" in url.lower():
                ext, ctype = ".png", "image/png"
            elif "webp" in ctype or ".webp" in url.lower():
                ext, ctype = ".webp", "image/webp"
            elif "pdf" in ctype or ".pdf" in url.lower():
                ext, ctype = ".pdf", "application/pdf"
            elif "sheet" in ctype or ".xlsx" in url.lower():
                ext, ctype = ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            elif "excel" in ctype or ".xls" in url.lower():
                ext, ctype = ".xls", "application/vnd.ms-excel"
            fname = f"alibaba_rate_{h[:10]}{ext}"
            return fname, body, ctype, h
        except Exception:
            continue
    return None


def _collect_conversations(page) -> list[dict[str, Any]]:
    return (
        page.evaluate("""() => {
          const out = [];
          let nodes = Array.from(document.querySelectorAll('.contact-item-container'));
          if (!nodes.length) {
            nodes = Array.from(document.querySelectorAll('[class*="session-item"], [role="listitem"]'));
          }
          for (let i = 0; i < nodes.length && out.length < 30; i++) {
            const n = nodes[i];
            const txt = (n.innerText || '').trim();
            if (!txt || txt.length < 3) continue;
            const lines = txt.split('\\n').map(s => s.trim()).filter(Boolean);
            out.push({
              idx: i,
              selector_mode: n.classList.contains('contact-item-container') ? 'contact' : 'fallback',
              cid: n.getAttribute('data-cid') || '',
              unread: parseInt(n.getAttribute('data-unread-count') || '0', 10) || 0,
              data_name: n.getAttribute('data-name') || '',
              lines,
              full_text: txt,
            });
          }
          return out;
        }""")
        or []
    )


def merge_alibaba_conversations(unread_items: list[dict[str, Any]], all_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merges Unread and All inbox lists without letting muted retired_cids threads hide All conversations."""
    unread_keys = {
        (it.get("cid") or it.get("full_text") or "").strip()
        for it in unread_items
        if (it.get("cid") or it.get("full_text") or "").strip()
    }
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in all_items:
        cid = (item.get("cid") or "").strip()
        key = cid or (item.get("full_text") or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        copy_item = dict(item)
        if key in unread_keys and int(copy_item.get("unread") or 0) <= 0:
            copy_item["unread"] = 1
        merged.append(copy_item)
    for item in unread_items:
        cid = (item.get("cid") or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        copy_item = dict(item)
        copy_item["unread"] = max(int(copy_item.get("unread") or 0), 1)
        merged.append(copy_item)
    merged.sort(key=lambda it: (0 if int(it.get("unread") or 0) > 0 else 1, it.get("idx", 0)))
    return merged


def run_watcher(cdp_url: str, api_base: str, max_replies: int, live: bool) -> dict[str, Any]:
    policy = get_automation_policy(api_base)
    one_shot_only = bool(policy.get("one_shot_outreach_only", True))
    if not policy.get("inbox_watcher_enabled", False):
        log_live("[SHARED-ACCOUNT SAFE] Alibaba Inbox Watcher is OFF (protects workmate chats & unread badges).")
        return {"status": "watcher_disabled_shared_account", "processed": 0, "sent": 0}
    paused, p_src = is_automation_paused(api_base, channel="alibaba")
    if paused and live:
        log_live(f"Global Pause active ({p_src}). Skipping live Alibaba watcher.")
        return {"status": "paused_global", "replies": 0}

    state = load_state()
    state.setdefault("last_hash", {})
    state.setdefault("reply_counts", {})
    state.setdefault("ai_bot_turns", {})
    state.setdefault("cid_to_fwd", {})
    state.setdefault("retired_cids", [])
    state.setdefault("seen_media_hashes", [])
    state.setdefault("needs_human", [])
    state.setdefault("thanked_ids", [])
    retired_cids = set(state.get("retired_cids") or [])

    if state.get("pause_until"):
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(state["pause_until"]):
                log_live(f"Alibaba paused until {state['pause_until']}.")
                return {"status": "paused_gate", "replies": 0}
        except Exception:
            pass

    cd_active, cd_until = get_shared_cooldown()
    if cd_active:
        log_live(f"Shared-IP Alibaba cooldown active until {cd_until} (Scraper :9224 hit a gate) — skipping inbox watcher to avoid the slider.")
        return {"status": "shared_ip_cooldown", "processed": 0, "sent": 0}

    client = httpx.Client(base_url=api_base, timeout=60.0, trust_env=False)
    fwds = [
        f
        for f in client.get("/api/forwarders?limit=1000").json()
        if (f.get("source") or "").startswith("alibaba") or "alibaba.com" in (f.get("website_url") or "").lower()
    ]
    fwd_by_id = {f["id"]: f for f in fwds}
    fwd_by_name = {f["company_name"].strip().lower(): f for f in fwds if f.get("company_name")}
    seen_hashes = set(state.get("seen_media_hashes") or [])

    processed = 0
    sent = 0
    gate_hit = False
    gate_kind = "slider"
    scan_stats = {"unread": 0, "total": 0, "matched": 0, "skipped_unmatched": 0, "already_answered": 0, "held_critic": 0}

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://message.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        cur_url = (page.url or "").lower()
        disconnected = False
        if "message.alibaba.com" in cur_url and "messenger" in cur_url:
            try:
                body_top = (page.inner_text("body") or "")[:400].lower()
                disconnected = "network connection has been disconnected" in body_top
            except Exception:
                disconnected = False
        if "message.alibaba.com" in cur_url and "messenger" in cur_url and not disconnected:
            log_live("Already on Alibaba Message Center (live WebSocket — skipping full reload).")
            human_idle(page, 1.2, 2.5)
        else:
            log_live(
                "Reloading Alibaba Message Center (WebSocket disconnected) ..."
                if disconnected
                else "Opening Alibaba Message Center (message.alibaba.com) ..."
            )
            page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=45000)
            human_idle(page, 3.0, 5.0)
        if detect_alibaba_gate(page) and not try_gate_autosolve(
            page, api_base, "alibaba_watcher", detect_alibaba_gate_kind, log_live
        ):
            gate_hit = True
            gate_kind = detect_alibaba_gate_kind(page) or "slider"
        else:
            # Dismiss any Alibaba inbox onboarding tooltip/overlay that intercepts clicks
            try:
                page.evaluate("""() => {
                  for (const sel of [
                    '.conv-list-onboarding button',
                    '[class*="onboarding"] button',
                    '[class*="onboarding"] [class*="close"]',
                    'button[aria-label*="close" i]',
                  ]) {
                    const b = document.querySelector(sel);
                    if (b) { try { b.click(); } catch (_) {} }
                  }
                }""")
                page.wait_for_timeout(400)
            except Exception:
                pass

            # Scan Unread first, then ALWAYS also collect All so retired unread threads never mask All.
            tab_snapshots: dict[str, list[dict[str, Any]]] = {}
            for tab_label in ("Unread", "All"):
                try:
                    tab_loc = page.locator(
                        f'button.conv-list-header__chip:has-text("{tab_label}"), '
                        f'button:has-text("{tab_label}"), div[role="tab"]:has-text("{tab_label}"), span:text-is("{tab_label}")'
                    ).first
                    if tab_loc.count() > 0 and tab_loc.is_visible():
                        tab_loc.click(force=True, timeout=2500)
                        page.wait_for_timeout(900)
                except Exception:
                    pass
                tab_snapshots[tab_label] = _collect_conversations(page)

            unread_items = tab_snapshots.get("Unread") or []
            all_items = tab_snapshots.get("All") or _collect_conversations(page)
            if unread_items:
                log_live(f"Found {len(unread_items)} UNREAD Alibaba conversations first.")
            conv_items = merge_alibaba_conversations(unread_items, all_items)
            scan_stats["unread"] = len(unread_items)
            scan_stats["total"] = len(conv_items)
            log_live(f"Found {len(conv_items)} Alibaba conversations to inspect.")

            for item in conv_items:
                if live and sent >= max_replies:
                    break
                cid = (item.get("cid") or "").strip()
                if cid and cid in retired_cids:
                    continue
                full_low = (item.get("full_text") or "").lower()
                lines_low = [ln.lower() for ln in (item.get("lines") or []) if len(ln) >= 4]
                if not full_low:
                    continue

                # 1. Primary match by persistent Alibaba data-cid
                matched = None
                if cid and cid in state["cid_to_fwd"]:
                    matched = fwd_by_id.get(state["cid_to_fwd"][cid])
                # 2. Exact line match on company name
                if not matched:
                    for ln in lines_low:
                        if ln in fwd_by_name:
                            matched = fwd_by_name[ln]
                            break
                # 3. Substring fallback on company name
                if not matched:
                    matched = next(
                        (
                            f
                            for name, f in fwd_by_name.items()
                            if len(name) >= 8 and (name in full_low or any(ln in name for ln in lines_low if len(ln) >= 8))
                        ),
                        None,
                    )
                if not matched and not one_shot_only:
                    # Auto-capture genuine inbound / RFQ Alibaba freight forwarders (disabled in one-shot shared-account mode!)
                    cand_cname = pick_inbound_company_name(item.get("lines") or [], item.get("data_name") or "")
                    if is_inbound_alibaba_freight_lead(cand_cname, item.get("full_text") or ""):
                        try:
                            cr = client.post(
                                "/api/forwarders",
                                json={
                                    "company_name": cand_cname,
                                    "website_url": "https://message.alibaba.com/",
                                    "source": "alibaba_inbound",
                                    "service_modes": "air,lcl",
                                    "notes": f"Inbound Alibaba / RFQ conversation auto-captured (cid={cid or 'none'})",
                                    "queue_outreach": False,
                                },
                            )
                            if cr.status_code == 200:
                                created = cr.json()
                                matched = created
                                fwd_by_id[created["id"]] = created
                                fwd_by_name[cand_cname.lower()] = created
                                log_live(f"  [AUTO-CAPTURED INBOUND ALIBABA #{created['id']}] {cand_cname} (RFQ/inbound)")
                        except Exception as exc:
                            log_live(f"  Auto-capture error for {cand_cname}: {exc}")

                if not matched or matched["id"] in set(state["needs_human"]):
                    scan_stats["skipped_unmatched"] += 1
                    continue
                scan_stats["matched"] += 1

                fid = matched["id"]
                cname = matched["company_name"]
                if cid and state["cid_to_fwd"].get(cid) != fid:
                    state["cid_to_fwd"][cid] = fid
                    save_state(state)

                row_sel = ".contact-item-container" if item.get("selector_mode") == "contact" else '[class*="session-item"], [role="listitem"]'
                row_loc = page.locator(f'.contact-item-container[data-cid="{cid}"]') if cid else page.locator(row_sel).nth(item["idx"])
                if row_loc.count() == 0:
                    row_loc = page.locator(row_sel).nth(item["idx"])
                if not human_click_in_frame(page, row_loc, timeout_ms=4000):
                    continue
                human_idle(page, 1.8, 2.8)

                # Extract Alibaba message bubbles + supplier media attachments sorted visually top->bottom
                sender_hints = [
                    s.strip()
                    for s in ([item.get("data_name") or ""] + list(item.get("lines") or [])[:2])
                    if isinstance(s, str) and 2 <= len(s.strip()) <= 40
                ]
                extracted = page.evaluate("""(senderHints) => {
                  const pane = document.querySelector('.message-container, [class*="message-list"], [class*="chat-content"], main') || document.body;
                  const wrappers = Array.from(pane.querySelectorAll('.message-item-wrapper'));
                  const hintSet = new Set((senderHints || []).map(s => String(s || '').trim().toLowerCase()).filter(Boolean));
                  // Also collect the active rep name shown in the top chat header
                  for (const hdr of document.querySelectorAll('[class*="session-header"] [class*="name"], [class*="chat-header"] [class*="name"], [class*="header-title"], [class*="contact-name"]')) {
                    const ht = (hdr.innerText || '').trim();
                    if (ht && ht.length >= 2 && ht.length <= 40) hintSet.add(ht.toLowerCase());
                  }
                  const items = [];
                  const media = [];
                  const systemNotices = [];
                  for (const w of wrappers) {
                    const cls = (w.className || '').toString().toLowerCase();
                    const isRight = cls.includes('item-right');
                    const isLeft = cls.includes('item-left');
                    if (!isRight && !isLeft) {
                      const sysTxt = (w.innerText || '').trim();
                      if (sysTxt) systemNotices.push(sysTxt);
                      continue;
                    }
                    if (cls.includes('card') && isRight) continue;
                    const r = w.getBoundingClientRect();
                    if (r.height <= 0 || r.width <= 0) continue;

                    // Collect supplier rate-card images or PDF/Excel links from left bubbles
                    let hasEmojiImg = false;
                    let hasLargeMedia = false;
                    if (isLeft) {
                      for (const img of w.querySelectorAll('img')) {
                        const src = img.currentSrc || img.src || '';
                        const alt = (img.alt || '').trim();
                        const nw = img.naturalWidth || img.getBoundingClientRect().width || 0;
                        const nh = img.naturalHeight || img.getBoundingClientRect().height || 0;
                        if (src && nw >= 140 && nh >= 100 && !src.includes('avatar') && !src.includes('emoji')) {
                          media.push({ url: src, ctype: 'image/jpeg', top: r.top });
                          hasLargeMedia = true;
                        } else if ((src.includes('emoji') || (nw > 0 && nw <= 64 && nh > 0 && nh <= 64 && !src.includes('avatar'))) && !alt.includes('avatar')) {
                          hasEmojiImg = true;
                        }
                      }
                      for (const a of w.querySelectorAll('a[href]')) {
                        const href = a.href || '';
                        if (/\\.(?:pdf|xlsx?|csv)(?:\\?|$)/i.test(href)) {
                          media.push({ url: href, ctype: 'application/octet-stream', top: r.top });
                          hasLargeMedia = true;
                        }
                      }
                    }

                    const raw = (w.innerText || '').trim();
                    const cleanedLines = raw.split('\\n').map(s => s.trim()).filter(s => {
                      if (!s) return false;
                      if (s.length === 1 && /^[A-Za-z]$/.test(s)) return false;
                      if (/^\\d{4}-\\d{2}-\\d{2}\\s+\\d{2}:\\d{2}$/.test(s)) return false;
                      if (/^(?:unread|read|reply|translate|user recalled a message\\.?)$/i.test(s)) return false;
                      return true;
                    });
                    let bodyLines = cleanedLines;
                    if (isLeft && cleanedLines.length >= 2 && cleanedLines[0].length <= 36 && !/[?.!,:]/.test(cleanedLines[0])) {
                      bodyLines = cleanedLines.slice(1);
                    } else if (isLeft && cleanedLines.length === 1 && (hintSet.has(cleanedLines[0].toLowerCase()) || hasEmojiImg || hasLargeMedia)) {
                      // 1-line left bubble whose only text is the rep display name (emoji-only or image-only message!)
                      bodyLines = [];
                    }
                    let text = bodyLines.join(' ').trim();
                    if (!text && isLeft && hasLargeMedia) {
                      text = '[Rate card image/file attached]';
                    } else if (!text && isLeft && hasEmojiImg && !hasLargeMedia) {
                      text = '😊';
                    }
                    if (!text) continue;
                    items.push({ top: r.top, text, is_ours: isRight });
                  }
                  items.sort((a, b) => a.top - b.top);
                  media.sort((a, b) => a.top - b.top);
                  const last = items.length ? items[items.length - 1] : null;
                  return {
                    items: items.slice(-10),
                    media: media.slice(-4),
                    system_notices: systemNotices.slice(-5),
                    last_text: last ? last.text : '',
                    last_is_ours: last ? last.is_ours : true,
                  };
                }""", sender_hints) or {}

                # Check for unseen rate-card image/PDF attachment even if text was short
                att = _download_latest_rate_attachment(ctx, extracted.get("media") or [], seen_hashes)
                if extracted.get("last_is_ours") and not att:
                    scan_stats["already_answered"] += 1
                    continue

                burst = []
                for m in reversed(extracted.get("items") or []):
                    if m.get("is_ours"):
                        break
                    burst.append(m["text"])
                burst.reverse()
                inbound = "\n".join(burst)[-1500:]
                if not inbound.strip() and not att:
                    continue

                # Retire rep thread immediately if Alibaba transferred us to a colleague (e.g. Luna -> Yuki)
                sys_banner = " | ".join(extracted.get("system_notices") or [])
                if not att:
                    fid_now = (matched or {}).get("id")
                    live_siblings = [
                        c for c, f in (state.get("cid_to_fwd") or {}).items()
                        if f == fid_now and c != cid and c not in retired_cids
                    ]
                    retire_now, handoff_reason = should_retire_handoff_thread(
                        inbound, sys_banner, has_live_sibling=bool(live_siblings)
                    )
                    if retire_now:
                        if cid and cid not in retired_cids:
                            retired_cids.add(cid)
                            state["retired_cids"] = sorted(retired_cids)[-500:]
                            save_state(state)
                        log_live(
                            f"  [RETIRED_HANDOFF_CID] {cname} (cid={cid or 'n/a'}): {handoff_reason} — muting old rep thread."
                        )
                        continue
                    if handoff_reason == "banner_only_last_live_thread":
                        log_live(
                            f"  [HANDOFF_KEEP_LIVE] {cname} (cid={cid or 'n/a'}): banner only on last live thread — keeping open."
                        )

                att_tag = att[3][:10] if att else "nomedia"
                sig = f"ali:{len(inbound)}:{inbound[-120:]}:{att_tag}"
                hash_key = f"{fid}:{cid}" if cid else str(fid)
                if state["last_hash"].get(hash_key) == sig:
                    scan_stats["already_answered"] += 1
                    continue

                # Auto-save WhatsApp / WeChat / Email if supplier dropped contact details in chat
                _sync_extracted_contacts(client, matched, inbound)

                esc = detect_needs_human_escalation(inbound)
                if esc:
                    state["needs_human"].append(fid)
                    state["last_hash"][hash_key] = sig
                    save_state(state)
                    log_live(f"[NEEDS_HUMAN] {cname} ({esc}): {inbound[:120]}")
                    send_telegram_alert(
                        api_base,
                        f"Kailangan ng Human Reply (Alibaba) — {cname}",
                        f"Bakit: Humingi ng human attention ({esc}).\n"
                        f"Huling sabi nila: \"{inbound[:260]}\"\n"
                        f"Huminto muna ang bot dito — pakisilip na lang sa Alibaba chat.",
                    )
                    continue

                # Wait patiently on emoji-only (👍) or "I will confirm and reply" holds — never nag!
                if not att and is_ack_or_checking_only(inbound):
                    log_live(f"[WAIT_CHECKING] {cname}: supplier sent ack/checking hold ({inbound[:80]!r}) — waiting patiently.")
                    if live:
                        state["last_hash"][hash_key] = sig
                        save_state(state)
                    continue

                # AI Smart Assistant loop guard: allow 1 clean clarification, then wait for a human rep
                ai_bot = is_alibaba_smart_assistant(inbound)
                ai_turns = int(state["ai_bot_turns"].get(hash_key, 0))
                if ai_bot and ai_turns >= 1 and not att:
                    log_live(f"[AI_BOT_WAIT_HUMAN] {cname}: Smart Assistant replied again ({ai_turns} prior turns) — waiting for human rep.")
                    if live:
                        state["last_hash"][hash_key] = sig
                        save_state(state)
                    continue

                files_param = {"attachment": (att[0], att[1], att[2])} if att else None
                if att:
                    log_live(f"  Downloaded new Alibaba rate attachment ({att[0]}, {len(att[1])} bytes) for Vision/PDF parsing!")

                pr = client.post(
                    f"/api/forwarders/{fid}/paste-reply",
                    data={"channel": "alibaba", "reply_text": inbound or "(see attached rate card)", "auto_respond": "false"},
                    files=files_param,
                )
                if pr.status_code != 200:
                    continue
                res = pr.json()
                processed += 1
                if live:
                    state["last_hash"][hash_key] = sig
                    if att:
                        seen_hashes.add(att[3])
                        state["seen_media_hashes"] = sorted(seen_hashes)[-400:]
                    save_state(state)
                new_state = res.get("state")
                log_live(f"Parsed Alibaba reply from {cname}: state={new_state} score={res.get('compliance_score')}")

                # If the supplier's final bubble says "I need to confirm the price" / "let me check",
                # we already saved earlier facts (e.g. 1 CBM min) to SQLite — now wait patiently!
                last_bubble = burst[-1] if burst else ""
                if not att and is_checking_hold_tail(last_bubble):
                    log_live(f"[WAIT_CHECKING_TAIL] {cname}: parsed facts, pausing reply because last msg is hold ({last_bubble[:80]!r}).")
                    continue

                # Strict one-shot outreach mode: parse inbound reply silently, NEVER send a 2nd message!
                if one_shot_only:
                    log_live(f"[ONE-SHOT READ-ONLY] Parsed Alibaba reply from {cname} (state={new_state}) — zero outbound reply sent.")
                    continue

                turns = int(state["reply_counts"].get(str(fid), 0))
                reply_msg = ""
                if ai_bot and ai_turns == 0:
                    reply_msg = (
                        "Please ignore the attached listing card — we need China-to-Philippines DDP freight forwarding "
                        "for unbranded lighting fixtures (general cargo) to Baesa, Quezon City, Metro Manila 1106. "
                        "Could a logistics specialist share your standard Air/kg and LCL/CBM DDP rates?"
                    )
                elif new_state in ("PARTIAL_QUOTE_FOLLOWUP", "REQUESTING_WAREHOUSE_DETAILS") and turns < 16:
                    dr = client.post(f"/api/forwarders/{fid}/assisted-draft?channel=alibaba")
                    if dr.status_code == 200:
                        reply_msg = (dr.json().get("message_text") or "").strip()
                elif new_state in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED") and fid not in set(state["thanked_ids"]):
                    reply_msg = "Thank you for sharing your rates and warehouse details! Our team will review and get back to you soon."

                if not reply_msg:
                    continue

                # 2nd-Pass Pre-Send AI Critic (verifies factual accuracy, natural human tone, zero hallucination)
                try:
                    cr_resp = client.post(
                        f"/api/forwarders/{fid}/review-draft",
                        json={"draft": reply_msg, "inbound": inbound[:500], "channel": "alibaba"},
                        timeout=30.0,
                    )
                    if cr_resp.status_code == 200:
                        cr_data = cr_resp.json()
                        if cr_data.get("passed"):
                            if cr_data.get("rewritten") and cr_data.get("text"):
                                log_live(f"  [CRITIC REWROTE] {cname}: fixed {cr_data.get('issues')} cleanly.")
                                reply_msg = str(cr_data["text"]).strip()
                        else:
                            issues_str = ", ".join(cr_data.get("issues") or ["critic_rejected"])
                            log_live(f"[CRITIC HOLD] {cname}: held reply for human review ({issues_str})")
                            scan_stats["held_critic"] += 1
                            state["needs_human"].append(fid)
                            save_state(state)
                            record_flight_event(
                                channel="alibaba",
                                job="alibaba_watcher",
                                event="critic_hold",
                                detail=f"Critic held draft ({issues_str}): {reply_msg[:180]}",
                                page=page,
                                forwarder_id=fid,
                                company_name=cname,
                                api_base=api_base,
                            )
                            send_telegram_alert(
                                api_base,
                                f"⏸️ Critic Auto-Hold (Alibaba) — {cname}",
                                f"Supplier: \"{inbound[:200]}\"\nDraft held ({issues_str}): \"{reply_msg[:200]}\"\nPakireply manually sa Alibaba chat.",
                            )
                            continue
                except Exception:
                    pass

                ok_out, out_reason = validate_outbound_reply(reply_msg, cname, inbound)
                if not ok_out:
                    log_live(f"[BLOCKED_BY_SANITY_GATE] {cname}: {out_reason}")
                    send_telegram_alert(
                        api_base,
                        f"Pinigil ng Bot ang Reply (Alibaba) — {cname}",
                        f"Hindi muna pinadala dahil may safety flag ({out_reason}).\nDraft sana: \"{reply_msg[:200]}\"",
                    )
                    continue

                if not live:
                    log_live(f"[DRY-RUN ALIBABA REPLY] {cname} ({new_state}, ai_bot={ai_bot}): {reply_msg[:130]}...")
                    continue

                # Proportional human reading pause before typing reply
                human_read_inbound_dwell(page, inbound)
                box = find_visible_locator(page, ALIBABA_COMPOSER_SELECTORS)
                if box is None:
                    log_live(f"[FAILED REPLY SEND] {cname}: Alibaba reply box not visible.")
                    record_flight_event(
                        channel="alibaba",
                        job="alibaba_watcher",
                        event="reply_box_missing",
                        detail="Alibaba reply box not visible in Message Center",
                        page=page,
                        forwarder_id=fid,
                        company_name=cname,
                        api_base=api_base,
                    )
                    continue
                if not send_alibaba_composer_message(page, page, box, reply_msg, human_type, log_fn=log_live):
                    log_live(f"[FAILED REPLY SEND] {cname}: Send button/delivery not confirmed — skipping sent mark.")
                    record_flight_event(
                        channel="alibaba",
                        job="alibaba_watcher",
                        event="reply_send_unconfirmed",
                        detail="Send button/delivery not confirmed in Message Center",
                        page=page,
                        forwarder_id=fid,
                        company_name=cname,
                        api_base=api_base,
                    )
                    continue

                sent += 1
                reset_channel_streak("alibaba")
                state["reply_counts"][str(fid)] = turns + 1
                if ai_bot:
                    state["ai_bot_turns"][hash_key] = ai_turns + 1
                if new_state in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED"):
                    state["thanked_ids"].append(fid)
                save_state(state)
                try:
                    client.post(f"/api/forwarders/{fid}/mark-assisted-sent", data={"channel": "alibaba", "body": reply_msg})
                except Exception:
                    pass
                log_live(f"[SENT LIVE ALIBABA REPLY] {cname} ({new_state}): {reply_msg[:110]}...")
                # Real-Time Telegram Transcript Mirror so boss can verify reply accuracy live
                send_telegram_alert(
                    api_base,
                    f"📨 Alibaba Reply — {cname}",
                    f"Supplier: \"{' '.join(inbound.split())[:220]}\"\nBot ({new_state}): \"{reply_msg[:260]}\"",
                )
                time.sleep(random.randint(20, 45))

    log_live(
        f"Scan summary: {scan_stats['unread']} unread / {scan_stats['total']} total -> "
        f"{scan_stats['matched']} matched DB, {scan_stats['skipped_unmatched']} skipped (non-freight/workmate), "
        f"{scan_stats['already_answered']} already answered, {scan_stats['held_critic']} critic-held, {sent} replied."
    )

    if gate_hit:
        record_flight_event(
            channel="alibaba",
            job="alibaba_watcher",
            event="gate_hit",
            detail=f"Verification/login wall hit in Message Center ({gate_kind})",
            api_base=api_base,
        )
        info = apply_gate_pause_to_state(
            state,
            source="chat",
            port=9223,
            job="alibaba_watcher",
            kind=gate_kind,
            detail=f"Verification/login wall hit in Message Center ({gate_kind})",
            pause_key="pause_until",
            alert_fn=send_telegram_alert,
            api_base=api_base,
        )
        save_state(state)
        log_live(
            f"ALIBABA VERIFICATION GATE HIT ({gate_kind}) — paused {info['pause_hours']:g}h until {info['pause_until']}; "
            f"shared-IP cooldown on :9224 until {info['shared_cooldown_until']}."
        )

    client.close()
    return {"status": "gate_paused" if gate_hit else "completed", "processed": processed, "sent": sent}


def main() -> None:
    parser = argparse.ArgumentParser(description="Dual-Browser Alibaba Message Center Watcher (:9223)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9223")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--max-replies", type=int, default=20)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--jitter", action="store_true", help="Wait random 15-95s before checking inbox (anti-bot)")
    args = parser.parse_args()

    if args.jitter:
        delay = random.randint(15, 95)
        log_live(f"Anti-bot jitter: waiting {delay}s before checking Alibaba inbox ...")
        time.sleep(delay)

    with alibaba_browser_lock("alibaba_watcher", wait_seconds=10) as acquired:
        if not acquired:
            owner = current_alibaba_lock_owner() or {}
            log_live(f"Skipped: Alibaba Chrome (:9223) is busy with '{owner.get('job')}'.")
            return
        run_watcher(args.cdp, args.api, args.max_replies, live=args.live)


if __name__ == "__main__":
    main()
