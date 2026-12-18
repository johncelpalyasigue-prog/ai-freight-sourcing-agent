"""
Shared Facebook photo / rate-card media helper.

Collects high-resolution public Page/post/group photo candidates inside `div[role="main"]`,
opens the FB photo viewer with trusted human clicks (Bézier mouse move + real CDP press),
downloads via the logged-in browser context, validates JPEG/PNG/WEBP magic bytes and size,
dedupes by URL + SHA-256, and submits the image to the quote-only backend scan endpoint.

Never opens Messenger / inbox / threads, never uses JS `.click()`, never posts or reacts.
Selectors for the FB photo viewer/carousel are marked `FILL: verify live` until probed.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from runtime_paths import DATA_DIR
from fb_human import (
    human_click_locator,
    human_dwell,
    human_escape,
    human_idle,
    human_move_to,
    human_scroll,
    human_wheel_scroll,
)

RATE_CARD_STATE_FILE = DATA_DIR / "fb_rate_card_state.json"

MIN_IMAGE_BYTES = 8 * 1024
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_SEEN_HASHES = 500
MAX_SEEN_URLS = 500

MAX_DOWNLOADS_PER_RUN = 12
MAX_OCR_PER_RUN = 6
MAX_PHOTO_OPENS_PER_RUN = 10
MAX_OCR_ERRORS_PER_RUN = 3

_PHOTO_SCOPE_CAPS = {"page": 6, "posts": 2, "post": 2, "group": 4}

_ALLOWED_MIME = ("image/jpeg", "image/jpg", "image/png", "image/webp")


def rate_card_scan_enabled() -> bool:
    return os.environ.get("FREIGHT_FB_RATE_CARD_SCAN", "0").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _log(log_fn: Callable[[str], None] | None, msg: str) -> None:
    if log_fn is not None:
        try:
            log_fn(msg)
            return
        except Exception:
            pass
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# Dedupe state
# ---------------------------------------------------------------------------

def load_rate_card_state() -> dict[str, Any]:
    try:
        if RATE_CARD_STATE_FILE.exists():
            data = json.loads(RATE_CARD_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data["seen_hashes"] = [str(h) for h in (data.get("seen_hashes") or [])]
                data["seen_urls"] = [str(u) for u in (data.get("seen_urls") or [])]
                return data
    except Exception:
        pass
    return {"seen_hashes": [], "seen_urls": []}


def save_rate_card_state(state: dict[str, Any]) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        state["seen_hashes"] = list(dict.fromkeys(state.get("seen_hashes") or []))[-MAX_SEEN_HASHES:]
        state["seen_urls"] = list(dict.fromkeys(state.get("seen_urls") or []))[-MAX_SEEN_URLS:]
        tmp = RATE_CARD_STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(RATE_CARD_STATE_FILE)
    except Exception:
        pass


def _mark_seen(hash_hex: str | None, url: str | None) -> None:
    state = load_rate_card_state()
    if hash_hex:
        state["seen_hashes"].append(hash_hex)
    if url:
        state["seen_urls"].append(url)
    save_rate_card_state(state)


# ---------------------------------------------------------------------------
# Candidate collection
# ---------------------------------------------------------------------------

_COLLECT_JS = r"""([scope, maxCandidates, token, excludeUrls]) => {
  const main = document.querySelector('div[role="main"]') || document.body;
  if (!main) return [];
  const excluded = new Set(excludeUrls || []);
  const isMessengerContext = (el) => {
    if (!el) return false;
    if (el.closest('div[role="navigation"], div[aria-label="Messenger"], div[aria-label="Chats"], div[role="banner"]')) return true;
    const a = el.closest('a[href]');
    const h = (a && a.href ? a.href : '').toLowerCase();
    return h.indexOf('/messages/') !== -1 || h.indexOf('/messenger') !== -1 || h.indexOf('/notifications') !== -1;
  };

  const pickFromSrcset = (srcset) => {
    if (!srcset) return '';
    let best = '';
    let bestScore = -1;
    for (const part of srcset.split(',')) {
      const bits = part.trim().split(/\s+/);
      if (!bits[0]) continue;
      const desc = (bits[1] || '1x').toLowerCase();
      let score = 1;
      if (desc.endsWith('w')) score = parseFloat(desc) || 1;
      else if (desc.endsWith('x')) score = (parseFloat(desc) || 1) * 1000;
      if (score > bestScore) { bestScore = score; best = bits[0]; }
    }
    return best;
  };
  const bestUrl = (el) => {
    if (el.tagName === 'IMG') {
      const ss = pickFromSrcset(el.getAttribute('srcset') || el.getAttribute('data-srcset') || '');
      if (ss) return ss;
      const ds = el.getAttribute('data-src') || '';
      if (ds) return ds;
      return el.currentSrc || el.src || '';
    }
    const bg = (window.getComputedStyle(el).backgroundImage || '');
    const m = bg.match(/url\(["']?([^"')]+)["']?\)/i);
    return m ? m[1] : '';
  };
  const cleanUrl = (u) => {
    if (!u) return '';
    let out = String(u).trim();
    if (out.indexOf('data:') === 0 || out.indexOf('blob:') === 0) return '';
    if (out.startsWith('//')) out = 'https:' + out;
    return out;
  };

  let root = main;
  if (scope === 'posts') {
    root = main;
  }
  const nodes = new Set();
  const imgSelector = 'img';
  for (const img of main.querySelectorAll(imgSelector)) nodes.add(img);
  for (const el of main.querySelectorAll('a[href*="/photo"] img, a[href*="/photos/"] img, div[data-ad-preview="message"] img, div[role="article"] img')) {
    nodes.add(el);
  }
  // Promo rate-card banners sometimes use background-image on large divs.
  for (const el of main.querySelectorAll('div[role="article"] div[style*="background-image"], div[role="article"] a[href*="/photo"] div[style*="background-image"], a[href*="/photos/"] div[style*="background-image"]')) {
    nodes.add(el);
  }

  const candidates = [];
  const seen = new Set();
  for (const el of nodes) {
    if (candidates.length >= maxCandidates) break;
    if (isMessengerContext(el)) continue;
    const inArticle = !!el.closest('div[role="article"], div[data-ad-preview="message"]');
    if (scope === 'groups' || scope === 'group') {
      // Prefer article-contained images when scanning feeds, falling back to large grid images.
    }
    const rect = el.getBoundingClientRect();
    if (!rect || rect.width < 180 || rect.height < 180) continue;
    if (el.tagName === 'IMG') {
      const nw = el.naturalWidth || 0;
      if (nw > 0 && nw < 300) continue;
    }
    const url = cleanUrl(bestUrl(el));
    if (!url || url.indexOf('http') !== 0) continue;
    if (excluded.has(url) || seen.has(url)) continue;
    // Reject obvious avatar/logo containers and tiny profile links.
    const anchor = el.closest('a[href]');
    const href = anchor && anchor.href ? String(anchor.href).split('?')[0] : '';
    const lowHref = href.toLowerCase();
    if (lowHref.indexOf('/messages/') !== -1 || lowHref.indexOf('/messenger') !== -1) continue;
    const isProfileAvatar = lowHref && (lowHref.indexOf('/photo') !== -1 || lowHref.indexOf('/photos/') !== -1) && rect.width < 220 && rect.height < 220;
    if (isProfileAvatar) continue;
    seen.add(url);
    const idx = candidates.length;
    const marker = token + '-' + idx;
    try { el.setAttribute('data-fbcard-id', marker); } catch (e) {}
    candidates.push({
      marker: marker,
      url: url,
      alt: (el.getAttribute && el.getAttribute('aria-label')) ? el.getAttribute('aria-label') : (el.getAttribute && el.getAttribute('alt')) ? el.getAttribute('alt') : '',
      width: Math.round(rect.width),
      height: Math.round(rect.height),
      natural_width: el.tagName === 'IMG' ? (el.naturalWidth || 0) : 0,
      href: href,
      in_article: inArticle,
      source: el.tagName === 'IMG' ? 'img' : 'background',
    });
  }
  return candidates;
}"""


def collect_photo_candidates(
    page,
    scope: str = "page",
    max_candidates: int | None = None,
    exclude_urls: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Collects public rate-card photo candidates inside div[role=main], tags each with a marker."""
    cap = int(max_candidates or _PHOTO_SCOPE_CAPS.get(scope, 4))
    token = f"fbcard{random.randint(100000, 999999)}"
    try:
        raw = page.evaluate(
            _COLLECT_JS,
            [scope, cap, token, sorted(exclude_urls or [])[:200]],
        )
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    return [c for c in raw if isinstance(c, dict) and c.get("marker") and c.get("url")][:cap]


# ---------------------------------------------------------------------------
# Trusted photo viewer open / close
# ---------------------------------------------------------------------------

def _wait_for_viewer(page, start_url: str, timeout_ms: int = 3800) -> bool:
    deadline_steps = max(1, int(timeout_ms / 300))
    for _ in range(deadline_steps):
        try:
            dlg = page.locator('div[role="dialog"] img').first
            if dlg.count() > 0 and dlg.is_visible():
                return True
        except Exception:
            pass
        try:
            cur = (page.url or "").lower()
            if "/photo" in cur and cur != (start_url or "").lower():
                return True
        except Exception:
            pass
        page.wait_for_timeout(300)
    return False


def _largest_viewer_image(page) -> str | None:
    js = r"""() => {
      const dlg = document.querySelector('div[role="dialog"]');
      const imgs = dlg ? Array.from(dlg.querySelectorAll('img')) : Array.from(document.querySelectorAll('div[role="main"] img'));
      let best = null;
      let bestArea = 0;
      for (const img of imgs) {
        const r = img.getBoundingClientRect();
        if (!r || r.width < 160 || r.height < 160) continue;
        const url = img.currentSrc || img.src || '';
        if (!url || url.indexOf('data:') === 0 || url.indexOf('blob:') === 0) continue;
        const nw = img.naturalWidth || 0;
        if (nw > 0 && nw < 400) continue;
        const area = r.width * r.height;
        if (area > bestArea) { bestArea = area; best = { url: url, natural_width: nw, width: r.width, height: r.height }; }
      }
      return best;
    }"""
    try:
        data = page.evaluate(js)
    except Exception:
        return None
    if isinstance(data, dict) and data.get("url"):
        return str(data["url"])
    return None


def _scroll_candidate_into_view(page, locator) -> None:
    try:
        vh = page.viewport_size["height"] if page.viewport_size else 900
    except Exception:
        vh = 900
    for _ in range(7):
        try:
            box = locator.bounding_box(timeout=1500)
        except Exception:
            box = None
        if box and box["y"] >= 70 and (box["y"] + box["height"]) <= (vh - 40):
            break
        try:
            if box and box["y"] + box["height"] > vh - 40:
                human_wheel_scroll(page, clicks=3, direction=1)
            else:
                human_wheel_scroll(page, clicks=3, direction=-1)
        except Exception:
            break
        page.wait_for_timeout(random.randint(220, 480))


def open_photo_human(
    page,
    candidate: dict[str, Any],
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Opens a candidate photo via trusted human click, reads viewer image URL(s), closes via Escape."""
    marker = str(candidate.get("marker") or "").strip()
    if not marker:
        return {"ok": False, "reason": "candidate_missing", "urls": []}
    locator = page.locator(f'[data-fbcard-id="{marker}"]').first
    try:
        if locator.count() == 0:
            return {"ok": False, "reason": "candidate_missing", "urls": []}
    except Exception:
        return {"ok": False, "reason": "candidate_missing", "urls": []}

    _scroll_candidate_into_view(page, locator)
    try:
        box = locator.bounding_box(timeout=2000)
        if box:
            human_move_to(
                page,
                box["x"] + box["width"] * random.uniform(0.35, 0.65),
                box["y"] + box["height"] * random.uniform(0.35, 0.65),
                steps=random.randint(8, 16),
            )
    except Exception:
        pass
    human_wheel_scroll(page, clicks=1, direction=1)
    human_dwell(page, 0.8, 2.2)

    start_url = page.url or ""
    clicked = human_click_locator(page, locator, timeout_ms=4000)
    if not clicked:
        return {"ok": False, "reason": "photo_click_failed", "urls": []}

    if not _wait_for_viewer(page, start_url, timeout_ms=3800):
        _log(log_fn, "  [RATE CARD] photo_open_timeout — no photo viewer detected, skipping candidate.")
        # If click navigated somewhere unrelated, try one clean back to the original surface.
        try:
            if (page.url or "") != start_url:
                page.go_back(wait_until="domcontentloaded", timeout=12000)
                page.wait_for_timeout(600)
        except Exception:
            pass
        return {"ok": False, "reason": "photo_open_timeout", "urls": []}

    human_dwell(page, 1.5, 3.5)
    urls: list[str] = []
    first = _largest_viewer_image(page)
    if first:
        urls.append(first)
    elif candidate.get("url"):
        urls.append(str(candidate["url"]))

    # Optional carousel advance: at most 2 slides, only if a visible Next control exists.
    # FILL: verify live — FB photo viewer carousel/next aria labels vary by surface.
    try:
        next_selectors = (
            'div[role="dialog"] div[aria-label="Next" i]',
            'div[role="dialog"] div[aria-label*="Next photo" i]',
            'div[role="dialog"] [aria-label="Next"]',
        )
        if random.random() < 0.45:
            for _ in range(2):
                nxt = None
                for sel in next_selectors:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        nxt = loc
                        break
                if nxt is None:
                    break
                if not human_click_locator(page, nxt, timeout_ms=1800):
                    break
                page.wait_for_timeout(random.randint(1300, 2400))
                human_dwell(page, 1.1, 2.4)
                nxt_url = _largest_viewer_image(page)
                if nxt_url and nxt_url not in urls:
                    urls.append(nxt_url)
    except Exception:
        pass

    closed = close_photo_human(page, restore_url=start_url)
    if not closed:
        _log(log_fn, "  [RATE CARD] photo_close_unconfirmed — continuing after Escape.")
    try:
        human_idle(page, 0.5, 1.2)
        human_move_to(page, random.uniform(260, 920), random.uniform(180, 520), steps=6)
    except Exception:
        pass
    return {"ok": True, "reason": "ok", "urls": urls}


def close_photo_human(page, restore_url: str | None = None) -> bool:
    """Closes the FB photo viewer with trusted Escape, falling back to the Close control."""
    try:
        if page.locator('div[role="dialog"] img').first.count() > 0:
            human_escape(page)
            page.wait_for_timeout(random.randint(650, 1000))
    except Exception:
        pass

    def _dialog_open() -> bool:
        try:
            loc = page.locator('div[role="dialog"] img').first
            return loc.count() > 0 and loc.is_visible()
        except Exception:
            return False

    if _dialog_open():
        # FILL: verify live — close button label on photo theater dialog.
        for sel in (
            'div[role="dialog"] div[aria-label="Close"]',
            'div[role="dialog"] div[aria-label*="Close" i]',
            'div[role="dialog"] a[aria-label="Close"]',
        ):
            loc = page.locator(sel).first
            try:
                if loc.count() > 0 and human_click_locator(page, loc, timeout_ms=1800):
                    page.wait_for_timeout(random.randint(500, 850))
                    break
            except Exception:
                continue

    if not _dialog_open():
        return True
    try:
        cur = (page.url or "").lower()
        if restore_url and cur != restore_url.lower() and "/photo" in cur:
            page.go_back(wait_until="domcontentloaded", timeout=12000)
            page.wait_for_timeout(600)
    except Exception:
        pass
    return not _dialog_open()


# ---------------------------------------------------------------------------
# Download / validate / dedupe / submit
# ---------------------------------------------------------------------------

def detect_image_extension(raw: bytes) -> str | None:
    if not raw or len(raw) < 12:
        return None
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return None


def download_rate_card(
    page,
    candidate_or_url: str | dict[str, Any],
    forwarder_id: int,
    referer: str | None = None,
) -> dict[str, Any]:
    """Downloads via logged-in browser context, validates image, dedupes URL+SHA-256."""
    url = (
        str(candidate_or_url.get("url") or "")
        if isinstance(candidate_or_url, dict)
        else str(candidate_or_url or "")
    ).strip()
    if not url.startswith("http"):
        return {"ok": False, "reason": "bad_url"}

    state = load_rate_card_state()
    if url in set(state.get("seen_urls") or []):
        return {"ok": False, "reason": "duplicate_url", "url": url}

    headers = {"Referer": referer or (getattr(page, "url", "") or "https://www.facebook.com/")}
    try:
        resp = page.context.request.get(url, headers=headers, timeout=25000)
    except Exception:
        return {"ok": False, "reason": "download_error", "url": url}
    try:
        status = int(resp.status)
        if status != 200:
            return {"ok": False, "reason": f"http_{status}", "url": url}
        ctype = str((resp.headers or {}).get("content-type") or "").split(";")[0].strip().lower()
        if not ctype.startswith("image/") or ctype not in _ALLOWED_MIME:
            return {"ok": False, "reason": "not_image_content_type", "url": url, "content_type": ctype}
        try:
            clen = int((resp.headers or {}).get("content-length") or 0)
            if clen > MAX_IMAGE_BYTES:
                return {"ok": False, "reason": "too_large", "url": url}
        except Exception:
            pass
        raw = resp.body()
    except Exception:
        return {"ok": False, "reason": "download_body_error", "url": url}

    if len(raw) < MIN_IMAGE_BYTES:
        return {"ok": False, "reason": "too_small", "url": url}
    if len(raw) > MAX_IMAGE_BYTES:
        return {"ok": False, "reason": "too_large", "url": url}
    ext = detect_image_extension(raw)
    if not ext:
        return {"ok": False, "reason": "invalid_magic", "url": url}

    digest = hashlib.sha256(raw).hexdigest()
    state = load_rate_card_state()
    if digest in set(state.get("seen_hashes") or []):
        return {"ok": False, "reason": "duplicate_hash", "url": url, "sha256": digest}

    _mark_seen(digest, url)
    return {
        "ok": True,
        "reason": "ok",
        "url": url,
        "data": raw,
        "size_bytes": len(raw),
        "sha256": digest,
        "ext": ext,
        "content_type": ctype,
    }


def submit_rate_card_scan(
    client: httpx.Client,
    forwarder_id: int,
    filename: str,
    raw: bytes,
    source_kind: str,
    source_url: str | None,
    timeout: float = 50.0,
) -> dict[str, Any]:
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(Path(filename).suffix.lower(), "application/octet-stream")
    try:
        resp = client.post(
            f"/api/forwarders/{forwarder_id}/rate-card-scan",
            data={"source_kind": source_kind, "source_url": source_url or ""},
            files={"attachment": (filename, raw, mime)},
            timeout=timeout,
        )
    except Exception:
        return {"ok": False, "ocr_ok": False, "reason": "request_error", "parsed_fields": {}, "conflicts": []}
    if resp.status_code != 200:
        return {"ok": False, "ocr_ok": False, "reason": f"http_{resp.status_code}", "parsed_fields": {}, "conflicts": []}
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {"ok": False, "ocr_ok": False, "reason": "bad_json"}
    except Exception:
        return {"ok": False, "ocr_ok": False, "reason": "bad_json"}


# ---------------------------------------------------------------------------
# High-level scan flow
# ---------------------------------------------------------------------------

def new_scan_budget() -> dict[str, Any]:
    return {
        "downloads": 0,
        "ocr": 0,
        "photo_opens": 0,
        "ocr_errors": 0,
        "ocr_disabled": False,
        "urls": set(),
    }


def scan_rate_cards_on_page(
    page,
    client: httpx.Client,
    forwarder_id: int,
    company_name: str,
    *,
    scope: str = "page",
    max_photos: int = 4,
    stats: dict[str, int] | None = None,
    run_budget: dict[str, Any] | None = None,
    log_fn: Callable[[str], None] | None = None,
    source_kind: str = "fb_page_photo",
    source_url: str | None = None,
    time_budget_s: float | None = None,
    page_health: Callable[[Any], str | None] | None = None,
) -> dict[str, Any]:
    """Collect -> open photos human-style -> download -> submit quote-only scan, bounded per run."""
    stats = stats if stats is not None else {
        "rate_card_candidates": 0,
        "photos_opened": 0,
        "rate_cards_downloaded": 0,
        "rate_cards_ocr_ok": 0,
        "rates_parsed": 0,
        "skipped": 0,
    }
    budget = run_budget if run_budget is not None else new_scan_budget()
    budget.setdefault("urls", set())
    started = time.monotonic()

    def _remaining_time() -> float:
        if time_budget_s is None:
            return 1e9
        return time_budget_s - (time.monotonic() - started)

    if not rate_card_scan_enabled():
        return {"ok": False, "reason": "scan_disabled", "results": []}
    if budget.get("ocr_disabled"):
        return {"ok": False, "reason": "ocr_disabled", "results": []}
    if (
        int(budget.get("downloads") or 0) >= MAX_DOWNLOADS_PER_RUN
        or int(budget.get("ocr") or 0) >= MAX_OCR_PER_RUN
        or int(budget.get("photo_opens") or 0) >= MAX_PHOTO_OPENS_PER_RUN
    ):
        return {"ok": False, "reason": "run_budget_exhausted", "results": []}
    if page_health is not None:
        try:
            health_reason = page_health(page)
            if health_reason:
                return {"ok": False, "reason": f"stealth_guard:{health_reason}", "results": []}
        except Exception:
            pass

    exclude = set(load_rate_card_state().get("seen_urls") or [])
    exclude |= set(budget.get("urls") or set())
    candidates = collect_photo_candidates(page, scope=scope, max_candidates=max(max_photos + 2, 4), exclude_urls=exclude)
    stats["rate_card_candidates"] = int(stats.get("rate_card_candidates") or 0) + len(candidates)
    if not candidates:
        return {"ok": True, "reason": "no_candidates", "results": []}

    results: list[dict[str, Any]] = []
    aborted_reason: str | None = None

    for cand in candidates:
        if len(results) >= max_photos:
            break
        if int(budget.get("photo_opens") or 0) >= MAX_PHOTO_OPENS_PER_RUN:
            aborted_reason = "photo_open_budget"
            break
        if int(budget.get("downloads") or 0) >= MAX_DOWNLOADS_PER_RUN or int(budget.get("ocr") or 0) >= MAX_OCR_PER_RUN:
            aborted_reason = "download_or_ocr_budget"
            break
        if int(budget.get("ocr_errors") or 0) >= MAX_OCR_ERRORS_PER_RUN:
            aborted_reason = "ocr_error_limit"
            break
        if _remaining_time() <= 3.5:
            aborted_reason = "time_budget"
            break
        if page_health is not None:
            try:
                hr = page_health(page)
                if hr:
                    aborted_reason = f"stealth_guard:{hr}"
                    break
            except Exception:
                pass

        budget["photo_opens"] = int(budget.get("photo_opens") or 0) + 1
        opened = open_photo_human(page, cand, log_fn=log_fn)
        if page_health is not None:
            try:
                hr = page_health(page)
                if hr:
                    aborted_reason = f"stealth_guard:{hr}"
                    break
            except Exception:
                pass
        if not opened.get("ok"):
            stats["skipped"] = int(stats.get("skipped") or 0) + 1
            results.append({"ok": False, "reason": opened.get("reason") or "open_failed", "url": cand.get("url")})
            continue
        stats["photos_opened"] = int(stats.get("photos_opened") or 0) + 1
        urls = [u for u in (opened.get("urls") or []) if u]
        if not urls:
            stats["skipped"] = int(stats.get("skipped") or 0) + 1
            results.append({"ok": False, "reason": "no_viewer_url", "url": cand.get("url")})
            continue

        for photo_url in urls[:2]:
            if int(budget.get("downloads") or 0) >= MAX_DOWNLOADS_PER_RUN:
                aborted_reason = "download_budget"
                break
            if _remaining_time() <= 2.0:
                aborted_reason = "time_budget"
                break
            budget["urls"].add(photo_url)
            dl = download_rate_card(page, photo_url, forwarder_id, referer=source_url or page.url)
            if not dl.get("ok"):
                if str(dl.get("reason", "")).startswith("duplicate"):
                    stats["skipped"] = int(stats.get("skipped") or 0) + 1
                else:
                    stats["skipped"] = int(stats.get("skipped") or 0) + 1
                    _log(log_fn, f"  [RATE CARD] {company_name} photo=skip reason={dl.get('reason')}")
                results.append({"ok": False, "reason": dl.get("reason"), "url": photo_url})
                continue
            budget["downloads"] = int(budget.get("downloads") or 0) + 1
            stats["rate_cards_downloaded"] = int(stats.get("rate_cards_downloaded") or 0) + 1
            digest = str(dl.get("sha256") or "")
            filename = f"fbrate_{forwarder_id}_{digest[:12]}{dl.get('ext') or '.jpg'}"

            if budget.get("ocr_disabled") or int(budget.get("ocr") or 0) >= MAX_OCR_PER_RUN:
                results.append({"ok": True, "ocr_ok": False, "reason": "ocr_budget", "sha256": digest})
                continue
            if int(budget.get("ocr_errors") or 0) >= MAX_OCR_ERRORS_PER_RUN:
                aborted_reason = "ocr_error_limit"
                break
            remaining = _remaining_time()
            if remaining <= 3.0:
                aborted_reason = "time_budget"
                break
            budget["ocr"] = int(budget.get("ocr") or 0) + 1
            submit_timeout = max(8.0, min(50.0, remaining if time_budget_s is not None else 50.0))
            scan = submit_rate_card_scan(
                client,
                forwarder_id,
                filename,
                dl["data"],
                source_kind,
                source_url or getattr(page, "url", None),
                timeout=submit_timeout,
            )
            reason = str(scan.get("reason") or "")
            ocr_ok = bool(scan.get("ocr_ok"))
            parsed = scan.get("parsed_fields") or {}
            if ocr_ok:
                stats["rate_cards_ocr_ok"] = int(stats.get("rate_cards_ocr_ok") or 0) + 1
                stats["rates_parsed"] = int(stats.get("rates_parsed") or 0) + len(parsed)
                parsed_keys = ",".join(sorted(parsed.keys())) or "none"
                _log(
                    log_fn,
                    f"  [RATE CARD] {company_name} photo=ok bytes={dl.get('size_bytes')} ocr=ok "
                    f"parsed={parsed_keys} modes={scan.get('service_modes') or 'unknown'}",
                )
            else:
                if reason == "scan_disabled":
                    aborted_reason = "scan_disabled"
                    stats["skipped"] = int(stats.get("skipped") or 0) + 1
                    results.append({"ok": False, "reason": reason})
                    break
                if reason == "no_api_key":
                    budget["ocr_disabled"] = True
                    stats["skipped"] = int(stats.get("skipped") or 0) + 1
                    _log(log_fn, f"  [RATE CARD] {company_name} ocr_unavailable reason=no_api_key — skipping further OCR this run.")
                elif reason in ("vision_error", "request_error", "bad_json") or reason.startswith("http_5"):
                    budget["ocr_errors"] = int(budget.get("ocr_errors") or 0) + 1
                    stats["skipped"] = int(stats.get("skipped") or 0) + 1
                    _log(log_fn, f"  [RATE CARD] {company_name} photo=ok bytes={dl.get('size_bytes')} ocr=skip reason={reason}")
                else:
                    stats["skipped"] = int(stats.get("skipped") or 0) + 1
                    _log(log_fn, f"  [RATE CARD] {company_name} photo=ok bytes={dl.get('size_bytes')} ocr=skip reason={reason or 'unknown'}")
            results.append(
                {
                    "ok": bool(scan.get("ok")),
                    "ocr_ok": ocr_ok,
                    "reason": reason,
                    "parsed_fields": parsed,
                    "service_modes": scan.get("service_modes"),
                    "conflicts": scan.get("conflicts") or [],
                    "sha256": digest,
                    "bytes": dl.get("size_bytes"),
                }
            )
            if aborted_reason:
                break
        if aborted_reason:
            break

    return {"ok": aborted_reason is None, "reason": aborted_reason or "ok", "results": results}
