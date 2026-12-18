"""
Deep Facebook Contact Extractor (WhatsApp, Viber, Phone/Mobile +63/+86, WeChat, Email).
Zero LLM tokens, pure deterministic Python + Playwright DOM/link extraction.
- Extracts from Page Intro/Bio, Recent Posts, href CTA links (wa.me, api.whatsapp.com, viber://, tel:),
  AND automatically checks the public 'About -> Contact and Basic Info' tab when WhatsApp/Viber isn't
  visible on the main Page view.
- Never attempts to bypass Private / Friends-Only personal profile walls.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
WECHAT_RE = re.compile(r"(?:wechat|we\s*chat|wx|vx|微信)[:：\s\-]*([A-Za-z0-9_\-+]{4,32})", re.IGNORECASE)

# PH mobiles (+63 9xx..., 09xx...), China mobiles (+86 1xx...), PH landlines (+63 2..., (02)...)
_PHONE_TOKEN_PAT = (
    r"(?:"
    r"\+?63[\s\-().]*9\d{2}[\s\-().]*\d{3}[\s\-().]*\d{4}"
    r"|(?<!\d)09\d{2}[\s\-]*\d{3}[\s\-]*\d{4}(?!\d)"
    r"|\+?86[\s\-().]*1[3-9]\d[\s\-().]*\d{4}[\s\-().]*\d{4}"
    r"|(?<!\d)1[3-9]\d[\s\-]*\d{4}[\s\-]*\d{4}(?!\d)"
    r"|\+?63[\s\-().]*2[\s\-().]*\d{4}[\s\-().]*\d{4}"
    r"|\(02\)[\s\-]*\d{4}[\s\-]*\d{4}"
    r")"
)
ANY_PHONE_RE = re.compile(_PHONE_TOKEN_PAT)

_BOTH_WA_VIBER_RE = re.compile(
    r"(?:(?:whats\s*app|wa)\s*[/&+,]\s*viber|viber\s*[/&+,]\s*(?:whats\s*app|wa))"
    r"[^\n]{0,28}?(" + _PHONE_TOKEN_PAT + r")",
    re.IGNORECASE,
)
_WA_LABELED_RE = re.compile(
    r"(?:whats\s*app|\bwa\b)[^\n]{0,28}?(" + _PHONE_TOKEN_PAT + r")",
    re.IGNORECASE,
)
_VIBER_LABELED_RE = re.compile(
    r"viber[^\n]{0,28}?(" + _PHONE_TOKEN_PAT + r")",
    re.IGNORECASE,
)
_WA_LINK_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?[^\"'\s]*phone=)(\+?\d{9,15})", re.IGNORECASE)
_VIBER_LINK_RE = re.compile(r"viber://(?:chat|add)\?[^\"'\s]*number=([+%A-Fa-f\d]{9,24})", re.IGNORECASE)
_TEL_LINK_RE = re.compile(r"^tel:([+\d\s\-().]{8,22})", re.IGNORECASE)

_BAD_EMAIL_DOMAINS = ("facebook.com", "fb.com", "example.com", "sentry.io", "instagram.com", "messenger.com")
_BAD_WECHAT_WORDS = {"wechat", "chat", "available", "yes", "number", "contact", "please", "here", "viber", "whatsapp"}


def normalize_phone(raw: str | None) -> str:
    """Normalizes PH (+639...) and China (+861...) numbers cleanly; returns empty string if invalid."""
    if not raw:
        return ""
    s = unquote(str(raw)).strip()
    digits = re.sub(r"\D", "", s)
    if len(digits) < 9 or len(digits) > 15:
        return ""
    # Reject obvious placeholder / repeating digit strings (e.g. 1111111111, 1234567890)
    if len(set(digits[-9:])) <= 2 or digits[-10:] in ("1234567890", "0123456789", "0912345678"):
        return ""
    if digits.startswith("09") and len(digits) == 11:
        return "+63" + digits[1:]
    if digits.startswith("639") and len(digits) == 12:
        return "+" + digits
    if digits.startswith("632") and len(digits) in (10, 11):
        return "+" + digits
    if digits.startswith("02") and len(digits) == 10:
        return "+63" + digits[1:]
    if digits.startswith("861") and len(digits) == 13:
        return "+" + digits
    if len(digits) == 11 and digits[0] == "1" and digits[1] in "3456789":
        return "+86" + digits
    if s.startswith("+"):
        return "+" + digits
    return digits


def _extract_link_contacts(links: list[str]) -> tuple[str | None, str | None, list[str]]:
    wa: str | None = None
    viber: str | None = None
    tels: list[str] = []
    for raw_href in links or []:
        href = unquote(str(raw_href or "")).strip()
        if not href:
            continue
        # Handle Facebook external redirect wrapper l.facebook.com/l.php?u=...
        if "l.facebook.com/l.php" in href.lower():
            try:
                qs = parse_qs(urlparse(href).query)
                if qs.get("u"):
                    href = unquote(qs["u"][0])
            except Exception:
                pass
        wm = _WA_LINK_RE.search(href)
        if wm and not wa:
            norm = normalize_phone(wm.group(1))
            if norm:
                wa = norm
        vm = _VIBER_LINK_RE.search(href)
        if vm and not viber:
            norm = normalize_phone(vm.group(1))
            if norm:
                viber = norm
        tm = _TEL_LINK_RE.match(href)
        if tm:
            norm = normalize_phone(tm.group(1))
            if norm and norm not in tels:
                tels.append(norm)
    return wa, viber, tels


def parse_contacts_from_text_and_links(
    text: str,
    links: list[str] | None = None,
) -> dict[str, Any]:
    """
    Pure contact extractor (0 tokens, unit-tested).
    Returns dict with optional keys:
      - primary_email: str
      - whatsapp_number: str
      - viber_number: str
      - wechat_id: str
      - phone_numbers: list[str]
    Rules:
      - 'WhatsApp/Viber: 09xx...' populates BOTH whatsapp_number AND viber_number.
      - Explicit 'WhatsApp:' or wa.me/ populates whatsapp_number.
      - Explicit 'Viber:' or viber:// populates viber_number.
      - All detected valid phones (including unlabeled ones) go into deduplicated phone_numbers.
    """
    out: dict[str, Any] = {}
    body = text or ""

    emails = [
        e.strip().lower()
        for e in EMAIL_RE.findall(body)
        if not any(e.lower().endswith(bad) for bad in _BAD_EMAIL_DOMAINS)
    ]
    if emails:
        out["primary_email"] = emails[0]

    wa_link, viber_link, tel_links = _extract_link_contacts(links or [])
    wa_num = wa_link
    viber_num = viber_link

    # 1. Combined WhatsApp/Viber label populates BOTH!
    for m in _BOTH_WA_VIBER_RE.finditer(body):
        norm = normalize_phone(m.group(1))
        if norm:
            if not wa_num:
                wa_num = norm
            if not viber_num:
                viber_num = norm
            break

    # 2. Separate WhatsApp label
    if not wa_num:
        for m in _WA_LABELED_RE.finditer(body):
            norm = normalize_phone(m.group(1))
            if norm:
                wa_num = norm
                break

    # 3. Separate Viber label
    if not viber_num:
        for m in _VIBER_LABELED_RE.finditer(body):
            norm = normalize_phone(m.group(1))
            if norm:
                viber_num = norm
                break

    # 4. Collect all deduplicated phone numbers (labeled + unlabeled + tel:)
    all_phones: list[str] = []
    for p in ([wa_num, viber_num] + tel_links + [normalize_phone(m.group(0)) for m in ANY_PHONE_RE.finditer(body)]):
        if p and p not in all_phones:
            all_phones.append(p)

    # 5. WeChat ID
    for wm in WECHAT_RE.finditer(body):
        wid = wm.group(1).strip().rstrip(".,;:")
        if wid and wid.lower() not in _BAD_WECHAT_WORDS:
            out["wechat_id"] = wid
            break

    if wa_num:
        out["whatsapp_number"] = wa_num
    if viber_num:
        out["viber_number"] = viber_num
    if all_phones:
        out["phone_numbers"] = all_phones[:6]
    return out


_POSTED_RATE_RE = re.compile(
    r"(?:(?:php|₱|usd|\$|rmb|¥)\s*\d[\d,]*(?:\.\d+)?\s*(?:/|\s*per\s*)(?:kg|cbm|kilo)|"
    r"\d[\d,]*(?:\.\d+)?\s*(?:php|₱|usd|\$|rmb|¥)?\s*(?:/kg|per\s*kg|/cbm|per\s*cbm))",
    re.IGNORECASE,
)


def extract_posted_rate_snippet(text: str) -> str | None:
    """Extracts a clean posted Air/kg or LCL/CBM rate snippet from FB Page intro or pinned/recent posts."""
    raw = (text or "").strip()
    if not raw or not _POSTED_RATE_RE.search(raw):
        return None
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    matched: list[str] = []
    for idx, ln in enumerate(lines):
        if _POSTED_RATE_RE.search(ln) or any(
            k in ln.lower() for k in ("air cargo", "air freight", "airfreight", "sea cargo", "sea freight", "lcl", "ddp", "cbm", "transit")
        ):
            if ln not in matched:
                matched.append(ln)
            if idx + 1 < len(lines) and len(matched) < 12:
                nxt = lines[idx + 1]
                if nxt not in matched and len(nxt) <= 180:
                    matched.append(nxt)
        if len(matched) >= 12:
            break
    snippet = "\n".join(matched).strip()
    return snippet[:1400] if (snippet and _POSTED_RATE_RE.search(snippet)) else None


def _read_page_text_and_links(page) -> tuple[str, list[str]]:
    try:
        data = page.evaluate(
            """() => {
              const main = document.querySelector('div[role="main"]') || document.body;
              const introText = (main ? main.innerText : '').slice(0, 9000);
              const postSnips = [];
              if (main) {
                for (const art of Array.from(main.querySelectorAll('div[role="article"]')).slice(0, 3)) {
                  const pt = (art.innerText || '').trim();
                  if (pt.length >= 25) postSnips.push(pt.slice(0, 1500));
                }
              }
              const text = (introText + '\\n' + postSnips.join('\\n---\\n')).slice(0, 14000);
              const links = [];
              const seen = new Set();
              const scope = main || document;
              for (const el of scope.querySelectorAll('a[href], div[role="button"][aria-label], a[aria-label]')) {
                const h = (el.href || el.getAttribute('data-lynx-uri') || '').trim();
                const lbl = (el.getAttribute('aria-label') || el.innerText || '').trim();
                if (h && !seen.has(h)) {
                  const low = h.toLowerCase();
                  if (low.includes('wa.me') || low.includes('whatsapp') || low.includes('viber') || low.startsWith('tel:') || low.includes('l.facebook.com')) {
                    seen.add(h);
                    links.push(h);
                  }
                }
                if (lbl && lbl.toLowerCase().includes('whatsapp')) {
                  const digits = lbl.replace(/[^\\d+]/g, '');
                  if (digits.length >= 9) {
                    const syn = 'https://wa.me/' + digits.replace(/^\\+/, '');
                    if (!seen.has(syn)) { seen.add(syn); links.push(syn); }
                  }
                }
              }
              return { text, links: links.slice(0, 50) };
            }"""
        ) or {}
        return str(data.get("text") or ""), list(data.get("links") or [])
    except Exception:
        return "", []


def build_fb_about_contact_url(page_url: str) -> str | None:
    """Builds the public Facebook 'About -> Contact and Basic Info' URL for a Page (never for groups/posts)."""
    raw = (page_url or "").strip()
    low = raw.lower()
    if not raw or "facebook.com/" not in low:
        return None
    if any(bad in low for bad in ("/groups/", "/posts/", "/permalink/", "/messages/", "/search/")):
        return None
    if "profile.php?id=" in low:
        base = raw.split("&")[0]
        return f"{base}&sk=about_contact_and_basic_info"
    clean = raw.split("?")[0].rstrip("/")
    if clean in ("https://www.facebook.com", "http://www.facebook.com", "https://facebook.com"):
        return None
    return f"{clean}/about_contact_and_basic_info"


def merge_contact_dicts(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    merged = dict(primary)
    for k in ("primary_email", "whatsapp_number", "viber_number", "wechat_id"):
        if not merged.get(k) and secondary.get(k):
            merged[k] = secondary[k]
    phones = list(dict.fromkeys(list(primary.get("phone_numbers") or []) + list(secondary.get("phone_numbers") or [])))
    if phones:
        merged["phone_numbers"] = phones[:6]
    return merged


def scrape_fb_page_contacts_deep(page, page_url: str, check_about_tab: bool = True) -> dict[str, Any]:
    """
    Extracts WhatsApp, Viber, Phone/Mobile (+63/+86), WeChat, and Email from an open Facebook Page.
    If neither WhatsApp nor Viber is visible on the landing view and `check_about_tab=True`,
    gently checks the public 'About -> Contact Info' tab and navigates back cleanly.
    """
    text1, links1 = _read_page_text_and_links(page)
    found = parse_contacts_from_text_and_links(text1, links1)
    posted_rates = extract_posted_rate_snippet(text1)
    if posted_rates:
        found["posted_rate_snippet"] = posted_rates

    if check_about_tab and not found.get("whatsapp_number") and not found.get("viber_number"):
        about_url = build_fb_about_contact_url(page_url)
        if about_url:
            orig_url = page.url or page_url
            try:
                page.goto(about_url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2200)
                text2, links2 = _read_page_text_and_links(page)
                about_found = parse_contacts_from_text_and_links(text2, links2)
                found = merge_contact_dicts(found, about_found)
            except Exception:
                pass
            finally:
                try:
                    page.goto(orig_url, wait_until="domcontentloaded", timeout=35000)
                    page.wait_for_timeout(1800)
                except Exception:
                    pass
    # Additive photo candidates for rate-card scanning (Phase 3); never touches Messenger dock.
    try:
        from fb_media import collect_photo_candidates

        found["photo_candidates"] = collect_photo_candidates(page, scope="page", max_candidates=6)
    except Exception:
        found["photo_candidates"] = []
    return found


def format_contact_summary(contacts: dict[str, Any]) -> str:
    """Formats a compact WA/Viber/Tel string for logs and Telegram handoff alerts."""
    parts: list[str] = []
    if contacts.get("whatsapp_number"):
        parts.append(f"WA: {contacts['whatsapp_number']}")
    if contacts.get("viber_number"):
        parts.append(f"Viber: {contacts['viber_number']}")
    phones = contacts.get("phone_numbers") or []
    if phones and not parts:
        parts.append(f"Tel: {phones[0]}")
    if contacts.get("wechat_id"):
        parts.append(f"WeChat: {contacts['wechat_id']}")
    return " | ".join(parts)
