"""
Hard Production Safety Guards for Facebook Automation (0 LLM tokens).
Prevents wrong-recipient sends, floating popup hijacks, language leaks (Chinese/Taglish),
Home Feed scraping, junk lead outreach, and handles human escalation ('needs_human').
"""
from __future__ import annotations

import random
import re
from pathlib import Path
from typing import Any
import httpx

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
PAUSE_FLAG_FILE = DATA_DIR / "automation_paused.flag"
FB_PAUSE_FLAG_FILE = DATA_DIR / "fb_paused.flag"
ALIBABA_PAUSE_FLAG_FILE = DATA_DIR / "alibaba_paused.flag"

_AIRLINE_OR_WRONG_COUNTRY_CUES = (
    "china airlines", "air china", "philippine airlines", "cebu pacific", "cathay pacific",
    "airasia", "singapore airlines", "vietnam airlines", "malaysia airlines",
    "duty free", "duty-free", "airport departure", "international departure",
    "ferragamo", "菲拉格慕", "免税", "出发大厅", "travel guide", "travel for dummies",
    "filipinos in china", "sewing machine", "hotel", "boutique", "cosmetics",
    "vietnam", "vn shipping", "shipping vn", "dnp shipping", "malaysia", "indonesia",
    "thailand", "cambodia", "singapore", "pakistan", "nigeria", "kenya", "ghana",
    "jamaica", "mexico", "canada", "gcc", "dubai", "uae", "saudi", "qatar", "kuwait",
    "usa fba", "amazon fba usa", "china to us", "china to usa", "china to uk",
    "china to europe", "china to canada", "china to australia", "china to africa",
    "china-nigeria", "china‑nigeria", "china-europe", "china-us",
    "air cargo week", "cargo news", "freightwaves", "the loadstar", "journal of commerce",
    "magazine", "trade publication", "news",
)
_PH_LANE_CUES = ("philippines", "manila", "cebu", "davao", "visayas", "luzon", "mindanao", "pinas", "ph)", "/ph", "菲律宾", "马尼拉")

_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")
_HC_WORD_RE = re.compile(r"\bhc\b", re.IGNORECASE)
_TAGALOG_OUTBOUND_RE = re.compile(
    r"\b(?:po|salamat|pwede|kayo|namin|niyo|walang|lang|tanong|magkano|meron|opo)\b",
    re.IGNORECASE,
)
_EXPLICIT_TAGALOG_INBOUND = ("salamat", "magkano", "pwede", "kayo", "namin", "po ba", "meron", "opo")
_INTL_COMPANY_CUES = ("co., ltd", "co. ltd", "limited", "shenzhen", "guangzhou", "international freight")

_GENERIC_NAME_STOP = {
    "inc", "ltd", "co", "corp", "corporation", "philippines", "services", "service",
    "logistics", "logistic", "cargo", "freight", "forwarding", "forwarder",
    "international", "shipping", "the", "and", "china", "manila", "ph",
}

_ESCALATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "bot_or_ai_question",
        re.compile(
            r"\b(?:"
            r"are you (?:a |an )?(?:ro)?bot|are you (?:an? )?(?:ai|chatbot|machine|real person|real human)|"
            r"(?:you are|you'?re|is this|talking to) (?:a |an )?(?:ro)?bot|"
            r"automated (?:ro)?bot|stop spamming|spam bot"
            r")\b",
            re.I,
        ),
    ),
    ("stop_or_optout", re.compile(r"\b(?:stop messaging|stop texting|do not message|don't message|unsubscribe|leave me alone)\b", re.I)),
    ("scam_or_angry", re.compile(r"\b(?:scam|scammer|report you|blocking you|wtf)\b", re.I)),
    ("call_or_external_meeting", re.compile(r"\b(?:call me|phone call|zoom call|google meet|video call|let's call)\b", re.I)),
    ("legal_or_docs_request", re.compile(r"\b(?:business permit|dti permit|sec registration|mayor'?s permit|sign (?:a )?contract|passport copy)\b", re.I)),
    (
        "already_provided_frustration",
        re.compile(
            r"\b(?:already (?:been )?provided|already sent (?:it |that )?(?:above|earlier|before)|"
            r"already told you|already gave you|i already (?:sent|gave|shared|provided))\b",
            re.I,
        ),
    ),
]

_JUNK_NAME_CUES = (
    "2026 guide", "top 10", "best forwarders", "shipping rates:", "shipping from china to philippines",
    "air cargo from guangzhou to manila", "cheap air cargo", "ddp door to door shipping from",
    "guangzhou to manila forwarder", "guangzhou to manila by air", "freight forwarder china to philippines",
    "物流攻略", "综合服务商", "海运专线双清", "双清包税到门专线", "菲律宾专线服务",
)


def has_chinese(text: str) -> bool:
    return bool(_CHINESE_RE.search(text or ""))


def is_junk_company_name(name: str) -> bool:
    """Returns True for generic single words ('China', '中国') or pre-filter SEO blog titles."""
    clean = (name or "").strip()
    low = clean.lower()
    if len(clean) < 4:
        return True
    if low in ("china", "philippines", "manila", "freight", "cargo", "logistics", "中国", "菲律宾"):
        return True
    if any(cue in low for cue in _JUNK_NAME_CUES):
        return True
    if len(clean) > 78 and ("shipping" in low or "专线" in clean or "guide" in low):
        return True
    return False


def close_floating_chat_popups(page) -> int:
    """Closes lower-right floating Facebook mini-chat popups with trusted CDP clicks (never JS .click())."""
    closed = 0
    try:
        from fb_human import human_click_locator
    except Exception:
        return 0
    try:
        sel = 'div[role="button"][aria-label*="Close chat" i], button[aria-label*="Close chat" i]'
        total = min(page.locator(sel).count(), 3)
        for i in range(total):
            btn = page.locator(sel).nth(i)
            try:
                inside_main = bool(
                    btn.evaluate(
                        "el => { const m = document.querySelector('div[role=\"main\"]'); return !!(m && m.contains(el)); }"
                    )
                )
            except Exception:
                inside_main = True
            if inside_main:
                continue
            try:
                if btn.count() > 0 and btn.is_visible() and human_click_locator(page, btn, timeout_ms=1500):
                    closed += 1
                    page.wait_for_timeout(random.randint(250, 500))
            except Exception:
                continue
    except Exception:
        pass
    return closed


def _distinctive_tokens(name: str) -> list[str]:
    clean = re.sub(r"\([^)]*\)", " ", (name or "").lower())
    toks = re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", clean)
    spec = [t for t in toks if t not in _GENERIC_NAME_STOP]
    return spec if spec else toks


def _is_placeholder_header(header: str) -> bool:
    """True when Messenger has not hydrated the real Page name yet (shows generic 'Facebook user')."""
    parts = [p.strip().lower() for p in (header or "").split("|") if p.strip()]
    if not parts:
        return True
    generic = {"facebook user", "facebook users", "messenger", "loading", "loading…", "unknown", "profile"}
    return all(p in generic or p.startswith("loading") for p in parts)


def verify_messenger_recipient(page, expected_company: str, expected_tid: str = "") -> tuple[bool, str]:
    """
    HARD PRE-SEND GATE: verifies the browser is on a real /messages/t/ URL AND that
    the active conversation header inside div[role="main"] matches expected_company.
    """
    cur_url = (page.url or "").strip()
    if "/messages/t/" not in cur_url.lower():
        return False, f"wrong_url:{cur_url[:60]}"

    def _read() -> dict[str, Any]:
        try:
            return page.evaluate("""() => {
              const mains = Array.from(document.querySelectorAll('div[role="main"]'));
              const main = mains.find(m => {
                const r = m.getBoundingClientRect();
                return r.width > 250 && r.height > 200;
              }) || mains[mains.length - 1];
              if (!main) return { header: '', snippet: '' };
              const snippet = (main.innerText || '').slice(0, 500).toLowerCase();
              // Top header title in VISIBLE Messenger full-page pane
              const candidates = [];
              for (const el of main.querySelectorAll('h1, h2, h3, a[role="link"] span, span[dir="auto"]')) {
                const r = el.getBoundingClientRect();
                if (r.top >= 40 && r.top <= 165 && r.width > 20 && r.height > 10) {
                  const t = (el.innerText || '').trim();
                  if (t && t.length >= 2 && t.length <= 120) candidates.push(t);
                }
              }
              return { header: candidates.slice(0, 4).join(' | '), snippet };
            }""") or {}
        except Exception as exc:
            return {"error": str(exc)}

    info = _read()
    if "error" in info:
        return False, f"header_read_error:{info['error']}"

    snippet = info.get("snippet") or ""
    if "create story" in snippet or "what's on your mind" in snippet:
        return False, "home_feed_dom_detected"

    header = (info.get("header") or "").strip()

    # Messenger hydrates the thread header lazily: a freshly opened Page thread shows the
    # generic "Facebook user" placeholder for ~3-5s before the real Page name lands.
    # Poll UNTIL a real name appears — the strict name match below is never relaxed.
    waits = 0
    while header and _is_placeholder_header(header) and waits < 4:
        page.wait_for_timeout(2000)
        waits += 1
        info = _read()
        if "error" in info:
            return False, f"header_read_error:{info['error']}"
        snippet = info.get("snippet") or ""
        if "create story" in snippet or "what's on your mind" in snippet:
            return False, "home_feed_dom_detected"
        header = (info.get("header") or "").strip()

    header_low = header.lower()
    if not header_low:
        # Allow ONLY if the exact numeric thread ID is actively in the URL
        if expected_tid and f"/messages/t/{expected_tid}" in cur_url:
            return True, "verified_by_exact_url_tid"
        return False, "empty_chat_header"
    if _is_placeholder_header(header):
        # Still a placeholder after polling: refuse to send blind (never trust the URL alone
        # when Messenger could not resolve the recipient name).
        return False, f"header_not_hydrated({header[:40]})"

    tokens = _distinctive_tokens(expected_company)
    if any(tok in header_low for tok in tokens):
        return True, f"header_matched({header[:50]})"

    # Fallback: first 4 non-space chars match
    exp_compact = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", (expected_company or "").lower())
    hdr_compact = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", header_low)
    if len(exp_compact) >= 4 and (exp_compact[:6] in hdr_compact or hdr_compact[:6] in exp_compact):
        return True, f"header_prefix_matched({header[:50]})"

    return False, f"header_mismatch(expected={expected_company!r}, got={header[:60]!r})"


def detect_needs_human_escalation(inbound_text: str) -> str | None:
    """Flags replies that require a real human instead of an automated AI response."""
    txt = (inbound_text or "").strip()
    if not txt:
        return None
    low = txt.lower()
    if "create story" in low or "what's on your mind" in low:
        return "leaked_feed_chrome"
    for label, pat in _ESCALATION_PATTERNS:
        if pat.search(txt):
            return label
    return None


_ARGUMENTATIVE_RE = re.compile(
    r"\b(?:we insist|insist on cod|do not accept prepayment|don't accept prepayment|refuse prepayment|i am chinese|chinese buyer)\b|我是中国|中国买家|坚持货到|不接受预付",
    re.IGNORECASE,
)


# BOSS RULE (2026-12-07): the agent's ONLY job is to pull rates — it must never volunteer
# our cargo specs (per-carton/per-piece weight, dimensions, unit value, product photos, packing list).
# Echoing THEIR numbers back ("your 1 CBM minimum", "USD 120/CBM") and asking THEM to take/send
# open-box cargo inspection photos or video stay allowed.
_SELF_CARGO_SPECS_RE = re.compile(
    r"(?:"
    r"\b(?:our|we|approx(?:imately)?|roughly|around|about|each|per|total)\s+(?:have|use|run|are|is|ship)?\s*\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?\s*(?:kgs?|kilograms?|grams?|cms?|centimeters?|inches|inch|cbm|m3)\b"
    r"|\b\d+(?:[.,]\d+)?\s*(?:kgs?|kilograms?|cms?|centimeters?|inches|inch)\b"
    r"|\b(?:send|share|provide|attach|forward|get)\b[^.?]{0,50}\b(?:weight|dims?|dimensions?|packing\s+(?:list|details?)|carton\s+details?|product\s+link|specs?)\b"
    r"|\b(?:i|we)(?:'ll|\s+(?:will|can|could|may|are\s+going\s+to))\s+(?:send|share|provide|attach|forward)\b[^.?]{0,40}\b(?:photos?|pictures?|pics?)\b"
    r"|\b(?:cartons?|boxes?|pieces?|items?|units?)\b[^.?]{0,25}\b(?:weigh|measure)\b"
    r"|\b(?:weighs?|measures?)\s+(?:about|around|approx\.?|approximately)?\s*\d"
    r")",
    re.IGNORECASE,
)


_FALSE_COMMITMENT_RE = re.compile(
    r"(?:"
    r"\b(?:cargo|goods|shipment|items)\s+(?:is|are)\s+(?:now\s+)?ready\b"
    r"|\b(?:proceed|go ahead)\s+with\s+(?:the\s+)?(?:booking|shipment|delivery|order)\b"
    r"|\b(?:book|reserve|confirm)\s+(?:the\s+|a\s+|our\s+)?(?:shipment|booking|space|container|order)\b"
    r"|\bwe\s+(?:will|are|can)\s+(?:book|reserve|ship|send\s+the\s+goods)\s+(?:now|today|tomorrow|it)?\b"
    r")",
    re.IGNORECASE,
)


def validate_outbound_reply(reply_text: str, company_name: str, latest_inbound: str = "") -> tuple[bool, str]:
    """
    FINAL PYTHON SANITY GATE before sending ANY Facebook Messenger / Alibaba reply:
    - ZERO Chinese characters outbound (we are a Philippine buyer; always English or mirrored Taglish).
    - ZERO Tagalog words unless the forwarder THEMSELVES wrote Tagalog in latest_inbound.
    - ZERO argumentative/wrong-identity phrases ('we insist', 'I am Chinese', 'HC').
    - Business & negotiation rules (price target, cargo inspection) live in Skills + Obsidian Playbook.
    """
    txt = (reply_text or "").strip()
    if not txt or len(txt) < 4:
        return False, "empty_reply"

    low = txt.lower()
    if _HC_WORD_RE.search(txt):
        return False, "forbidden_hc_mention"
    if "subject:" in low or "create story" in low or "what's on your mind" in low:
        return False, "forbidden_artifact_text"
    if _ARGUMENTATIVE_RE.search(txt):
        return False, "argumentative_or_wrong_identity"

    # HARD LOCK: ZERO Chinese characters outbound on Facebook/Alibaba chat!
    if has_chinese(txt):
        return False, "forbidden_chinese_outbound"

    wc = len(re.findall(r"[A-Za-z0-9]+", txt))
    if wc > 68:
        return False, f"too_many_words({wc}w)"

    # STRICT TAGALOG MIRRORING LOCK: NEVER send Tagalog unless forwarder actually wrote Tagalog!
    inb_low = (latest_inbound or "").lower()
    inb_has_tagalog = any(
        cue in inb_low
        for cue in (" po", "po?", "po!", "po.", "opo", "salamat", "magkano", "pwede", "kayo", "namin", "niyo", "meron")
    )
    if not inb_has_tagalog and _TAGALOG_OUTBOUND_RE.search(txt):
        return False, "unexpected_tagalog_without_forwarder_tagalog"

    # HARD LOCK: never disclose our own cargo specs — the agent only pulls rates.
    if _SELF_CARGO_SPECS_RE.search(txt):
        return False, "forbidden_cargo_spec_disclosure"

    # HARD LOCK: never invent operational facts (cargo ready / booking / shipment commitment).
    if _FALSE_COMMITMENT_RE.search(txt):
        return False, "forbidden_shipping_commitment"

    return True, "ok"


def is_irrelevant_fb_page(name: str, url: str = "", snippet: str = "") -> bool:
    """Blocks airlines, news publications, and non-Philippines country forwarders at harvest time."""
    if is_junk_company_name(name):
        return True
    # Check name + url FIRST (never let search-query strings in `snippet` falsely trigger has_ph!)
    name_url_blob = f"{name} {url}".lower()
    if any(
        k in name_url_blob
        for k in (
            "china airlines", "air china", "philippine airlines", "cebu pacific", "cathay pacific",
            "airasia", "air cargo week", "freightwaves", "the loadstar",
            "duty free", "duty-free", "ferragamo", "菲拉格慕", "免税", "出发大厅",
            "travel guide", "travel for dummies", "filipinos in china", "sewing machine",
        )
    ):
        return True
    has_wrong_in_name = any(k in name_url_blob for k in _AIRLINE_OR_WRONG_COUNTRY_CUES)
    has_ph_in_name = any(k in name_url_blob for k in _PH_LANE_CUES)
    if has_wrong_in_name and not has_ph_in_name:
        return True
    blob = f"{name} {url} {snippet}".lower()
    has_wrong_country = any(k in blob for k in _AIRLINE_OR_WRONG_COUNTRY_CUES)
    has_ph = any(k in blob for k in _PH_LANE_CUES)
    if has_wrong_country and not has_ph:
        return True
    return False


def is_automation_paused(
    api_base: str | None = "http://127.0.0.1:8000",
    flag_path: Path = PAUSE_FLAG_FILE,
    channel: str | None = None,
) -> tuple[bool, str]:
    """
    Global + Per-Channel Kill-Switch:
    - Checks local master data/automation_paused.flag first.
    - When channel is 'facebook'/'fb' or 'alibaba', also checks data/fb_paused.flag or data/alibaba_paused.flag.
    - Finally checks backend /api/settings (automation_paused, fb_enabled, alibaba_enabled).
    """
    if flag_path.exists():
        return True, "local_pause_flag"
    norm_ch = (channel or "").strip().lower()
    if norm_ch in ("fb", "facebook"):
        fb_flag = flag_path.parent / "fb_paused.flag" if flag_path != PAUSE_FLAG_FILE else FB_PAUSE_FLAG_FILE
        if fb_flag.exists():
            return True, "local_fb_pause_flag"
    elif norm_ch in ("alibaba", "ali"):
        ali_flag = flag_path.parent / "alibaba_paused.flag" if flag_path != PAUSE_FLAG_FILE else ALIBABA_PAUSE_FLAG_FILE
        if ali_flag.exists():
            return True, "local_alibaba_pause_flag"
    if api_base:
        try:
            with httpx.Client(timeout=3.5, trust_env=False) as c:
                r = c.get(f"{api_base.rstrip('/')}/api/settings")
                if r.status_code == 200:
                    data = r.json()
                    if data.get("automation_paused"):
                        return True, "settings_automation_paused"
                    if norm_ch in ("fb", "facebook") and data.get("fb_enabled") is False:
                        return True, "settings_fb_disabled"
                    if norm_ch in ("alibaba", "ali") and data.get("alibaba_enabled") is False:
                        return True, "settings_alibaba_disabled"
        except Exception:
            pass
    return False, ""


def get_automation_policy(api_base: str | None = "http://127.0.0.1:8000") -> dict[str, Any]:
    """
    Reads live outreach policy from FreightAgent PH /api/settings with fail-safe shared-account defaults:
    - one_shot_outreach_only = True  (strictly 1 message per brand-new forwarder; zero replies/follow-ups/nudges)
    - inbox_watcher_enabled  = False (never opens Messenger or Alibaba inbox; protects workmate's unread chats)
    - active_hours_start/end = 9..20 (Asia/Manila hour window; supports overnight wrap e.g. 20..6)
    """
    policy: dict[str, Any] = {
        "one_shot_outreach_only": True,
        "inbox_watcher_enabled": False,
        "active_hours_start": 9,
        "active_hours_end": 20,
    }
    if not api_base:
        return policy
    try:
        with httpx.Client(timeout=3.5, trust_env=False) as c:
            r = c.get(f"{api_base.rstrip('/')}/api/settings")
            if r.status_code == 200:
                data = r.json()
                if "one_shot_outreach_only" in data:
                    policy["one_shot_outreach_only"] = bool(data["one_shot_outreach_only"])
                if "inbox_watcher_enabled" in data:
                    policy["inbox_watcher_enabled"] = bool(data["inbox_watcher_enabled"])
                if data.get("active_hours_start") is not None:
                    policy["active_hours_start"] = max(0, min(23, int(data["active_hours_start"])))
                if data.get("active_hours_end") is not None:
                    policy["active_hours_end"] = max(0, min(23, int(data["active_hours_end"])))
    except Exception:
        pass
    return policy


def is_within_active_hours(start_hour: int, end_hour: int, current_hour: int) -> bool:
    """
    Returns True if current_hour (0..23) falls inside [start_hour, end_hour] inclusive.
    Supports both daytime windows (e.g. 9..20) and overnight off-peak windows (e.g. 20..6).
    """
    s = int(start_hour) % 24
    e = int(end_hour) % 24
    h = int(current_hour) % 24
    if s <= e:
        return s <= h <= e
    return h >= s or h <= e


def send_telegram_alert(api_base: str, title: str, detail: str) -> bool:
    """Pushes an immediate alert to @hc_freight_ph_bot via FreightAgent PH (zero raw tokens in scripts)."""
    try:
        with httpx.Client(timeout=12.0, trust_env=False) as c:
            r = c.post(
                f"{api_base.rstrip('/')}/api/export/telegram-alert",
                json={"title": title[:160], "detail": detail[:900]},
            )
            return r.status_code == 200 and bool(r.json().get("ok"))
    except Exception:
        return False


_ACK_RATE_OR_INFO_RE = re.compile(
    r"(?:usd|php|rmb|\$|₱|¥)\s*\d|\d+\s*(?:/kg|/cbm|per\s*kg|per\s*cbm)|"
    r"\b(?:warehouse|address|guangzhou|shenzhen|yiwu|quezon|manila|baesa|cod|transit|days|minimum|min\s*\d+)\b",
    re.IGNORECASE,
)
_PURE_ACK_RE = re.compile(
    r"^(?:ok(?:ay|ey)?|noted|sure|copy|got it|understood|received|thanks?|thank you|ty|"
    r"sige|opo|po|yes|alright|no problem|np|roger|good|great|welcome|"
    r"my pleasure|you'?re welcome|noted with thanks|ok noted|okay noted|ok understood|"
    r"okay understood|好的|收到|明白|没问题)(?:\s+po)?[\s!.,~❤️👍👌🙏😊]*$",
    re.IGNORECASE,
)
_CHECKING_HOLD_RE = re.compile(
    r"\b(?:"
    r"(?:will|need to|have to|going to) confirm(?:\s+(?:the\s+)?(?:price|rate|cost|quote|it|and\s+reply))?|"
    r"will check|need to check|let me check|i'?ll check|we'?ll check|"
    r"check with (?:my|our) (?:team|colleague|warehouse|manager|ops|boss)|"
    r"confirm and reply|confirm with|get back to you|reply (?:to )?you (?:soon|later|shortly)|"
    r"wait a (?:moment|minute|sec|second|while)|one moment|just a (?:moment|minute|sec)|"
    r"give me (?:a moment|some time|a minute)|hold on|checking (?:for you|now|it|the price|the rate)|"
    r"calculate (?:for you|the price|the rate)|quote you (?:soon|later|shortly)|revert (?:soon|shortly)|"
    r"check ko muna|tanong ko muna|wait lang|sandali lang|balikan (?:kita|ko kayo|namin)"
    r")\b",
    re.IGNORECASE,
)


def is_checking_hold_tail(last_bubble: str) -> bool:
    """True when the supplier's final bubble says they are still confirming/checking the price (no '?' asked)."""
    raw = (last_bubble or "").strip()
    if not raw or "?" in raw or "？" in raw:
        return False
    if re.search(r"(?:usd|php|rmb|\$|₱|¥)\s*\d|\d+\s*(?:/kg|/cbm|per\s*kg|per\s*cbm)", raw, re.I):
        return False
    return len(raw) <= 160 and bool(_CHECKING_HOLD_RE.search(raw))


def is_ack_or_checking_only(text: str) -> bool:
    """
    Returns True when a supplier reply is ONLY an emoji/reaction (e.g. 👍), a short
    acknowledgment ('ok', 'noted', 'thanks'), or a 'checking / will confirm and reply'
    hold with NO question and NO rates/warehouse details — so the bot waits patiently
    instead of nagging them 5 minutes later.
    """
    raw = (text or "").strip()
    if not raw:
        return False
    if "?" in raw or "？" in raw:
        return False
    if _ACK_RATE_OR_INFO_RE.search(raw):
        return False
    # Emoji / punctuation-only reaction (e.g. 👍, 👌, 🙏)
    if not re.search(r"[A-Za-z0-9\u4e00-\u9fff]", raw):
        return True
    cleaned = re.sub(r"\s+", " ", raw)
    if _PURE_ACK_RE.match(cleaned):
        return True
    if len(cleaned) <= 160 and _CHECKING_HOLD_RE.search(cleaned):
        return True
    return False
