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
from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner
from fb_human import detect_service_modes, human_idle, human_scroll
from fb_safety import is_automation_paused, is_junk_company_name, send_telegram_alert

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
STATE_FILE = DATA_DIR / "alibaba_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "alibaba_live.log"

DEFAULT_QUERIES = [
    "China to Philippines DDP air freight forwarder",
    "China to Manila sea freight LCL DDP shipping agent",
]

CAPTCHA_SIGNALS = (
    "slide to verify", "please slide", "security verification", "unusual traffic",
    "verify you are human", "sign in to continue", "punish", "baxia-dialog",
)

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


def detect_alibaba_gate(page) -> bool:
    try:
        u = (page.url or "").lower()
        if any(k in u for k in ("login.alibaba", "passport.alibaba", "punish", "captcha")):
            return True
        txt = (page.inner_text("body") or "")[:1800].lower()
        return any(sig in txt for sig in CAPTCHA_SIGNALS)
    except Exception:
        return False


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


def parse_alibaba_trust_signals(snippet: str) -> dict[str, Any]:
    """Extracts Alibaba storefront credibility cues: Verified Supplier, Trade Assurance, and years active."""
    low = (snippet or "").lower()
    verified = ("verified supplier" in low) or ("verified pro" in low) or bool(re.search(r"\bverified\b", low))
    trade_assurance = "trade assurance" in low
    ym = _YEARS_RE.search(snippet or "")
    years = int(ym.group(1)) if ym else None
    priority = (2 if verified else 0) + (1 if trade_assurance else 0) + (2 if (years is not None and years >= 2) else 0)
    parts: list[str] = []
    if verified:
        parts.append("Verified")
    if trade_assurance:
        parts.append("Trade Assurance")
    if years is not None:
        parts.append(f"{years} yrs")
    if verified or (years is not None and years >= 2):
        tag = f"[TRUST: {' | '.join(parts)}]" if parts else "[TRUST: Established]"
    else:
        yr_note = f"{years} yr" if years is not None else "years unknown"
        tag = f"[CAUTION: Unverified / {yr_note}]"
    return {
        "verified": verified,
        "trade_assurance": trade_assurance,
        "years": years,
        "priority": priority,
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

    state = load_state()
    if state.get("pause_until"):
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(state["pause_until"]):
                log_live(f"Alibaba paused until {state['pause_until']} (prior verification gate).")
                return {"status": "paused_gate", "saved": 0}
        except Exception:
            pass

    client = httpx.Client(base_url=api_base, timeout=30.0, trust_env=False)
    known = set(state.get("known_keys") or [])
    try:
        for f in client.get("/api/forwarders?limit=300").json():
            if f.get("company_name"):
                known.add(f["company_name"].strip().lower())
            if f.get("website_url"):
                known.add(f["website_url"].strip().lower().split("?")[0])
    except Exception:
        pass

    saved: list[dict[str, Any]] = []
    gate_hit = False

    with sync_playwright() as p:
        browser = connect_over_cdp_with_recovery(
            p, cdp_url, fresh_url="https://www.alibaba.com/", timeout_ms=25000, log_fn=log_live
        )
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for q in queries:
            if len(saved) >= max_leads or gate_hit:
                break
            log_live(f"Searching Alibaba suppliers (human search bar): '{q}' ...")
            searched = human_alibaba_search(page, q)
            if not searched:
                qs = str(httpx.QueryParams({"SearchText": q}))
                url = f"https://www.alibaba.com/trade/search?{qs}"
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                human_idle(page, 2.2, 4.0)
            if detect_alibaba_gate(page):
                gate_hit = True
                break

            human_browse_search_results(page, steps=3)
            cards = page.evaluate("""() => {
              const out = [];
              const seen = new Set();
              const selectors = ['a[href*=".en.alibaba.com"]', 'a[href*="/company_profile.html"]', 'a[href*="alibaba.com/product-detail"]'];
              for (const sel of selectors) {
                for (const a of document.querySelectorAll(sel)) {
                  const href = (a.href || '').split('?')[0];
                  if (!href || seen.has(href)) continue;
                  const card = a.closest('div[class*="card"], div[class*="offer"], div[class*="item"]') || a.parentElement;
                  const snippet = ((card ? card.innerText : a.innerText) || '').trim().slice(0, 350);
                  // Extract supplier company name (Co., Ltd. / Logistics / Freight)
                  let cname = '';
                  if (card) {
                    const compLink = card.querySelector('a[href*=".en.alibaba.com"], a[href*="company_profile"]');
                    if (compLink) cname = (compLink.innerText || '').trim().split('\\n')[0];
                  }
                  if (!cname) cname = (a.innerText || '').trim().split('\\n')[0];
                  if (!cname || cname.length < 5 || cname.length > 130) continue;
                  seen.add(href);
                  out.push({ company_name: cname, url: href, snippet });
                }
              }
              return out.slice(0, 25);
            }""") or []

            # Sort supplier cards so Verified + Trade Assurance + >=2 yrs storefronts are harvested FIRST
            enriched_cards = []
            for c in cards:
                snip = (c.get("snippet") or "").strip()
                trust = parse_alibaba_trust_signals(snip)
                enriched_cards.append((trust["priority"], c, trust))
            enriched_cards.sort(key=lambda item: -item[0])

            for _, c, trust in enriched_cards:
                if len(saved) >= max_leads:
                    break
                cname = re.sub(r"\s+", " ", (c.get("company_name") or "").strip())
                curl = (c.get("url") or "").strip().split("?")[0]
                snip = (c.get("snippet") or "").strip()
                if not is_valid_alibaba_forwarder(cname, snip):
                    continue
                if cname.lower() in known or curl.lower() in known:
                    continue
                modes = detect_service_modes(f"{cname} {snip} {q}") or "air,lcl"
                if dry_run:
                    log_live(f"  [DRY-RUN ALIBABA] {cname} | {trust['tag']} | modes={modes} | {curl}")
                    saved.append({"company_name": cname, "url": curl, "modes": modes, "trust": trust["tag"]})
                    known.add(cname.lower())
                    continue
                try:
                    resp = client.post(
                        "/api/forwarders",
                        json={
                            "company_name": cname[:200],
                            "website_url": curl,
                            "source": "alibaba",
                            "service_modes": modes,
                            "notes": f"Alibaba Search: '{q}' | {trust['tag']} | Modes: {modes} | {snip[:180]}",
                            "queue_outreach": False,
                        },
                    )
                    if resp.status_code == 200:
                        fid = resp.json()["id"]
                        known.add(cname.lower())
                        known.add(curl.lower())
                        state["known_keys"] = sorted(known)[-500:]
                        save_state(state)
                        log_live(f"  [SAVED ALIBABA #{fid}] {cname} | {trust['tag']} | modes={modes}")
                        saved.append({"id": fid, "company_name": cname, "url": curl, "trust": trust["tag"]})
                except Exception as exc:
                    log_live(f"  Save error for {cname}: {exc}")

            human_idle(page, 2.0, 4.5)

    if gate_hit:
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
        state["pause_until"] = pause_dt
        save_state(state)
        log_live(f"ALIBABA VERIFICATION/LOGIN GATE HIT — paused 12h until {pause_dt}")
        send_telegram_alert(
            api_base,
            "ALIBABA VERIFICATION / LOGIN NEEDED",
            f"Alibaba Harvester (:9223) hit a login or verification screen and paused until {pause_dt}. Please verify manually in launch_alibaba_browser.bat.",
        )

    client.close()
    log_live(f"Alibaba Harvester finished: {len(saved)} leads ({'dry-run' if dry_run else 'live'}).")
    return {"status": "gate_paused" if gate_hit else "completed", "saved": len(saved), "leads": saved}


def main() -> None:
    parser = argparse.ArgumentParser(description="Dual-Browser Alibaba Freight Forwarder Harvester (:9223)")
    parser.add_argument("--cdp", default="http://127.0.0.1:9223")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--queries", nargs="*", default=None)
    parser.add_argument("--max-leads", type=int, default=8)
    parser.add_argument("--live", action="store_true", help="Save discovered Alibaba suppliers into SQLite")
    args = parser.parse_args()

    with alibaba_browser_lock("alibaba_harvester", wait_seconds=10) as acquired:
        if not acquired:
            owner = current_alibaba_lock_owner() or {}
            log_live(f"Skipped: Alibaba Chrome (:9223) is busy with '{owner.get('job')}'.")
            return
        queries = args.queries
        if not queries:
            st = load_state()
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
            save_state(st)
        run_harvester(args.cdp, args.api, queries, args.max_leads, dry_run=not args.live)


if __name__ == "__main__":
    main()
