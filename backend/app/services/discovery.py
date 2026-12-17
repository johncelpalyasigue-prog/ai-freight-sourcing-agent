import asyncio
import csv
import io
import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote, urljoin, urlparse
import httpx
import openpyxl
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import AppSettings, DiscoveryJob, Forwarder, ForwarderState
from app.services.state_machine import get_or_create_quote

DEFAULT_DISCOVERY_QUERIES = [
    "China to Philippines LCL DDP freight forwarder",
    "Guangzhou to Manila sea cargo LCL airfreight door to door",
    "China Philippines freight forwarder CBM rate warehouse",
    "中国到菲律宾双清包税 散货拼箱 空运专线",
]

EXCLUDED_DOMAINS = {
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "youtube.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "reddit.com",
    "wikipedia.org",
    "alibaba.com",
    "made-in-china.com",
    "amazon.com",
    "shopee.ph",
    "lazada.com.ph",
    "zhihu.com",
    "baidu.com",
    "bing.com",
    "google.com",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
WECHAT_RE = re.compile(r"(?:wechat|微信|vx|wx)[:：\s]*([A-Za-z0-9_\-]{4,30})", re.IGNORECASE)
WA_LINK_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=)(\+?\d{8,15})", re.IGNORECASE)
VIBER_LINK_RE = re.compile(r"viber://(?:chat|add)\?[^\"'\s]*number=([+%A-Fa-f\d]{9,24})", re.IGNORECASE)
VIBER_TEXT_RE = re.compile(r"viber[:：\s\-]*(\+?\d[\d\s\-().]{7,18})", re.IGNORECASE)
TG_LINK_RE = re.compile(r"(?:t\.me/|telegram\.me/)([A-Za-z0-9_]{4,32})", re.IGNORECASE)
PHONE_RE = re.compile(r"(?:\+?86[\s\-]?1\d{2}[\s\-]?\d{4}[\s\-]?\d{4}|\+?63[\s\-]?9\d{2}[\s\-]?\d{3}[\s\-]?\d{4}|09\d{2}[\s\-]?\d{3}[\s\-]?\d{4})")

BAD_EMAIL_DOMAINS = {"example.com", "sentry.io", "wixpress.com", "schema.org", "w3.org", "wordpress.org"}


def extract_root_domain(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
        host = (parsed.netloc or "").lower().split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        return host or None
    except Exception:
        return None


def _clean_emails(raw_emails: list[str]) -> list[str]:
    seen: list[str] = []
    for e in raw_emails:
        em = e.strip().lower().rstrip(".,;:")
        if "@" not in em:
            continue
        domain = em.split("@")[-1]
        if domain in BAD_EMAIL_DOMAINS:
            continue
        if any(em.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")):
            continue
        if em not in seen:
            seen.append(em)
    return seen


def _parse_contacts_from_html(html: str, base_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    title = (soup.title.string.strip() if soup.title and soup.title.string else "")[:180]
    text = soup.get_text(" ", strip=True)

    emails: list[str] = []
    whatsapp: str | None = None
    viber: str | None = None
    telegram: str | None = None
    wechat: str | None = None
    contact_links: list[str] = []

    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        low = href.lower()
        if low.startswith("mailto:"):
            addr = href[7:].split("?")[0].strip()
            if addr:
                emails.append(addr)
        elif "wa.me/" in low or "whatsapp.com" in low:
            m = WA_LINK_RE.search(href)
            if m and not whatsapp:
                whatsapp = m.group(1)
        elif "viber://" in low:
            vm = VIBER_LINK_RE.search(href)
            if vm and not viber:
                viber = unquote(vm.group(1)).strip()
        elif "t.me/" in low or "telegram.me/" in low:
            m = TG_LINK_RE.search(href)
            if m and not telegram and m.group(1).lower() not in ("share", "joinchat"):
                telegram = f"@{m.group(1)}"
        elif any(k in low for k in ("contact", "about", "lianxi", "联系")):
            full = urljoin(base_url, href)
            if extract_root_domain(full) == extract_root_domain(base_url) and full not in contact_links:
                contact_links.append(full)

    emails.extend(EMAIL_RE.findall(text))
    cleaned_emails = _clean_emails(emails)

    if not wechat:
        wm = WECHAT_RE.search(text)
        if wm:
            wechat = wm.group(1).strip()

    phones = list(dict.fromkeys(m.strip() for m in PHONE_RE.findall(text)))[:5]
    if not whatsapp:
        wa_text = re.search(r"whatsapp[:：\s]*(\+?\d[\d\s\-]{7,16})", text, re.IGNORECASE)
        if wa_text:
            whatsapp = re.sub(r"[\s\-]", "", wa_text.group(1))
    if not viber:
        vb_text = VIBER_TEXT_RE.search(text)
        if vb_text:
            viber = re.sub(r"[\s\-().]", "", vb_text.group(1))

    return {
        "title": title,
        "emails": cleaned_emails,
        "whatsapp": whatsapp,
        "viber": viber,
        "wechat": wechat,
        "telegram": telegram,
        "phones": phones,
        "contact_links": contact_links[:2],
    }


async def _fetch_html_fast(client: httpx.AsyncClient, url: str) -> str | None:
    try:
        resp = await client.get(url, follow_redirects=True, timeout=12.0)
        if resp.status_code == 200 and "text/html" in (resp.headers.get("content-type") or "").lower():
            return resp.text
    except Exception:
        return None
    return None


async def _fetch_html_playwright(url: str) -> str | None:
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
            )
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_timeout(1200)
                return await page.content()
            finally:
                await browser.close()
    except Exception:
        return None


async def crawl_website_contacts(url: str) -> dict[str, Any]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
    }
    combined: dict[str, Any] = {
        "title": "",
        "emails": [],
        "whatsapp": None,
        "viber": None,
        "wechat": None,
        "telegram": None,
        "phones": [],
    }
    async with httpx.AsyncClient(headers=headers, verify=False) as client:
        html = await _fetch_html_fast(client, url)
        if not html:
            html = await _fetch_html_playwright(url)
        if not html:
            return combined

        home = _parse_contacts_from_html(html, url)
        combined["title"] = home["title"]
        combined["emails"].extend(home["emails"])
        combined["whatsapp"] = home["whatsapp"]
        combined["viber"] = home.get("viber")
        combined["wechat"] = home["wechat"]
        combined["telegram"] = home["telegram"]
        combined["phones"].extend(home["phones"])

        # Visit contact pages if primary email not found yet
        if not combined["emails"]:
            candidate_urls = list(home["contact_links"])
            parsed = urlparse(url)
            base = f"{parsed.scheme}://{parsed.netloc}"
            for suffix in ("/contact", "/contact-us"):
                cand = base + suffix
                if cand not in candidate_urls:
                    candidate_urls.append(cand)

            for sub_url in candidate_urls[:2]:
                sub_html = await _fetch_html_fast(client, sub_url)
                if not sub_html:
                    continue
                sub = _parse_contacts_from_html(sub_html, sub_url)
                combined["emails"].extend(sub["emails"])
                combined["whatsapp"] = combined["whatsapp"] or sub["whatsapp"]
                combined["viber"] = combined["viber"] or sub.get("viber")
                combined["wechat"] = combined["wechat"] or sub["wechat"]
                combined["telegram"] = combined["telegram"] or sub["telegram"]
                combined["phones"].extend(sub["phones"])

    combined["emails"] = _clean_emails(combined["emails"])
    combined["phones"] = list(dict.fromkeys(combined["phones"]))[:5]
    return combined


def _sync_ddg_search(query: str, max_results: int) -> list[dict[str, str]]:
    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS  # type: ignore

    results: list[dict[str, str]] = []
    with DDGS() as ddgs:
        for r in ddgs.text(query, max_results=max_results):
            href = r.get("href") or r.get("url") or ""
            title = r.get("title") or ""
            if href:
                results.append({"title": title, "url": href})
    return results


async def _search_serper(api_key: str, query: str, max_results: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": min(max_results, 100)},
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
                "source": "serper",
            }
            for item in data.get("organic", [])
            if item.get("link")
        ]


async def _search_serper_places(api_key: str, query: str, max_results: int) -> list[dict[str, Any]]:
    """Queries Serper Google Maps / Places endpoint for real registered freight forwarder businesses."""
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://google.serper.dev/places",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": min(max_results, 20)},
        )
        resp.raise_for_status()
        data = resp.json()
        results: list[dict[str, Any]] = []
        for item in data.get("places", []):
            title = (item.get("title") or "").strip()
            if not title:
                continue
            rating_val = item.get("rating")
            try:
                rating_float = float(rating_val) if rating_val is not None else None
            except (TypeError, ValueError):
                rating_float = None
            rev_val = item.get("ratingCount")
            try:
                rev_int = int(rev_val) if rev_val is not None else None
            except (TypeError, ValueError):
                rev_int = None
            results.append(
                {
                    "title": title,
                    "url": (item.get("website") or "").strip() or None,
                    "address": (item.get("address") or "").strip() or None,
                    "phone": (item.get("phoneNumber") or "").strip() or None,
                    "rating": rating_float,
                    "reviews": rev_int,
                    "snippet": item.get("category") or "",
                    "source": "serper_maps",
                }
            )
        return results


def _extract_snippet_contacts(snippet: str) -> dict[str, Any]:
    if not snippet:
        return {"emails": [], "phones": [], "whatsapp": None}
    emails = _clean_emails(EMAIL_RE.findall(snippet))
    phones = list(dict.fromkeys(m.strip() for m in PHONE_RE.findall(snippet)))[:3]
    wa = None
    wa_m = re.search(r"(?:whatsapp|wa|viber)[:：\s]*(\+?\d[\d\s\-]{7,16})", snippet, re.IGNORECASE)
    if wa_m:
        wa = re.sub(r"[\s\-]", "", wa_m.group(1))
    return {"emails": emails, "phones": phones, "whatsapp": wa}


async def _search_tavily(api_key: str, query: str, max_results: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={"api_key": api_key, "query": query, "max_results": max_results},
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "snippet": item.get("content", ""),
                "source": "tavily",
            }
            for item in data.get("results", [])
            if item.get("url")
        ]


async def _enrich_company_contacts_serper(api_key: str, company_name: str) -> dict[str, Any]:
    """Secondary Serper lookup to find WhatsApp / Email / WeChat for Alibaba or Facebook leads."""
    clean_name = re.sub(r"[^\w\s\u4e00-\u9fff&-]+", " ", company_name).strip()[:70]
    if len(clean_name) < 3:
        return {"emails": [], "phones": [], "whatsapp": None}
    try:
        hits = await _search_serper(api_key, f'"{clean_name}" whatsapp OR email OR contact', 3)
        combined_snip = "\n".join(f"{h.get('title','')} {h.get('snippet','')}" for h in hits)
        return _extract_snippet_contacts(combined_snip)
    except Exception:
        return {"emails": [], "phones": [], "whatsapp": None}


async def run_discovery_job(
    db: AsyncSession,
    settings: AppSettings,
    campaign_id: int,
    queries: list[str] | None = None,
    max_results_per_query: int = 10,
    auto_queue_outreach: bool = True,
    discovery_mode: str = "both",
    include_facebook: bool = True,
    include_fb_groups: bool = True,
    include_alibaba: bool = True,
    enrich_contacts: bool = True,
) -> DiscoveryJob:
    active_queries = [q.strip() for q in (queries or DEFAULT_DISCOVERY_QUERIES) if q.strip()]
    base_provider = settings.search_provider if (settings.search_api_key and settings.search_provider in ("serper", "tavily")) else "duckduckgo"
    mode = discovery_mode if discovery_mode in ("both", "maps", "web", "priority_only") else "both"
    provider_label = base_provider
    if base_provider == "serper":
        tags = []
        if include_facebook or include_fb_groups:
            tags.append("fb")
        if include_alibaba:
            tags.append("alibaba")
        if mode != "priority_only":
            tags.append(mode)
        provider_label = "serper_" + ("+".join(tags) if tags else mode)

    job = DiscoveryJob(
        campaign_id=campaign_id,
        provider=provider_label,
        queries_json=json.dumps(active_queries, ensure_ascii=False),
        status="running",
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    errors: list[str] = []
    seen_domains: set[str] = set()
    seen_names: set[str] = set()
    seen_special_urls: set[str] = set()
    candidates: list[dict[str, Any]] = []

    # Load existing domains & company names in campaign to avoid duplicates
    existing_res = await db.execute(
        select(Forwarder.domain, Forwarder.company_name, Forwarder.website_url).where(
            Forwarder.campaign_id == campaign_id
        )
    )
    for dom, cname, wurl in existing_res.all():
        if dom and dom.lower() not in ("facebook.com", "alibaba.com"):
            seen_domains.add(dom.lower())
        if cname:
            seen_names.add(cname.strip().lower())
        if wurl and any(h in wurl.lower() for h in ("facebook.com", "alibaba.com")):
            seen_special_urls.add(wurl.split("?")[0].rstrip("/").lower())

    JUNK_ARTICLE_PATTERNS = (
        "top 10 ", "top 5 ", "best forwarders", "2026 guide", "2025 guide", "complete guide",
        "ultimate guide", "how to ship from china", "shipping rates: china to philippines",
        "shipping from china to philippines (", "cost, time &", "everything you need to know",
    )

    def _is_junk_article(title_low: str, url_low: str) -> bool:
        if any(p in title_low for p in JUNK_ARTICLE_PATTERNS):
            return True
        if any(seg in url_low for seg in ("/blog/", "/guide/", "/guides/", "/news/", "/article/", "wikipedia.org", "reddit.com", "quora.com")):
            return True
        return False

    def _add_candidate(hit: dict[str, Any], allow_fb: bool = False, allow_alibaba: bool = False) -> None:
        url = hit.get("url")
        dom = extract_root_domain(url) if url else None
        title = (hit.get("title") or "").strip()
        norm_name = title.lower()
        url_low = (url or "").lower()

        if dom and (dom == "facebook.com" or dom.endswith(".facebook.com")):
            if not allow_fb:
                return
            clean_url = (url or "").split("?")[0].rstrip("/").lower()
            if not clean_url or clean_url in seen_special_urls:
                return
            seen_special_urls.add(clean_url)
            candidates.append({**hit, "domain": "facebook.com", "skip_crawl": True})
            return

        if _is_junk_article(norm_name, url_low):
            return

        if dom and (dom == "alibaba.com" or dom.endswith(".alibaba.com")):
            if not allow_alibaba:
                return
            clean_url = (url or "").split("?")[0].rstrip("/").lower()
            if not clean_url or clean_url in seen_special_urls:
                return
            seen_special_urls.add(clean_url)
            candidates.append({**hit, "domain": "alibaba.com", "skip_crawl": True})
            return

        if dom:
            if dom in EXCLUDED_DOMAINS or any(dom.endswith("." + bad) for bad in EXCLUDED_DOMAINS):
                return
            if dom in seen_domains:
                return
            seen_domains.add(dom)
            if norm_name:
                seen_names.add(norm_name)
            candidates.append({**hit, "domain": dom, "skip_crawl": False})
        else:
            if not norm_name or norm_name in seen_names:
                return
            seen_names.add(norm_name)
            candidates.append({**hit, "domain": None, "skip_crawl": True})

    for q in active_queries:
        # 1. Priority: Public Facebook Pages & Groups via Serper (zero FB login)
        if base_provider == "serper" and include_facebook:
            try:
                fb_q = f"site:facebook.com {q}" if "site:facebook.com" not in q.lower() else q
                fb_hits = await _search_serper(settings.search_api_key, fb_q, min(max_results_per_query, 10))
                for fh in fb_hits:
                    fh["source"] = "serper_facebook"
                    _add_candidate(fh, allow_fb=True)
            except Exception as exc:
                errors.append(f"FB Pages '{q}' error: {exc}")

        if base_provider == "serper" and include_fb_groups:
            try:
                fbg_q = f"site:facebook.com/groups {q}"
                fbg_hits = await _search_serper(settings.search_api_key, fbg_q, min(max_results_per_query, 10))
                for fh in fbg_hits:
                    fh["source"] = "serper_fb_group"
                    _add_candidate(fh, allow_fb=True)
            except Exception as exc:
                errors.append(f"FB Groups '{q}' error: {exc}")

        # 2. Priority: Alibaba Forwarders via Serper site:alibaba.com (zero CAPTCHA)
        if base_provider == "serper" and include_alibaba:
            try:
                ali_q = f"site:alibaba.com {q}"
                ali_hits = await _search_serper(settings.search_api_key, ali_q, min(max_results_per_query, 10))
                for ah in ali_hits:
                    ah["source"] = "serper_alibaba"
                    _add_candidate(ah, allow_alibaba=True)
            except Exception as exc:
                errors.append(f"Alibaba '{q}' error: {exc}")

        # 3. Optional Google Maps / Places via Serper
        if base_provider == "serper" and mode in ("both", "maps"):
            try:
                places = await _search_serper_places(settings.search_api_key, q, max_results_per_query)
                for p in places:
                    _add_candidate(p, allow_fb=False)
            except Exception as exc:
                errors.append(f"Maps query '{q}' error: {exc}")

        # 4. Optional Web Search (Serper / Tavily / DuckDuckGo)
        if mode in ("both", "web") or base_provider != "serper":
            try:
                if base_provider == "serper":
                    hits = await _search_serper(settings.search_api_key, q, max_results_per_query)
                elif base_provider == "tavily":
                    hits = await _search_tavily(settings.search_api_key, q, max_results_per_query)
                else:
                    hits = await asyncio.to_thread(_sync_ddg_search, q, max_results_per_query)
                for hit in hits:
                    _add_candidate(hit, allow_fb=include_facebook, allow_alibaba=include_alibaba)
            except Exception as exc:
                errors.append(f"Web query '{q}' error: {exc}")

    # Crawl & enrich candidates with bounded concurrency
    sem = asyncio.Semaphore(10)
    enrich_budget = {"left": 15}  # cap secondary enrichment Serper calls per job

    async def _crawl_one(cand: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        if not cand.get("url") or cand.get("skip_crawl"):
            snip = _extract_snippet_contacts(cand.get("snippet") or "")
            if (
                enrich_contacts
                and base_provider == "serper"
                and not snip["emails"]
                and not snip["whatsapp"]
                and enrich_budget["left"] > 0
                and cand.get("title")
            ):
                enrich_budget["left"] -= 1
                async with sem:
                    enr = await _enrich_company_contacts_serper(
                        settings.search_api_key,
                        cand["title"].split("|")[0].split("-")[0].strip(),
                    )
                    snip["emails"] = _clean_emails(snip["emails"] + enr["emails"])
                    snip["whatsapp"] = snip["whatsapp"] or enr["whatsapp"]
                    snip["phones"] = list(dict.fromkeys(snip["phones"] + enr["phones"]))[:5]
            return cand, {
                "title": cand.get("title") or "",
                "emails": snip["emails"],
                "whatsapp": snip["whatsapp"],
                "wechat": None,
                "telegram": None,
                "phones": snip["phones"],
            }
        async with sem:
            info = await crawl_website_contacts(cand["url"])
            snip = _extract_snippet_contacts(cand.get("snippet") or "")
            info["emails"] = _clean_emails(list(info.get("emails") or []) + snip["emails"])
            info["whatsapp"] = info.get("whatsapp") or snip["whatsapp"]
            info["phones"] = list(dict.fromkeys(list(info.get("phones") or []) + snip["phones"]))[:5]
            return cand, info

    crawl_cap = min(len(candidates), 100)
    crawled = await asyncio.gather(*(_crawl_one(c) for c in candidates[:crawl_cap]), return_exceptions=True)

    leads_created = 0
    emails_found = 0
    for item in crawled:
        if isinstance(item, Exception):
            errors.append(str(item))
            continue
        cand, info = item
        emails = info.get("emails") or []
        primary_email = emails[0] if emails else None
        secondary = emails[1:5] if len(emails) > 1 else []

        phones = list(info.get("phones") or [])
        if cand.get("phone") and cand["phone"] not in phones:
            phones.insert(0, cand["phone"])

        whatsapp = info.get("whatsapp") or (phones[0] if phones else None)
        raw_title = cand.get("title") or info.get("title") or cand.get("domain") or "Unknown Forwarder"
        company_name = raw_title.split("|")[0].split(" - Facebook")[0].split(" - Alibaba")[0].strip()[:200]
        if not company_name:
            company_name = cand.get("domain") or "Unknown Forwarder"

        # Junk blog/guide article filter: skip SEO articles & generic guides unless they have verified direct contact
        low_title = company_name.lower()
        junk_markers = (
            "top 10", "top 5", "best forwarders", "2025 guide", "2026 guide", "complete guide",
            "how to ship", "cost, time", "shipping rates:", "reddit", "quora", "wikipedia",
        )
        if any(jm in low_title for jm in junk_markers) and not primary_email and not whatsapp:
            continue

        if primary_email:
            emails_found += 1
            initial_state = ForwarderState.OUTREACH_QUEUED if auto_queue_outreach else ForwarderState.CONTACT_EXTRACTED
        elif whatsapp or info.get("wechat") or info.get("telegram") or phones or cand.get("domain") in ("facebook.com", "alibaba.com"):
            initial_state = ForwarderState.ASSISTED_READY
        else:
            initial_state = ForwarderState.DISCOVERED

        fwd = Forwarder(
            campaign_id=campaign_id,
            company_name=company_name,
            website_url=cand.get("url"),
            domain=cand.get("domain"),
            source=cand.get("source") or base_provider,
            primary_email=primary_email,
            secondary_emails_json=json.dumps(secondary),
            whatsapp_number=whatsapp,
            viber_number=info.get("viber"),
            wechat_id=info.get("wechat"),
            telegram_handle=info.get("telegram"),
            phone_numbers_json=json.dumps(phones[:5]),
            google_rating=cand.get("rating"),
            google_reviews_count=cand.get("reviews"),
            maps_address=cand.get("address"),
            state=initial_state,
        )
        db.add(fwd)
        await db.flush()
        await get_or_create_quote(db, fwd)
        leads_created += 1

    job.leads_found = leads_created
    job.emails_found = emails_found
    job.status = "completed" if (leads_created > 0 or not errors) else "failed"
    job.error_log = "\n".join(errors) if errors else None
    job.completed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(job)
    return job


async def import_forwarders_from_file(
    db: AsyncSession,
    campaign_id: int,
    filename: str,
    content: bytes,
    auto_queue_outreach: bool = True,
) -> dict[str, int]:
    rows: list[dict[str, str]] = []
    if filename.lower().endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if all_rows:
            headers = [str(h or "").strip().lower() for h in all_rows[0]]
            for r in all_rows[1:]:
                row_dict = {headers[i]: str(r[i] or "").strip() for i in range(min(len(headers), len(r)))}
                rows.append(row_dict)
    else:
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in r.items()})

    imported = 0
    skipped = 0
    for r in rows:
        name = r.get("company_name") or r.get("company") or r.get("name") or ""
        email_addr = r.get("primary_email") or r.get("email") or ""
        website = r.get("website_url") or r.get("website") or r.get("url") or ""
        whatsapp = r.get("whatsapp_number") or r.get("whatsapp") or ""
        wechat = r.get("wechat_id") or r.get("wechat") or ""
        telegram = r.get("telegram_handle") or r.get("telegram") or ""
        notes = r.get("notes") or ""

        if not name and not email_addr and not website:
            skipped += 1
            continue
        if not name:
            name = extract_root_domain(website) or email_addr.split("@")[-1]

        domain = extract_root_domain(website)
        if email_addr:
            dup = await db.execute(
                select(Forwarder).where(
                    Forwarder.campaign_id == campaign_id,
                    Forwarder.primary_email.ilike(email_addr),
                )
            )
            if dup.scalar_one_or_none():
                skipped += 1
                continue

        if email_addr:
            state = ForwarderState.OUTREACH_QUEUED if auto_queue_outreach else ForwarderState.CONTACT_EXTRACTED
        elif whatsapp or wechat or telegram:
            state = ForwarderState.ASSISTED_READY
        else:
            state = ForwarderState.DISCOVERED

        fwd = Forwarder(
            campaign_id=campaign_id,
            company_name=name[:250],
            website_url=website or None,
            domain=domain,
            source="csv",
            primary_email=email_addr or None,
            whatsapp_number=whatsapp or None,
            wechat_id=wechat or None,
            telegram_handle=telegram or None,
            notes=notes or None,
            state=state,
        )
        db.add(fwd)
        await db.flush()
        await get_or_create_quote(db, fwd)
        imported += 1

    await db.commit()
    return {"imported": imported, "skipped": skipped}
