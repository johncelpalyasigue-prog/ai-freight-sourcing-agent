"""
Dedicated Parallel Alibaba Scraper & Pre-Vetter Worker (CDP 127.0.0.1:9224 -> FreightAgent PH :8000).
Runs 100% concurrently with logged-in Alibaba Chat/Watcher (:9223) using its own Chrome profile
(C:\\SBAutomation\\FreightScraper), its own lock (data/scraper_browser.lock), and its own state file
(data/alibaba_scraper_state.json — NEVER touches data/alibaba_freight_state.json!).

Smart Auto-Refill Buffer:
- Maintains 10..30 pre-vetted `ready_to_chat=True` Alibaba leads (at least 50% Air Freight).
- When ready < 10 and unvetted < 5 (or ready Air < 5), harvests fresh Air+LCL suppliers on :9224 first.
- Pre-vets up to `max_prep` (default 5) storefronts per tick with polite 3-6s shared-IP pacing:
    1. Scrapes public company_profile.html + /contactinfo.html (WA/Viber/Phone/Email/WeChat)
    2. Verifies live Chat/Contact CTA button (pre-retires unreachable storefronts -> chat_button_verified=False)
    3. Pre-generates a unique Qwen Stage-1 opener (/assisted-draft?channel=alibaba) validated by validate_outbound_reply
    4. Patches `ready_to_chat=True`, `pre_drafted_opener`, `chat_button_verified=True` into SQLite
- If :9224 hits a slider CAPTCHA, pauses ONLY :9224 for 2h (Chat :9223 continues replying uninterrupted!).
"""
from __future__ import annotations

import argparse
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from playwright.sync_api import sync_playwright

from alibaba_harvester import (
    DEFAULT_QUERIES,
    detect_alibaba_gate,
    load_scraper_state,
    run_harvester,
    save_scraper_state,
)
from alibaba_human import (
    ALIBABA_CONTACT_BUTTON_SELECTORS,
    connect_over_cdp_with_recovery,
    find_visible_locator,
    scrape_alibaba_store_contacts,
)
from fb_safety import is_automation_paused, is_junk_company_name, send_telegram_alert, validate_outbound_reply
from flight_recorder import record_flight_event, reset_channel_streak
from runtime_paths import DATA_DIR
from scraper_lock import current_scraper_lock_owner, scraper_browser_lock

LIVE_LOG_FILE = DATA_DIR / "alibaba_live.log"
BUFFER_MIN = 10
BUFFER_MAX = 30
AIR_MIN = 5

AIR_PRIORITY_QUERIES = [
    "China to Philippines DDP air freight forwarder",
    "Guangzhou to Manila door to door DDP air cargo",
    "Shenzhen to Manila air freight DDP per kg",
]


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [ALIBABA-PREVET] {msg}"
    print(line, flush=True)
    LIVE_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def compute_prevet_plan(
    forwarders: list[dict[str, Any]],
    *,
    buffer_min: int = BUFFER_MIN,
    buffer_max: int = BUFFER_MAX,
    air_min: int = AIR_MIN,
    max_prep: int = 5,
) -> dict[str, Any]:
    """
    Pure deterministic planner for the 10..30 READY_TO_CHAT buffer with 50% Air Freight balance.
    Returns counts, whether harvesting is needed first, and ordered unvetted candidate list.
    """
    excluded = {"COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "DISQUALIFIED", "DISQUALIFIED_HARD"}
    ready_all = 0
    ready_air = 0
    unvetted: list[dict[str, Any]] = []

    for f in forwarders or []:
        if f.get("state") in excluded or f.get("last_contacted_at"):
            continue
        wurl = (f.get("website_url") or "").lower()
        src = (f.get("source") or "").lower()
        if "alibaba.com" not in wurl and "alibaba" not in src:
            continue
        if is_junk_company_name(f.get("company_name") or ""):
            continue
        if f.get("chat_button_verified") is False:
            continue
        if f.get("ready_to_chat"):
            ready_all += 1
            if "air" in (f.get("service_modes") or "").lower():
                ready_air += 1
        else:
            unvetted.append(f)

    needs_air = ready_air < air_min
    unvetted.sort(
        key=lambda f: (
            0 if (needs_air and "air" in (f.get("service_modes") or "").lower()) else (0 if "air" in (f.get("service_modes") or "").lower() else 1),
            -int(f.get("id") or 0),
        )
    )
    remaining_cap = max(0, buffer_max - ready_all)
    prep_quota = min(max_prep, remaining_cap)
    unvetted_air = sum(1 for f in unvetted if "air" in (f.get("service_modes") or "").lower())
    need_harvest = (ready_all < buffer_min and len(unvetted) < 5) or (needs_air and unvetted_air < 2 and ready_all < buffer_max)

    return {
        "ready_all": ready_all,
        "ready_air": ready_air,
        "unvetted_count": len(unvetted),
        "needs_air": needs_air,
        "need_harvest": need_harvest,
        "prep_quota": prep_quota,
        "candidates": unvetted[:prep_quota],
    }


def verify_storefront_has_chat_button(page, url: str, detect_gate_fn) -> tuple[bool, str]:
    """Checks if a live Chat/Contact CTA exists on company_profile.html or storefront root `/`."""
    if find_visible_locator(page, ALIBABA_CONTACT_BUTTON_SELECTORS) is not None:
        return True, "profile_chat_button"
    try:
        parsed = urlparse(url)
        if parsed.scheme and parsed.netloc:
            root_url = f"{parsed.scheme}://{parsed.netloc}/"
            if root_url.rstrip("/") != (page.url or "").rstrip("/"):
                page.goto(root_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1800)
                if detect_gate_fn(page):
                    return False, "gate_hit"
                if find_visible_locator(page, ALIBABA_CONTACT_BUTTON_SELECTORS) is not None:
                    return True, "storefront_root_chat_button"
    except Exception:
        pass
    return False, "no_chat_button"


def run_prevetter(
    cdp_url: str = "http://127.0.0.1:9224",
    api_base: str = "http://127.0.0.1:8000",
    max_prep: int = 5,
    live: bool = True,
) -> dict[str, Any]:
    paused, p_src = is_automation_paused(api_base, channel="alibaba")
    if paused and live:
        log_live(f"Alibaba channel paused ({p_src}). Skipping parallel pre-vetter.")
        return {"status": "paused_global", "prepped": 0}

    scr_state = load_scraper_state()
    pu = scr_state.get("scraper_pause_until")
    if pu:
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(pu):
                log_live(f"Scraper (:9224) paused until {pu} (Chat :9223 unaffected).")
                return {"status": "paused_scraper_gate", "prepped": 0}
        except Exception:
            pass

    client = httpx.Client(base_url=api_base, timeout=45.0, trust_env=False)
    try:
        all_fwds = client.get("/api/forwarders?limit=1000").json()
    except Exception as exc:
        log_live(f"Failed to load forwarders from API: {exc}")
        client.close()
        return {"status": "api_error", "prepped": 0}

    plan = compute_prevet_plan(all_fwds, max_prep=max_prep)
    if plan["prep_quota"] <= 0:
        log_live(
            f"[BUFFER FULL] Ready-to-Chat queue at {plan['ready_all']}/{BUFFER_MAX} "
            f"(Air={plan['ready_air']}) — skipping pre-vet (0 tokens, 0 clicks)."
        )
        client.close()
        return {"status": "buffer_full", "prepped": 0, "ready_all": plan["ready_all"]}

    # Top up raw leads on :9224 first if buffer is below minimum or Air leads are low
    harvested = 0
    if plan["need_harvest"]:
        queries = [AIR_PRIORITY_QUERIES[int(time.time()) % len(AIR_PRIORITY_QUERIES)], DEFAULT_QUERIES[1]] if plan["needs_air"] else list(DEFAULT_QUERIES)
        log_live(
            f"[AUTO-REFILL] Ready={plan['ready_all']}/{BUFFER_MIN} (Air={plan['ready_air']}/{AIR_MIN}), "
            f"Unvetted={plan['unvetted_count']} -> harvesting on :9224 first ({queries})..."
        )
        hres = run_harvester(cdp_url, api_base, queries, max_leads=6, dry_run=not live)
        harvested = int(hres.get("saved") or 0)
        if hres.get("status") == "gate_paused":
            client.close()
            return {"status": "paused_scraper_gate", "prepped": 0, "harvested": harvested}
        try:
            all_fwds = client.get("/api/forwarders?limit=1000").json()
            plan = compute_prevet_plan(all_fwds, max_prep=max_prep)
        except Exception:
            pass

    candidates = plan["candidates"]
    if not candidates:
        log_live(f"No unvetted Alibaba leads to pre-vet (ready={plan['ready_all']}, harvested={harvested}).")
        client.close()
        return {"status": "no_candidates", "prepped": 0, "harvested": harvested}

    log_live(
        f"Starting parallel pre-vet on {cdp_url} for {len(candidates)} supplier(s) "
        f"(Ready={plan['ready_all']}/{BUFFER_MAX}, Air={plan['ready_air']})..."
    )
    prepped = 0
    unreachable = 0
    gate_hit = False

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for idx, fwd in enumerate(candidates):
            fid = fwd["id"]
            cname = fwd["company_name"]
            url = (fwd.get("website_url") or "").strip()
            if not url:
                continue

            # Skip cross-channel duplicates before burning browser/Qwen work
            try:
                cc = client.get(f"/api/forwarders/{fid}/can-contact").json()
                if not cc.get("can_contact", True):
                    log_live(f"  [PRE-VET DUP SKIP] #{fid} {cname}: {cc.get('reason')}")
                    if live:
                        client.patch(f"/api/forwarders/{fid}", json={"ready_to_chat": False, "chat_button_verified": False})
                    continue
            except Exception:
                pass

            log_live(f"  [{idx + 1}/{len(candidates)}] Pre-vetting #{fid} {cname}: {url}")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=40000)
                page.wait_for_timeout(random.randint(1800, 3000))
            except Exception as exc:
                log_live(f"  [PRE-VET NAV ERROR] #{fid} {cname}: {exc}")
                continue

            if detect_alibaba_gate(page):
                gate_hit = True
                record_flight_event(
                    channel="alibaba_scraper",
                    job="alibaba_prevetter",
                    event="gate_hit",
                    detail=f"Scraper (:9224) hit CAPTCHA while pre-vetting #{fid} {cname}",
                    page=page,
                    forwarder_id=fid,
                    company_name=cname,
                    url=url,
                    api_base=api_base,
                )
                break

            # 1. Verify live Chat/Contact CTA before drafting
            has_btn, btn_detail = verify_storefront_has_chat_button(page, url, detect_alibaba_gate)
            if btn_detail == "gate_hit":
                gate_hit = True
                break

            # 2. Scrape public contacts from company_profile.html + /contactinfo.html
            contact_patch: dict[str, Any] = {}
            try:
                scraped_c = scrape_alibaba_store_contacts(
                    page, url, check_contactinfo=True, detect_gate_fn=detect_alibaba_gate
                )
                for ck in ("primary_email", "whatsapp_number", "viber_number", "wechat_id"):
                    if scraped_c.get(ck) and not fwd.get(ck):
                        contact_patch[ck] = scraped_c[ck]
                if scraped_c.get("phone_numbers"):
                    contact_patch["phone_numbers"] = scraped_c["phone_numbers"]
            except Exception:
                pass

            if not has_btn:
                unreachable += 1
                log_live(f"  [PRE-VET UNREACHABLE] #{fid} {cname}: no Chat CTA ({btn_detail}) — retired before :9223 wastes clicks.")
                if live:
                    client.patch(
                        f"/api/forwarders/{fid}",
                        json={**contact_patch, "ready_to_chat": False, "chat_button_verified": False},
                    )
                time.sleep(random.uniform(3.0, 5.5))
                continue

            # 3. Pre-generate unique Qwen Stage-1 opener (automatically avoids other pre_drafted_openers!)
            opener_text = ""
            try:
                dr = client.post(f"/api/forwarders/{fid}/assisted-draft?channel=alibaba")
                if dr.status_code == 200:
                    cand = (dr.json().get("message_text") or "").strip()
                    ok_out, out_reason = validate_outbound_reply(cand, cname, "")
                    if ok_out:
                        opener_text = cand
                    else:
                        log_live(f"  [PRE-VET DRAFT REJECTED] #{fid} {cname}: {out_reason}")
            except Exception as exc:
                log_live(f"  [PRE-VET DRAFT ERROR] #{fid} {cname}: {exc}")

            if opener_text and live:
                patch_body = {
                    **contact_patch,
                    "ready_to_chat": True,
                    "pre_drafted_opener": opener_text,
                    "chat_button_verified": True,
                }
                client.patch(f"/api/forwarders/{fid}", json=patch_body)
                prepped += 1
                c_keys = [k for k in ("whatsapp_number", "viber_number", "primary_email") if patch_body.get(k) or fwd.get(k)]
                log_live(
                    f"  [READY_TO_CHAT #{fid}] {cname} ({btn_detail}) | contacts={c_keys or 'guest-fallback'} | draft={opener_text[:70]}..."
                )
            elif opener_text:
                prepped += 1
                log_live(f"  [DRY-RUN READY_TO_CHAT #{fid}] {cname} ({btn_detail})")

            # Shared-IP polite pacing (3-6s between storefront visits)
            if idx < len(candidates) - 1:
                time.sleep(random.uniform(3.0, 6.0))

    if gate_hit:
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        scr_state["scraper_pause_until"] = pause_dt
        save_scraper_state(scr_state)
        log_live(f"SCRAPER (:9224) PAUSED 2h until {pause_dt} (Chat :9223 stays active!).")
        send_telegram_alert(
            api_base,
            "Alibaba Scraper (:9224) Paused 2h — Chat (:9223) Still Running",
            f"Pre-Vetter on :9224 hit a slider CAPTCHA and paused until {pause_dt}. Logged-in Alibaba Chat (:9223) is unaffected and still running.",
        )
    else:
        reset_channel_streak("alibaba_scraper")

    client.close()
    log_live(
        f"Parallel Pre-Vetter finished: prepped={prepped}, unreachable_retired={unreachable}, harvested={harvested}."
    )
    return {
        "status": "paused_scraper_gate" if gate_hit else "completed",
        "prepped": prepped,
        "unreachable": unreachable,
        "harvested": harvested,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Parallel Alibaba Scraper & Pre-Vetter (:9224)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9224")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--max-prep", type=int, default=5)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()

    with scraper_browser_lock("alibaba_prevetter", wait_seconds=10) as acquired:
        if not acquired:
            owner = current_scraper_lock_owner() or {}
            log_live(f"Skipped: Scraper Chrome (:9224) is busy with '{owner.get('job')}'.")
            return
        run_prevetter(cdp_url=args.cdp, api_base=args.api, max_prep=args.max_prep, live=args.live)


if __name__ == "__main__":
    main()
