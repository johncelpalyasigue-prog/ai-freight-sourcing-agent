"""
2-Layer Pre-Send Chat Reviewer for FreightAgent PH (Facebook Messenger & Alibaba).
Layer 1: Zero-token deterministic Python policy check (no Chinese, strict Tagalog mirror,
         no HC, no arguing, no wrong identity, <=52 words).
Layer 2: Lightweight qwen3.8-flash (non-thinking) reviewer (~150 tokens, runs ONLY when
         a real reply is drafted) to catch repeated facts ('no batteries' twice),
         over-target LCL price acceptance (>PHP 7,000/CBM), hallucinated terms, or awkward tone
         and rewrite cleanly in 1 shot.
"""
from __future__ import annotations

import json
import re
from typing import Any
from openai import AsyncOpenAI
from app.models import AppSettings
try:
    from app.services.llm_client import _fb_include_fcl_enabled
except ImportError:
    import os as _os

    def _fb_include_fcl_enabled() -> bool:
        return _os.environ.get("FREIGHT_FB_INCLUDE_FCL", "1").strip().lower() not in ("0", "false", "no", "off")

_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")
_FCL_ASK_RE = re.compile(
    r"\b(?:fcl|20\s*(?:ft|feet|gp)|40\s*(?:ft|feet|gp|hq|hc)|20\s*['′尺]|40\s*['′尺]|整柜|货柜)\b",
    re.IGNORECASE,
)
_HC_WORD_RE = re.compile(r"(?<![0-9a-z])hc(?![0-9a-z])", re.IGNORECASE)
_QC_ABBREV_RE = re.compile(r"\bqc\b", re.IGNORECASE)
_TAGALOG_OUT_RE = re.compile(
    r"\b(?:po|salamat|pwede|kayo|namin|niyo|walang|lang|tanong|magkano|meron|opo)\b",
    re.IGNORECASE,
)
_TAGALOG_IN_CUES = (
    " po", "po?", "po!", "po.", "opo", "salamat", "magkano", "pwede",
    "kayo", "namin", "niyo", "meron", "wala ", "walang", "saan",
)
_BAD_TONE_OR_IDENTITY_RE = re.compile(
    r"\b(?:we insist|insist on cod|do not accept prepayment|don't accept prepayment|refuse prepayment|i am chinese|chinese buyer)\b|我是中国|中国买家|坚持货到|不接受预付",
    re.IGNORECASE,
)


def deterministic_review(
    draft: str,
    forwarder_latest_inbound: str = "",
    channel: str = "facebook",
    lead_service_modes: str = "",
) -> tuple[bool, list[str]]:
    """Layer 1 (0 LLM tokens): hard policy & language-mirroring check."""
    issues: list[str] = []
    txt = (draft or "").strip()
    if len(txt) < 10:
        return False, ["empty_or_too_short"]

    if _HC_WORD_RE.search(txt):
        issues.append("mentions_HC")
    if _BAD_TONE_OR_IDENTITY_RE.search(txt):
        issues.append("argumentative_or_wrong_identity")
    inb_text = forwarder_latest_inbound or ""
    lead_modes = {p.strip().lower() for p in (lead_service_modes or "").split(",") if p.strip()}
    if _FCL_ASK_RE.search(txt):
        if channel == "alibaba":
            issues.append("fcl_not_allowed_on_alibaba")
        elif channel == "facebook":
            lead_has_fcl = "fcl" in lead_modes
            inbound_mentions_fcl = bool(_FCL_ASK_RE.search(inb_text))
            if not _fb_include_fcl_enabled() or not (lead_has_fcl or inbound_mentions_fcl):
                issues.append("unexpected_fcl_ask_lead_not_fcl")
    if channel in ("facebook", "alibaba"):
        if _CHINESE_RE.search(txt):
            issues.append("contains_chinese_outbound")
        wc = len(re.findall(r"[A-Za-z0-9]+", txt))
        if wc > 65:
            issues.append(f"too_long_{wc}w")
        inb_low = inb_text.lower()
        allow_tagalog = (channel == "facebook") and any(c in inb_low for c in _TAGALOG_IN_CUES)
        if not allow_tagalog and _TAGALOG_OUT_RE.search(txt):
            issues.append("unexpected_tagalog_without_forwarder_tagalog")
        if channel == "alibaba" and _QC_ABBREV_RE.search(txt):
            issues.append("abbreviated_QC_on_alibaba")

    return len(issues) == 0, issues


def _extract_json(raw: str) -> dict[str, Any]:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    s, e = txt.find("{"), txt.rfind("}")
    if s != -1 and e > s:
        return json.loads(txt[s : e + 1])
    return json.loads(txt)


async def review_outbound_draft(
    settings: AppSettings,
    draft: str,
    company_name: str,
    forwarder_latest_inbound: str,
    last_our_outbound: str,
    product_facts: str,
    channel: str = "facebook",
    lead_service_modes: str = "",
) -> dict[str, Any]:
    """
    Runs Layer 1 (0 tokens) + Layer 2 (lightweight Qwen non-thinking reviewer) before returning
    an outbound chat message. Rewrites automatically if any issue is found.
    """
    l1_ok, l1_issues = deterministic_review(
        draft, forwarder_latest_inbound, channel=channel, lead_service_modes=lead_service_modes
    )

    if not settings.llm_api_key or not settings.llm_api_key.strip():
        return {"passed": l1_ok, "text": draft, "issues": l1_issues, "reviewed_by_llm": False}

    inb_low = (forwarder_latest_inbound or "").lower()
    allow_tagalog = (channel == "facebook") and any(c in inb_low for c in _TAGALOG_IN_CUES)
    lang_rule = (
        "Natural Taglish/PH-English is allowed because the forwarder wrote Tagalog."
        if allow_tagalog
        else "PURE International English ONLY (ZERO Chinese characters, ZERO Tagalog words like 'po', 'lang', 'walang', 'salamat')."
    )

    lead_modes = {p.strip().lower() for p in (lead_service_modes or "").split(",") if p.strip()}
    fb_fcl_ok = (
        channel in ("facebook", "fb")
        and _fb_include_fcl_enabled()
        and ("fcl" in lead_modes or bool(_FCL_ASK_RE.search(forwarder_latest_inbound or "")))
    )
    if channel == "alibaba":
        rule7 = (
            "7. Pro-Buyer DDP & Natural Tone: Strictly 12-58 words, 1-2 short natural human B2B sentences, "
            "NO bullet lists, NO FCL asks. When quoting Air/LCL, confirm 100% all-in DDP (customs, tax, Manila port, "
            "trucking to Quezon City) and Air volumetric divisor/min kg.\n"
        )
    elif fb_fcl_ok:
        rule7 = (
            "7. Pro-Buyer DDP & Natural Tone: Strictly 12-58 words, 1-2 short natural human B2B sentences, "
            "NO bullet lists. FCL 20ft/40ft/40HQ asks ARE allowed because this lead advertises FCL or asked about FCL — "
            "match the lead's advertised modes (FCL-only if they advertise only containers; Air+LCL+FCL if all three). "
            "When quoting Air/LCL/FCL, confirm 100% all-in DDP (customs, tax, Manila port, trucking to Quezon City) and Air volumetric divisor/min kg.\n"
        )
    else:
        rule7 = (
            "7. Pro-Buyer DDP & Natural Tone: Strictly 12-58 words, 1-2 short natural human B2B sentences, "
            "NO bullet lists, NO FCL asks (this Facebook lead does not advertise FCL). When quoting Air/LCL, "
            "confirm 100% all-in DDP (customs, tax, Manila port, trucking to Quezon City) and Air volumetric divisor/min kg.\n"
        )

    prompt = (
        "You are a strict Pre-Send Chat Reviewer for a Philippine importer in Quezon City, Metro Manila.\n"
        f"Forwarder: {company_name}\n"
        f"Our previous outbound message: \"{(last_our_outbound or '(none)')[:200]}\"\n"
        f"Forwarder's latest message: \"{(forwarder_latest_inbound or '(initial opener)')[:280]}\"\n"
        f"Proposed reply to review: \"{draft}\"\n"
        f"FACTS:\n{product_facts[:650]}\n\n"
        "CHECK THESE 8 RULES:\n"
        f"1. Language: {lang_rule}\n"
        "2. Identity & Answer-First: We are a Philippine buyer in Quezon City (NEVER say we are Chinese or in China). If the forwarder asked a direct question, answer it naturally first.\n"
        "3. Never Argue: If they decline COD or state payment terms, politely say 'Noted on your payment terms, thank you!' — NEVER argue or say 'we insist / refuse prepayment'.\n"
        "4. No Repetition: Do NOT repeat 'no batteries' or 'corrugated boxes' if our previous message already said it and they didn't ask again.\n"
        "5. No Hallucinations / No Booking Commitments: NEVER invent carton weights/dimensions/prices, NEVER promise to book or confirm cargo is ready, NEVER mention 'HC'. Asking about cargo inspection service & fee IS ALLOWED; if asked what kind, say open the box to check for damage and take photos/short video.\n"
        "6. LCL Price Target (<= PHP 7,000/CBM, ~USD 120/CBM, ~RMB 860/CBM): NEVER praise or accept a quote above PHP 7,000/CBM (NEVER say 'sounds fair' or 'good price'). Politely counter with our PHP 7,000/CBM benchmark for recurring orders.\n"
        + rule7
        + (
            "8. Alibaba B2B Clarity: NEVER abbreviate 'QC' alone — always write 'Quezon City, Metro Manila 1106, Philippines'. If they mention a wrong product card/listing or are an AI assistant, politely clarify to ignore the listing and ask for standard China-to-Manila DDP Air/LCL rates or a human logistics rep.\n"
            if channel == "alibaba"
            else "8. Natural Human Texting: Keep warm, concise, and free of corporate robot clichés.\n"
        )
        + (f"Rule-engine already flagged: {l1_issues}. You MUST fix them.\n" if l1_issues else "")
        + 'Return ONLY JSON: {"pass": true/false, "issues": ["..."], "fixed_reply": "rewritten reply if pass=false else empty string"}'
    )

    try:
        client = AsyncOpenAI(
            api_key=settings.llm_api_key.strip(),
            base_url=(settings.llm_base_url or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1").strip(),
            timeout=25.0,
        )
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=220,
            extra_body={"enable_thinking": False},
        )
        data = _extract_json(resp.choices[0].message.content or "")
        llm_pass = bool(data.get("pass"))
        fixed = (data.get("fixed_reply") or "").strip()
        all_issues = list(dict.fromkeys(l1_issues + [str(x) for x in (data.get("issues") or [])]))

        if llm_pass and l1_ok:
            return {"passed": True, "text": draft, "issues": [], "reviewed_by_llm": True}

        if fixed:
            fix_ok, fix_issues = deterministic_review(fixed, forwarder_latest_inbound, channel=channel)
            if fix_ok:
                return {"passed": True, "text": fixed, "issues": all_issues, "reviewed_by_llm": True, "rewritten": True}
            return {"passed": False, "text": fixed, "issues": list(dict.fromkeys(all_issues + fix_issues)), "reviewed_by_llm": True}

        return {"passed": l1_ok, "text": draft, "issues": all_issues, "reviewed_by_llm": True}
    except Exception:
        return {"passed": l1_ok, "text": draft, "issues": l1_issues, "reviewed_by_llm": False}
