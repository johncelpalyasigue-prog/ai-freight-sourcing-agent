"""
Dual-Browser Alibaba Supplier Auto-Chatter (CDP 127.0.0.1:9223 -> FreightAgent PH :8000).
Contacts uncontacted Alibaba freight forwarders using FreightAgent PH's anti-repetition
pure-English opener (/assisted-draft?channel=alibaba), curved mouse clicks, human_type,
strict daily warm-up cap (5/day), and validate_outbound_reply safety gate.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright

from alibaba_harvester import detect_alibaba_gate, load_state, save_state
from alibaba_human import (
    connect_over_cdp_with_recovery,
    get_alibaba_warmup_daily_cap,
    human_alibaba_between_dm_break,
    human_click_in_frame,
    human_read_supplier_profile,
)
from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner
from alibaba_watcher import extract_contacts_from_text
from fb_human import human_click_locator, human_idle, human_scroll, human_type
from fb_safety import is_automation_paused, is_junk_company_name, send_telegram_alert, validate_outbound_reply

ALIBABA_FOLLOWUP_VARIANTS = (
    "Hi! Just following up on our China-to-Philippines DDP inquiry for unbranded lighting fixtures to Baesa, Quezon City 1106. Are you able to share your standard air per kg and LCL sea per CBM rates?",
    "Hello! Checking back in on our earlier message — do you offer China-to-Manila DDP air and LCL sea freight for unbranded lighting fixtures? Would appreciate your standard rate per kg and per CBM.",
    "Hi there, quick follow-up on our DDP shipping inquiry to Quezon City, Metro Manila 1106 (unbranded lighting fixtures). Could you share your standard airfreight and LCL sea rates?",
)

ROOT = Path(__file__).resolve().parents[1]
LIVE_LOG_FILE = ROOT / "data" / "alibaba_live.log"


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [ALIBABA-CHAT] {msg}"
    print(line, flush=True)
    LIVE_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def run_chatter(cdp_url: str, api_base: str, max_dms: int, live: bool, daily_cap: int | None = None) -> dict[str, Any]:
    paused, p_src = is_automation_paused(api_base)
    if paused and live:
        log_live(f"Global Pause active ({p_src}). Skipping live Alibaba chatter.")
        return {"status": "paused_global", "sent": 0}

    state = load_state()
    state.setdefault("daily_sent", {})
    state.setdefault("contacted_ids", [])
    if daily_cap is None:
        daily_cap = get_alibaba_warmup_daily_cap(state)
    if state.get("pause_until"):
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(state["pause_until"]):
                log_live(f"Alibaba paused until {state['pause_until']}.")
                return {"status": "paused_gate", "sent": 0}
        except Exception:
            pass

    today = datetime.now().strftime("%Y-%m-%d")
    sent_today = int(state["daily_sent"].get(today, 0))
    if live and sent_today >= daily_cap:
        log_live(f"Daily Alibaba outreach cap reached ({sent_today}/{daily_cap}).")
        return {"status": "daily_cap_reached", "sent": 0}

    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?limit=300").json()
    contacted_set = set(state["contacted_ids"])
    targets = [
        f
        for f in all_fwds
        if f["id"] not in contacted_set
        and not f.get("last_contacted_at")
        and f.get("state") not in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "DISQUALIFIED", "DISQUALIFIED_HARD")
        and "alibaba.com" in (f.get("website_url") or "").lower()
        and not is_junk_company_name(f.get("company_name") or "")
    ]
    targets.sort(key=lambda f: 0 if "air" in (f.get("service_modes") or "").lower() else 1)
    # Ask Qwen 3.8 Flash AI Lead Judge to pick the strongest Verified China->PH forwarders first (only when >= 2)
    if len(targets) >= 2:
        try:
            cand_pool = targets[:12]
            rr = client.post(
                "/api/discovery/ai-rank-leads",
                json={"channel": "alibaba", "candidate_ids": [f["id"] for f in cand_pool], "limit": max_dms},
            )
            if rr.status_code == 200:
                rj = rr.json()
                ranked_ids = rj.get("ranked_ids") or []
                if ranked_ids:
                    by_id = {f["id"]: f for f in targets}
                    reordered = [by_id[i] for i in ranked_ids if i in by_id]
                    tail = [f for f in targets if f["id"] not in set(ranked_ids)]
                    targets = reordered + tail
                    if reordered:
                        log_live(f"[AI-JUDGE] ({rj.get('source')}) Top Alibaba pick: {reordered[0]['company_name']} — {rj.get('top_reason', '')}")
        except Exception:
            pass
    targets = targets[:max_dms]
    log_live(f"Found {len(targets)} uncontacted Alibaba forwarders (cap {sent_today}/{daily_cap}, live={live}).")
    if not targets:
        client.close()
        return {"status": "no_targets", "sent": 0}

    sent_count = 0
    gate_hit = False

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for idx, fwd in enumerate(targets):
            if live and (sent_today + sent_count) >= daily_cap:
                break
            fid = fwd["id"]
            cname = fwd["company_name"]
            url = fwd["website_url"]

            try:
                cc = client.get(f"/api/forwarders/{fid}/can-contact").json()
                if not cc.get("can_contact", True):
                    log_live(f"  [SKIP DUP] {cname}: {cc.get('reason')}")
                    continue
            except Exception:
                pass

            dr = client.post(f"/api/forwarders/{fid}/assisted-draft?channel=alibaba")
            if dr.status_code != 200:
                continue
            msg_text = (dr.json().get("message_text") or "").strip()
            ok_out, out_reason = validate_outbound_reply(msg_text, cname, "")
            if not ok_out:
                log_live(f"  [BLOCKED_BY_SANITY_GATE] {cname}: {out_reason}")
                continue

            log_live(f"Opening Alibaba supplier #{fid} {cname}: {url}")
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            if detect_alibaba_gate(page):
                gate_hit = True
                break

            # Read Company Profile naturally (6-11.5s scroll + dwell) before clicking Chat now
            human_read_supplier_profile(page, min_s=6.0, max_s=11.5)
            chat_btn = page.locator(
                'button:has-text("Chat now"), a:has-text("Chat now"), '
                'button:has-text("Contact supplier"), a:has-text("Contact supplier")'
            ).first
            if chat_btn.count() == 0:
                log_live(f"  [SKIP] {cname}: no Chat/Contact button found.")
                continue

            if not live:
                log_live(f"  [DRY-RUN READY] {cname}: {msg_text[:110]}...")
                sent_count += 1
                continue

            prev_tab_count = len(ctx.pages)
            human_click_locator(page, chat_btn, timeout_ms=4000)
            human_idle(page, 2.5, 4.5)

            # Check if clicking opened a new tab (e.g. Contact supplier inquiry page)
            target_page = ctx.pages[-1] if len(ctx.pages) > prev_tab_count else page
            if target_page is not page:
                try:
                    target_page.wait_for_load_state("domcontentloaded", timeout=15000)
                except Exception:
                    pass
            if detect_alibaba_gate(target_page):
                gate_hit = True
                break

            # Locate Alibaba OneTalk iframe (onetalk.alibaba.com) OR main-page composer
            composer_ctx = None
            box = None
            deadline = time.time() + 12.0
            while time.time() < deadline and box is None:
                # 1. Prefer OneTalk / Message iframe when present
                for fr in target_page.frames:
                    if any(k in (fr.url or "").lower() for k in ("onetalk.alibaba.com", "message.alibaba.com")):
                        cand = fr.locator('textarea.send-textarea, textarea, div[contenteditable="true"]').first
                        try:
                            if cand.count() > 0 and cand.is_visible():
                                composer_ctx = fr
                                box = cand
                                break
                        except Exception:
                            pass
                if box is not None:
                    break
                # 2. Fallback to any visible textarea / contenteditable on target_page
                cand_main = target_page.locator('textarea.send-textarea, textarea, div[contenteditable="true"]').last
                try:
                    if cand_main.count() > 0 and cand_main.is_visible():
                        composer_ctx = target_page
                        box = cand_main
                        break
                except Exception:
                    pass
                target_page.wait_for_timeout(450)

            if box is None or composer_ctx is None:
                log_live(f"  [SKIP] {cname}: chat composer did not open.")
                if target_page is not page:
                    try:
                        target_page.close()
                    except Exception:
                        pass
                continue

            human_click_in_frame(target_page, box, timeout_ms=4000)
            human_type(target_page, msg_text)
            target_page.wait_for_timeout(random.randint(750, 1550))
            send_btn = composer_ctx.locator(
                'button.send-tool-button, button:has-text("Send"), button[type="submit"]'
            ).last
            if send_btn.count() > 0 and send_btn.is_visible():
                if not human_click_in_frame(target_page, send_btn, timeout_ms=4000):
                    target_page.keyboard.press("Enter")
            else:
                target_page.keyboard.press("Enter")
            target_page.wait_for_timeout(2000)
            if target_page is not page:
                try:
                    target_page.close()
                except Exception:
                    pass

            sent_count += 1
            state["daily_sent"][today] = sent_today + sent_count
            state["contacted_ids"].append(fid)
            save_state(state)
            try:
                client.post(
                    f"/api/forwarders/{fid}/mark-assisted-sent",
                    data={"channel": "alibaba", "body": msg_text},
                )
            except Exception:
                pass
            log_live(f"  [SENT LIVE ALIBABA] #{fid} {cname}: {msg_text[:100]}...")
            if idx + 1 < len(targets):
                human_alibaba_between_dm_break(page, min_s=35.0, max_s=72.0)

    if gate_hit:
        now_utc = datetime.now(timezone.utc)
        pause_dt = (now_utc + timedelta(hours=12)).isoformat()
        state["pause_until"] = pause_dt
        state["last_gate_hit_at"] = now_utc.isoformat()
        save_state(state)
        log_live(f"ALIBABA VERIFICATION/LOGIN GATE HIT — paused 12h until {pause_dt}")
        send_telegram_alert(
            api_base,
            "ALIBABA VERIFICATION / LOGIN NEEDED",
            f"Alibaba Auto-Chatter (:9223) hit a verification/login gate and paused until {pause_dt}.",
        )

    client.close()
    return {"status": "gate_paused" if gate_hit else "completed", "sent": sent_count}


def is_alibaba_followup_eligible(fwd: dict[str, Any], nudged_ids: set[int], now_utc: datetime | None = None, min_hours: float = 4.0) -> bool:
    """True if an Alibaba INITIAL_SENT supplier has been silent >= min_hours with 0 replies and never nudged yet."""
    if fwd.get("id") in nudged_ids:
        return False
    if fwd.get("state") != "INITIAL_SENT":
        return False
    if fwd.get("last_reply_at"):
        return False
    if "alibaba.com" not in (fwd.get("website_url") or "").lower():
        return False
    lc = fwd.get("last_contacted_at")
    if not lc:
        return False
    try:
        dt = datetime.fromisoformat(lc.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ref = now_utc or datetime.now(timezone.utc)
        return (ref - dt).total_seconds() >= min_hours * 3600
    except Exception:
        return False


def run_alibaba_followup(cdp_url: str, api_base: str, live: bool, min_hours: float = 4.0) -> dict[str, Any]:
    """Sends AT MOST 1 polite pure-English follow-up to a silent Alibaba supplier (>= 4h after opener)."""
    paused, _ = is_automation_paused(api_base)
    if paused and live:
        return {"status": "paused_global", "sent": 0}

    state = load_state()
    nudged_ids = set(state.get("nudged_ids") or [])
    needs_human = set(state.get("needs_human") or [])
    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?limit=300").json()
    now_utc = datetime.now(timezone.utc)
    eligible = [
        f for f in all_fwds
        if f["id"] not in needs_human and is_alibaba_followup_eligible(f, nudged_ids, now_utc=now_utc, min_hours=min_hours)
    ]
    if not eligible:
        client.close()
        return {"status": "none_eligible", "sent": 0}

    fwd = eligible[0]
    fid, cname, url = fwd["id"], fwd["company_name"], fwd["website_url"]
    msg_text = ALIBABA_FOLLOWUP_VARIANTS[fid % len(ALIBABA_FOLLOWUP_VARIANTS)]
    ok_out, out_reason = validate_outbound_reply(msg_text, cname, "")
    if not ok_out:
        log_live(f"[FOLLOWUP BLOCKED] #{fid} {cname}: {out_reason}")
        client.close()
        return {"status": "blocked", "sent": 0}

    gate_hit = False
    sent = 0
    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log_live(f"[FOLLOWUP] Opening silent Alibaba supplier #{fid} {cname} (>= {min_hours:.0f}h no reply)...")
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if detect_alibaba_gate(page):
            gate_hit = True
        else:
            human_read_supplier_profile(page, min_s=3.5, max_s=6.5)
            chat_btn = page.locator(
                'button:has-text("Chat now"), a:has-text("Chat now"), '
                'button:has-text("Contact supplier"), a:has-text("Contact supplier")'
            ).first
            if chat_btn.count() > 0:
                if not live:
                    log_live(f"  [DRY-RUN FOLLOWUP READY] #{fid} {cname}: {msg_text[:90]}...")
                    sent = 1
                else:
                    prev_tabs = len(ctx.pages)
                    human_click_locator(page, chat_btn, timeout_ms=4000)
                    human_idle(page, 2.5, 4.0)
                    target_page = ctx.pages[-1] if len(ctx.pages) > prev_tabs else page
                    composer_ctx = None
                    box = None
                    deadline = time.time() + 12.0
                    while time.time() < deadline and box is None:
                        for fr in target_page.frames:
                            if any(k in (fr.url or "").lower() for k in ("onetalk.alibaba.com", "message.alibaba.com")):
                                cand = fr.locator('textarea.send-textarea, textarea, div[contenteditable="true"]').first
                                try:
                                    if cand.count() > 0 and cand.is_visible():
                                        composer_ctx, box = fr, cand
                                        break
                                except Exception:
                                    pass
                        if box is not None:
                            break
                        target_page.wait_for_timeout(450)
                    if box is not None and composer_ctx is not None:
                        human_click_in_frame(target_page, box, timeout_ms=4000)
                        human_type(target_page, msg_text)
                        target_page.wait_for_timeout(random.randint(700, 1400))
                        send_btn = composer_ctx.locator(
                            'button.send-tool-button, button:has-text("Send"), button[type="submit"]'
                        ).last
                        if send_btn.count() > 0 and send_btn.is_visible():
                            if not human_click_in_frame(target_page, send_btn, timeout_ms=4000):
                                target_page.keyboard.press("Enter")
                        else:
                            target_page.keyboard.press("Enter")
                        target_page.wait_for_timeout(2000)
                        if target_page is not page:
                            try:
                                target_page.close()
                            except Exception:
                                pass
                        sent = 1
                        nudged = state.setdefault("nudged_ids", [])
                        if fid not in nudged:
                            nudged.append(fid)
                        today = datetime.now().strftime("%Y-%m-%d")
                        df = state.setdefault("daily_followups", {})
                        df[today] = int(df.get(today, 0)) + 1
                        state["last_followup_at"] = time.time()
                        save_state(state)
                        log_live(f"  [SENT LIVE FOLLOWUP] #{fid} {cname}: {msg_text[:95]}...")
                        # Return cleanly to Alibaba inbox after follow-up
                        try:
                            page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=35000)
                        except Exception:
                            pass

    if gate_hit:
        now_utc = datetime.now(timezone.utc)
        state["pause_until"] = (now_utc + timedelta(hours=12)).isoformat()
        state["last_gate_hit_at"] = now_utc.isoformat()
        save_state(state)
        log_live("ALIBABA GATE HIT during follow-up — paused 12h.")
    client.close()
    return {"status": "gate_paused" if gate_hit else "completed", "sent": sent}


def run_alibaba_enrich(cdp_url: str, api_base: str, live: bool) -> dict[str, Any]:
    """Productive idle browse: visits 1 un-enriched Alibaba lead profile to extract Email/WhatsApp/WeChat."""
    paused, _ = is_automation_paused(api_base)
    if paused and live:
        return {"status": "paused_global", "enriched": 0}

    state = load_state()
    enriched_ids = set(state.get("enriched_ids") or [])
    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?limit=300").json()
    cands = [
        f for f in all_fwds
        if f["id"] not in enriched_ids
        and "alibaba.com" in (f.get("website_url") or "").lower()
        and not (f.get("primary_email") or f.get("whatsapp_number") or f.get("wechat_id"))
        and f.get("state") not in ("DISQUALIFIED", "DISQUALIFIED_HARD")
    ]
    if not cands:
        client.close()
        return {"status": "none_to_enrich", "enriched": 0}

    fwd = cands[0]
    fid, cname, url = fwd["id"], fwd["company_name"], fwd["website_url"]
    gate_hit = False
    found_contacts: dict[str, str] = {}

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log_live(f"[ENRICH] Browsing Alibaba profile #{fid} {cname} for direct Email/WhatsApp/WeChat...")
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if detect_alibaba_gate(page):
            gate_hit = True
        else:
            human_read_supplier_profile(page, min_s=5.0, max_s=9.0)
            body_text = ""
            try:
                body_text = page.evaluate("() => (document.body.innerText || '').slice(0, 12000)") or ""
            except Exception:
                pass
            found_contacts = extract_contacts_from_text(body_text)
            if found_contacts and live:
                try:
                    client.patch(f"/api/forwarders/{fid}", json=found_contacts)
                    log_live(f"  [ENRICHED #{fid}] {cname}: saved {found_contacts}")
                except Exception:
                    pass
            else:
                log_live(f"  [ENRICHED #{fid}] {cname}: profile reviewed (no public direct email/WA listed).")
            enr = state.setdefault("enriched_ids", [])
            if fid not in enr:
                enr.append(fid)
            today = datetime.now().strftime("%Y-%m-%d")
            de = state.setdefault("daily_enriches", {})
            de[today] = int(de.get(today, 0)) + 1
            state["last_enrich_at"] = time.time()
            save_state(state)
            try:
                page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=35000)
            except Exception:
                pass

    if gate_hit:
        now_utc = datetime.now(timezone.utc)
        state["pause_until"] = (now_utc + timedelta(hours=12)).isoformat()
        state["last_gate_hit_at"] = now_utc.isoformat()
        save_state(state)
        log_live("ALIBABA GATE HIT during profile enrichment — paused 12h.")
    client.close()
    return {"status": "gate_paused" if gate_hit else "completed", "enriched": 1 if not gate_hit else 0, "contacts": found_contacts}


def main() -> None:
    parser = argparse.ArgumentParser(description="Dual-Browser Alibaba Supplier Auto-Chatter (:9223)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9223")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--max-dms", type=int, default=3)
    parser.add_argument("--followup-one", action="store_true", help="Send 1 polite follow-up to a silent >=4h supplier")
    parser.add_argument("--enrich-one", action="store_true", help="Enrich 1 uncontacted supplier profile for direct Email/WA")
    parser.add_argument("--live", action="store_true", help="Actually send messages (default: dry-run)")
    args = parser.parse_args()

    job_name = "alibaba_followup" if args.followup_one else ("alibaba_enrich" if args.enrich_one else "alibaba_chatter")
    with alibaba_browser_lock(job_name, wait_seconds=10) as acquired:
        if not acquired:
            owner = current_alibaba_lock_owner() or {}
            log_live(f"Skipped: Alibaba Chrome (:9223) is busy with '{owner.get('job')}'.")
            return
        if args.followup_one:
            run_alibaba_followup(args.cdp, args.api, live=args.live)
        elif args.enrich_one:
            run_alibaba_enrich(args.cdp, args.api, live=args.live)
        else:
            run_chatter(args.cdp, args.api, args.max_dms, live=args.live)


if __name__ == "__main__":
    main()
