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

from alibaba_harvester import detect_alibaba_gate, detect_alibaba_gate_kind, load_state, save_state
from alibaba_ip_safety import apply_gate_pause_to_state, get_shared_cooldown
from twocaptcha_solver import try_gate_autosolve
from alibaba_human import (
    ALIBABA_CONTACT_BUTTON_SELECTORS,
    connect_over_cdp_with_recovery,
    find_visible_locator,
    get_alibaba_warmup_daily_cap,
    has_prior_alibaba_outbound,
    human_alibaba_between_dm_break,
    human_read_supplier_profile,
    open_alibaba_supplier_composer,
    scrape_alibaba_store_contacts,
    send_alibaba_composer_message,
)
from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner
from alibaba_watcher import extract_contacts_from_text
from fb_human import human_type
from fb_safety import (
    get_automation_policy,
    is_automation_paused,
    is_junk_company_name,
    send_telegram_alert,
    validate_outbound_reply,
)
from flight_recorder import record_flight_event, reset_channel_streak

ALIBABA_FOLLOWUP_VARIANTS = (
    "Hi! Just following up on our China-to-Philippines DDP inquiry for unbranded lighting fixtures to Baesa, Quezon City 1106. Are you able to share your standard air per kg and LCL sea per CBM rates?",
    "Hello! Checking back in on our earlier message — do you offer China-to-Manila DDP air and LCL sea freight for unbranded lighting fixtures? Would appreciate your standard rate per kg and per CBM.",
    "Hi there, quick follow-up on our DDP shipping inquiry to Quezon City, Metro Manila 1106 (unbranded lighting fixtures). Could you share your standard airfreight and LCL sea rates?",
)

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
LIVE_LOG_FILE = DATA_DIR / "alibaba_live.log"


def is_predraft_fresh(pre_vetted_at: str | None, max_age_hours: float = 24.0) -> bool:
    """Returns True when pre_vetted_at is within max_age_hours (protects against stale pre-drafts)."""
    if not pre_vetted_at:
        return True
    try:
        dt = datetime.fromisoformat(str(pre_vetted_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        return age_h <= max_age_hours
    except Exception:
        return False


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [ALIBABA-CHAT] {msg}"
    print(line, flush=True)
    LIVE_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _chat_gate_block_reason(state: dict[str, Any]) -> tuple[str, str]:
    """Returns (status, log_message) when :9223 must skip due to pause_until or shared-IP cooldown."""
    pu = state.get("pause_until")
    if pu:
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(pu):
                return "paused_gate", f"Alibaba paused until {pu}."
        except Exception:
            pass
    cd_active, cd_until = get_shared_cooldown()
    if cd_active:
        return "shared_ip_cooldown", f"Shared-IP Alibaba cooldown active until {cd_until} — skipping to avoid the slider."
    return "", ""


def run_chatter(cdp_url: str, api_base: str, max_dms: int, live: bool, daily_cap: int | None = None) -> dict[str, Any]:
    paused, p_src = is_automation_paused(api_base, channel="alibaba")
    if paused and live:
        log_live(f"Global Pause active ({p_src}). Skipping live Alibaba chatter.")
        return {"status": "paused_global", "sent": 0}

    state = load_state()
    state.setdefault("daily_sent", {})
    state.setdefault("contacted_ids", [])
    if daily_cap is None:
        daily_cap = get_alibaba_warmup_daily_cap(state)
    block_status, block_msg = _chat_gate_block_reason(state)
    if block_status:
        log_live(block_msg)
        return {"status": block_status, "sent": 0}

    today = datetime.now().strftime("%Y-%m-%d")
    sent_today = int(state["daily_sent"].get(today, 0))
    if live and sent_today >= daily_cap:
        log_live(f"Daily Alibaba outreach cap reached ({sent_today}/{daily_cap}).")
        return {"status": "daily_cap_reached", "sent": 0}

    policy = get_automation_policy(api_base)
    one_shot_only = bool(policy.get("one_shot_outreach_only", True))
    watch_inbox = bool(policy.get("inbox_watcher_enabled", False))

    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?limit=1000").json()
    contacted_set = (
        set(state["contacted_ids"])
        | set(state.get("skipped_blind_form_ids") or [])
        | set(state.get("skipped_unreachable_ids") or [])
    )
    targets = [
        f
        for f in all_fwds
        if f["id"] not in contacted_set
        and not f.get("last_contacted_at")
        and f.get("chat_button_verified") is not False
        and f.get("state") not in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "DISQUALIFIED", "DISQUALIFIED_HARD")
        and "alibaba.com" in (f.get("website_url") or "").lower()
        and not is_junk_company_name(f.get("company_name") or "")
    ]
    # Fast-path priority: pre-vetted `ready_to_chat=True` leads FIRST (with Air Freight prioritized inside each tier!)
    targets.sort(
        key=lambda f: (
            0 if f.get("ready_to_chat") else 1,
            0 if "air" in (f.get("service_modes") or "").lower() else 1,
        )
    )
    # Ask Qwen 3.8 Flash AI Lead Judge to rank candidates (preserving ready_to_chat=True priority!)
    ready_targets = [f for f in targets if f.get("ready_to_chat")]
    unvetted_targets = [f for f in targets if not f.get("ready_to_chat")]
    if len(ready_targets) < max_dms and len(unvetted_targets) >= 2:
        try:
            cand_pool = unvetted_targets[:12]
            rr = client.post(
                "/api/discovery/ai-rank-leads",
                json={"channel": "alibaba", "candidate_ids": [f["id"] for f in cand_pool], "limit": max_dms},
            )
            if rr.status_code == 200:
                rj = rr.json()
                ranked_ids = rj.get("ranked_ids") or []
                if ranked_ids:
                    by_id = {f["id"]: f for f in unvetted_targets}
                    reordered = [by_id[i] for i in ranked_ids if i in by_id]
                    tail = [f for f in unvetted_targets if f["id"] not in set(ranked_ids)]
                    unvetted_targets = reordered + tail
                    if reordered:
                        log_live(f"[AI-JUDGE] ({rj.get('source')}) Top Alibaba pick: {reordered[0]['company_name']} — {rj.get('top_reason', '')}")
        except Exception:
            pass
    targets = (ready_targets + unvetted_targets)[:max_dms]
    log_live(f"Found {len(targets)} uncontacted Alibaba forwarders (cap {sent_today}/{daily_cap}, live={live}).")
    if not targets:
        client.close()
        return {"status": "no_targets", "sent": 0}

    sent_count = 0
    gate_hit = False
    gate_kind = "slider"
    gate_detail = "Alibaba Auto-Chatter verification gate"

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

            # Fast-Path: reuse fresh pre-drafted opener from Scraper :9224 when valid (saves Qwen latency!)
            used_predraft = False
            msg_text = ""
            predraft = (fwd.get("pre_drafted_opener") or "").strip()
            if fwd.get("ready_to_chat") and predraft and is_predraft_fresh(fwd.get("pre_vetted_at"), max_age_hours=24.0):
                ok_pre, _ = validate_outbound_reply(predraft, cname, "")
                if ok_pre:
                    msg_text = predraft
                    used_predraft = True
                    log_live(f"  [FAST-PATH READY_TO_CHAT] Reusing fresh pre-drafted opener for #{fid} {cname}.")
            if not msg_text:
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
            if detect_alibaba_gate(page) and not try_gate_autosolve(
                page, api_base, "alibaba_chatter", detect_alibaba_gate_kind, log_live
            ):
                gate_hit = True
                gate_kind = detect_alibaba_gate_kind(page) or "slider"
                gate_detail = f"Chatter (:9223) hit {gate_kind} opening #{fid} {cname}"
                break

            # Fast-path dwell if pre-vetted on :9224; guest-fallback contact grab if :9224 saw 0 contacts!
            has_existing_contacts = bool(fwd.get("whatsapp_number") or fwd.get("viber_number") or fwd.get("primary_email"))
            if used_predraft and has_existing_contacts:
                human_read_supplier_profile(page, min_s=2.5, max_s=4.5)
            else:
                human_read_supplier_profile(page, min_s=5.0, max_s=9.0)
                try:
                    scraped_c = scrape_alibaba_store_contacts(page, url, check_contactinfo=True, detect_gate_fn=detect_alibaba_gate)
                    contact_patch: dict[str, Any] = {}
                    for ck in ("primary_email", "whatsapp_number", "viber_number", "wechat_id"):
                        if scraped_c.get(ck) and not fwd.get(ck):
                            contact_patch[ck] = scraped_c[ck]
                    if scraped_c.get("phone_numbers"):
                        contact_patch["phone_numbers"] = scraped_c["phone_numbers"]
                    if contact_patch and live:
                        client.patch(f"/api/forwarders/{fid}", json=contact_patch)
                        log_live(f"  [CONTACTS CAPTURED #{fid}] {cname}: {contact_patch}")
                except Exception:
                    pass
            if detect_alibaba_gate(page) and not try_gate_autosolve(
                page, api_base, "alibaba_chatter", detect_alibaba_gate_kind, log_live
            ):
                gate_hit = True
                gate_kind = detect_alibaba_gate_kind(page) or "slider"
                gate_detail = f"Chatter (:9223) hit {gate_kind} scraping contacts for #{fid} {cname}"
                break
            if not live:
                if find_visible_locator(page, ALIBABA_CONTACT_BUTTON_SELECTORS) is None:
                    log_live(f"  [SKIP] {cname}: no Chat/Contact button found.")
                    continue
                log_live(f"  [DRY-RUN READY] {cname}: {msg_text[:110]}...")
                sent_count += 1
                continue

            target_page, composer_ctx, box, open_status = open_alibaba_supplier_composer(
                ctx, page, detect_alibaba_gate
            )
            if open_status == "no_button":
                log_live(f"  [SKIP] {cname}: no Chat/Contact button found — marking skipped_unreachable_ids.")
                record_flight_event(
                    channel="alibaba",
                    job="alibaba_chatter",
                    event="no_button",
                    detail=f"No Chat/Contact button on profile or storefront root",
                    page=page,
                    forwarder_id=fid,
                    company_name=cname,
                    url=url,
                    api_base=api_base,
                )
                sk_u = state.setdefault("skipped_unreachable_ids", [])
                if fid not in sk_u:
                    sk_u.append(fid)
                    save_state(state)
                continue
            if open_status == "gate_hit" and target_page is not None and try_gate_autosolve(
                target_page, api_base, "alibaba_chatter", detect_alibaba_gate_kind, log_live
            ):
                target_page, composer_ctx, box, open_status = open_alibaba_supplier_composer(
                    ctx, page, detect_alibaba_gate
                )
            if open_status == "gate_hit":
                gate_kind = (detect_alibaba_gate_kind(target_page) if target_page is not None else "") or "slider"
                gate_detail = f"Chatter (:9223) hit {gate_kind} opening composer for #{fid} {cname}"
                record_flight_event(
                    channel="alibaba",
                    job="alibaba_chatter",
                    event="gate_hit",
                    detail="Verification/login gate opened on Chat click",
                    page=target_page,
                    forwarder_id=fid,
                    company_name=cname,
                    url=url,
                    api_base=api_base,
                )
                if target_page is not page:
                    try:
                        target_page.close()
                    except Exception:
                        pass
                gate_hit = True
                break
            if open_status != "ready":
                log_live(f"  [SKIP] {cname}: chat composer did not open — marking skipped_unreachable_ids.")
                record_flight_event(
                    channel="alibaba",
                    job="alibaba_chatter",
                    event="no_composer",
                    detail="Alibaba chat composer did not open on profile or storefront root",
                    page=target_page,
                    forwarder_id=fid,
                    company_name=cname,
                    url=url,
                    api_base=api_base,
                )
                sk_u = state.setdefault("skipped_unreachable_ids", [])
                if fid not in sk_u:
                    sk_u.append(fid)
                    save_state(state)
                if target_page is not page:
                    try:
                        target_page.close()
                    except Exception:
                        pass
                continue

            # Wait briefly for OneTalk history to hydrate, then abort if blind form or ANY prior outbound bubble exists!
            target_page.wait_for_timeout(1800)
            blocked_prior, prior_reason = has_prior_alibaba_outbound(
                target_page, composer_ctx, box, reject_blind_form=one_shot_only
            )
            if blocked_prior:
                if target_page is not page:
                    try:
                        target_page.close()
                    except Exception:
                        pass
                if prior_reason.startswith("prior_outbound_bubbles"):
                    log_live(f"  [SKIP ALREADY_MESSAGED_IN_BROWSER] #{fid} {cname}: {prior_reason} — protecting shared account!")
                    if fid not in state["contacted_ids"]:
                        state["contacted_ids"].append(fid)
                        save_state(state)
                    try:
                        client.post(
                            f"/api/forwarders/{fid}/mark-already-contacted",
                            json={"reason": f"alibaba:{prior_reason}", "channel": "alibaba"},
                        )
                    except Exception:
                        pass
                else:
                    log_live(f"  [SKIP BLIND_CONTACT_FORM] #{fid} {cname}: {prior_reason} — skipping to protect shared account.")
                    sk = state.setdefault("skipped_blind_form_ids", [])
                    if fid not in sk:
                        sk.append(fid)
                        save_state(state)
                continue

            ok_send = send_alibaba_composer_message(
                target_page, composer_ctx, box, msg_text, human_type, log_fn=log_live
            )
            if target_page is not page:
                try:
                    target_page.close()
                except Exception:
                    pass
            if not ok_send:
                log_live(f"  [FAILED SEND] {cname}: Send button/delivery not confirmed — NOT marking sent.")
                continue

            sent_count += 1
            reset_channel_streak("alibaba")
            state["daily_sent"][today] = sent_today + sent_count
            state["contacted_ids"].append(fid)
            try:
                client.patch(f"/api/forwarders/{fid}", json={"ready_to_chat": False})
            except Exception:
                pass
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

        if sent_count > 0 and not gate_hit and watch_inbox:
            try:
                page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=35000)
            except Exception:
                pass

    if gate_hit:
        info = apply_gate_pause_to_state(
            state,
            source="chat",
            port=9223,
            job="alibaba_chatter",
            kind=gate_kind,
            detail=gate_detail,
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
    policy = get_automation_policy(api_base)
    if policy.get("one_shot_outreach_only", True):
        log_live("[ONE-SHOT MODE] Alibaba 4h follow-up disabled — zero follow-up messages allowed.")
        return {"status": "disabled_one_shot_mode", "sent": 0}
    paused, _ = is_automation_paused(api_base, channel="alibaba")
    if paused and live:
        return {"status": "paused_global", "sent": 0}

    state = load_state()
    block_status, block_msg = _chat_gate_block_reason(state)
    if block_status:
        log_live(block_msg)
        return {"status": block_status, "sent": 0}
    nudged_ids = set(state.get("nudged_ids") or [])
    needs_human = set(state.get("needs_human") or [])
    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?limit=1000").json()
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
    gate_kind = "slider"
    gate_detail = f"Follow-up (:9223) gate on #{fid} {cname}"
    sent = 0
    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log_live(f"[FOLLOWUP] Opening silent Alibaba supplier #{fid} {cname} (>= {min_hours:.0f}h no reply)...")
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if detect_alibaba_gate(page) and not try_gate_autosolve(
            page, api_base, "alibaba_chatter_followup", detect_alibaba_gate_kind, log_live
        ):
            gate_hit = True
            gate_kind = detect_alibaba_gate_kind(page) or "slider"
        else:
            human_read_supplier_profile(page, min_s=3.5, max_s=6.5)
            if not live:
                if find_visible_locator(page, ALIBABA_CONTACT_BUTTON_SELECTORS) is not None:
                    log_live(f"  [DRY-RUN FOLLOWUP READY] #{fid} {cname}: {msg_text[:90]}...")
                    sent = 1
            else:
                target_page, composer_ctx, box, open_status = open_alibaba_supplier_composer(
                    ctx, page, detect_alibaba_gate
                )
                if open_status == "gate_hit" and target_page is not None and try_gate_autosolve(
                    target_page, api_base, "alibaba_chatter_followup", detect_alibaba_gate_kind, log_live
                ):
                    target_page, composer_ctx, box, open_status = open_alibaba_supplier_composer(
                        ctx, page, detect_alibaba_gate
                    )
                if open_status == "gate_hit":
                    gate_hit = True
                    gate_kind = (detect_alibaba_gate_kind(target_page) if target_page is not None else "") or "slider"
                elif open_status == "ready":
                    ok_send = send_alibaba_composer_message(
                        target_page, composer_ctx, box, msg_text, human_type, log_fn=log_live
                    )
                    if ok_send:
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
                    else:
                        log_live(f"  [FAILED FOLLOWUP SEND] #{fid} {cname}: Send not confirmed.")
                if target_page is not page:
                    try:
                        target_page.close()
                    except Exception:
                        pass
                # Return cleanly to Alibaba inbox after follow-up (never re-navigate into a gate)
                if not gate_hit:
                    try:
                        page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=35000)
                    except Exception:
                        pass

    if gate_hit:
        info = apply_gate_pause_to_state(
            state,
            source="chat",
            port=9223,
            job="alibaba_followup",
            kind=gate_kind,
            detail=gate_detail,
            pause_key="pause_until",
            alert_fn=send_telegram_alert,
            api_base=api_base,
        )
        save_state(state)
        log_live(
            f"ALIBABA VERIFICATION GATE HIT ({gate_kind}) during follow-up — paused {info['pause_hours']:g}h until {info['pause_until']}; "
            f"shared-IP cooldown on :9224 until {info['shared_cooldown_until']}."
        )
    client.close()
    return {"status": "gate_paused" if gate_hit else "completed", "sent": sent}


def run_alibaba_enrich(cdp_url: str, api_base: str, live: bool) -> dict[str, Any]:
    """Productive idle browse: visits 1 un-enriched Alibaba lead profile to extract Email/WhatsApp/WeChat."""
    paused, _ = is_automation_paused(api_base, channel="alibaba")
    if paused and live:
        return {"status": "paused_global", "enriched": 0}

    state = load_state()
    block_status, block_msg = _chat_gate_block_reason(state)
    if block_status:
        log_live(block_msg)
        return {"status": block_status, "enriched": 0}
    enriched_ids = set(state.get("enriched_ids") or [])
    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    all_fwds = client.get("/api/forwarders?limit=1000").json()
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
    gate_kind = "slider"
    gate_detail = f"Enrich (:9223) gate on #{fid} {cname}"
    found_contacts: dict[str, str] = {}

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        log_live(f"[ENRICH] Browsing Alibaba profile #{fid} {cname} for direct Email/WhatsApp/WeChat...")
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        if detect_alibaba_gate(page) and not try_gate_autosolve(
            page, api_base, "alibaba_enrich", detect_alibaba_gate_kind, log_live
        ):
            gate_hit = True
            gate_kind = detect_alibaba_gate_kind(page) or "slider"
        else:
            human_read_supplier_profile(page, min_s=5.0, max_s=9.0)
            found_contacts = scrape_alibaba_store_contacts(
                page, url, check_contactinfo=True, detect_gate_fn=detect_alibaba_gate
            )
            if detect_alibaba_gate(page) and not try_gate_autosolve(
                page, api_base, "alibaba_enrich", detect_alibaba_gate_kind, log_live
            ):
                gate_hit = True
                gate_kind = detect_alibaba_gate_kind(page) or "slider"
            else:
                if not found_contacts:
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
                    log_live(f"  [ENRICHED #{fid}] {cname}: profile & contactinfo reviewed (no public direct email/WA/Viber listed).")
                enr = state.setdefault("enriched_ids", [])
                if fid not in enr:
                    enr.append(fid)
                today = datetime.now().strftime("%Y-%m-%d")
                de = state.setdefault("daily_enriches", {})
                de[today] = int(de.get(today, 0)) + 1
                state["last_enrich_at"] = time.time()
                save_state(state)
                if get_automation_policy(api_base).get("inbox_watcher_enabled", False):
                    try:
                        page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=35000)
                    except Exception:
                        pass

    if gate_hit:
        info = apply_gate_pause_to_state(
            state,
            source="chat",
            port=9223,
            job="alibaba_enrich",
            kind=gate_kind,
            detail=gate_detail,
            pause_key="pause_until",
            alert_fn=send_telegram_alert,
            api_base=api_base,
        )
        save_state(state)
        log_live(
            f"ALIBABA VERIFICATION GATE HIT ({gate_kind}) during profile enrichment — paused {info['pause_hours']:g}h until {info['pause_until']}; "
            f"shared-IP cooldown on :9224 until {info['shared_cooldown_until']}."
        )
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
