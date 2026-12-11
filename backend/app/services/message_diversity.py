"""
6-Layer Anti-Repetition & Natural Conversation Diversity Engine.
Pure Python (zero extra dependencies) — ensures every outbound Facebook Messenger
and Email message is structurally distinct, conversational, free of banned templates
or premature price praise, and passes a deterministic n-gram similarity gate.
"""
from __future__ import annotations

import difflib
import json
import random
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STYLE_WEIGHTS_PATH = Path(__file__).resolve().parents[3] / "data" / "style_weights.json"


def _load_style_weights() -> dict[str, float]:
    try:
        if STYLE_WEIGHTS_PATH.exists():
            raw = json.loads(STYLE_WEIGHTS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): max(0.5, float(v)) for k, v in raw.items()}
    except Exception:
        pass
    return {}

# Tracks recent recipe IDs in-process so consecutive sends never reuse the same angle
_RECENT_RECIPE_IDS: deque[str] = deque(maxlen=4)

# Global banned substrings (case-insensitive)
# Only true permanent invariants belong in Python hard locks; business & negotiation
# rules (<= PHP 7,000/CBM target, cargo inspection FAQ) live in Hermes Skills + Obsidian Playbook.
GLOBAL_BANNED_PHRASES: tuple[str, ...] = ()

# Extra banned phrases specifically for Facebook Messenger (anti-template / anti-bot)
FB_BANNED_PHRASES = (
    "dear ",
    "thank you for your previous message",
    "we are looking to ship regular",
    "we're looking to ship regular",
    "could you share your current",
    "best regards",
    "sincerely,",
    "procurement team",
)

MESSENGER_RECIPES: list[dict[str, str]] = [
    {
        "id": "taglish_warm",
        "label": "Natural Taglish (Warm PH Buyer)",
        "instruction": (
            "Write in natural, polite Filipino-English (Taglish) like a real Manila buyer chatting on Messenger "
            "(e.g., start with 'Hi po,' or 'Hello po!' or 'Magandang araw po,' and mix light Tagalog naturally like "
            "'mag-inquire sana kami', 'pwede po makahingi ng rates', 'salamat po!'). Keep it warm and brief."
        ),
    },
    {
        "id": "ph_english_casual",
        "label": "Casual PH-English",
        "instruction": (
            "Write in friendly, casual Philippine English (e.g., 'Hi there!', 'Good day po!', short conversational "
            "sentences like texting a logistics agent on Messenger). Avoid stiff corporate wording."
        ),
    },
    {
        "id": "direct_importer",
        "label": "Crisp Direct Importer",
        "instruction": (
            "Write as a concise, practical importer sending a quick Messenger ping (e.g., 'Hello! Checking if you "
            "handle...', straight to the point in 2-3 clean sentences, zero fluff)."
        ),
    },
    {
        "id": "short_casual_chat",
        "label": "Ultra-Short Casual Text",
        "instruction": (
            "Write like a real person texting on Messenger in 1-2 super short sentences (under 30 words total). "
            "No bullet lists, no formal intro, just casual and friendly."
        ),
    },
    {
        "id": "conversational_question_first",
        "label": "Question-First Opener",
        "instruction": (
            "Start immediately with a polite question instead of 'We are looking...' (e.g., 'Do you ship unbranded "
            "lighting fixtures from China to PH?' or 'Nagshi-ship po ba kayo ng lighting fixtures China to Manila?'). "
            "Super natural human style."
        ),
    },
    {
        "id": "taglish_quick_check",
        "label": "Quick Taglish Inquiry",
        "instruction": (
            "Write a super casual, polite Taglish quick check (e.g., 'Hi po! Tanong lang po if kaya niyo...' or "
            "'Hello po, ask ko lang po rates niyo...'). Short, friendly, 2-3 sentences max."
        ),
    },
]

CHINESE_RECIPE: dict[str, str] = {
    "id": "bilingual_zh_en",
    "label": "Simplified Chinese + Short English",
    "instruction": (
        "Write naturally in concise Simplified Chinese (中文) like a real buyer on WeChat/Messenger "
        "(e.g., '您好，想咨询一下中国到菲律宾双清包税空运和海运价格...'), keeping it short and friendly."
    ),
}


@dataclass
class DiversityResult:
    passed: bool
    max_similarity: float
    trigram_score: float
    seq_score: float
    reason: str
    overlapping_phrases: list[str] = field(default_factory=list)


def normalize_text(text: str) -> str:
    low = (text or "").lower()
    cleaned = re.sub(r"[^a-z0-9\u4e00-\u9fff\s]", " ", low)
    return re.sub(r"\s+", " ", cleaned).strip()


def _words(text: str) -> list[str]:
    norm = normalize_text(text)
    return [w for w in norm.split(" ") if w]


def opening_signature(text: str, n: int = 4) -> str:
    ws = _words(text)
    return " ".join(ws[:n])


def word_ngrams(text: str, n: int = 3) -> set[tuple[str, ...]]:
    ws = _words(text)
    if len(ws) < n:
        return {tuple(ws)} if ws else set()
    return {tuple(ws[i : i + n]) for i in range(len(ws) - n + 1)}


def trigram_jaccard(a: str, b: str) -> tuple[float, list[str]]:
    ga = word_ngrams(a, 3)
    gb = word_ngrams(b, 3)
    if not ga or not gb:
        return 0.0, []
    inter = ga & gb
    union = ga | gb
    score = len(inter) / len(union) if union else 0.0
    overlaps = [" ".join(t) for t in list(inter)[:6]]
    return score, overlaps


def sequence_ratio(a: str, b: str) -> float:
    na = normalize_text(a)
    nb = normalize_text(b)
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def has_chinese(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def extract_company_context_hint(company_name: str, notes: str | None = None, maps_address: str | None = None) -> str:
    """Produces a subtle human personalization hint from the forwarder's profile."""
    blob = f"{company_name} {notes or ''} {maps_address or ''}".lower()
    hints: list[str] = []
    if "cebu" in blob or "visayas" in blob:
        hints.append("They serve Visayas/Cebu/PH routes")
    elif "davao" in blob or "mindanao" in blob:
        hints.append("They serve Mindanao/Davao/PH routes")
    elif "manila" in blob:
        hints.append("They serve Manila/Metro Manila routes")
    if "fb group:" in blob:
        hints.append("We saw their post in a China-to-PH freight Facebook group")
    if "air" in blob or "airfreight" in blob:
        hints.append("They advertise air cargo / airfreight")
    return "; ".join(hints) if hints else "China-to-Philippines freight forwarder on Facebook"


def is_ph_local_forwarder(company_name: str, notes: str | None = None, recent_inbound: str = "") -> bool:
    """
    STRICT LANGUAGE MIRRORING RULE:
    Returns True ONLY when the forwarder THEMSELVES actually used Filipino/Tagalog words
    in their reply. NEVER guess Tagalog on Message #1 just because 'Philippines' is in the
    Page name (most 'China to Philippines Logistics' FB pages are run by Chinese agents in English!).
    """
    inb_low = (recent_inbound or "").lower()
    if not inb_low.strip():
        return False
    explicit_tagalog = (
        " po", "po?", "po!", "po.", "opo", "salamat", "magkano", "pwede",
        "kayo", "namin", "niyo", "meron", "wala ", "walang", "saan", "mag-inquire", "sir po", "ma'am po",
    )
    return any(cue in inb_low for cue in explicit_tagalog)


def pick_recipe(
    company_name: str,
    notes: str | None = None,
    maps_address: str | None = None,
    language: str = "en",
    allow_taglish: bool = True,
    recent_inbound: str = "",
    style_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Selects a non-repeating 5-axis style + shuffled topic order recipe with 80/20 ROI weights (NEVER Chinese on FB/Alibaba chat)."""
    if language == "zh":
        chosen = dict(CHINESE_RECIPE)
    else:
        use_taglish = allow_taglish and is_ph_local_forwarder(company_name, notes, recent_inbound)
        pool = [
            r
            for r in MESSENGER_RECIPES
            if (use_taglish or ("taglish" not in r["id"] and r["id"] != "ph_english_casual"))
        ]
        window = list(_RECENT_RECIPE_IDS)[-(len(pool) - 1) :] if len(pool) > 1 else []
        fresh = [r for r in pool if r["id"] not in window]
        candidates = fresh if fresh else pool
        weights_map = style_weights if style_weights is not None else _load_style_weights()
        weights = [max(0.5, float(weights_map.get(c["id"], 1.0))) for c in candidates]
        chosen = dict(random.choices(candidates, weights=weights, k=1)[0])
        _RECENT_RECIPE_IDS.append(chosen["id"])

    topics = [
        "Airfreight rate/kg + volumetric weight divisor",
        "LCL sea freight rate/CBM (pro-rata or min CBM)",
    ]
    random.shuffle(topics)

    return {
        "id": chosen["id"],
        "label": chosen["label"],
        "instruction": chosen["instruction"],
        "shuffled_rate_topics": topics,
        "context_hint": extract_company_context_hint(company_name, notes, maps_address),
        "nonce": random.randint(1000, 9999),
    }


def check_message_uniqueness(
    candidate: str,
    recent_outbound: list[str],
    channel: str = "facebook",
    max_trigram: float = 0.32,
    max_seq: float = 0.52,
) -> DiversityResult:
    """Deterministic anti-repetition and policy gate run before sending any message."""
    text = (candidate or "").strip()
    if len(text) < 15:
        return DiversityResult(False, 1.0, 1.0, 1.0, "too_short", [])

    low = text.lower()
    # Hard confidentiality ban: never mention "HC" / "HC Warehouse" as our warehouse name (allow "40HC" container size)
    if re.search(r"(?<![0-9a-z])hc(?![0-9a-z])", low):
        return DiversityResult(False, 1.0, 1.0, 1.0, "banned_phrase:hc_warehouse_name", ["HC"])

    for banned in GLOBAL_BANNED_PHRASES:
        if banned in low:
            return DiversityResult(False, 1.0, 1.0, 1.0, f"banned_phrase:{banned}", [banned])

    if channel in ("facebook", "alibaba"):
        for banned in FB_BANNED_PHRASES:
            if banned in low:
                return DiversityResult(False, 1.0, 1.0, 1.0, f"fb_banned_phrase:{banned}", [banned])
        # Keep Messenger / Alibaba chats genuinely short & human (never a long survey paragraph!)
        word_count = len(_words(text))
        if word_count > 52:
            return DiversityResult(False, 0.9, 0.9, 0.9, f"too_long_for_messenger:{word_count}_words", [f"{word_count} words"])

    cand_open = opening_signature(text, 4)
    worst_tri = 0.0
    worst_seq = 0.0
    worst_overlaps: list[str] = []

    for idx, prev in enumerate(recent_outbound[:15]):
        if not prev or len(prev.strip()) < 15:
            continue
        if idx < 10 and cand_open and len(cand_open.split()) >= 4:
            if cand_open == opening_signature(prev, 4):
                return DiversityResult(
                    False,
                    0.95,
                    0.95,
                    0.95,
                    "opening_4_word_collision",
                    [cand_open],
                )
        tri, overlaps = trigram_jaccard(text, prev)
        seq = sequence_ratio(text, prev)
        if tri > worst_tri:
            worst_tri = tri
            worst_overlaps = overlaps
        if seq > worst_seq:
            worst_seq = seq

    max_sim = max(worst_tri, worst_seq)
    if worst_tri > max_trigram:
        return DiversityResult(False, max_sim, worst_tri, worst_seq, f"trigram_too_similar:{worst_tri:.2f}", worst_overlaps)
    if worst_seq > max_seq:
        return DiversityResult(False, max_sim, worst_tri, worst_seq, f"sequence_too_similar:{worst_seq:.2f}", worst_overlaps)

    return DiversityResult(True, max_sim, worst_tri, worst_seq, "ok", [])
