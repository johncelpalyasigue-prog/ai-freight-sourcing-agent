"""
Quote-only Facebook rate-card scan orchestration.

Reads a public FB rate-card image with vision OCR, parses quote fields through the same
extractor as inbound replies, fills ONLY empty quote fields (conflicts are reported, not
overwritten), unions detected service modes, and stores attachment/OCR metadata on the
forwarder. Never creates a Message, never changes Forwarder.state / fb_outreach_status, and
never triggers drafting or auto-reply.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSettings, Campaign, Forwarder, Quote
from app.services import vision_ocr
from app.services.llm_client import extract_reply_with_llm
from app.services.state_machine import get_or_create_quote, refresh_quote_metrics

MAX_STORED_ATTACHMENTS = 20
MAX_EXTRACTED_TEXT_CHARS = 12000

# Only rate/structured quote fields; no contact/warehouse/state workflow fields.
RATE_CARD_QUOTE_FIELDS = {
    "lcl_rate_per_cbm",
    "lcl_currency",
    "lcl_min_cbm",
    "lcl_pro_rata_status",
    "lcl_pro_rata_notes",
    "air_rate_per_kg",
    "air_currency",
    "air_volumetric_divisor",
    "air_notes",
    "fcl_20ft_rate",
    "fcl_40ft_rate",
    "fcl_40hq_rate",
    "fcl_demurrage_free_days",
    "fcl_notes",
    "containers_per_week",
    "lcl_transit_days",
    "air_transit_days",
}

_FCL_RATE_FIELDS = {
    "fcl_20ft_rate",
    "fcl_40ft_rate",
    "fcl_40hq_rate",
    "fcl_demurrage_free_days",
    "fcl_notes",
}

_NEGATED_FCL_RE = re.compile(
    r"\b(?:no|not|without|don'?t|do not|never)\s+(?:do\s+|offer\s+|handle\s+|provide\s+)?fcl\b"
    r"|fcl\s+(?:not\s+(?:available|offered|supported)|unavailable)"
    r"|不含整柜|不做整柜|无整柜|没有整柜",
    re.IGNORECASE,
)
_AIR_RE = re.compile(
    r"\bair\s*(?:freight|freight\s+rate|cargo|rate|shipment)?\b|空运|/kg\b|per\s+kg\b|php\s*/\s*kg",
    re.IGNORECASE,
)
_LCL_RE = re.compile(
    r"\blcl\b|拼箱|散货|/\s*cbm\b|per\s+cbm\b|cbm\b",
    re.IGNORECASE,
)
_FCL_RE = re.compile(
    r"\bfcl\b|整柜|货柜|集装箱|\b20\s*(?:ft|feet|gp|'|’|尺)\b|\b40\s*(?:ft|feet|gp|hq|hc|'|’|尺)\b|20尺|40尺",
    re.IGNORECASE,
)


def rate_card_scan_enabled() -> bool:
    import os

    return os.environ.get("FREIGHT_FB_RATE_CARD_SCAN", "0").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def detect_rate_card_modes(text: str) -> set[str]:
    """Detects Air/LCL/FCL markers on OCR text with a negation guard for FCL."""
    raw = text or ""
    cleaned = _NEGATED_FCL_RE.sub(" ", raw)
    modes: set[str] = set()
    if _AIR_RE.search(cleaned):
        modes.add("air")
    if _LCL_RE.search(cleaned):
        modes.add("lcl")
    if _FCL_RE.search(cleaned):
        modes.add("fcl")
    return modes


def _ordered_modes(modes: set[str]) -> list[str]:
    ordered = [m for m in ("air", "lcl", "fcl") if m in modes]
    ordered.extend(sorted(m for m in modes if m not in ("air", "lcl", "fcl")))
    return ordered


def union_service_modes(existing: str | None, detected: set[str]) -> str | None:
    modes = {p.strip().lower() for p in (existing or "").split(",") if p.strip()}
    modes |= {m for m in detected if m}
    ordered = _ordered_modes(modes)
    return ",".join(ordered) if ordered else None


def _load_attachments(fwd: Forwarder) -> list[dict[str, Any]]:
    raw = getattr(fwd, "attachments_json", None) or "[]"
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _append_attachment(fwd: Forwarder, entry: dict[str, Any]) -> None:
    entries = _load_attachments(fwd)
    entries.append(entry)
    entries = entries[-MAX_STORED_ATTACHMENTS:]
    fwd.attachments_json = json.dumps(entries, ensure_ascii=False)


def _norm_value(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip()).lower()


def _is_empty_quote_value(val: Any) -> bool:
    if val is None:
        return True
    text = str(val).strip()
    return not text or text.lower() in ("unknown", "n/a", "none")


def _flag_conflict(forwarder: Forwarder, quote: Quote, field: str, existing: Any, incoming: Any) -> None:
    marker = f"[rate-card conflict: {field}: kept '{existing}' vs OCR '{incoming}']"
    if field in _FCL_RATE_FIELDS:
        base = (quote.fcl_notes or "").strip()
        if marker not in base:
            quote.fcl_notes = (f"{base} | {marker}" if base else marker)[:2000]
    else:
        base = (forwarder.notes or "").strip()
        if marker not in base:
            forwarder.notes = (f"{base} | {marker}" if base else marker)[:4000]


def apply_rate_card_quote_updates(
    forwarder: Forwarder,
    quote: Quote,
    extraction: dict[str, Any],
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Fill empty quote fields only; returns (parsed_fields, conflicts)."""
    updates = extraction.get("quote_updates") or {}
    parsed: dict[str, str] = {}
    conflicts: list[dict[str, Any]] = []

    for key, raw_val in updates.items():
        if key not in RATE_CARD_QUOTE_FIELDS or raw_val is None:
            continue
        val = str(raw_val).strip()
        if not val:
            continue
        if key.endswith("_status") and val.lower() == "unknown":
            continue
        if key.endswith("_status"):
            val = val.lower()

        current = getattr(quote, key, None)
        if _is_empty_quote_value(current):
            setattr(quote, key, val)
            parsed[key] = val
        elif _norm_value(current) == _norm_value(val):
            continue
        else:
            conflicts.append({"field": key, "existing": str(current), "incoming": val})
            _flag_conflict(forwarder, quote, key, current, val)

    if parsed:
        refresh_quote_metrics(quote)
    return parsed, conflicts


async def scan_rate_card(
    db: AsyncSession,
    settings: AppSettings,
    forwarder: Forwarder,
    image_path: Path,
    saved_attachment: dict[str, Any],
    *,
    source_url: str | None = None,
    source_kind: str = "fb_page_photo",
    sha256: str | None = None,
) -> dict[str, Any]:
    """Runs vision OCR + quote-only parse. Caller commits the session."""
    filename = saved_attachment.get("filename") or image_path.name
    raw_bytes = b""
    try:
        raw_bytes = image_path.read_bytes()
    except OSError:
        pass
    digest = sha256 or (hashlib.sha256(raw_bytes).hexdigest() if raw_bytes else "")

    ocr = await vision_ocr.transcribe_rate_card_image_result(image_path, settings)
    ocr_ok = bool(ocr.get("ok"))
    reason = ocr.get("reason") or ("ok" if ocr_ok else "vision_error")
    extracted_text = (ocr.get("text") or "")[:MAX_EXTRACTED_TEXT_CHARS]

    entry = {
        "filename": filename,
        "path": str(saved_attachment.get("path") or image_path),
        "size_bytes": saved_attachment.get("size_bytes", len(raw_bytes)),
        "extracted_text": extracted_text,
        "source_kind": source_kind,
        "source_url": source_url,
        "ocr_model": ocr.get("model"),
        "ocr_ok": ocr_ok,
        "ocr_reason": reason,
        "sha256": digest,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }
    _append_attachment(forwarder, entry)

    parsed_fields: dict[str, str] = {}
    conflicts: list[dict[str, Any]] = []
    detected_modes: set[str] = set()

    if ocr_ok and extracted_text:
        detected_modes = detect_rate_card_modes(extracted_text)
        forwarder.service_modes = union_service_modes(forwarder.service_modes, detected_modes)
        quote = await get_or_create_quote(db, forwarder)

        campaign = None
        if forwarder.campaign_id is not None:
            c_res = await db.execute(select(Campaign).where(Campaign.id == forwarder.campaign_id))
            campaign = c_res.scalar_one_or_none()
        if campaign is None:
            c_res = await db.execute(select(Campaign).order_by(Campaign.id.asc()).limit(1))
            campaign = c_res.scalar_one_or_none()
        if campaign is not None:
            extraction = await extract_reply_with_llm(
                settings=settings,
                campaign=campaign,
                forwarder=forwarder,
                existing_quote=quote,
                reply_text="[Public Facebook rate card image scan]",
                attachment_text=extracted_text,
            )
            parsed_fields, conflicts = apply_rate_card_quote_updates(forwarder, quote, extraction)

    await db.commit()
    await db.refresh(forwarder)

    return {
        "ok": True,
        "ocr_ok": ocr_ok,
        "reason": reason,
        "extracted_text": extracted_text,
        "parsed_fields": parsed_fields,
        "service_modes": forwarder.service_modes,
        "conflicts": conflicts,
        "ocr_model": ocr.get("model"),
    }
