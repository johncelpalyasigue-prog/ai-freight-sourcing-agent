"""
Permanent Real-Time Facebook Group Harvester (CDP 127.0.0.1:9222 -> FreightAgent PH :8000)
Streams every discovered China-to-PH Airfreight / LCL / FCL forwarder directly into
http://127.0.0.1:8000/api/forwarders in real time so Comparison Matrix updates immediately.
"""
import argparse
import json
import os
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
from fb_human import NON_FREIGHT_RED_FLAGS, detect_air_lcl_modes, human_return_home, human_scroll
from fb_safety import is_automation_paused, is_irrelevant_fb_page, send_telegram_alert
from flight_recorder import record_flight_event, reset_channel_streak

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
STATE_FILE = DATA_DIR / "fb_freight_state.json"
LIVE_LOG_FILE = DATA_DIR / "fb_harvester_live.log"

DEFAULT_VERIFIED_GROUPS = [
    ("575245383668298", "Import/Export Freight Forwarder (AIR & SEA) *PHILIPPINES*"),
    ("720646466815995", "AIR/SEA Cargo Freight Forwarder-Import CHINA to PHILIPPINES [PHIL.WKCARGO]"),
    ("552215355718485", "China to Philippines Importer"),
]

ROTATING_PH_QUERY_PAIRS: list[tuple[str, str]] = [
    ("Guangzhou to Manila air cargo door to door", "China to Manila LCL DDP sea freight"),
    ("PHP/CBM China Philippines door to door", "Guangzhou Supply Chain Philippines DDP"),
    ("Yiwu to Manila cargo forwarder DDP", "China to Philippines consolidation warehouse LCL"),
    ("China-Philippines DDP 国际", "中国到菲律宾 双清 专线"),
    ("Shenzhen to Manila air freight DDP", "Guangzhou to Philippines sea cargo door to door"),
    ("China to Philippines air cargo per kg", "China to Manila sea freight per CBM"),
]


def pick_rotating_fb_queries(state: dict[str, Any]) -> list[str]:
    """Rotates through 4 PH-specific Airfreight + LCL DDP query pairs so runs never go stale."""
    idx = int(state.get("fb_query_rotation_idx") or 0) % len(ROTATING_PH_QUERY_PAIRS)
    pair = list(ROTATING_PH_QUERY_PAIRS[idx])
    state["fb_query_rotation_idx"] = (idx + 1) % len(ROTATING_PH_QUERY_PAIRS)
    return pair

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PH_PHONE_RE = re.compile(r"(?:\+?63[\s\-]?9\d{2}[\s\-]?\d{3}[\s\-]?\d{4}|09\d{2}[\s\-]?\d{3}[\s\-]?\d{4})")
CN_PHONE_RE = re.compile(r"\+?86[\s\-]?1\d{2}[\s\-]?\d{4}[\s\-]?\d{4}")
WECHAT_RE = re.compile(r"(?:wechat|wx|vx|微信)[:：\s]*([A-Za-z0-9_\-]{4,30})", re.IGNORECASE)

FREIGHT_KEYWORDS = (
    "cbm", "lcl", "airfreight", "air freight", "air cargo", "air express", "sea cargo", "sea freight",
    "logistics", "logistical", "supply chain", "consolidator", "consolidation", "php/cbm", "php/kg",
    "ddp", "door to door", "door-to-door", "forwarder", "forwarding", "freight", "guangzhou",
    "yiwu", "shenzhen", "manila", "china to ph", "china to philippines",
    "双清", "海运", "空运", "货代", "菲律宾", "散货", "国际", "供应链", "专线", "门到门", "清关", "披索", "立方",
)

PAGE_NAME_FREIGHT_COMPOUNDS = (
    "cargo", "freight", "logistic", "forward", "shipping", "supply chain", "consolidat",
    "airfreight", "air freight", "air cargo", "air express", "sea freight", "sea cargo",
    "ddp", "cbm", "lcl", "express", "import", "货代", "物流", "空运", "海运", "专线", "供应链",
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

    # Expand up to 2 "View more comments" links so active airfreight commenters surface
    try:
        page.evaluate("""() => {
          let clicked = 0;
          for (const btn of document.querySelectorAll('div[role="button"], span')) {
            const t = (btn.innerText || '').trim().toLowerCase();
            if (t.indexOf('view more comments') !== -1 || t.indexOf('view all') !== -1) {
              btn.click();
              clicked++;
              if (clicked >= 2) break;
            }
          }
        }""")
        page.wait_for_timeout(1800)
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

    with sync_playwright() as p:
        log_live(f"Connecting to open Chrome CDP at {cdp_url} ...")
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        target_groups = [
            {"url": f"https://www.facebook.com/groups/{gid}/", "name": gname}
            for gid, gname in DEFAULT_VERIFIED_GROUPS
        ]

        # Optional extra group search via queries
        for q in queries[:2]:
            qs = str(httpx.QueryParams({"q": q}))
            search_url = f"https://www.facebook.com/search/groups/?{qs}"
            log_live(f"Searching FB Groups for query: {q}")
            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_timeout(3000)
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
            for q in queries[:2]:
                if len(saved_leads) >= page_lead_cap:
                    break
                qs = str(httpx.QueryParams({"q": q}))
                pages_url = f"https://www.facebook.com/search/pages/?{qs}"
                log_live(f"Searching FB Business Pages (cap {page_lead_cap}/{max_leads}) for: {q}")
                try:
                    page.goto(pages_url, wait_until="domcontentloaded", timeout=40000)
                    page.wait_for_timeout(3200)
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
                        modes = detect_air_lcl_modes(f"{pname} {q}") or "air"
                        payload = {
                            "company_name": pname[:200],
                            "website_url": purl,
                            "fb_page_id": pid_m.group(1) if pid_m else None,
                            "service_modes": modes,
                            "notes": f"FB Page Search: '{q}' | Modes: {modes}",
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
                                log_live(f"  [SAVED FB PAGE #{fid}] {pname} | url={purl} | modes={modes}")
                                saved_leads.append({"id": fid, "company_name": pname, "post_url": purl, "group": f"FB Page Search: {q}"})
                        except Exception as exc:
                            errors.append(f"Save FB page {pname}: {exc}")
                except Exception as exc:
                    errors.append(f"FB Page search '{q}': {exc}")

        # Source #2: Facebook Search Posts (live Air/LCL rate-card posts with WA/Viber/PHP-CBM!)
        posts_lead_cap = max(page_lead_cap + 1, int(max_leads * 0.60))
        if not checkpoint_hit and len(saved_leads) < posts_lead_cap:
            for q in queries[:2]:
                if len(saved_leads) >= posts_lead_cap:
                    break
                sp_url = build_fb_search_posts_url(q)
                log_live(f"Searching FB Posts (live rate cards, cap {posts_lead_cap}/{max_leads}) for: {q}")
                try:
                    page.goto(sp_url, wait_until="domcontentloaded", timeout=40000)
                    page.wait_for_timeout(3200)
                    if detect_checkpoint(page):
                        checkpoint_hit = True
                        break
                    post_blocks = extract_posts_from_page(page, sp_url, max_scrolls=3)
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
                        modes = detect_air_lcl_modes(f"{author} {text} {q}") or "air,lcl"
                        payload = {
                            "company_name": author[:200],
                            "website_url": best_url,
                            "primary_email": contacts["email"],
                            "whatsapp_number": contacts["whatsapp"],
                            "viber_number": contacts.get("viber"),
                            "wechat_id": contacts["wechat"],
                            "phone_numbers": contacts.get("phones") or [],
                            "fb_page_id": fb_page_id,
                            "service_modes": modes,
                            "notes": f"FB Search Posts: '{q}' | Modes: {modes} | Snippet: {text[:220]}",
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
                                log_live(f"  [SAVED FB POST #{fid}] {author} | WA={contacts['whatsapp']} | Viber={contacts.get('viber')} | modes={modes}")
                                if contacts["has_rate_signal"]:
                                    try:
                                        client.post(
                                            f"/api/forwarders/{fid}/paste-reply",
                                            data={"channel": "facebook", "reply_text": text[:3500], "auto_respond": "false"},
                                            timeout=45.0,
                                        )
                                    except Exception:
                                        pass
                                saved_leads.append({"id": fid, "company_name": author, "post_url": post_url or best_url, "whatsapp": contacts["whatsapp"], "email": contacts["email"], "group": f"FB Search Posts: {q}"})
                        except Exception as exc:
                            errors.append(f"Save FB Search Post {author}: {exc}")
                except Exception as exc:
                    errors.append(f"FB Search Posts '{q}': {exc}")

        # Source #3: Facebook Ad Library (active PH-targeted China->PH paying forwarders!)
        ads_lead_cap = max(posts_lead_cap + 1, int(max_leads * 0.80))
        if not checkpoint_hit and len(saved_leads) < ads_lead_cap:
            ad_query = queries[0] if queries else "China to Philippines cargo DDP"
            ad_url = build_fb_ad_library_url(ad_query)
            log_live(f"Searching FB Ad Library (active PH forwarder ads, cap {ads_lead_cap}/{max_leads}) for: {ad_query}")
            try:
                page.goto(ad_url, wait_until="domcontentloaded", timeout=40000)
                page.wait_for_timeout(3500)
                if detect_checkpoint(page):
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
                        modes = detect_air_lcl_modes(f"{pname} {snip} {ad_query}") or "air,lcl"
                        payload = {
                            "company_name": pname[:200],
                            "website_url": purl,
                            "primary_email": contacts["email"],
                            "whatsapp_number": contacts["whatsapp"],
                            "viber_number": contacts.get("viber"),
                            "wechat_id": contacts["wechat"],
                            "phone_numbers": contacts.get("phones") or [],
                            "fb_page_id": pid_m.group(1) if pid_m else None,
                            "service_modes": modes,
                            "notes": f"FB Ad Library (Active PH Ad): '{ad_query}' | Modes: {modes} | Snippet: {snip[:180]}",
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
                                log_live(f"  [SAVED FB AD LEAD #{fid}] {pname} | url={purl} | modes={modes}")
                                saved_leads.append({"id": fid, "company_name": pname, "post_url": purl, "whatsapp": contacts["whatsapp"], "email": contacts["email"], "group": f"FB Ad Library: {ad_query}"})
                        except Exception as exc:
                            errors.append(f"Save FB Ad lead {pname}: {exc}")
            except Exception as exc:
                errors.append(f"FB Ad Library '{ad_query}': {exc}")

        if not checkpoint_hit:
            for grp in target_groups:
                if len(saved_leads) >= max_leads:
                    break
                if is_blocked_group(grp.get("name", ""), grp.get("url", "")):
                    log_live(f"Skipping blocked/off-lane group: {grp['name']}")
                    continue
                log_live(f"Scanning group: {grp['name']} ({grp['url']})")
                try:
                    page.goto(grp["url"], wait_until="domcontentloaded", timeout=35000)
                    page.wait_for_timeout(3200)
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
                        modes = detect_air_lcl_modes(f"{author} {text}")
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
        log_live(f"CHECKPOINT DETECTED — paused account for 24h until {pause_dt}")
        send_telegram_alert(
            api_base,
            "FACEBOOK CHECKPOINT DETECTED — 24h PAUSE",
            f"FB Group Harvester hit a checkpoint/login wall. Paused until {pause_dt}. Please check Chrome manually.",
        )

    report = {
        "run_id": run_id,
        "mode": "discover_realtime",
        "dry_run": dry_run,
        "groups_scanned": groups_scanned,
        "forwarders_saved": len(saved_leads),
        "forwarders_with_email_or_wa": sum(1 for x in saved_leads if x.get("email") or x.get("whatsapp")),
        "messages_drafted_or_sent": 0,
        "rate_cards_downloaded": 0,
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
