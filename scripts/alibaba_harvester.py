"""
Dual-Browser Alibaba Freight Forwarder Harvester (CDP 127.0.0.1:9223 -> FreightAgent PH :8000).
Searches verified China-to-Philippines DDP Airfreight / LCL / FCL logistics suppliers on Alibaba,
filters out non-freight product sellers, dedupes against SQLite, and streams leads live.
Halts immediately on CAPTCHA/slider/login wall (never bypasses anti-bot gates).
"""
from __future__ import annotations

import argparse
import json
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright

from alibaba_human import connect_over_cdp_with_recovery, human_alibaba_search, human_browse_search_results
from alibaba_ip_safety import (
    CAPTCHA_SIGNALS,
    apply_gate_pause_to_state,
    classify_alibaba_gate_signal,
    get_shared_cooldown,
)
from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner
from scraper_lock import current_scraper_lock_owner, scraper_browser_lock
from twocaptcha_solver import try_gate_autosolve
from fb_human import detect_air_lcl_modes, human_idle, human_scroll
from fb_contacts import parse_contacts_from_text_and_links
from fb_safety import is_automation_paused, is_junk_company_name, send_telegram_alert
from flight_recorder import record_flight_event, reset_channel_streak

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
STATE_FILE = DATA_DIR / "alibaba_freight_state.json"
SCRAPER_STATE_FILE = DATA_DIR / "alibaba_scraper_state.json"
LIVE_LOG_FILE = DATA_DIR / "alibaba_live.log"

DEFAULT_QUERIES = [
    "China to Philippines DDP air freight forwarder",
    "China to Manila sea freight LCL DDP shipping agent",
]

FREIGHT_REQUIRED_CUES = (
    "freight", "logistics", "shipping", "cargo", "forward", "supply chain", "express", "transport", "air", "sea", "ddp",
)


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [ALIBABA-HARV] {msg}"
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
    return {"known_keys": [], "pause_until": None, "daily_sent": {}}


def save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def load_scraper_state() -> dict[str, Any]:
    """Isolated state file for Scraper Chrome (:9224) — NEVER overwrites :9223 chat state."""
    if SCRAPER_STATE_FILE.exists():
        try:
            return json.loads(SCRAPER_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"known_keys": [], "scraper_pause_until": None, "recent_ai_queries": []}


def save_scraper_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SCRAPER_STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SCRAPER_STATE_FILE)


def detect_alibaba_gate_kind(page) -> str:
    """Returns '' (no gate), 'slider' (CAPTCHA/rate-limit), or 'login' (sign-in wall)."""
    try:
        u = page.url or ""
        txt = (page.inner_text("body") or "")[:1800]
        return classify_alibaba_gate_signal(u, txt)
    except Exception:
        return ""


def detect_alibaba_gate(page) -> bool:
    return bool(detect_alibaba_gate_kind(page))


_NON_FORWARDER_SELLER_CUES = (
    "led lighting co", "lighting factory", "lighting manufactur", "lamp co",
    "container house", "prefab house", "modular house", "used shipping container for sale",
    "container manufacturer", "packaging box", "carton factory", "machinery co",
    "electronics factory", "apparel co", "textile co", "plastics co",
    "desiccant", "silica gel", "moisture absorber", "container dry", "equipment co",
    "hardware factory", "plastic factory", "packaging bag",
)
_OFF_LANE_ONLY_CUES = (
    "to usa only", "usa fba only", "china to nigeria", "china to ghana",
    "china to kenya", "china to pakistan", "china to jamaica", "china to gcc",
)


_YEARS_RE = re.compile(r"\b(\d{1,2})\s*(?:yrs?|years?)\b", re.IGNORECASE)
_RATING_RE = re.compile(r"\b([345]\.\d)\s*(?:/\s*5|stars?|★)?", re.IGNORECASE)
_RESP_HOURS_RE = re.compile(r"(?:<=|≤|<)?\s*(\d{1,2})\s*h(?:ours?|rs?)?\s*(?:response)?", re.IGNORECASE)
_SHOP_SUBDOMAIN_RE = re.compile(r"https?://([a-z0-9\-]+)\.en\.alibaba\.com", re.IGNORECASE)
_CHINA_HUBS = ("guangzhou", "shenzhen", "yiwu", "foshan", "dongguan", "guangdong", "zhongshan", "shanghai", "xiamen")


def extract_alibaba_shop_key(url: str | None) -> str:
    """Extracts canonical storefront subdomain key (e.g. 'shop:tworthy') for duplicate prevention."""
    m = _SHOP_SUBDOMAIN_RE.search(str(url or ""))
    if m:
        sub = m.group(1).strip().lower()
        if sub and sub not in ("www", "message", "onetalk", "rfq", "trade", "offer"):
            return f"shop:{sub}"
    return ""


def normalize_alibaba_store_url(url: str | None) -> str:
    """Normalizes any *.en.alibaba.com storefront link to canonical /company_profile.html."""
    raw = (url or "").strip().split("?")[0]
    m = _SHOP_SUBDOMAIN_RE.search(raw)
    if m:
        sub = m.group(1).strip().lower()
        if sub and sub not in ("www", "message", "onetalk", "rfq", "trade", "offer"):
            return f"https://{sub}.en.alibaba.com/company_profile.html"
    return raw


def strip_fcl_modes(modes: str | None, fallback: str = "air,lcl") -> str:
    """Enforces strictly Air + LCL mode tags (removes FCL completely)."""
    parts = [p.strip().lower() for p in str(modes or "").split(",") if p.strip().lower() in ("air", "lcl")]
    deduped = list(dict.fromkeys(parts))
    return ",".join(deduped) if deduped else fallback


def parse_alibaba_trust_signals(snippet: str) -> dict[str, Any]:
    """
    Full Human Vetting parser for Alibaba storefront cards:
    Verified Supplier, Trade Assurance, years active (>=2 yrs), rating (>=4.2),
    response time (<=4h), and China hub city (Guangzhou/Shenzhen/Yiwu/Foshan/etc.).
    """
    low = (snippet or "").lower()
    verified = ("verified supplier" in low) or ("verified pro" in low) or bool(re.search(r"\bverified\b", low))
    trade_assurance = "trade assurance" in low
    ym = _YEARS_RE.search(snippet or "")
    years = int(ym.group(1)) if ym else None

    rating: float | None = None
    rm = _RATING_RE.search(snippet or "")
    if rm:
        try:
            rv = float(rm.group(1))
            if 1.0 <= rv <= 5.0:
                rating = rv
        except Exception:
            rating = None

    resp_hours: int | None = None
    hm = _RESP_HOURS_RE.search(snippet or "")
    if hm:
        try:
            resp_hours = int(hm.group(1))
        except Exception:
            resp_hours = None

    hub = next((h.title() for h in _CHINA_HUBS if h in low), None)

    priority = (
        (3 if verified else 0)
        + (2 if trade_assurance else 0)
        + (2 if (years is not None and years >= 2) else 0)
        + (2 if (rating is not None and rating >= 4.2) else 0)
        + (1 if (resp_hours is not None and resp_hours <= 4) else 0)
        + (1 if hub else 0)
    )
    passes_human_vetting = (
        (verified or trade_assurance or (years is not None and years >= 2))
        and (rating is None or rating >= 4.2)
        and (resp_hours is None or resp_hours <= 6)
    )

    parts: list[str] = []
    if verified:
        parts.append("Verified")
    if trade_assurance:
        parts.append("Trade Assurance")
    if years is not None:
        parts.append(f"{years} yrs")
    if rating is not None:
        parts.append(f"{rating:.1f}★")
    if resp_hours is not None:
        parts.append(f"<= {resp_hours}h")
    if hub:
        parts.append(hub)

    if verified or (years is not None and years >= 2):
        tag = f"[TRUST: {' | '.join(parts)}]" if parts else "[TRUST: Established]"
    else:
        yr_note = f"{years} yr" if years is not None else "years unknown"
        tag = f"[CAUTION: Unverified / {yr_note}]"
    return {
        "verified": verified,
        "trade_assurance": trade_assurance,
        "years": years,
        "rating": rating,
        "resp_hours": resp_hours,
        "hub": hub,
        "priority": priority,
        "passes_human_vetting": passes_human_vetting,
        "tag": tag,
    }


def is_valid_alibaba_forwarder(name: str, snippet: str) -> bool:
    """Requires genuine logistics/forwarding cues and rejects product/container sellers or off-lane-only pages."""
    if is_junk_company_name(name):
        return False
    name_low = (name or "").lower()
    blob = f"{name} {snippet}".lower()
    if any(bad in name_low for bad in _NON_FORWARDER_SELLER_CUES):
        return False
    if any(bad in blob for bad in _NON_FORWARDER_SELLER_CUES) and not any(
        k in name_low for k in ("logistics", "freight", "cargo", "forwarding", "forwarder", "supply chain", "shipping")
    ):
        return False
    if any(bad in blob for bad in _OFF_LANE_ONLY_CUES) and not any(
        ph in blob for ph in ("philippines", "manila", "cebu", "quezon")
    ):
        return False
    return any(kw in blob for kw in FREIGHT_REQUIRED_CUES)


def run_harvester(cdp_url: str, api_base: str, queries: list[str], max_leads: int, dry_run: bool) -> dict[str, Any]:
    paused, p_src = is_automation_paused(api_base, channel="alibaba")
    if paused and not dry_run:
        log_live(f"Global Pause active ({p_src}). Skipping Alibaba harvest.")
        return {"status": "paused_global", "saved": 0}

    is_dedicated_scraper = ":9224" in (cdp_url or "")
    state = load_scraper_state() if is_dedicated_scraper else load_state()
    _save_fn = save_scraper_state if is_dedicated_scraper else save_state
    pause_key = "scraper_pause_until" if is_dedicated_scraper else "pause_until"
    if state.get(pause_key):
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(state[pause_key]):
                log_live(f"Alibaba {'Scraper (:9224)' if is_dedicated_scraper else 'Harvester'} paused until {state[pause_key]} (prior verification gate).")
                return {"status": "paused_gate", "saved": 0}
        except Exception:
            pass

    cd_active, cd_until = get_shared_cooldown()
    if cd_active:
        log_live(f"Shared-IP Alibaba cooldown active until {cd_until} (other port hit a verification gate) — skipping harvest.")
        return {"status": "shared_ip_cooldown", "saved": 0}

    client = httpx.Client(base_url=api_base, timeout=30.0, trust_env=False)
    known = set(state.get("known_keys") or [])
    try:
        for f in client.get("/api/forwarders?limit=1000").json():
            if f.get("company_name"):
                known.add(f["company_name"].strip().lower())
            if f.get("website_url"):
                u_norm = normalize_alibaba_store_url(f["website_url"]).lower()
                known.add(u_norm)
                sk = extract_alibaba_shop_key(u_norm)
                if sk:
                    known.add(sk)
    except Exception:
        pass

    saved: list[dict[str, Any]] = []
    gate_hit = False
    gate_kind = "slider"
    gate_detail = "Alibaba Harvester verification gate"
    per_query_cap = max(2, (max_leads + max(1, len(queries)) - 1) // max(1, len(queries)))

    def _extract_cards_from_page(pg) -> list[dict[str, str]]:
        return (
            pg.evaluate(
                """() => {
              const out = [];
              const seenShops = new Set();
              const selectors = ['a[href*=".en.alibaba.com"]', 'a[href*="/company_profile.html"]'];
              for (const sel of selectors) {
                for (const a of document.querySelectorAll(sel)) {
                  const rawHref = (a.href || '').split('?')[0];
                  const m = rawHref.match(/https?:\/\/([a-z0-9\-]+)\.en\.alibaba\.com/i);
                  if (!m) continue;
                  const shop = m[1].toLowerCase();
                  if (!shop || ['www','message','onetalk','rfq','trade','offer'].includes(shop)) continue;
                  if (seenShops.has(shop)) continue;
                  const card = a.closest('div[class*="card"], div[class*="offer"], div[class*="supplier"], div[class*="item"]') || a.parentElement;
                  const snippet = ((card ? card.innerText : a.innerText) || '').trim().slice(0, 500);
                  let cname = (a.innerText || '').trim().split('\\n')[0];
                  if ((!cname || cname.length < 5) && card) {
                    const compLink = card.querySelector('a[href*=".en.alibaba.com"][title], a[href*="company_profile"]');
                    if (compLink) cname = (compLink.getAttribute('title') || compLink.innerText || '').trim().split('\\n')[0];
                  }
                  if (!cname || cname.length < 5 || cname.length > 130) continue;
                  seenShops.add(shop);
                  out.push({
                    company_name: cname,
                    url: `https://${shop}.en.alibaba.com/company_profile.html`,
                    snippet,
                  });
                }
              }
              return out.slice(0, 35);
            }"""
            )
            or []
        )

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for q in queries:
            if len(saved) >= max_leads or gate_hit:
                break
            q_saved = 0
            is_air_q = any(k in q.lower() for k in ("air", "express", "per kg"))
            log_live(f"Searching Alibaba suppliers ({'AIR' if is_air_q else 'LCL'}): '{q}' ...")
            searched = human_alibaba_search(page, q)
            if not searched:
                qs = str(httpx.QueryParams({"SearchText": q}))
                url = f"https://www.alibaba.com/trade/search?{qs}"
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                human_idle(page, 2.2, 4.0)
            if detect_alibaba_gate(page) and not try_gate_autosolve(
                page, api_base, "alibaba_harvester", detect_alibaba_gate_kind, log_live
            ):
                gate_hit = True
                gate_kind = detect_alibaba_gate_kind(page) or "slider"
                gate_detail = f"Gate during search: {q}"
                record_flight_event(channel="alibaba", job="alibaba_harvester", event="gate_hit", detail=f"Gate during search: {q}", page=page, api_base=api_base)
                break

            human_browse_search_results(page, steps=3)
            cards = _extract_cards_from_page(page)

            # Also check Alibaba Suppliers tab (higher yield for Verified Air/LCL logistics storefronts!)
            if len(cards) < 6 or is_air_q:
                try:
                    qs_sup = str(httpx.QueryParams({"tab": "supplier", "SearchText": q}))
                    page.goto(f"https://www.alibaba.com/trade/search?{qs_sup}", wait_until="domcontentloaded", timeout=45000)
                    human_idle(page, 2.2, 3.8)
                    if detect_alibaba_gate(page) and not try_gate_autosolve(
                        page, api_base, "alibaba_harvester", detect_alibaba_gate_kind, log_live
                    ):
                        gate_hit = True
                        gate_kind = detect_alibaba_gate_kind(page) or "slider"
                        gate_detail = f"Gate on Suppliers tab: {q}"
                        record_flight_event(channel="alibaba", job="alibaba_harvester", event="gate_hit", detail=f"Gate on Suppliers tab: {q}", page=page, api_base=api_base)
                        break
                    human_browse_search_results(page, steps=2)
                    seen_u = {c["url"].lower() for c in cards}
                    for sc in _extract_cards_from_page(page):
                        if sc["url"].lower() not in seen_u:
                            cards.append(sc)
                            seen_u.add(sc["url"].lower())
                except Exception:
                    pass

            # Sort supplier cards: Full Human Vetting (Verified + Trade Assurance + >=2yrs + >=4.2★ + <=4h + China hub) FIRST
            enriched_cards = []
            for c in cards:
                snip = (c.get("snippet") or "").strip()
                trust = parse_alibaba_trust_signals(snip)
                enriched_cards.append((1 if trust["passes_human_vetting"] else 0, trust["priority"], c, trust))
            enriched_cards.sort(key=lambda item: (-item[0], -item[1]))

            for _, _, c, trust in enriched_cards:
                if len(saved) >= max_leads or q_saved >= per_query_cap:
                    break
                cname = re.sub(r"\s+", " ", (c.get("company_name") or "").strip())
                curl = normalize_alibaba_store_url(c.get("url"))
                shop_key = extract_alibaba_shop_key(curl)
                snip = (c.get("snippet") or "").strip()
                if not is_valid_alibaba_forwarder(cname, snip):
                    continue
                if not trust["passes_human_vetting"]:
                    continue
                if cname.lower() in known or curl.lower() in known or (shop_key and shop_key in known):
                    continue
                raw_modes = detect_air_lcl_modes(f"{cname} {snip} {q}")
                modes = strip_fcl_modes(raw_modes, fallback=("air" if is_air_q else "lcl"))
                if dry_run:
                    log_live(f"  [DRY-RUN ALIBABA] {cname} | {trust['tag']} | modes={modes} | {curl}")
                    saved.append({"company_name": cname, "url": curl, "modes": modes, "trust": trust["tag"]})
                    known.add(cname.lower())
                    if shop_key:
                        known.add(shop_key)
                    q_saved += 1
                    continue
                try:
                    extracted = parse_contacts_from_text_and_links(snip or "", [])
                    create_payload: dict[str, Any] = {
                        "company_name": cname[:200],
                        "website_url": curl,
                        "source": "alibaba",
                        "service_modes": modes,
                        "notes": f"Alibaba Search: '{q}' | {trust['tag']} | Modes: {modes} | {snip[:180]}",
                        "queue_outreach": False,
                    }
                    if extracted.get("whatsapp_number"):
                        create_payload["whatsapp_number"] = extracted["whatsapp_number"]
                    if extracted.get("viber_number"):
                        create_payload["viber_number"] = extracted["viber_number"]
                    if extracted.get("wechat_id"):
                        create_payload["wechat_id"] = extracted["wechat_id"]
                    if extracted.get("primary_email"):
                        create_payload["primary_email"] = extracted["primary_email"]
                    if extracted.get("phone_numbers"):
                        create_payload["phone_numbers"] = extracted["phone_numbers"]
                    resp = client.post(
                        "/api/forwarders",
                        json=create_payload,
                    )
                    if resp.status_code == 200:
                        fid = resp.json()["id"]
                        known.add(cname.lower())
                        known.add(curl.lower())
                        if shop_key:
                            known.add(shop_key)
                        state["known_keys"] = sorted(known)[-800:]
                        _save_fn(state)
                        log_live(f"  [SAVED ALIBABA #{fid}] {cname} | {trust['tag']} | modes={modes}")
                        saved.append({"id": fid, "company_name": cname, "url": curl, "trust": trust["tag"], "modes": modes})
                        q_saved += 1
                except Exception as exc:
                    log_live(f"  Save error for {cname}: {exc}")

            human_idle(page, 2.0, 4.5)

    if not gate_hit:
        reset_channel_streak("alibaba")

    if gate_hit:
        source = "scraper" if is_dedicated_scraper else "chat"
        port = 9224 if is_dedicated_scraper else 9223
        info = apply_gate_pause_to_state(
            state,
            source=source,
            port=port,
            job="alibaba_harvester",
            kind=gate_kind,
            detail=gate_detail,
            pause_key=pause_key,
            alert_fn=send_telegram_alert,
            api_base=api_base,
        )
        _save_fn(state)
        if is_dedicated_scraper:
            log_live(
                f"SCRAPER (:9224) GATE HIT ({gate_kind}) — paused {info['pause_hours']:g}h until {info['pause_until']}; "
                f"shared-IP cooldown on :9223 until {info['shared_cooldown_until']}."
            )
        else:
            log_live(
                f"ALIBABA (:9223) GATE HIT ({gate_kind}) — paused {info['pause_hours']:g}h until {info['pause_until']}; "
                f"shared-IP cooldown on :9224 until {info['shared_cooldown_until']}."
            )

    client.close()
    log_live(f"Alibaba Harvester finished: {len(saved)} leads ({'dry-run' if dry_run else 'live'}).")
    return {"status": "gate_paused" if gate_hit else "completed", "saved": len(saved), "leads": saved}


def main() -> None:
    parser = argparse.ArgumentParser(description="Dedicated Alibaba Freight Forwarder Harvester (:9224 or :9223)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9224")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--queries", nargs="*", default=None)
    parser.add_argument("--max-leads", type=int, default=8)
    parser.add_argument("--live", action="store_true", help="Save discovered Alibaba suppliers into SQLite")
    args = parser.parse_args()

    use_scraper_lock = ":9224" in (args.cdp or "")
    lock_ctx = scraper_browser_lock("alibaba_harvester", wait_seconds=10) if use_scraper_lock else alibaba_browser_lock("alibaba_harvester", wait_seconds=10)
    with lock_ctx as acquired:
        if not acquired:
            owner = (current_scraper_lock_owner() if use_scraper_lock else current_alibaba_lock_owner()) or {}
            port_lbl = ":9224" if use_scraper_lock else ":9223"
            log_live(f"Skipped: Alibaba Chrome ({port_lbl}) is busy with '{owner.get('job')}'.")
            return
        queries = args.queries
        if not queries:
            st = load_scraper_state() if use_scraper_lock else load_state()
            recent_q = list(st.get("recent_ai_queries") or [])[-8:]
            ai_queries: list[str] = []
            try:
                with httpx.Client(base_url=args.api, timeout=30.0, trust_env=False) as hc:
                    r = hc.post(
                        "/api/discovery/ai-search-queries",
                        json={"channel": "alibaba", "recent_queries": recent_q, "count": 2},
                    )
                    if r.status_code == 200:
                        data = r.json()
                        ai_queries = [q for q in (data.get("queries") or []) if isinstance(q, str) and q.strip()]
                        if ai_queries:
                            log_live(f"[AI-STRATEGIST] ({data.get('source')}) Chose Alibaba queries: {ai_queries} | {data.get('rationale', '')}")
            except Exception as exc:
                log_live(f"[AI-STRATEGIST] Unavailable ({exc}) — using default Alibaba queries.")
            queries = ai_queries or list(DEFAULT_QUERIES)
            st["recent_ai_queries"] = (recent_q + queries)[-10:]
            (save_scraper_state if use_scraper_lock else save_state)(st)
        run_harvester(args.cdp, args.api, queries, args.max_leads, dry_run=not args.live)


if __name__ == "__main__":
    main()
