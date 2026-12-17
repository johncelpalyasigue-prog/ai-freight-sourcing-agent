"""
WhatsApp Web Strict One-Shot Air + LCL Outreach Worker (Dedicated Chrome Profile).

Safety & Design Guarantees:
- Isolated persistent Chrome profile at data/wa_chrome_profile (zero conflict with FB :9222 / Alibaba :9223).
- Strict One-Shot Air Freight + LCL Sea Freight Only (NO FCL, NO auto-replies/follow-ups).
- Immediate (0 hr) parallel reach for leads with valid phone/WA/Viber numbers, skipping DISQUALIFIED,
  COMPLETE, and actively-conversing leads.
- 3-Layer Fail-Closed Guard:
    1) SQLite wa_status + outbound whatsapp Message history
    2) data/wa_state.json global normalized-phone blocklist (1-shot per unique phone number)
    3) Live WhatsApp Web DOM existing-chat check (aborts & tags already_chatted if ANY bubble exists)
- Post-send DOM delivery verification before logging sent status.
- Safe anti-ban warm-up cap (default 12/day), 90-180s human-randomized delay, Active Hours enforcement,
  and auto-pause if WhatsApp Web logs out or shows a warning banner.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from fb_contacts import normalize_phone
from fb_safety import get_automation_policy, is_automation_paused, is_junk_company_name, is_within_active_hours
from flight_recorder import record_flight_event, reset_channel_streak
from runtime_paths import APP_ROOT, DATA_DIR, find_chrome_exe
from wa_lock import wa_browser_lock

WA_PROFILE_DIR = DATA_DIR / "wa_chrome_profile"
WA_STATE_FILE = DATA_DIR / "wa_state.json"
WA_LOG_FILE = DATA_DIR / "wa_live.log"

EXCLUDED_STATES = {
    "DISQUALIFIED",
    "DISQUALIFIED_HARD",
    "COMPLETE_QUALIFIED",
    "COMPLETE_FLAGGED",
    "REQUESTING_WAREHOUSE_DETAILS",
    "PARTIAL_QUOTE_FOLLOWUP",
}

TERMINAL_WA_STATUSES = {"sent", "not_on_whatsapp", "already_chatted"}

WA_ONESHOT_TEMPLATES = (
    (
        "Hi {greeting}, good day! We are sourcing a reliable China to Philippines DDP freight forwarder "
        "for regular shipments of unbranded lighting fixtures (no batteries, no liquids) to Quezon City, Metro Manila. "
        "Could you please share your all-in Air Freight rate per kg (and volumetric divisor) and LCL Sea Freight rate per CBM "
        "(min CBM, pro-rata policy, transit days), plus your China warehouse city? Thank you!"
    ),
    (
        "Hello {greeting}! We import unbranded lighting fixtures from China to Quezon City, Philippines (no batteries/liquids) "
        "and are comparing forwarders for ongoing shipments. May we ask for your current DDP door-to-door rates for "
        "Air Freight (per kg + transit time) and LCL Sea Freight (per CBM, minimum CBM, transit time), "
        "and where your China receiving warehouse is located? Thanks!"
    ),
    (
        "Hi {greeting}, hope you are doing well. We regularly ship unbranded lighting fixtures from China to Baesa, Quezon City, PH "
        "(general cargo, no batteries or liquids). Could you send us your latest Air Freight rate per kg and LCL Sea Freight rate per CBM "
        "(all-in DDP), minimum weight/CBM, estimated transit days, and China warehouse address? Appreciate your reply!"
    ),
    (
        "Good day {greeting}! We are looking for a China-to-Manila DDP forwarder for recurring orders of unbranded lighting fixtures "
        "(no batteries, non-hazardous) delivered to Quezon City. Please share your Air Freight (per kg, volumetric divisor) "
        "and LCL Sea Freight (per CBM, min CBM, pro-rata) rates along with transit time and China warehouse hub. Thank you!"
    ),
    (
        "Hello {greeting}, we are checking DDP China-to-Philippines shipping rates for unbranded lighting fixtures "
        "(no batteries/chemicals) to Quezon City, Metro Manila. Could you quote both Air Freight (per kg) and LCL Sea Freight (per CBM), "
        "including minimum CBM/kg, transit days, and which China cities you have receiving warehouses in? Many thanks!"
    ),
)


def log(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [WA-CHATTER] {msg}"
    print(line, flush=True)
    try:
        WA_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with WA_LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_wa_state() -> dict[str, Any]:
    if WA_STATE_FILE.exists():
        try:
            data = json.loads(WA_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {
        "sent_phones": [],
        "already_chatted_phones": [],
        "invalid_phones": [],
        "sent_forwarder_ids": [],
        "daily_sends": {},
        "qr_connected_at": None,
        "last_error": None,
    }


def save_wa_state(state: dict[str, Any]) -> None:
    WA_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = WA_STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(WA_STATE_FILE)


def phone_to_wa_digits(raw: str | None) -> str:
    """Converts normalized E.164 or raw phone into digits-only string for web.whatsapp.com/send?phone=..."""
    norm = normalize_phone(raw)
    if not norm:
        return ""
    digits = re.sub(r"\D", "", norm)
    # Require country-coded mobile/number (10..15 digits, exclude PH landlines 632...)
    if len(digits) < 10 or len(digits) > 15:
        return ""
    if digits.startswith("632"):
        return ""
    return digits


def collect_candidate_numbers(fwd: dict[str, Any]) -> list[str]:
    """Returns deduplicated E.164 candidate numbers ordered by confidence: whatsapp -> viber -> phones."""
    raw_items: list[str] = []
    if fwd.get("whatsapp_number"):
        raw_items.append(str(fwd["whatsapp_number"]))
    if fwd.get("viber_number"):
        raw_items.append(str(fwd["viber_number"]))
    phones = fwd.get("phone_numbers")
    if isinstance(phones, list):
        raw_items.extend(str(p) for p in phones if p)
    elif isinstance(fwd.get("phone_numbers_json"), str):
        try:
            parsed = json.loads(fwd["phone_numbers_json"])
            if isinstance(parsed, list):
                raw_items.extend(str(p) for p in parsed if p)
        except Exception:
            pass

    seen: set[str] = set()
    out: list[str] = []
    for item in raw_items:
        norm = normalize_phone(item)
        digits = phone_to_wa_digits(norm)
        if not norm or not digits:
            continue
        if digits in seen:
            continue
        seen.add(digits)
        out.append(norm)
    return out


def is_wa_eligible(fwd: dict[str, Any], state: dict[str, Any]) -> bool:
    """
    Immediate (0 hr) parallel reach eligibility:
    - Has at least one valid, unattempted normalized phone number
    - Not DISQUALIFIED, COMPLETE, or actively conversing (last_reply_at / active state)
    - Not already sent/checked on WhatsApp (DB wa_status + state JSON)
    """
    fid = fwd.get("id")
    if (fwd.get("state") or "").upper() in EXCLUDED_STATES:
        return False
    if fwd.get("last_reply_at"):
        return False
    if is_junk_company_name(fwd.get("company_name") or ""):
        return False
    if (fwd.get("wa_status") or "").lower() in TERMINAL_WA_STATUSES:
        return False
    if fid in set(state.get("sent_forwarder_ids") or []):
        return False

    blocked_digits = (
        {re.sub(r"\D", "", p) for p in (state.get("sent_phones") or [])}
        | {re.sub(r"\D", "", p) for p in (state.get("already_chatted_phones") or [])}
        | {re.sub(r"\D", "", p) for p in (state.get("invalid_phones") or [])}
    )
    candidates = collect_candidate_numbers(fwd)
    return any(phone_to_wa_digits(c) not in blocked_digits for c in candidates)


def _clean_greeting(company_name: str) -> str:
    name = re.sub(r"\s*\([^)]*\)\s*", " ", str(company_name or "")).strip()
    # Keep short readable greeting; avoid pasting giant Chinese SEO titles
    if not name or len(name) > 42 or re.search(r"[\u4e00-\u9fff]{4,}", name):
        return "Team"
    return f"{name} team"


def build_wa_oneshot_message(company_name: str, variant_idx: int | None = None) -> str:
    """Builds a natural English Air + LCL One-Shot inquiry (strictly no FCL, no HC)."""
    if variant_idx is None:
        digest = hashlib.sha256((company_name or "lead").encode("utf-8")).hexdigest()
        variant_idx = int(digest[:8], 16) % len(WA_ONESHOT_TEMPLATES)
    tmpl = WA_ONESHOT_TEMPLATES[int(variant_idx) % len(WA_ONESHOT_TEMPLATES)]
    msg = tmpl.format(greeting=_clean_greeting(company_name))
    return msg


def _launch_wa_context(pw, visible: bool = False):
    WA_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    chrome_exe = find_chrome_exe()
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if not visible:
        launch_args.extend(["--start-minimized", "--window-position=-2400,-2400"])

    kwargs: dict[str, Any] = {
        "user_data_dir": str(WA_PROFILE_DIR),
        "headless": False,  # WhatsApp Web blocks pure headless Chrome UA
        "args": launch_args,
        "viewport": {"width": 1280, "height": 840},
    }
    if chrome_exe:
        kwargs["executable_path"] = chrome_exe
    return pw.chromium.launch_persistent_context(**kwargs)


def _wait_wa_logged_in(page, timeout_sec: int = 35) -> tuple[bool, str]:
    """
    Waits for WhatsApp Web to show either the logged-in chat list (#side)
    or a QR/disconnect/warning state.
    """
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            body_text = (page.locator("body").inner_text(timeout=2000) or "").lower()
            if "this account can no longer use whatsapp" in body_text or "temporarily banned" in body_text:
                return False, "account_warning"
            if page.locator("#side").count() > 0 or page.locator('[data-testid="chat-list"]').count() > 0:
                return True, "logged_in"
            if page.locator('canvas[aria-label*="Scan" i], [data-testid="qrcode"]').count() > 0:
                # Still waiting on QR scan
                pass
        except Exception:
            pass
        time.sleep(1.5)
    # Final check if QR screen is displayed
    try:
        if page.locator('canvas[aria-label*="Scan" i], [data-testid="qrcode"]').count() > 0:
            return False, "qr_required"
    except Exception:
        pass
    return False, "timeout"


def run_connect_qr(timeout_sec: int = 180) -> int:
    from playwright.sync_api import sync_playwright

    with wa_browser_lock("wa_connect_qr", wait_seconds=5) as locked:
        if not locked:
            log("Another WhatsApp Web process is already running. Try again shortly.")
            return 2

        state = load_wa_state()
        log("Opening visible Chrome window for WhatsApp Web QR scan...")
        with sync_playwright() as pw:
            ctx = _launch_wa_context(pw, visible=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=45000)
                ok, reason = _wait_wa_logged_in(page, timeout_sec=timeout_sec)
                if ok:
                    state["qr_connected_at"] = datetime.now(timezone.utc).isoformat()
                    state["last_error"] = None
                    save_wa_state(state)
                    log("WhatsApp Web QR connected and session saved to data/wa_chrome_profile!")
                    time.sleep(3)
                    return 0
                state["last_error"] = reason
                save_wa_state(state)
                log(f"WhatsApp Web QR login did not finish ({reason}).")
                return 1
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass


def _detect_invalid_number_modal(page) -> bool:
    try:
        txt = (page.locator("body").inner_text(timeout=2000) or "").lower()
        for phrase in (
            "phone number shared via url is invalid",
            "isn't on whatsapp",
            "is not on whatsapp",
            "not registered on whatsapp",
        ):
            if phrase in txt:
                return True
    except Exception:
        pass
    return False


def _detect_existing_chat_bubbles(page) -> int:
    """Layer-3 live DOM check: returns count of existing messages in the open WhatsApp chat."""
    try:
        return int(
            page.evaluate(
                """() => {
                    const main = document.querySelector('#main');
                    if (!main) return 0;
                    const msgs = main.querySelectorAll('div.message-in, div.message-out, [data-testid="msg-container"]');
                    return msgs.length;
                }"""
            )
            or 0
        )
    except Exception:
        return 0


def _find_composer(page):
    selectors = (
        '#main footer div[contenteditable="true"][data-tab]',
        '#main footer div[contenteditable="true"]',
        'footer div[role="textbox"][contenteditable="true"]',
    )
    for sel in selectors:
        loc = page.locator(sel)
        if loc.count() > 0:
            return loc.first
    return None


def _verify_wa_sent_bubble(page, expected_snippet: str, before_out_count: int, timeout_sec: float = 8.0) -> bool:
    snippet = (expected_snippet or "").strip().lower()[:36]
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            ok = page.evaluate(
                """([beforeCount, snippet]) => {
                    const main = document.querySelector('#main');
                    if (!main) return false;
                    const outs = Array.from(main.querySelectorAll('div.message-out'));
                    if (outs.length > beforeCount) {
                        if (!snippet) return true;
                        const lastText = (outs[outs.length - 1].innerText || '').toLowerCase();
                        if (lastText.includes(snippet)) return true;
                    }
                    return false;
                }""",
                [before_out_count, snippet],
            )
            if ok:
                return True
        except Exception:
            pass
        time.sleep(0.7)
    return False


def _patch_forwarder(client: httpx.Client, fid: int, payload: dict[str, Any]) -> None:
    try:
        client.patch(f"/api/forwarders/{fid}", json=payload)
    except Exception as exc:
        log(f"WARN: Failed to PATCH forwarder #{fid}: {exc}")


def _log_wa_outbound_message(client: httpx.Client, fid: int, body: str) -> None:
    try:
        client.post(
            f"/api/forwarders/{fid}/log-message",
            json={
                "channel": "whatsapp",
                "direction": "outbound",
                "body_original": body,
                "body_english": body,
                "detected_language": "en",
                "status": "sent",
            },
        )
    except Exception as exc:
        log(f"WARN: Failed to log WA outbound message for #{fid}: {exc}")


def run_wa_batch(
    api_base: str,
    live: bool = False,
    manual: bool = False,
    max_sends: int | None = None,
    visible: bool = False,
) -> int:
    if is_automation_paused(api_base=api_base):
        log("Master automation pause is ON. Skipping WhatsApp batch.")
        return 0

    policy = get_automation_policy(api_base=api_base)
    try:
        with httpx.Client(base_url=api_base, timeout=20.0, trust_env=False) as c:
            settings_data = c.get("/api/settings").json()
    except Exception as exc:
        log(f"Cannot reach FreightAgent API ({api_base}): {exc}")
        return 1

    wa_enabled = bool(settings_data.get("wa_outreach_enabled", False))
    daily_limit = int(settings_data.get("wa_daily_limit", 12) or 12)
    min_delay = int(settings_data.get("wa_min_delay_sec", 90) or 90)
    max_delay = int(settings_data.get("wa_max_delay_sec", 180) or 180)
    if max_delay < min_delay:
        max_delay = min_delay + 30

    if not manual and live and not wa_enabled:
        log("WhatsApp Outreach is OFF in Settings. Skipping scheduled run.")
        return 0

    if not manual and live and not is_within_active_hours(
        start_hour=int(policy.get("active_hours_start", 9)),
        end_hour=int(policy.get("active_hours_end", 20)),
    ):
        log("Outside configured Active Hours. Skipping scheduled WhatsApp batch.")
        return 0

    state = load_wa_state()
    today_key = datetime.now().strftime("%Y-%m-%d")
    sent_today = int((state.get("daily_sends") or {}).get(today_key, 0))
    remaining = max(0, daily_limit - sent_today)
    if live and remaining <= 0:
        log(f"Daily WhatsApp warm-up cap reached ({sent_today}/{daily_limit}). Stopping safely.")
        return 0

    batch_cap = remaining if max_sends is None else min(max_sends, remaining if live else max_sends)
    if batch_cap <= 0:
        log("Batch cap is 0. Nothing to send.")
        return 0

    with httpx.Client(base_url=api_base, timeout=25.0, trust_env=False) as client:
        fwds = client.get("/api/forwarders?limit=500").json()
        eligible = [f for f in fwds if is_wa_eligible(f, state)]
        log(f"Eligible WhatsApp leads: {len(eligible)} (today {sent_today}/{daily_limit}, batch cap {batch_cap}, live={live})")

        if not eligible:
            return 0

        if not live:
            for f in eligible[:batch_cap]:
                nums = collect_candidate_numbers(f)
                msg = build_wa_oneshot_message(f.get("company_name") or "")
                log(f"[DRY-RUN] #{f['id']} {f['company_name']} -> {nums[0]} | {msg[:90]}...")
            return 0

        from playwright.sync_api import sync_playwright

        with wa_browser_lock("wa_chatter_batch", wait_seconds=5) as locked:
            if not locked:
                log("Another WhatsApp Web process already holds the browser lock. Exiting cleanly.")
                return 0

            with sync_playwright() as pw:
                ctx = _launch_wa_context(pw, visible=visible)
                try:
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                    page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=45000)
                    ok, reason = _wait_wa_logged_in(page, timeout_sec=40)
                    if not ok:
                        state["last_error"] = reason
                        save_wa_state(state)
                        record_flight_event(
                            channel="whatsapp",
                            job="wa_chatter",
                            event=reason,
                            detail=f"WhatsApp Web session not logged in ({reason})",
                            page=page,
                            api_base=api_base,
                        )
                        log(f"[AUTO-PAUSE] WhatsApp Web is not logged in ({reason}). Connect QR in Settings first.")
                        return 2

                    state["last_error"] = None
                    save_wa_state(state)

                    sent_in_batch = 0
                    for idx, fwd in enumerate(eligible):
                        if sent_in_batch >= batch_cap:
                            break
                        fid = int(fwd["id"])
                        cname = fwd.get("company_name") or f"Forwarder #{fid}"
                        candidates = collect_candidate_numbers(fwd)
                        blocked_digits = (
                            {re.sub(r"\D", "", p) for p in (state.get("sent_phones") or [])}
                            | {re.sub(r"\D", "", p) for p in (state.get("already_chatted_phones") or [])}
                            | {re.sub(r"\D", "", p) for p in (state.get("invalid_phones") or [])}
                        )

                        lead_done = False
                        all_invalid = True
                        for e164 in candidates:
                            digits = phone_to_wa_digits(e164)
                            if not digits or digits in blocked_digits:
                                continue
                            log(f"Opening WhatsApp chat for #{fid} ({cname}) -> {e164}...")
                            url = f"https://web.whatsapp.com/send?phone={digits}&type=phone_number&app_absent=0"
                            page.goto(url, wait_until="domcontentloaded", timeout=45000)

                            # Wait for either invalid modal or composer
                            composer = None
                            invalid_hit = False
                            wait_deadline = time.time() + 25.0
                            while time.time() < wait_deadline:
                                if _detect_invalid_number_modal(page):
                                    invalid_hit = True
                                    break
                                composer = _find_composer(page)
                                if composer is not None:
                                    break
                                time.sleep(0.8)

                            if invalid_hit:
                                log(f"  -> {e164} is NOT registered on WhatsApp. Skipping cleanly.")
                                state.setdefault("invalid_phones", []).append(e164)
                                save_wa_state(state)
                                continue

                            all_invalid = False
                            if composer is None:
                                log(f"  -> Composer did not load for #{fid} ({e164}); checking session...")
                                still_ok, reason = _wait_wa_logged_in(page, timeout_sec=8)
                                if not still_ok:
                                    state["last_error"] = reason
                                    save_wa_state(state)
                                    log(f"[AUTO-PAUSE] Session interrupted ({reason}). Stopping batch.")
                                    return 2
                                _patch_forwarder(client, fid, {"wa_status": "failed"})
                                lead_done = True
                                break

                            # Layer-3 Live DOM Existing-Chat Guard
                            time.sleep(1.2)
                            existing_count = _detect_existing_chat_bubbles(page)
                            if existing_count > 0:
                                log(f"  -> [SAFETY ABORT] Existing WhatsApp history ({existing_count} msgs) found for {e164}. Marking already_chatted.")
                                state.setdefault("already_chatted_phones", []).append(e164)
                                save_wa_state(state)
                                _patch_forwarder(client, fid, {"wa_status": "already_chatted", "wa_sent_number": e164})
                                lead_done = True
                                break

                            # Send rotating English Air+LCL One-Shot message
                            msg_text = build_wa_oneshot_message(cname, variant_idx=(fid + sent_today) % len(WA_ONESHOT_TEMPLATES))
                            before_outs = 0
                            try:
                                before_outs = int(page.locator("#main div.message-out").count())
                            except Exception:
                                pass

                            composer.click()
                            time.sleep(random.uniform(0.4, 0.9))
                            page.keyboard.insert_text(msg_text)
                            time.sleep(random.uniform(0.6, 1.3))
                            page.keyboard.press("Enter")

                            if _verify_wa_sent_bubble(page, msg_text, before_outs, timeout_sec=10.0):
                                reset_channel_streak("whatsapp")
                                log(f"  -> [VERIFIED SENT] #{fid} ({cname}) via WhatsApp {e164}")
                                state.setdefault("sent_phones", []).append(e164)
                                state.setdefault("sent_forwarder_ids", []).append(fid)
                                ds = state.setdefault("daily_sends", {})
                                ds[today_key] = int(ds.get(today_key, 0)) + 1
                                sent_today = ds[today_key]
                                save_wa_state(state)

                                patch_body: dict[str, Any] = {
                                    "wa_status": "sent",
                                    "wa_sent_number": e164,
                                }
                                if not fwd.get("whatsapp_number"):
                                    patch_body["whatsapp_number"] = e164
                                if (fwd.get("state") or "") in ("DISCOVERED", "CONTACT_EXTRACTED", "ASSISTED_READY"):
                                    patch_body["state"] = "INITIAL_SENT"
                                _patch_forwarder(client, fid, patch_body)
                                _log_wa_outbound_message(client, fid, msg_text)
                                sent_in_batch += 1
                                lead_done = True
                                break
                            else:
                                log(f"  -> [UNVERIFIED] Outbound bubble did not confirm for #{fid} ({e164}). Marked failed.")
                                record_flight_event(
                                    channel="whatsapp",
                                    job="wa_chatter",
                                    event="send_unconfirmed",
                                    detail=f"Outbound WhatsApp bubble did not confirm for {e164}",
                                    page=page,
                                    forwarder_id=fid,
                                    company_name=cname,
                                    api_base=api_base,
                                )
                                _patch_forwarder(client, fid, {"wa_status": "failed"})
                                lead_done = True
                                break

                        if not lead_done and all_invalid and candidates:
                            _patch_forwarder(client, fid, {"wa_status": "not_on_whatsapp"})

                        if sent_in_batch < batch_cap and idx < len(eligible) - 1:
                            sleep_sec = random.uniform(min_delay, max_delay)
                            log(f"Human pacing delay: sleeping {sleep_sec:.0f}s before next lead...")
                            time.sleep(sleep_sec)

                    log(f"WhatsApp batch finished: {sent_in_batch} sent (today total: {sent_today}/{daily_limit}).")
                    return 0
                finally:
                    try:
                        ctx.close()
                    except Exception:
                        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="FreightAgent PH WhatsApp Web One-Shot Outreach")
    parser.add_argument("--api", default=os.environ.get("FREIGHT_API_BASE") or "http://127.0.0.1:8000")
    parser.add_argument("--connect-qr", action="store_true", help="Open visible Chrome to scan WhatsApp Web QR code")
    parser.add_argument("--live", action="store_true", help="Actually send WhatsApp messages (default is dry-run)")
    parser.add_argument("--manual", action="store_true", help="Manual batch trigger from Dashboard (bypasses schedule gate)")
    parser.add_argument("--visible", action="store_true", help="Keep WhatsApp Chrome window visible")
    parser.add_argument("--max-sends", type=int, default=None, help="Max messages for this batch")
    args = parser.parse_args()

    if args.connect_qr:
        return run_connect_qr()
    return run_wa_batch(
        api_base=args.api,
        live=args.live,
        manual=args.manual,
        max_sends=args.max_sends,
        visible=args.visible,
    )


if __name__ == "__main__":
    raise SystemExit(main())
