"""
Permanent Real-Time Facebook Group Harvester (CDP 127.0.0.1:9222 -> FreightAgent PH :8000)
Streams every discovered China-to-PH Airfreight / LCL / FCL forwarder directly into
http://127.0.0.1:8000/api/forwarders in real time so Comparison Matrix updates immediately.
"""
import argparse
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import httpx
from playwright.sync_api import sync_playwright
from fb_contacts import parse_contacts_from_text_and_links
from fb_lock import current_lock_owner, fb_browser_lock
import fb_media
from fb_human import (
    NON_FREIGHT_RED_FLAGS,
    HumanSessionPacer,
    detect_fb_service_modes,
    human_click_selector,
    human_dwell,
    human_goto,
    human_return_home,
    human_scroll,
    human_search_facebook,
    probe_fb_reachability,
)
from fb_safety import is_automation_paused, is_irrelevant_fb_page, send_telegram_alert
from flight_recorder import record_flight_event, reset_channel_streak
import fb_stealth_guard

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
STATE_FILE = DATA_DIR / "fb_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "fb_harvester_live.log"
REACHABILITY_PROBE_CAP = 3

DEFAULT_VERIFIED_GROUPS = [
    ("575245383668298", "Import/Export Freight Forwarder (AIR & SEA) *PHILIPPINES*"),
    ("720646466815995", "AIR/SEA Cargo Freight Forwarder-Import CHINA to PHILIPPINES [PHIL.WKCARGO]"),
    ("552215355718485", "China to Philippines Importer"),
]

ROTATING_PH_QUERY_PAIRS: list[tuple[str, str]] = [
    # Each pair mixes modes (FCL/LCL/Air, EN + 中文) so every source pass touches multiple service types.
    ("China to Philippines FCL 20ft 40ft container forwarder", "China to Manila LCL consolidation per CBM"),
    ("China to Manila LCL consolidation per CBM", "40HQ container shipping China to Manila door to door"),
    ("40HQ container shipping China to Manila door to door", "Guangzhou to Manila air cargo door to door"),
    ("Guangzhou to Manila air cargo door to door", "China to Philippines FCL DDP forwarder"),
    ("China to Philippines FCL DDP forwarder", "China to Philippines LCL sea freight door to door"),
    ("China to Philippines LCL sea freight door to door", "中国到菲律宾 整柜 海运 双清"),
    ("中国到菲律宾 整柜 海运 双清", "Guangzhou consolidation warehouse Philippines LCL"),
    ("Guangzhou consolidation warehouse Philippines LCL", "中国到菲律宾 拼箱 海运 散货"),
    ("菲律宾 20尺 40尺 货柜 海运", "China to Manila air freight per kg DDP"),
    ("China to Manila FCL 20GP 40HC container rates", "PHP/CBM China Philippines door to door"),
    ("Yiwu to Manila cargo forwarder DDP", "China to Philippines LCL sea freight per CBM DDP"),
    ("China-Philippines DDP 国际", "广州到马尼拉 拼箱 散货 双清"),
]


def pick_rotating_fb_queries(state: dict[str, Any]) -> list[str]:
    """Rotates through PH-specific Air/LCL/FCL DDP query pairs so runs never go stale."""
    idx = int(state.get("fb_query_rotation_idx") or 0) % len(ROTATING_PH_QUERY_PAIRS)
    pair = list(ROTATING_PH_QUERY_PAIRS[idx])
    state["fb_query_rotation_idx"] = (idx + 1) % len(ROTATING_PH_QUERY_PAIRS)
    return pair


def _query_mode_tags(query: str) -> set[str]:
    return {m for m in detect_fb_service_modes(query).split(",") if m}


def build_balanced_query_bank(
    queries: list[str],
    rotation_idx: int = 0,
    min_size: int = 6,
    max_size: int = 12,
) -> list[str]:
    """Ensures every pass has at least one FCL, LCL, and Air query in its rotation bank, pair-aligned."""
    bank: list[str] = []
    for q in (queries or []):
        clean = (q or "").strip()
        if clean and clean not in bank:
            bank.append(clean)
    flat = [q for pair in ROTATING_PH_QUERY_PAIRS for q in pair]
    offset = (int(rotation_idx) * 2) % len(flat)
    rotated = flat[offset:] + flat[:offset]
    for q in rotated:
        tags = set().union(*(_query_mode_tags(x) for x in bank)) if bank else set()
        has_cjk = any(re.search(r"[\u4e00-\u9fff]", x) for x in bank)
        if len(bank) >= min_size and len(bank) % 2 == 0 and {"air", "lcl", "fcl"}.issubset(tags) and has_cjk:
            break
        if q not in bank:
            bank.append(q)
    bank = bank[:max_size]
    if len(bank) % 2:
        bank = bank[:-1]
    return bank


def queries_for_source(
    bank: list[str],
    source_index: int,
    rotation: int = 0,
    count: int = 2,
) -> list[str]:
    """Fair per-source fan-out: each source gets one rotating mixed pair from the balanced bank."""
    if not bank:
        return []
    pair_slots = max(1, len(bank) // 2)
    start = ((int(rotation) + int(source_index)) % pair_slots) * 2
    picked = [bank[(start + i) % len(bank)] for i in range(min(count, len(bank)))]
    return list(dict.fromkeys(picked))


def _new_source_metrics() -> dict[str, dict[str, Any]]:
    return {
        "page_search": {"queries": [], "leads": 0, "reachable": 0, "no_button": 0,
                        "mode_mix": {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}},
        "search_posts": {"queries": [], "leads": 0, "reachable": 0, "no_button": 0,
                         "mode_mix": {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}},
        "ad_library": {"queries": [], "leads": 0, "reachable": 0, "no_button": 0,
                       "mode_mix": {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}},
        "groups": {"queries": [], "leads": 0, "reachable": 0, "no_button": 0,
                   "mode_mix": {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}},
    }


def _modes_bucket(modes: str) -> str:
    parts = [p.strip().lower() for p in (modes or "").split(",") if p.strip()]
    if not parts:
        return "unknown"
    if len(parts) > 1:
        return "mixed"
    return parts[0] if parts[0] in ("air", "lcl", "fcl") else "unknown"


def _record_lead_metric(metrics: dict[str, dict[str, Any]], source: str, modes: str) -> None:
    bucket = metrics.setdefault(source, {"queries": [], "leads": 0, "reachable": 0, "no_button": 0,
                                         "mode_mix": {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}})
    bucket["leads"] += 1
    key = _modes_bucket(modes)
    bucket["mode_mix"][key] = bucket["mode_mix"].get(key, 0) + 1


def _record_reachability_metric(metrics: dict[str, dict[str, Any]], source: str, reachable: bool) -> None:
    bucket = metrics.setdefault(source, {"queries": [], "leads": 0, "reachable": 0, "no_button": 0,
                                         "mode_mix": {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}})
    bucket["reachable" if reachable else "no_button"] += 1

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PH_PHONE_RE = re.compile(r"(?:\+?63[\s\-]?9\d{2}[\s\-]?\d{3}[\s\-]?\d{4}|09\d{2}[\s\-]?\d{3}[\s\-]?\d{4})")
CN_PHONE_RE = re.compile(r"\+?86[\s\-]?1\d{2}[\s\-]?\d{4}[\s\-]?\d{4}")
WECHAT_RE = re.compile(r"(?:wechat|wx|vx|微信)[:：\s]*([A-Za-z0-9_\-]{4,30})", re.IGNORECASE)

FREIGHT_KEYWORDS = (
    "cbm", "lcl", "fcl", "20ft", "40ft", "40hq", "40hc", "20gp", "40gp", "container",
    "airfreight", "air freight", "air cargo", "air express", "sea cargo", "sea freight",
    "logistics", "logistical", "supply chain", "consolidator", "consolidation", "php/cbm", "php/kg",
    "ddp", "door to door", "door-to-door", "forwarder", "forwarding", "freight", "guangzhou",
    "yiwu", "shenzhen", "manila", "china to ph", "china to philippines",
    "双清", "海运", "空运", "货代", "菲律宾", "散货", "国际", "供应链", "专线", "门到门", "清关", "披索", "立方",
    "整柜", "20尺", "40尺", "货柜", "拼箱",
)

PAGE_NAME_FREIGHT_COMPOUNDS = (
    "cargo", "freight", "logistic", "forward", "shipping", "supply chain", "consolidat",
    "airfreight", "air freight", "air cargo", "air express", "sea freight", "sea cargo",
    "ddp", "cbm", "lcl", "fcl", "container", "20ft", "40ft", "40hq", "40hc", "20gp", "40gp",
    "express", "import", "货代", "物流", "空运", "海运", "专线", "供应链", "整柜", "货柜", "20尺", "40尺",
)


def is_valid_fb_freight_page_name(name: str, url: str = "") -> bool:
    """Strict freight-page name gate (prevents loose 'air' substring matching Duty Free / Airport stores)."""
    clean = (name or "").strip()
    if len(clean) < 4 or len(clean) > 110:
        return False
    low = clean.lower()
    if any(bad in low for bad in NON_FREIGHT_RED_FLAGS):
        return False
    if is_blocked_group(clean, url) or is_irrelevant_fb_page(clean, url, ""):
        return False
    return any(tok in low for tok in PAGE_NAME_FREIGHT_COMPOUNDS)


def build_fb_search_posts_url(query: str) -> str:
    qs = str(httpx.QueryParams({"q": query}))
    return f"https://www.facebook.com/search/posts/?{qs}"


def build_fb_ad_library_url(query: str) -> str:
    qs = str(
        httpx.QueryParams(
            {
                "active_status": "active",
                "ad_type": "all",
                "country": "PH",
                "media_type": "all",
                "search_type": "keyword_unordered",
                "q": query,
            }
        )
    )
    return f"https://www.facebook.com/ads/library/?{qs}"

CHECKPOINT_SIGNALS = (
    "checkpoint", "temporarily blocked", "account locked", "confirm your identity",
    "suspicious activity", "log in to continue", "you must log in", "security check",
)


def log_live(msg: str) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] [HARVESTER] {msg}"
    print(line, flush=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if LIVE_LOG_FILE.exists():
        try:
            lines = LIVE_LOG_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
            if len(lines) > 2000:
                LIVE_LOG_FILE.write_text("\n".join(lines[-1200:]) + "\n", encoding="utf-8")
        except Exception:
            pass
    with LIVE_LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"known_keys": [], "contacted_threads": [], "account_pause_until": None}


def save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def clean_phone(raw: str) -> str:
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("09") and len(digits) == 11:
        return "+63" + digits[1:]
    if digits.startswith("639") and len(digits) == 12:
        return "+" + digits
    return digits


def extract_post_contacts(text: str) -> dict[str, Any]:
    parsed = parse_contacts_from_text_and_links(text)
    phones = list(parsed.get("phone_numbers") or [])
    has_rate_signal = bool(
        re.search(r"(?:php|₱|usd|\$|rmb|¥)\s*\d|\d+\s*(?:/kg|per\s*kg|/cbm|per\s*cbm)", text, re.I)
    )
    return {
        "email": parsed.get("primary_email"),
        "whatsapp": parsed.get("whatsapp_number"),
        "viber": parsed.get("viber_number"),
        "wechat": parsed.get("wechat_id"),
        "phones": phones,
        "has_rate_signal": has_rate_signal,
    }


def is_freight_post(text: str) -> bool:
    low = text.lower()
    if any(bad in low for bad in NON_FREIGHT_RED_FLAGS):
        return False
    hits = sum(1 for kw in FREIGHT_KEYWORDS if kw in low)
    return hits >= 2 and len(text.strip()) >= 40


def _load_playbook_blocked_terms() -> list[str]:
    """Reads human-maintained '## Custom Blocked Groups' bullets from docs/Learned Playbook.md live (0 tokens)."""
    pb = ROOT / "docs" / "Learned Playbook.md"
    if not pb.exists():
        return []
    try:
        full = pb.read_text(encoding="utf-8")
        m = re.search(r"(?m)^<!-- BEGIN AUTO -->\s*$", full)
        raw = full[: m.start()] if m else full
        in_sec = False
        terms: list[str] = []
        for ln in raw.splitlines():
            s = ln.strip()
            if s.startswith("## "):
                if in_sec:
                    break
                in_sec = s.lower().startswith("## custom blocked groups")
                continue
            if in_sec and s.startswith("- "):
                val = s[2:].strip().lower()
                if val and not val.startswith("("):
                    terms.append(val)
        return terms
    except Exception:
        return []


def is_blocked_group(name: str, url: str) -> bool:
    blob = f"{name} {url}".lower()
    blocked_terms = [
        "payment assistance", "air china", "complaints", "pakistan", "freetown",
        "nigeria", "usa fba", "china-europe", "hiring", "job", "2791626787824586",
        "929215409781692", "1437558978390585", "336503634962733", "425776702251619",
        "615800522819921", "676927098006732",
        "travel guide", "travel for dummies", "filipinos in china", "expat",
        "sewing machine", "duty free", "duty-free", "airport", "visa", "hotel",
        "airline", "restaurant", "real estate", "boutique", "ferragamo", "菲拉格慕", "免税", "出发大厅",
    ] + _load_playbook_blocked_terms()
    return any(t in blob for t in blocked_terms)


def detect_checkpoint(page) -> bool:
    try:
        url_low = (page.url or "").lower()
        if "checkpoint" in url_low or "login" in url_low:
            return True
        body_snip = (page.inner_text("body") or "")[:1500].lower()
        return any(sig in body_snip for sig in CHECKPOINT_SIGNALS)
    except Exception:
        return False


def extract_posts_from_page(page, group_url: str, max_scrolls: int = 4) -> list[dict[str, str]]:
    """Extracts visible post blocks AND forwarder comments with direct author Page/Profile URLs."""
    human_scroll(page, steps=max_scrolls)

    # Expand up to 2 "View more comments" links via trusted human clicks (never JS btn.click())
    try:
        for _ in range(2):
            clicked = human_click_selector(
                page,
                'div[role="main"] div[role="button"]:has-text("View more comments"), '
                'div[role="main"] span:has-text("View more comments"), '
                'div[role="main"] div[role="button"]:has-text("View all comments"), '
                'div[role="main"] span:has-text("View all comments")',
                timeout_ms=1200,
            )
            if not clicked:
                break
            page.wait_for_timeout(random.randint(900, 1800))
    except Exception:
        pass

    # Pure plain-JS DOM extraction strictly inside div[role="main"] (never reads Messenger chat dock!)
    js_extract = """() => {
      const results = [];
      const seen = new Set();
      const main = document.querySelector('div[role="main"]') || document;
      const blocks = main.querySelectorAll('div[role="article"], div[data-ad-preview="message"]');
      for (const el of blocks) {
        const text = (el.innerText || '').trim();
        if (text.length < 45) continue;
        const key = text.slice(0, 120);
        if (seen.has(key)) continue;
        seen.add(key);

        let author = '';
        let authorUrl = '';
        const headerLinks = el.querySelectorAll('h2 a[href], h3 a[href], strong a[href], a[role="link"][href]');
        for (const a of headerLinks) {
          const href = a.href || '';
          const txt = (a.innerText || '').trim().split('\\n')[0];
          if (!txt || txt.length < 2) continue;
          if (href.indexOf('facebook.com/') !== -1 &&
              href.indexOf('/posts/') === -1 && href.indexOf('/permalink/') === -1 &&
              href.indexOf('/photo') === -1 && href.indexOf('/hashtag/') === -1) {
            if (!author) author = txt;
            if (!authorUrl && href.indexOf('/groups/') === -1) {
              authorUrl = href.indexOf('profile.php') !== -1 ? href.split('&')[0] : href.split('?')[0];
            } else if (!authorUrl && href.indexOf('/user/') !== -1) {
              authorUrl = href.split('?')[0];
            }
          }
        }
        if (!author) {
          const h = el.querySelector('h2, h3, strong, a[role="link"] span');
          if (h && h.innerText) author = h.innerText.trim().split('\\n')[0];
        }

        let postUrl = '';
        const links = el.querySelectorAll('a[href]');
        for (const a of links) {
          const href = a.href || '';
          if (href.indexOf('/posts/') !== -1 || href.indexOf('/permalink/') !== -1) {
            postUrl = href.split('?')[0];
            break;
          }
        }
        results.push({ author, author_url: authorUrl, text: text.slice(0, 2500), post_url: postUrl });
      }
      return results;
    }"""
    try:
        raw_posts = page.evaluate(js_extract)
    except Exception as exc:
        log_live(f"DOM extraction warning on {group_url}: {exc}")
        return []
    return raw_posts or []


def probe_page_reachability_and_tag(
    page,
    client,
    fid: int,
    page_url: str,
    base_notes: str,
    state: dict[str, Any],
) -> bool | None:
    """Opens a saved Page, probes for Message button/thread, tags notes + state so chatter ranks reachable first."""
    try:
        if not human_goto(page, page_url, reason="reachability_probe"):
            return None
        reach = probe_fb_reachability(page)
        reachable = bool(reach.get("reachable_via_messenger"))
        tag = "reachable" if reachable else "no_button"
        reach_map = state.setdefault("fb_reachability", {})
        key = page_url.lower().split("?")[0].rstrip("/")
        reach_map[key] = {
            "fid": fid,
            "reachable": reachable,
            "has_message_button": bool(reach.get("has_message_button")),
            "existing_thread": bool(reach.get("existing_thread")),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
        if len(reach_map) > 200:
            for old_key in list(reach_map.keys())[: len(reach_map) - 200]:
                reach_map.pop(old_key, None)
        note = f"{base_notes} | [fb_reachability:{tag}]"[:2000]
        client.patch(f"/api/forwarders/{fid}", json={"notes": note}, timeout=15.0)
        return reachable
    except Exception:
        return None


def run_harvester(
    cdp_url: str,
    api_base: str,
    queries: list[str],
    max_leads: int,
    dry_run: bool,
) -> dict[str, Any]:
    run_id = f"fbharv-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    paused, p_src = is_automation_paused(api_base, channel="facebook")
    if paused and not dry_run:
        log_live(f"Global Pause active ({p_src}). Skipping live harvester run.")
        return {"run_id": run_id, "status": "paused_global", "forwarders_saved": 0}
    # Append-only log (never wipe chatter/watcher history!)
    log_live(f"Starting Facebook Group Harvester run_id={run_id} (dry_run={dry_run}, max_leads={max_leads})")

    state = load_state()
    pause_until = state.get("account_pause_until")
    if pause_until:
        try:
            if datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
                log_live(f"PAUSED until {pause_until} due to prior Facebook checkpoint. Exiting safely.")
                return {"run_id": run_id, "status": "paused_cooldown", "checkpoint_hit": True}
        except Exception:
            pass

    # Bypass any system proxy for localhost API calls
    client = httpx.Client(base_url=api_base, timeout=30.0, trust_env=False)

    # Load existing forwarder names/emails/phones for dedupe
    known_keys: set[str] = set(state.get("known_keys") or [])
    try:
        existing = client.get("/api/forwarders?limit=1000").json()
        for f in existing:
            if f.get("company_name"):
                known_keys.add(f["company_name"].strip().lower())
            if f.get("primary_email"):
                known_keys.add(f["primary_email"].strip().lower())
            if f.get("whatsapp_number"):
                known_keys.add(clean_phone(f["whatsapp_number"]))
            if f.get("website_url"):
                wurl = f["website_url"].strip().lower()
                if "profile.php?id=" in wurl:
                    wurl = wurl.split("&")[0]
                else:
                    wurl = wurl.split("?")[0].rstrip("/")
                if wurl and wurl not in ("https://www.facebook.com", "http://www.facebook.com"):
                    known_keys.add(wurl)
            if f.get("fb_page_id"):
                known_keys.add(f"fb_id:{str(f['fb_page_id']).strip()}")
            if f.get("fb_thread_id"):
                known_keys.add(f"fb_id:{str(f['fb_thread_id']).strip()}")
        log_live(f"Loaded dedupe baseline: {len(existing)} existing forwarders in FreightAgent PH.")
    except Exception as exc:
        log_live(f"Warning: could not load existing forwarders from API: {exc}")

    groups_scanned: list[dict[str, Any]] = []
    saved_leads: list[dict[str, Any]] = []
    errors: list[str] = []
    checkpoint_hit = False
    source_metrics = _new_source_metrics()
    rate_card_stats: dict[str, int] = {
        "rate_card_candidates": 0,
        "photos_opened": 0,
        "rate_cards_downloaded": 0,
        "rate_cards_ocr_ok": 0,
        "rates_parsed": 0,
        "skipped": 0,
    }
    rotation_idx = int(state.get("fb_query_rotation_idx") or 0)
    source_rotation = int(state.get("fb_source_rotation") or 0)
    query_bank = build_balanced_query_bank(queries, rotation_idx=rotation_idx)
    group_queries = queries_for_source(query_bank, 0, source_rotation, 2)
    page_queries = queries_for_source(query_bank, 1, source_rotation, 2)
    post_queries = queries_for_source(query_bank, 2, source_rotation, 2)
    ad_queries = queries_for_source(query_bank, 3, source_rotation, 2)
    ad_query = ad_queries[source_rotation % len(ad_queries)] if ad_queries else "China to Philippines cargo DDP"
    probe_budget = [REACHABILITY_PROBE_CAP]
    rate_card_budget = fb_media.new_scan_budget()
    post_scan_budget = [4]
    stealth_triggered = False
    pacer = HumanSessionPacer(max_actions=30, session_min_s=240.0, session_max_s=660.0, log_fn=log_live)
    log_live(f"Balanced query bank ({len(query_bank)}): {query_bank}")

    with sync_playwright() as p:
        log_live(f"Connecting to open Chrome CDP at {cdp_url} ...")
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        source_metrics["groups"]["queries"] = list(group_queries)
        source_metrics["page_search"]["queries"] = list(page_queries)
        source_metrics["search_posts"]["queries"] = list(post_queries)
        source_metrics["ad_library"]["queries"] = [ad_query]

        def _scan_current_page(
            fid: int,
            label: str,
            source_kind: str,
            src_url: str | None,
            scope: str = "page",
            max_photos: int = 2,
        ) -> None:
            nonlocal checkpoint_hit, stealth_triggered
            if not fb_media.rate_card_scan_enabled():
                return
            try:
                res = fb_media.scan_rate_cards_on_page(
                    page,
                    client,
                    fid,
                    label,
                    scope=scope,
                    max_photos=max_photos,
                    stats=rate_card_stats,
                    run_budget=rate_card_budget,
                    log_fn=log_live,
                    source_kind=source_kind,
                    source_url=src_url,
                    page_health=lambda p: fb_stealth_guard.check_page_health(p),
                )
                if res.get("reason") == "scan_disabled":
                    log_live(f"  [RATE CARD] {label} scan skipped: flag off or endpoint disabled.")
                if str(res.get("reason") or "").startswith("stealth_guard:"):
                    guard_reason = fb_stealth_guard.guard_page(
                        page, api_base=api_base, job="fb_group_harvester", log_fn=log_live
                    )
                    if guard_reason:
                        stealth_triggered = True
                        checkpoint_hit = True
            except Exception as exc:
                log_live(f"  [RATE CARD] {label} scan error: {exc}")

        def _scan_post_url(fid: int, label: str, post_url: str, source_kind: str) -> None:
            nonlocal checkpoint_hit, stealth_triggered
            if not fb_media.rate_card_scan_enabled():
                return
            if post_scan_budget[0] <= 0 or not post_url or "facebook.com" not in post_url.lower():
                return
            if "/messages/" in post_url.lower() or "/messenger" in post_url.lower():
                return
            post_scan_budget[0] -= 1
            if human_goto(page, post_url, reason="post_rate_card_scan"):
                guard_reason = fb_stealth_guard.guard_page(
                    page, api_base=api_base, job="fb_group_harvester", log_fn=log_live
                )
                if guard_reason:
                    stealth_triggered = True
                    checkpoint_hit = True
                    return
                try:
                    human_scroll(page, steps=1, allow_scrollback=False)
                    _scan_current_page(fid, label, source_kind, post_url, scope="post", max_photos=2)
                finally:
                    try:
                        page.go_back(wait_until="domcontentloaded", timeout=15000)
                        page.wait_for_timeout(700)
                    except Exception:
                        pass

        def _guard_now() -> bool:
            nonlocal checkpoint_hit, stealth_triggered
            if fb_stealth_guard.guard_page(
                page, api_base=api_base, job="fb_group_harvester", log_fn=log_live
            ):
                stealth_triggered = True
                checkpoint_hit = True
                return True
            return False

        target_groups = [
            {"url": f"https://www.facebook.com/groups/{gid}/", "name": gname}
            for gid, gname in DEFAULT_VERIFIED_GROUPS
        ]

        # Optional extra group search via queries
        for q in group_queries:
            if checkpoint_hit or not pacer.can_act():
                if not pacer.can_act():
                    log_live(f"  [PACING] Action/session budget spent ({pacer.actions} actions, {pacer.elapsed_s():.0f}s) — stopping discovery cleanly.")
                break
            log_live(f"Searching FB Groups for query: {q}")
            try:
                human_search_facebook(page, q, surface="groups")
                pacer.note_action()
                page.wait_for_timeout(random.randint(900, 1800))
                human_dwell(page, 1.5, 3.0)
                human_scroll(page, steps=1, allow_scrollback=False)
                if _guard_now():
                    break
                if detect_checkpoint(page):
                    checkpoint_hit = True
                    break
                found_urls = page.evaluate("""() => {
                  const out = [];
                  for (const a of document.querySelectorAll('a[href]')) {
                    const h = a.href || '';
                    if (h.indexOf('facebook.com/groups/') !== -1 && h.indexOf('/posts/') === -1) {
                      const clean = h.split('?')[0];
                      const title = (a.innerText || '').trim().split('\\n')[0];
                      if (title.length > 4 && out.findIndex(x => x.url === clean) === -1) {
                        out.push({ url: clean, name: title });
                      }
                    }
                  }
                  return out.slice(0, 3);
                }""")
                for g in found_urls or []:
                    if is_blocked_group(g.get("name", ""), g.get("url", "")):
                        continue
                    if not any(t["url"].rstrip("/") == g["url"].rstrip("/") for t in target_groups):
                        target_groups.append(g)
            except Exception as exc:
                errors.append(f"Search '{q}': {exc}")

        # Source #1: Direct Facebook Business Pages Search (capped at 35% of max_leads so Groups/Posts/Ads all get slots!)
        page_lead_cap = max(1, int(max_leads * 0.35))
        if not checkpoint_hit and len(saved_leads) < page_lead_cap:
            for q in page_queries:
                if checkpoint_hit or len(saved_leads) >= page_lead_cap:
                    break
                if not pacer.can_act():
                    log_live(f"  [PACING] Action/session budget spent ({pacer.actions} actions, {pacer.elapsed_s():.0f}s) — stopping discovery cleanly.")
                    break
                log_live(f"Searching FB Business Pages (cap {page_lead_cap}/{max_leads}) for: {q}")
                try:
                    human_search_facebook(page, q, surface="pages")
                    pacer.note_action()
                    page.wait_for_timeout(random.randint(900, 1800))
                    human_dwell(page, 1.5, 3.2)
                    if _guard_now():
                        break
                    if detect_checkpoint(page):
                        checkpoint_hit = True
                        break
                    human_scroll(page, steps=2)
                    found_pages = page.evaluate("""() => {
                      const out = [];
                      const seen = new Set();
                      const main = document.querySelector('div[role="main"]') || document;
                      const bad = ['/search/', '/groups/', '/posts/', '/photo', '/hashtag/', '/watch/', '/login', '/help/', '/messages/', '/marketplace/'];
                      const compounds = ['cargo', 'freight', 'logistic', 'forward', 'shipping', 'supply chain', 'consolidat', 'airfreight', 'air freight', 'air cargo', 'air express', 'sea freight', 'sea cargo', 'ddp', 'cbm', 'lcl', 'express', 'import', '货代', '物流', '空运', '海运', '专线', '供应链'];
                      for (const a of main.querySelectorAll('a[href]')) {
                        const raw = a.href || '';
                        if (raw.indexOf('facebook.com/') === -1) continue;
                        if (bad.some(p => raw.indexOf(p) !== -1)) continue;
                        let href = raw.indexOf('profile.php') !== -1 ? (raw.indexOf('&') !== -1 ? raw.slice(0, raw.indexOf('&')) : raw) : raw.split('?')[0];
                        if (href === 'https://www.facebook.com/' || seen.has(href)) continue;
                        const name = (a.innerText || '').trim().split('\\n')[0];
                        if (name.length < 4 || name.length > 100) continue;
                        const low = name.toLowerCase();
                        if (!compounds.some(c => low.indexOf(c) !== -1)) continue;
                        seen.add(href);
                        out.push({ name, url: href });
                      }
                      return out.slice(0, 8);
                    }""") or []
                    for pg in found_pages:
                        if len(saved_leads) >= page_lead_cap:
                            break
                        pname = pg["name"].strip()
                        purl = pg["url"].strip()
                        pid_m = re.search(r"profile\.php\?id=(\d+)", purl)
                        pid_key = f"fb_id:{pid_m.group(1)}" if pid_m else ""
                        purl_norm = purl.lower().split("&")[0] if "profile.php?id=" in purl.lower() else purl.lower().split("?")[0].rstrip("/")
                        if pname.lower() in known_keys or purl.lower() in known_keys or purl_norm in known_keys or (pid_key and pid_key in known_keys):
                            continue
                        if not is_valid_fb_freight_page_name(pname, purl):
                            log_live(f"  [SKIP IRRELEVANT PAGE] {pname} ({purl})")
                            continue
                        modes = detect_fb_service_modes(f"{pname} {q}")
                        payload = {
                            "company_name": pname[:200],
                            "website_url": purl,
                            "fb_page_id": pid_m.group(1) if pid_m else None,
                            "service_modes": modes or None,
                            "notes": f"FB Page Search: '{q}' | Modes: {modes or 'unknown'}",
                            "queue_outreach": False,
                        }
                        try:
                            resp = client.post("/api/forwarders", json=payload)
                            if resp.status_code == 200:
                                fid = resp.json()["id"]
                                known_keys.add(pname.lower())
                                known_keys.add(purl.lower())
                                known_keys.add(purl_norm)
                                if pid_key:
                                    known_keys.add(pid_key)
                                state["known_keys"] = sorted(known_keys)
                                save_state(state)
                                log_live(f"  [SAVED FB PAGE #{fid}] {pname} | url={purl} | modes={modes or 'unknown'}")
                                saved_leads.append({"id": fid, "company_name": pname, "post_url": purl, "group": f"FB Page Search: {q}"})
                                _record_lead_metric(source_metrics, "page_search", modes)
                                page_open_ok = False
                                if probe_budget[0] > 0:
                                    probe_budget[0] -= 1
                                    reach = probe_page_reachability_and_tag(
                                        page,
                                        client,
                                        fid,
                                        purl,
                                        f"FB Page Search: '{q}' | Modes: {modes or 'unknown'}",
                                        state,
                                    )
                                    if _guard_now():
                                        break
                                    if reach is not None:
                                        page_open_ok = True
                                        _record_reachability_metric(source_metrics, "page_search", reach)
                                        save_state(state)
                                        log_live(f"    [REACHABILITY] {pname}: {'reachable' if reach else 'no_button'}")
                                if fb_media.rate_card_scan_enabled():
                                    if not page_open_ok and human_goto(page, purl, reason="rate_card_scan"):
                                        page_open_ok = True
                                    if page_open_ok:
                                        _scan_current_page(fid, pname, "fb_page_photo", purl, scope="page", max_photos=3)
                                    if _guard_now():
                                        break
                        except Exception as exc:
                            errors.append(f"Save FB page {pname}: {exc}")
                except Exception as exc:
                    errors.append(f"FB Page search '{q}': {exc}")

        # Source #2: Facebook Search Posts (live Air/LCL rate-card posts with WA/Viber/PHP-CBM!)
        posts_lead_cap = max(page_lead_cap + 1, int(max_leads * 0.60))
        if not checkpoint_hit and len(saved_leads) < posts_lead_cap:
            for q in post_queries:
                if checkpoint_hit or len(saved_leads) >= posts_lead_cap:
                    break
                if not pacer.can_act():
                    log_live(f"  [PACING] Action/session budget spent ({pacer.actions} actions, {pacer.elapsed_s():.0f}s) — stopping discovery cleanly.")
                    break
                log_live(f"Searching FB Posts (live rate cards, cap {posts_lead_cap}/{max_leads}) for: {q}")
                try:
                    human_search_facebook(page, q, surface="posts")
                    pacer.note_action()
                    page.wait_for_timeout(random.randint(900, 1800))
                    human_dwell(page, 1.5, 3.2)
                    if _guard_now():
                        break
                    if detect_checkpoint(page):
                        checkpoint_hit = True
                        break
                    post_blocks = extract_posts_from_page(page, build_fb_search_posts_url(q), max_scrolls=3)
                    log_live(f"  Extracted {len(post_blocks)} FB Search Post blocks for '{q}'")
                    for post in post_blocks:
                        if len(saved_leads) >= posts_lead_cap:
                            break
                        text = post.get("text") or ""
                        if not is_freight_post(text):
                            continue
                        author = (post.get("author") or "").strip()
                        bad_authors = ("facebook", "anonymous participant", "active", "you sent", "messenger", "chats", "sponsored")
                        if not author or any(b in author.lower() for b in bad_authors) or is_irrelevant_fb_page(author, post.get("author_url") or "", text[:250]):
                            continue
                        contacts = extract_post_contacts(text)
                        author_url = (post.get("author_url") or "").strip()
                        post_url = (post.get("post_url") or "").strip()
                        best_url = author_url if (author_url and "/groups/" not in author_url.lower()) else (post_url or author_url)
                        if not best_url:
                            continue
                        pm = re.search(r"profile\.php\?id=(\d+)", best_url)
                        fb_page_id = pm.group(1) if pm else None
                        norm_b = best_url.lower().split("&")[0] if "profile.php?id=" in best_url.lower() else best_url.lower().split("?")[0].rstrip("/")
                        dedupe_tokens = [author.lower(), norm_b]
                        for k_c in ("email", "whatsapp", "viber"):
                            if contacts.get(k_c):
                                dedupe_tokens.append(contacts[k_c])
                        if fb_page_id:
                            dedupe_tokens.append(f"fb_id:{fb_page_id}")
                        if any(tok in known_keys for tok in dedupe_tokens):
                            continue
                        modes = detect_fb_service_modes(f"{author} {text} {q}")
                        payload = {
                            "company_name": author[:200],
                            "website_url": best_url,
                            "primary_email": contacts["email"],
                            "whatsapp_number": contacts["whatsapp"],
                            "viber_number": contacts.get("viber"),
                            "wechat_id": contacts["wechat"],
                            "phone_numbers": contacts.get("phones") or [],
                            "fb_page_id": fb_page_id,
                            "service_modes": modes or None,
                            "notes": f"FB Search Posts: '{q}' | Modes: {modes or 'unknown'} | Snippet: {text[:220]}",
                            "queue_outreach": False,
                        }
                        try:
                            resp = client.post("/api/forwarders", json=payload)
                            if resp.status_code == 200:
                                fid = resp.json()["id"]
                                for tok in dedupe_tokens:
                                    known_keys.add(tok)
                                state["known_keys"] = sorted(known_keys)
                                save_state(state)
                                log_live(f"  [SAVED FB POST #{fid}] {author} | WA={contacts['whatsapp']} | Viber={contacts.get('viber')} | modes={modes or 'unknown'}")
                                _record_lead_metric(source_metrics, "search_posts", modes)
                                if contacts["has_rate_signal"]:
                                    try:
                                        client.post(
                                            f"/api/forwarders/{fid}/paste-reply",
                                            data={"channel": "facebook", "reply_text": text[:3500], "auto_respond": "false"},
                                            timeout=45.0,
                                        )
                                    except Exception:
                                        pass
                                if fb_media.rate_card_scan_enabled():
                                    page_scanned = False
                                    if probe_budget[0] > 0 and best_url and "/groups/" not in best_url.lower():
                                        probe_budget[0] -= 1
                                        reach = probe_page_reachability_and_tag(
                                            page,
                                            client,
                                            fid,
                                            best_url,
                                            f"FB Search Posts: '{q}' | Modes: {modes or 'unknown'}",
                                            state,
                                        )
                                        if reach is not None:
                                            page_scanned = True
                                            _record_reachability_metric(source_metrics, "search_posts", reach)
                                            save_state(state)
                                            _scan_current_page(fid, author, "fb_page_photo", best_url, scope="page", max_photos=2)
                                        if _guard_now():
                                            break
                                    if not page_scanned and post_url:
                                        _scan_post_url(fid, author, post_url, "fb_post_photo")
                                    if _guard_now():
                                        break
                                saved_leads.append({"id": fid, "company_name": author, "post_url": post_url or best_url, "whatsapp": contacts["whatsapp"], "email": contacts["email"], "group": f"FB Search Posts: {q}"})
                        except Exception as exc:
                            errors.append(f"Save FB Search Post {author}: {exc}")
                except Exception as exc:
                    errors.append(f"FB Search Posts '{q}': {exc}")

        # Source #3: Facebook Ad Library (active PH-targeted China->PH paying forwarders!)
        ads_lead_cap = max(posts_lead_cap + 1, int(max_leads * 0.80))
        if not checkpoint_hit and len(saved_leads) < ads_lead_cap and pacer.can_act():
            ad_url = build_fb_ad_library_url(ad_query)
            log_live(f"Searching FB Ad Library (active PH forwarder ads, cap {ads_lead_cap}/{max_leads}) for: {ad_query}")
            try:
                if not human_goto(page, ad_url, reason="ad_library"):
                    raise RuntimeError("human_goto failed for Ad Library")
                pacer.note_action()
                human_dwell(page, 1.5, 3.2)
                if _guard_now():
                    pass
                elif detect_checkpoint(page):
                    checkpoint_hit = True
                else:
                    human_scroll(page, steps=2)
                    found_ads = page.evaluate("""() => {
                      const out = [];
                      const seen = new Set();
                      const bad = ['/ads/library', '/help/', '/privacy', '/policies', '/login', '/legal', '/business/'];
                      for (const a of document.querySelectorAll('a[href*="facebook.com/"]')) {
                        const raw = a.href || '';
                        if (bad.some(b => raw.indexOf(b) !== -1)) continue;
                        let href = raw.indexOf('profile.php') !== -1 ? (raw.indexOf('&') !== -1 ? raw.slice(0, raw.indexOf('&')) : raw) : raw.split('?')[0];
                        if (href === 'https://www.facebook.com/' || seen.has(href)) continue;
                        const name = (a.innerText || '').trim().split('\\n')[0];
                        if (name.length < 4 || name.length > 90) continue;
                        const card = a.closest('div[class]') ? a.parentElement.parentElement.parentElement : null;
                        const snippet = card ? (card.innerText || '').slice(0, 500) : '';
                        seen.add(href);
                        out.push({ name, url: href, snippet });
                      }
                      return out.slice(0, 10);
                    }""") or []
                    for ad in found_ads:
                        if len(saved_leads) >= ads_lead_cap:
                            break
                        pname = (ad.get("name") or "").strip()
                        purl = (ad.get("url") or "").strip()
                        snip = (ad.get("snippet") or "").strip()
                        if not is_valid_fb_freight_page_name(pname, purl):
                            continue
                        pid_m = re.search(r"profile\.php\?id=(\d+)", purl)
                        pid_key = f"fb_id:{pid_m.group(1)}" if pid_m else ""
                        purl_norm = purl.lower().split("&")[0] if "profile.php?id=" in purl.lower() else purl.lower().split("?")[0].rstrip("/")
                        if pname.lower() in known_keys or purl_norm in known_keys or (pid_key and pid_key in known_keys):
                            continue
                        contacts = extract_post_contacts(snip)
                        modes = detect_fb_service_modes(f"{pname} {snip} {ad_query}")
                        payload = {
                            "company_name": pname[:200],
                            "website_url": purl,
                            "primary_email": contacts["email"],
                            "whatsapp_number": contacts["whatsapp"],
                            "viber_number": contacts.get("viber"),
                            "wechat_id": contacts["wechat"],
                            "phone_numbers": contacts.get("phones") or [],
                            "fb_page_id": pid_m.group(1) if pid_m else None,
                            "service_modes": modes or None,
                            "notes": f"FB Ad Library (Active PH Ad): '{ad_query}' | Modes: {modes or 'unknown'} | Snippet: {snip[:180]}",
                            "queue_outreach": False,
                        }
                        try:
                            resp = client.post("/api/forwarders", json=payload)
                            if resp.status_code == 200:
                                fid = resp.json()["id"]
                                known_keys.add(pname.lower())
                                known_keys.add(purl_norm)
                                if pid_key:
                                    known_keys.add(pid_key)
                                state["known_keys"] = sorted(known_keys)
                                save_state(state)
                                log_live(f"  [SAVED FB AD LEAD #{fid}] {pname} | url={purl} | modes={modes or 'unknown'}")
                                _record_lead_metric(source_metrics, "ad_library", modes)
                                if fb_media.rate_card_scan_enabled() and probe_budget[0] > 0 and "/groups/" not in purl.lower():
                                    probe_budget[0] -= 1
                                    reach = probe_page_reachability_and_tag(
                                        page,
                                        client,
                                        fid,
                                        purl,
                                        f"FB Ad Library (Active PH Ad): '{ad_query}' | Modes: {modes or 'unknown'}",
                                        state,
                                    )
                                    if reach is not None:
                                        _record_reachability_metric(source_metrics, "ad_library", reach)
                                        save_state(state)
                                        _scan_current_page(fid, pname, "fb_page_photo", purl, scope="page", max_photos=2)
                                    if _guard_now():
                                        break
                                saved_leads.append({"id": fid, "company_name": pname, "post_url": purl, "whatsapp": contacts["whatsapp"], "email": contacts["email"], "group": f"FB Ad Library: {ad_query}"})
                        except Exception as exc:
                            errors.append(f"Save FB Ad lead {pname}: {exc}")
            except Exception as exc:
                errors.append(f"FB Ad Library '{ad_query}': {exc}")

        if not checkpoint_hit:
            for grp in target_groups:
                if checkpoint_hit or len(saved_leads) >= max_leads:
                    break
                if not pacer.can_act():
                    log_live(f"  [PACING] Action/session budget spent ({pacer.actions} actions, {pacer.elapsed_s():.0f}s) — stopping discovery cleanly.")
                    break
                if is_blocked_group(grp.get("name", ""), grp.get("url", "")):
                    log_live(f"Skipping blocked/off-lane group: {grp['name']}")
                    continue
                log_live(f"Scanning group: {grp['name']} ({grp['url']})")
                try:
                    if not human_goto(page, grp["url"], reason="group_scan"):
                        raise RuntimeError("human_goto failed for group")
                    pacer.note_action()
                    human_dwell(page, 1.5, 3.0)
                    if _guard_now():
                        break
                    if detect_checkpoint(page):
                        checkpoint_hit = True
                        break

                    posts = extract_posts_from_page(page, grp["url"], max_scrolls=4)
                    groups_scanned.append({"name": grp["name"], "url": grp["url"], "active": len(posts) > 0})
                    log_live(f"  Extracted {len(posts)} raw blocks from {grp['name']}")

                    for post in posts:
                        if len(saved_leads) >= max_leads:
                            break
                        text = post.get("text") or ""
                        if not is_freight_post(text):
                            continue

                        author = (post.get("author") or "").strip()
                        bad_authors = ("facebook", "anonymous participant", "active", "you sent", "messenger", "chats", "sponsored")
                        if not author or any(b in author.lower() for b in bad_authors) or is_irrelevant_fb_page(author, post.get("author_url") or "", text[:250]):
                            continue

                        contacts = extract_post_contacts(text)
                        dedupe_tokens = [author.lower()]
                        if contacts["email"]:
                            dedupe_tokens.append(contacts["email"])
                        if contacts["whatsapp"]:
                            dedupe_tokens.append(contacts["whatsapp"])
                        if contacts.get("viber"):
                            dedupe_tokens.append(contacts["viber"])
                        if any(tok in known_keys for tok in dedupe_tokens):
                            continue

                        # Prefer direct author FB Page URL over generic group URL!
                        author_url = (post.get("author_url") or "").strip()
                        post_url = (post.get("post_url") or "").strip()
                        best_url = (
                            author_url
                            if (author_url and "/groups/" not in author_url.lower())
                            else (post_url or author_url or grp["url"])
                        )
                        modes = detect_fb_service_modes(f"{author} {text}")
                        pm = re.search(r"profile\.php\?id=(\d+)", best_url)
                        fb_page_id = pm.group(1) if pm else None
                        if fb_page_id:
                            dedupe_tokens.append(f"fb_id:{fb_page_id}")
                        if best_url and "/groups/" not in best_url.lower():
                            norm_b = best_url.lower().split("&")[0] if "profile.php?id=" in best_url.lower() else best_url.lower().split("?")[0].rstrip("/")
                            dedupe_tokens.append(norm_b)
                        if any(tok in known_keys for tok in dedupe_tokens):
                            continue

                        payload = {
                            "company_name": author[:200],
                            "website_url": best_url,
                            "primary_email": contacts["email"],
                            "whatsapp_number": contacts["whatsapp"],
                            "viber_number": contacts.get("viber"),
                            "wechat_id": contacts["wechat"],
                            "phone_numbers": contacts.get("phones") or [],
                            "fb_page_id": fb_page_id,
                            "service_modes": modes or None,
                            "notes": f"FB Group: {grp['name']} | Modes: {modes or 'general'} | Snippet: {text[:220]}",
                            "queue_outreach": bool(contacts["email"] and not dry_run),
                        }
                        try:
                            resp = client.post("/api/forwarders", json=payload)
                            if resp.status_code == 200:
                                created = resp.json()
                                fid = created["id"]
                                for tok in dedupe_tokens:
                                    known_keys.add(tok)
                                state["known_keys"] = sorted(known_keys)
                                save_state(state)

                                log_live(
                                    f"  [SAVED LIVE #{fid}] {author} | WA={contacts['whatsapp']} | Email={contacts['email']}"
                                )
                                _record_lead_metric(source_metrics, "groups", modes)

                                # If post contains rates/terms, immediately parse via Qwen 3.8 Flash!
                                if contacts["has_rate_signal"]:
                                    pr = client.post(
                                        f"/api/forwarders/{fid}/paste-reply",
                                        data={
                                            "channel": "facebook",
                                            "reply_text": text[:3500],
                                            "auto_respond": "false",
                                        },
                                        timeout=45.0,
                                    )
                                    if pr.status_code == 200:
                                        pinfo = pr.json()
                                        log_live(
                                            f"    -> Qwen extracted live score={pinfo.get('compliance_score')}/100 state={pinfo.get('state')}"
                                        )
                                _scan_post_url(fid, author, post_url, "fb_group_photo")

                                saved_leads.append(
                                    {
                                        "id": fid,
                                        "company_name": author,
                                        "post_url": post_url,
                                        "whatsapp": contacts["whatsapp"],
                                        "email": contacts["email"],
                                        "group": grp["name"],
                                    }
                                )
                        except Exception as exc:
                            errors.append(f"API save failed for {author}: {exc}")
                except Exception as exc:
                    errors.append(f"Group {grp['url']}: {exc}")
                pacer.after_page(page)

        if checkpoint_hit:
            record_flight_event(
                channel="facebook",
                job="fb_group_harvester",
                event="checkpoint",
                detail="FB Group Harvester hit a checkpoint/login wall",
                page=page,
                url=page.url,
                api_base=api_base,
            )
        else:
            reset_channel_streak("facebook")
            human_return_home(page, scroll_once=True)

    if checkpoint_hit:
        pause_dt = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        state["account_pause_until"] = pause_dt
        save_state(state)
        log_live(f"CHECKPOINT DETECTED — paused account until {pause_dt}")
        if not stealth_triggered:
            send_telegram_alert(
                api_base,
                "FACEBOOK CHECKPOINT DETECTED — 24h PAUSE",
                f"FB Group Harvester hit a checkpoint/login wall. Paused until {pause_dt}. Please check Chrome manually.",
            )

    mode_mix_total = {"air": 0, "lcl": 0, "fcl": 0, "mixed": 0, "unknown": 0}
    source_summary: dict[str, dict[str, Any]] = {}
    for src_name, sm in source_metrics.items():
        source_summary[src_name] = {
            "queries": sm.get("queries", []),
            "leads": sm.get("leads", 0),
            "reachable": sm.get("reachable", 0),
            "no_button": sm.get("no_button", 0),
            "mode_mix": dict(sm.get("mode_mix", {})),
        }
        for mk, mv in (sm.get("mode_mix") or {}).items():
            if mk in mode_mix_total:
                mode_mix_total[mk] += int(mv)
        log_live(
            f"[SOURCE-METRICS] {src_name}: leads={sm.get('leads', 0)} reachable={sm.get('reachable', 0)} "
            f"no_button={sm.get('no_button', 0)} modes={sm.get('mode_mix', {})} queries={sm.get('queries', [])}"
        )
    log_live(
        f"[RUN-METRICS] total_leads={len(saved_leads)} mode_mix={mode_mix_total} "
        f"reachable={sum(v['reachable'] for v in source_summary.values())} "
        f"no_button={sum(v['no_button'] for v in source_summary.values())} "
        f"rate_cards={rate_card_stats} dms_sent=0"
    )
    state["fb_source_rotation"] = source_rotation + 1
    save_state(state)

    report = {
        "run_id": run_id,
        "mode": "discover_realtime",
        "dry_run": dry_run,
        "groups_scanned": groups_scanned,
        "forwarders_saved": len(saved_leads),
        "forwarders_with_email_or_wa": sum(1 for x in saved_leads if x.get("email") or x.get("whatsapp")),
        "messages_drafted_or_sent": 0,
        "rate_cards_downloaded": rate_card_stats["rate_cards_downloaded"],
        "rate_card_stats": rate_card_stats,
        "source_metrics": source_summary,
        "mode_mix": mode_mix_total,
        "checkpoint_hit": checkpoint_hit,
        "findings": [
            f"Saved {len(saved_leads)} new forwarders in real time across {len(groups_scanned)} Facebook groups."
        ],
        "leads": saved_leads,
        "errors": errors,
        "status": "checkpoint_paused" if checkpoint_hit else "completed",
    }
    try:
        client.post("/api/discovery/fb-subagent-report", json=report)
        log_live(f"Run complete! Posted report {run_id} ({len(saved_leads)} new forwarders saved).")
    except Exception as exc:
        log_live(f"Failed to post final report: {exc}")
    finally:
        client.close()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Real-time Facebook Group Freight Forwarder Harvester")
    parser.add_argument("--cdp", default="http://127.0.0.1:9222")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--queries", nargs="*", default=None)
    parser.add_argument("--max-leads", type=int, default=10)
    parser.add_argument("--live", action="store_true", help="Auto-queue discovered email leads")
    args = parser.parse_args()
    with fb_browser_lock("fb_group_harvester", wait_seconds=10) as acquired:
        if not acquired:
            owner = current_lock_owner() or {}
            log_live(f"Skipped: Chrome CDP is currently busy with '{owner.get('job', 'another job')}' (PID {owner.get('pid')}).")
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
                        json={"channel": "facebook", "recent_queries": recent_q, "count": 2},
                    )
                    if r.status_code == 200:
                        data = r.json()
                        ai_queries = [q for q in (data.get("queries") or []) if isinstance(q, str) and q.strip()]
                        if ai_queries:
                            log_live(f"[AI-STRATEGIST] ({data.get('source')}) Chose FB queries: {ai_queries} | {data.get('rationale', '')}")
            except Exception as exc:
                log_live(f"[AI-STRATEGIST] Unavailable ({exc}) — falling back to PH rotation.")
            if ai_queries:
                queries = ai_queries
            else:
                queries = pick_rotating_fb_queries(st)
                log_live(f"Using rotating PH-only queries: {queries}")
            st["recent_ai_queries"] = (recent_q + queries)[-10:]
            save_state(st)
        run_harvester(
            cdp_url=args.cdp,
            api_base=args.api,
            queries=queries,
            max_leads=args.max_leads,
            dry_run=not args.live,
        )


if __name__ == "__main__":
    main()
