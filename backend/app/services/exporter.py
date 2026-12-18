"""
Executive-Grade Excel (.xlsx) & CSV Exporter for FreightAgent PH (Air + LCL Only).

Workbook structure:
  1. Executive Overview          — KPI summary cards (live Excel formulas), Platform & Outreach breakdown,
                                   Color Legend, and Top Quoted Air+LCL Shortlist.
  2. Active Forwarder Comparison — Color-grouped section banners, clickable Page/Store & Direct Chat links,
                                   Deterministic FB Chat Proof & WhatsApp Status badges, Direct Contacts
                                   (WA/Viber/Phone/WeChat/Email), Air & LCL Quotes, Warehouses, Evidence.
  3. Contacts Ready (WA & Viber) — Actionable outreach sheet sorted by WA/Viber availability with clickable
                                   wa.me & viber:// links and live FB/WA status badges.
  4. Excluded or Disqualified    — Compact audit log of rejected/off-lane/non-forwarder leads.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from typing import Any, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import inspect as sa_inspect

from app.api.serializers import infer_platform
from app.models import Forwarder, ForwarderState

# ---- Visual Palette (Executive Slate / Teal / Semantic Badges) ----
FONT_FAMILY = "Segoe UI"

FILL_TITLE = PatternFill("solid", fgColor="0F172A")
FILL_SUBTITLE = PatternFill("solid", fgColor="1E293B")
FILL_ZEBRA = PatternFill("solid", fgColor="F8FAFC")
FILL_WHITE = PatternFill("solid", fgColor="FFFFFF")
FILL_KPI_BG = PatternFill("solid", fgColor="F1F5F9")

# Section group colors (Row 2 banner + Row 3 column header)
GRP_LEAD_FILL = PatternFill("solid", fgColor="1E293B")
GRP_PROOF_FILL = PatternFill("solid", fgColor="3730A3")
GRP_CONTACT_FILL = PatternFill("solid", fgColor="0F766E")
GRP_QUOTE_FILL = PatternFill("solid", fgColor="9A3412")
GRP_TERMS_FILL = PatternFill("solid", fgColor="334155")
GRP_EVIDENCE_FILL = PatternFill("solid", fgColor="475569")

SUB_LEAD_FILL = PatternFill("solid", fgColor="334155")
SUB_PROOF_FILL = PatternFill("solid", fgColor="4338CA")
SUB_CONTACT_FILL = PatternFill("solid", fgColor="115E59")
SUB_QUOTE_FILL = PatternFill("solid", fgColor="B45309")
SUB_TERMS_FILL = PatternFill("solid", fgColor="475569")
SUB_EVIDENCE_FILL = PatternFill("solid", fgColor="64748B")

# Semantic badge fills & fonts
FILL_GREEN = PatternFill("solid", fgColor="DCFCE7")
FONT_GREEN = Font(name=FONT_FAMILY, size=10, bold=True, color="166534")

FILL_YELLOW = PatternFill("solid", fgColor="FEF9C3")
FONT_YELLOW = Font(name=FONT_FAMILY, size=10, bold=True, color="854D0E")

FILL_RED = PatternFill("solid", fgColor="FEE2E2")
FONT_RED = Font(name=FONT_FAMILY, size=10, bold=True, color="991B1B")

FILL_BLUE = PatternFill("solid", fgColor="DBEAFE")
FONT_BLUE = Font(name=FONT_FAMILY, size=10, bold=True, color="1E40AF")

FILL_ORANGE = PatternFill("solid", fgColor="FFEDD5")
FONT_ORANGE = Font(name=FONT_FAMILY, size=10, bold=True, color="9A3412")

FILL_TEAL = PatternFill("solid", fgColor="CCFBF1")
FONT_TEAL = Font(name=FONT_FAMILY, size=10, bold=True, color="115E59")

FILL_MUTED = PatternFill("solid", fgColor="F1F5F9")
FONT_MUTED = Font(name=FONT_FAMILY, size=10, color="475569")

FONT_TITLE = Font(name=FONT_FAMILY, size=14, bold=True, color="FFFFFF")
FONT_SUBTITLE = Font(name=FONT_FAMILY, size=9, italic=True, color="CBD5E1")
FONT_GROUP = Font(name=FONT_FAMILY, size=10, bold=True, color="FFFFFF")
FONT_HEADER = Font(name=FONT_FAMILY, size=10, bold=True, color="FFFFFF")
FONT_BODY = Font(name=FONT_FAMILY, size=10, color="0F172A")
FONT_COMPANY = Font(name=FONT_FAMILY, size=10, bold=True, color="0F172A")
FONT_LINK = Font(name=FONT_FAMILY, size=10, underline="single", color="1D4ED8")
FONT_KPI_LABEL = Font(name=FONT_FAMILY, size=9, bold=True, color="475569")
FONT_KPI_VAL = Font(name=FONT_FAMILY, size=18, bold=True, color="0F172A")

THIN_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)
HEADER_BORDER = Border(
    left=Side(style="thin", color="94A3B8"),
    right=Side(style="thin", color="94A3B8"),
    top=Side(style="thin", color="94A3B8"),
    bottom=Side(style="medium", color="0F172A"),
)
KPI_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="medium", color="0F766E"),
    bottom=Side(style="thin", color="CBD5E1"),
)

# ---- Active Forwarder Comparison Column Spec (grouped, Air + LCL focus) ----
# Tuple: (Header, SectionGroup, GroupFill, SubFill, Width)
ACTIVE_COL_SPECS: list[tuple[str, str, PatternFill, PatternFill, int]] = [
    ("Company Name", "LEAD & DIRECT LINKS", GRP_LEAD_FILL, SUB_LEAD_FILL, 30),
    ("Platform", "LEAD & DIRECT LINKS", GRP_LEAD_FILL, SUB_LEAD_FILL, 13),
    ("Service Modes", "LEAD & DIRECT LINKS", GRP_LEAD_FILL, SUB_LEAD_FILL, 16),
    ("Pipeline Stage", "LEAD & DIRECT LINKS", GRP_LEAD_FILL, SUB_LEAD_FILL, 22),
    ("Direct Page / Store Link", "LEAD & DIRECT LINKS", GRP_LEAD_FILL, SUB_LEAD_FILL, 24),
    ("Direct Chat Link", "LEAD & DIRECT LINKS", GRP_LEAD_FILL, SUB_LEAD_FILL, 20),
    ("FB Chat Status", "OUTREACH PROOF (ZERO GUESSWORK)", GRP_PROOF_FILL, SUB_PROOF_FILL, 22),
    ("FB Exact Proof / Reason", "OUTREACH PROOF (ZERO GUESSWORK)", GRP_PROOF_FILL, SUB_PROOF_FILL, 36),
    ("WA Status", "OUTREACH PROOF (ZERO GUESSWORK)", GRP_PROOF_FILL, SUB_PROOF_FILL, 17),
    ("WhatsApp", "DIRECT CONTACTS", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 18),
    ("Viber", "DIRECT CONTACTS", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 18),
    ("Phone / Mobile", "DIRECT CONTACTS", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 20),
    ("WeChat", "DIRECT CONTACTS", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 16),
    ("Email", "DIRECT CONTACTS", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 26),
    ("Score", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 9),
    ("Air Rate / kg", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 15),
    ("Air Vol Divisor", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 14),
    ("Air Transit", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 13),
    ("LCL Rate / CBM", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 22),
    ("LCL vs 7K Target", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 22),
    ("Min CBM", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 11),
    ("Pro-Rata", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 12),
    ("LCL Transit", "AIR & LCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 13),
    ("FCL 20ft Rate", "FCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 18),
    ("FCL 40ft Rate", "FCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 18),
    ("FCL 40HQ Rate", "FCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 18),
    ("FCL Free Days", "FCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 14),
    ("FCL Notes", "FCL QUOTES (DDP)", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 32),
    ("DDP to Baesa QC", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 15),
    ("COD", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 12),
    ("Cargo Inspection", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 24),
    ("Fragile Tape", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 13),
    ("China Warehouse", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 32),
    ("China Contact", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 22),
    ("PH Warehouse", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 30),
    ("PH Contact", "TERMS & WAREHOUSES", GRP_TERMS_FILL, SUB_TERMS_FILL, 22),
    ("AI Summary (EN)", "EVIDENCE & NOTES", GRP_EVIDENCE_FILL, SUB_EVIDENCE_FILL, 40),
    ("Quote Evidence / Source", "EVIDENCE & NOTES", GRP_EVIDENCE_FILL, SUB_EVIDENCE_FILL, 38),
]

EXPORT_COLUMNS: list[str] = [s[0] for s in ACTIVE_COL_SPECS]

CONTACTS_COL_SPECS: list[tuple[str, str, PatternFill, PatternFill, int]] = [
    ("Company Name", "LEAD IDENTITY", GRP_LEAD_FILL, SUB_LEAD_FILL, 30),
    ("Platform", "LEAD IDENTITY", GRP_LEAD_FILL, SUB_LEAD_FILL, 13),
    ("FB Chat Status", "OUTREACH STATUS", GRP_PROOF_FILL, SUB_PROOF_FILL, 21),
    ("WA Status", "OUTREACH STATUS", GRP_PROOF_FILL, SUB_PROOF_FILL, 16),
    ("WhatsApp", "DIRECT CHANNELS (CLICK TO CHAT)", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 19),
    ("Viber", "DIRECT CHANNELS (CLICK TO CHAT)", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 19),
    ("Phone / Mobile", "DIRECT CHANNELS (CLICK TO CHAT)", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 22),
    ("WeChat", "DIRECT CHANNELS (CLICK TO CHAT)", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 16),
    ("Email", "DIRECT CHANNELS (CLICK TO CHAT)", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 26),
    ("Air Rate / kg", "QUOTED RATES", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 15),
    ("LCL Rate / CBM", "QUOTED RATES", GRP_QUOTE_FILL, SUB_QUOTE_FILL, 22),
    ("Direct Page / Store Link", "DIRECT LINK", GRP_LEAD_FILL, SUB_LEAD_FILL, 24),
]

CONTACTS_EXPORT_COLUMNS: list[str] = [s[0] for s in CONTACTS_COL_SPECS]

EXCLUDED_COL_SPECS: list[tuple[str, str, PatternFill, PatternFill, int]] = [
    ("Company Name", "EXCLUDED LEAD", GRP_LEAD_FILL, SUB_LEAD_FILL, 34),
    ("Platform", "EXCLUDED LEAD", GRP_LEAD_FILL, SUB_LEAD_FILL, 13),
    ("Status", "EXCLUDED LEAD", GRP_LEAD_FILL, SUB_LEAD_FILL, 20),
    ("Direct Page / Store Link", "EXCLUDED LEAD", GRP_LEAD_FILL, SUB_LEAD_FILL, 28),
    ("WhatsApp", "CONTACTS ON FILE", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 18),
    ("Viber", "CONTACTS ON FILE", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 18),
    ("Phone / Mobile", "CONTACTS ON FILE", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 20),
    ("Email", "CONTACTS ON FILE", GRP_CONTACT_FILL, SUB_CONTACT_FILL, 26),
    ("Exclusion Reason / Audit Notes", "AUDIT TRAIL", GRP_EVIDENCE_FILL, SUB_EVIDENCE_FILL, 52),
]

_FB_PROFILE_ID_RE = re.compile(r"(?:profile\.php\?id=|facebook\.com/|messages/t/)(\d{8,20})", re.IGNORECASE)


def _digits_only(raw: str | None) -> str:
    return re.sub(r"\D", "", str(raw or ""))


def _safe_messages(fwd: Forwarder) -> list[Any]:
    try:
        state = sa_inspect(fwd)
        if "messages" in state.unloaded:
            return []
        return list(fwd.messages or [])
    except Exception:
        return list(getattr(fwd, "messages", None) or [])


def _extract_quote_evidence(fwd: Forwarder) -> str:
    msgs = _safe_messages(fwd)
    inbound = [m for m in msgs if getattr(m, "direction", "") == "inbound"]
    if not inbound:
        return ""
    attachments: list[str] = []
    for m in inbound:
        raw_att = getattr(m, "attachments_json", None) or "[]"
        try:
            for item in json.loads(raw_att):
                fn = (item.get("filename") or "").strip()
                if fn and fn not in attachments:
                    attachments.append(fn)
        except Exception:
            pass
    latest = inbound[-1]
    snippet = (getattr(latest, "body_english", None) or getattr(latest, "body_original", None) or "").strip()
    snippet = " ".join(snippet.split())[:180]
    parts: list[str] = []
    if attachments:
        parts.append(f"Files: {', '.join(attachments[:3])}")
    if snippet:
        parts.append(f'Latest reply: "{snippet}"')
    return " | ".join(parts)


def _format_lcl_target(flags: dict[str, str], q) -> str:
    if not q or not getattr(q, "lcl_rate_per_cbm", None):
        return ""
    f = flags.get("lcl_price_target")
    if f == "green":
        return "<= PHP 7,000 (Target Hit)"
    if f == "yellow":
        return "Near 7K (Negotiate)"
    if f == "red":
        return "Over PHP 7,000 (High)"
    return ""


def _format_inspection(q) -> str:
    if not q:
        return "unknown"
    status = (getattr(q, "free_inspection_status", None) or "unknown").lower()
    notes = (getattr(q, "free_inspection_notes", None) or "").strip()
    if status == "yes":
        return f"Free (Included){' — ' + notes if notes else ''}"
    if status == "paid":
        return f"Paid{' (' + notes + ')' if notes else ''}"
    if status == "no":
        return f"No{' — ' + notes if notes else ''}"
    return "unknown"


def _human_fb_status(fwd: Forwarder, platform: str) -> tuple[str, str]:
    """Returns (display_status, exact_reason) strictly from recorded proof fields or DB messages."""
    if platform != "Facebook":
        return f"N/A ({platform})", f"Lead sourced on {platform} (not Facebook)"

    raw_status = (getattr(fwd, "fb_outreach_status", None) or "").strip().upper()
    raw_reason = (getattr(fwd, "fb_outreach_reason", None) or "").strip()

    msgs = _safe_messages(fwd)
    fb_outs = [m for m in msgs if getattr(m, "channel", "") == "facebook" and getattr(m, "direction", "") == "outbound"]

    if not raw_status:
        if fb_outs:
            raw_status = "SENT_VERIFIED"
            raw_reason = raw_reason or f"{len(fb_outs)} outbound Messenger message(s) logged in DB"
        elif "[already_contacted:" in (getattr(fwd, "notes", None) or "").lower():
            raw_status = "ALREADY_IN_MESSENGER"
            raw_reason = raw_reason or "Existing workmate Messenger thread (protected)"
        elif not (fwd.website_url or "").strip() or "/groups/" in (fwd.website_url or "").lower():
            raw_status = "NO_FB_PAGE_URL"
            raw_reason = raw_reason or "Group post only / no direct FB Page URL"
        else:
            raw_status = "NOT_ATTEMPTED_YET"
            raw_reason = raw_reason or "Queued — FB chatter has not visited this page yet"

    label_map = {
        "SENT_VERIFIED": "Sent Verified",
        "ALREADY_IN_MESSENGER": "Already in Messenger",
        "NO_MESSAGE_BUTTON": "No Message Button",
        "NON_FRIEND_RESTRICTED": "FB Restricted",
        "PAGE_UNAVAILABLE": "Page Unavailable",
        "NO_FB_PAGE_URL": "No FB Page URL",
        "NOT_ATTEMPTED_YET": "Not Attempted Yet",
    }
    return label_map.get(raw_status, raw_status), raw_reason


def _human_wa_status(fwd: Forwarder) -> str:
    ws = (getattr(fwd, "wa_status", None) or "").strip().lower()
    if ws == "sent":
        return "WA Sent"
    if ws == "not_on_whatsapp":
        return "Not on WA"
    if ws == "already_chatted":
        return "Already Chatted"
    if ws == "failed":
        return "WA Failed"
    has_num = bool(
        (getattr(fwd, "whatsapp_number", None) or "").strip()
        or (getattr(fwd, "viber_number", None) or "").strip()
        or (getattr(fwd, "phone_numbers_json", None) not in (None, "", "[]"))
    )
    return "Pending WA" if has_num else "No Number"


def _build_direct_chat_link(fwd: Forwarder, platform: str) -> tuple[str, str | None]:
    """Returns (display_text, hyperlink_url) for 1-click manual outreach."""
    wa = (getattr(fwd, "whatsapp_number", None) or "").strip()
    if wa and len(_digits_only(wa)) >= 10:
        return "Chat on WhatsApp", f"https://wa.me/{_digits_only(wa)}"
    viber = (getattr(fwd, "viber_number", None) or "").strip()
    if viber and len(_digits_only(viber)) >= 10:
        return "Open in Viber", f"viber://chat?number=%2B{_digits_only(viber)}"
    if platform == "Facebook":
        tid = (getattr(fwd, "fb_thread_id", None) or getattr(fwd, "fb_page_id", None) or "").strip()
        if not tid and fwd.website_url:
            m = _FB_PROFILE_ID_RE.search(fwd.website_url)
            if m:
                tid = m.group(1)
        if tid:
            return "Open Messenger", f"https://www.facebook.com/messages/t/{tid}"
    if fwd.website_url and platform == "Alibaba":
        return "Open Alibaba Store", fwd.website_url
    return "", None


def _page_link_label(url: str | None, platform: str) -> str:
    if not url:
        return ""
    if platform == "Facebook":
        if "/groups/" in url.lower():
            return "Open FB Group Post"
        return "Open Facebook Page"
    if platform == "Alibaba":
        return "Open Alibaba Store"
    return "Open Website"


def _row_values(fwd: Forwarder) -> tuple[list[Any], dict[str, Any]]:
    q = getattr(fwd, "quote", None)
    flags = json.loads(q.flags_json) if (q and getattr(q, "flags_json", None)) else {}
    phones = json.loads(fwd.phone_numbers_json) if getattr(fwd, "phone_numbers_json", None) else []
    platform = infer_platform(fwd.website_url, fwd.source, getattr(fwd, "notes", None))
    fb_status, fb_reason = _human_fb_status(fwd, platform)
    wa_status = _human_wa_status(fwd)
    chat_label, chat_url = _build_direct_chat_link(fwd, platform)
    page_url = (fwd.website_url or "").strip() or None
    page_label = _page_link_label(page_url, platform)

    ph_contact = " ".join(
        x for x in [getattr(q, "ph_contact_person", None) or "", getattr(q, "ph_contact_number", None) or ""] if x
    ).strip() if q else ""
    cn_contact = " ".join(
        x for x in [getattr(q, "china_contact_person", None) or "", getattr(q, "china_contact_number", None) or ""] if x
    ).strip() if q else ""

    score_val = int(q.compliance_score) if (q and q.compliance_score is not None) else 0
    vals = [
        fwd.company_name,
        platform,
        (getattr(fwd, "service_modes", None) or "").strip(),
        fwd.state,
        page_label if page_url else "",
        chat_label,
        fb_status,
        fb_reason,
        wa_status,
        getattr(fwd, "whatsapp_number", None) or "",
        getattr(fwd, "viber_number", None) or "",
        ", ".join(phones[:3]) if phones else "",
        getattr(fwd, "wechat_id", None) or "",
        fwd.primary_email or "",
        score_val,
        (f"{getattr(q, 'air_currency', None) or ''} {q.air_rate_per_kg}".strip() if (q and getattr(q, "air_rate_per_kg", None)) else ""),
        (q.air_volumetric_divisor or "") if q else "",
        (q.air_transit_days or "") if q else "",
        (f"{q.lcl_currency or ''} {q.lcl_rate_per_cbm}".strip() if (q and q.lcl_rate_per_cbm) else ""),
        _format_lcl_target(flags, q),
        (q.lcl_min_cbm or "") if q else "",
        (q.lcl_pro_rata_status or "unknown") if q else "unknown",
        (q.lcl_transit_days or "") if q else "",
        (getattr(q, "fcl_20ft_rate", None) or "") if q else "",
        (getattr(q, "fcl_40ft_rate", None) or "") if q else "",
        (getattr(q, "fcl_40hq_rate", None) or "") if q else "",
        (getattr(q, "fcl_demurrage_free_days", None) or "") if q else "",
        (getattr(q, "fcl_notes", None) or "") if q else "",
        (q.ddp_to_hc_status or "unknown") if q else "unknown",
        (q.cod_delivery_first_status or "unknown") if q else "unknown",
        _format_inspection(q),
        (q.fragile_tape_status or "unknown") if q else "unknown",
        (q.china_warehouse_address or "") if q else "",
        cn_contact,
        (q.ph_warehouse_address or "") if q else "",
        ph_contact,
        (q.ai_summary_en or "") if q else "",
        _extract_quote_evidence(fwd),
    ]
    meta = {
        "flags": flags,
        "platform": platform,
        "fb_status": fb_status,
        "wa_status": wa_status,
        "page_url": page_url,
        "chat_url": chat_url,
        "score": score_val,
        "wa_number": getattr(fwd, "whatsapp_number", None) or "",
        "viber_number": getattr(fwd, "viber_number", None) or "",
    }
    return vals, meta


def _write_grouped_header(
    ws,
    title: str,
    subtitle: str,
    col_specs: list[tuple[str, str, PatternFill, PatternFill, int]],
) -> None:
    total_cols = len(col_specs)
    last_col = get_column_letter(total_cols)

    # Row 1: Title Banner
    ws.merge_cells(f"A1:{last_col}1")
    c1 = ws["A1"]
    c1.value = f"{title}   |   {subtitle}"
    c1.fill = FILL_TITLE
    c1.font = FONT_TITLE
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    # Row 2: Merged Section Group Banners
    ws.row_dimensions[2].height = 22
    col_idx = 1
    while col_idx <= total_cols:
        grp_name = col_specs[col_idx - 1][1]
        grp_fill = col_specs[col_idx - 1][2]
        end_idx = col_idx
        while end_idx < total_cols and col_specs[end_idx][1] == grp_name:
            end_idx += 1
        if end_idx > col_idx:
            ws.merge_cells(start_row=2, start_column=col_idx, end_row=2, end_column=end_idx)
        for ci in range(col_idx, end_idx + 1):
            cell = ws.cell(row=2, column=ci)
            cell.fill = grp_fill
            cell.border = HEADER_BORDER
        head_cell = ws.cell(row=2, column=col_idx, value=grp_name)
        head_cell.font = FONT_GROUP
        head_cell.alignment = Alignment(horizontal="center", vertical="center")
        col_idx = end_idx + 1

    # Row 3: Column Sub-Headers
    ws.row_dimensions[3].height = 28
    for ci, (col_name, _grp, _gfill, sub_fill, width) in enumerate(col_specs, start=1):
        cell = ws.cell(row=3, column=ci, value=col_name)
        cell.fill = sub_fill
        cell.font = FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = HEADER_BORDER
        ws.column_dimensions[get_column_letter(ci)].width = width


def _apply_platform_badge(cell, platform: str) -> None:
    if platform == "Facebook":
        cell.fill, cell.font = FILL_BLUE, FONT_BLUE
    elif platform == "Alibaba":
        cell.fill, cell.font = FILL_ORANGE, FONT_ORANGE
    elif platform == "Web":
        cell.fill, cell.font = FILL_TEAL, FONT_TEAL
    else:
        cell.fill, cell.font = FILL_MUTED, FONT_MUTED
    cell.alignment = Alignment(horizontal="center", vertical="top")


def _apply_fb_status_badge(cell, status_label: str) -> None:
    if status_label == "Sent Verified":
        cell.fill, cell.font = FILL_GREEN, FONT_GREEN
    elif status_label == "Already in Messenger":
        cell.fill, cell.font = FILL_BLUE, FONT_BLUE
    elif status_label in ("No Message Button", "FB Restricted", "Page Unavailable", "No FB Page URL"):
        cell.fill, cell.font = FILL_RED, FONT_RED
    elif status_label == "Not Attempted Yet":
        cell.fill, cell.font = FILL_YELLOW, FONT_YELLOW
    else:
        cell.fill, cell.font = FILL_MUTED, FONT_MUTED
    cell.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)


def _apply_wa_status_badge(cell, wa_status: str) -> None:
    if wa_status == "WA Sent":
        cell.fill, cell.font = FILL_GREEN, FONT_GREEN
    elif wa_status == "Already Chatted":
        cell.fill, cell.font = FILL_BLUE, FONT_BLUE
    elif wa_status in ("Not on WA", "WA Failed"):
        cell.fill, cell.font = FILL_RED, FONT_RED
    elif wa_status == "Pending WA":
        cell.fill, cell.font = FILL_YELLOW, FONT_YELLOW
    else:
        cell.fill, cell.font = FILL_MUTED, FONT_MUTED
    cell.alignment = Alignment(horizontal="center", vertical="top")


def _apply_flag_style(cell, flag: str | None) -> None:
    if flag == "green":
        cell.fill, cell.font = FILL_GREEN, FONT_GREEN
    elif flag == "yellow":
        cell.fill, cell.font = FILL_YELLOW, FONT_YELLOW
    elif flag == "red":
        cell.fill, cell.font = FILL_RED, FONT_RED


def _sort_active_forwarders(rows: Sequence[Forwarder]) -> list[Forwarder]:
    def _key(f: Forwarder):
        q = getattr(f, "quote", None)
        score = int(q.compliance_score) if (q and q.compliance_score is not None) else 0
        has_rates = 1 if (q and (q.air_rate_per_kg or q.lcl_rate_per_cbm)) else 0
        has_contact = 1 if (getattr(f, "whatsapp_number", None) or getattr(f, "viber_number", None)) else 0
        return (-score, -has_rates, -has_contact, (f.company_name or "").lower())

    return sorted(rows, key=_key)


def _configure_print_and_view(ws, freeze_cell: str, filter_row: int, total_cols: int, total_rows: int) -> None:
    ws.freeze_panes = freeze_cell
    ws.views.sheetView[0].showGridLines = True
    if total_rows >= filter_row:
        ws.auto_filter.ref = f"A{filter_row}:{get_column_letter(total_cols)}{total_rows}"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _populate_active_sheet(ws, rows: Sequence[Forwarder], stamp: str) -> None:
    ws.sheet_properties.tabColor = "0F766E"
    sorted_rows = _sort_active_forwarders(rows)
    _write_grouped_header(
        ws,
        "ACTIVE FORWARDER COMPARISON (AIR + LCL DDP)",
        f"Generated {stamp} · Click blue links to open pages/chats directly — no manual FB search needed",
        ACTIVE_COL_SPECS,
    )

    col_idx_map = {name: i + 1 for i, name in enumerate(EXPORT_COLUMNS)}
    flag_cols = {
        col_idx_map["LCL vs 7K Target"]: "lcl_price_target",
        col_idx_map["Pro-Rata"]: "lcl_pro_rata",
        col_idx_map["DDP to Baesa QC"]: "ddp",
        col_idx_map["COD"]: "cod",
        col_idx_map["Cargo Inspection"]: "free_inspection",
        col_idx_map["Fragile Tape"]: "fragile_tape",
    }

    for idx, fwd in enumerate(sorted_rows):
        r_idx = 4 + idx
        vals, meta = _row_values(fwd)
        row_fill = FILL_WHITE if idx % 2 == 0 else FILL_ZEBRA

        for c_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=r_idx, column=c_idx, value=val)
            c.font = FONT_COMPANY if c_idx == 1 else FONT_BODY
            c.fill = row_fill
            c.border = THIN_BORDER
            c.alignment = Alignment(vertical="top", wrap_text=True)

        # Clickable links
        if meta["page_url"]:
            pc = ws.cell(row=r_idx, column=col_idx_map["Direct Page / Store Link"])
            pc.hyperlink = meta["page_url"]
            pc.font = FONT_LINK
        if meta["chat_url"]:
            cc = ws.cell(row=r_idx, column=col_idx_map["Direct Chat Link"])
            cc.hyperlink = meta["chat_url"]
            cc.font = FONT_LINK
        if meta["wa_number"] and len(_digits_only(meta["wa_number"])) >= 10:
            wc = ws.cell(row=r_idx, column=col_idx_map["WhatsApp"])
            wc.hyperlink = f"https://wa.me/{_digits_only(meta['wa_number'])}"
            wc.font = FONT_LINK
        if meta["viber_number"] and len(_digits_only(meta["viber_number"])) >= 10:
            vc = ws.cell(row=r_idx, column=col_idx_map["Viber"])
            vc.hyperlink = f"viber://chat?number=%2B{_digits_only(meta['viber_number'])}"
            vc.font = FONT_LINK

        # Semantic badges
        _apply_platform_badge(ws.cell(row=r_idx, column=col_idx_map["Platform"]), meta["platform"])
        _apply_fb_status_badge(ws.cell(row=r_idx, column=col_idx_map["FB Chat Status"]), meta["fb_status"])
        _apply_wa_status_badge(ws.cell(row=r_idx, column=col_idx_map["WA Status"]), meta["wa_status"])

        score_cell = ws.cell(row=r_idx, column=col_idx_map["Score"])
        score_cell.alignment = Alignment(horizontal="center", vertical="top")
        if meta["score"] >= 70:
            score_cell.fill, score_cell.font = FILL_GREEN, FONT_GREEN
        elif meta["score"] >= 40:
            score_cell.fill, score_cell.font = FILL_YELLOW, FONT_YELLOW

        for fc_idx, flag_key in flag_cols.items():
            _apply_flag_style(ws.cell(row=r_idx, column=fc_idx), meta["flags"].get(flag_key))

        ws.row_dimensions[r_idx].height = 28

    _configure_print_and_view(ws, "B4", 3, len(EXPORT_COLUMNS), max(3, 3 + len(sorted_rows)))


def _populate_contacts_sheet(ws, rows: Sequence[Forwarder], stamp: str) -> None:
    ws.sheet_properties.tabColor = "15803D"
    _write_grouped_header(
        ws,
        "CONTACTS READY — WHATSAPP, VIBER & DIRECT OUTREACH LIST",
        f"Generated {stamp} · Sorted with WhatsApp & Viber leads first · Click any blue number to chat immediately",
        CONTACTS_COL_SPECS,
    )

    actionable: list[tuple[int, Forwarder]] = []
    for fwd in rows:
        phones = json.loads(fwd.phone_numbers_json) if getattr(fwd, "phone_numbers_json", None) else []
        wa = (getattr(fwd, "whatsapp_number", None) or "").strip()
        viber = (getattr(fwd, "viber_number", None) or "").strip()
        wechat = (getattr(fwd, "wechat_id", None) or "").strip()
        email = (fwd.primary_email or "").strip()
        if not (wa or viber or phones or wechat or email):
            continue
        priority = (4 if wa else 0) + (3 if viber else 0) + (2 if phones else 0) + (1 if wechat else 0)
        actionable.append((priority, fwd))

    actionable.sort(key=lambda pair: (-pair[0], (pair[1].company_name or "").lower()))

    for idx, (_prio, fwd) in enumerate(actionable):
        r_idx = 4 + idx
        phones = json.loads(fwd.phone_numbers_json) if getattr(fwd, "phone_numbers_json", None) else []
        wa = (getattr(fwd, "whatsapp_number", None) or "").strip()
        viber = (getattr(fwd, "viber_number", None) or "").strip()
        wechat = (getattr(fwd, "wechat_id", None) or "").strip()
        email = (fwd.primary_email or "").strip()
        platform = infer_platform(fwd.website_url, fwd.source, getattr(fwd, "notes", None))
        fb_status, _ = _human_fb_status(fwd, platform)
        wa_status = _human_wa_status(fwd)
        q = getattr(fwd, "quote", None)
        page_url = (fwd.website_url or "").strip() or None
        page_label = _page_link_label(page_url, platform)

        vals = [
            fwd.company_name,
            platform,
            fb_status,
            wa_status,
            wa,
            viber,
            ", ".join(phones[:3]),
            wechat,
            email,
            (f"{getattr(q, 'air_currency', None) or ''} {q.air_rate_per_kg}".strip() if (q and getattr(q, "air_rate_per_kg", None)) else ""),
            (f"{q.lcl_currency or ''} {q.lcl_rate_per_cbm}".strip() if (q and q.lcl_rate_per_cbm) else ""),
            page_label if page_url else "",
        ]
        row_fill = FILL_WHITE if idx % 2 == 0 else FILL_ZEBRA
        for c_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=r_idx, column=c_idx, value=val)
            c.font = FONT_COMPANY if c_idx == 1 else FONT_BODY
            c.fill = row_fill
            c.border = THIN_BORDER
            c.alignment = Alignment(vertical="top", wrap_text=True)

        _apply_platform_badge(ws.cell(row=r_idx, column=2), platform)
        _apply_fb_status_badge(ws.cell(row=r_idx, column=3), fb_status)
        _apply_wa_status_badge(ws.cell(row=r_idx, column=4), wa_status)

        if wa and len(_digits_only(wa)) >= 10:
            wc = ws.cell(row=r_idx, column=5)
            wc.hyperlink = f"https://wa.me/{_digits_only(wa)}"
            wc.font = FONT_LINK
        if viber and len(_digits_only(viber)) >= 10:
            vc = ws.cell(row=r_idx, column=6)
            vc.hyperlink = f"viber://chat?number=%2B{_digits_only(viber)}"
            vc.font = FONT_LINK
        if page_url:
            pc = ws.cell(row=r_idx, column=12)
            pc.hyperlink = page_url
            pc.font = FONT_LINK
        ws.row_dimensions[r_idx].height = 24

    _configure_print_and_view(ws, "B4", 3, len(CONTACTS_EXPORT_COLUMNS), max(3, 3 + len(actionable)))


def _populate_excluded_sheet(ws, rows: Sequence[Forwarder], stamp: str) -> None:
    ws.sheet_properties.tabColor = "9F1239"
    _write_grouped_header(
        ws,
        "EXCLUDED OR DISQUALIFIED LEADS (AUDIT TRAIL)",
        f"Generated {stamp} · Automatically skipped by Air+LCL / China-to-PH filters",
        EXCLUDED_COL_SPECS,
    )
    for idx, fwd in enumerate(rows):
        r_idx = 4 + idx
        phones = json.loads(fwd.phone_numbers_json) if getattr(fwd, "phone_numbers_json", None) else []
        platform = infer_platform(fwd.website_url, fwd.source, getattr(fwd, "notes", None))
        page_url = (fwd.website_url or "").strip() or None
        q = getattr(fwd, "quote", None)
        reason = (q.ai_summary_en if (q and q.ai_summary_en) else "") or (getattr(fwd, "notes", None) or "")
        vals = [
            fwd.company_name,
            platform,
            fwd.state,
            _page_link_label(page_url, platform) if page_url else "",
            getattr(fwd, "whatsapp_number", None) or "",
            getattr(fwd, "viber_number", None) or "",
            ", ".join(phones[:3]),
            fwd.primary_email or "",
            reason[:320],
        ]
        row_fill = FILL_WHITE if idx % 2 == 0 else FILL_ZEBRA
        for c_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=r_idx, column=c_idx, value=val)
            c.font = FONT_COMPANY if c_idx == 1 else FONT_BODY
            c.fill = row_fill
            c.border = THIN_BORDER
            c.alignment = Alignment(vertical="top", wrap_text=True)
        _apply_platform_badge(ws.cell(row=r_idx, column=2), platform)
        if page_url:
            pc = ws.cell(row=r_idx, column=4)
            pc.hyperlink = page_url
            pc.font = FONT_LINK
        ws.row_dimensions[r_idx].height = 24

    _configure_print_and_view(ws, "B4", 3, len(EXCLUDED_COL_SPECS), max(3, 3 + len(rows)))


def _populate_executive_overview(
    ws,
    active: Sequence[Forwarder],
    excluded: Sequence[Forwarder],
    stamp: str,
) -> None:
    ws.sheet_properties.tabColor = "0F172A"
    ws.views.sheetView[0].showGridLines = False

    # Column widths tailored for clean executive layout (A..H)
    widths = {"A": 30, "B": 16, "C": 18, "D": 20, "E": 18, "F": 18, "G": 20, "H": 24}
    for col_l, w in widths.items():
        ws.column_dimensions[col_l].width = w

    # Hero Banner
    ws.merge_cells("A1:H1")
    ws["A1"] = "FREIGHTAGENT PH — AIR & LCL FORWARDER SOURCING REPORT"
    ws["A1"].fill = FILL_TITLE
    ws["A1"].font = Font(name=FONT_FAMILY, size=16, bold=True, color="FFFFFF")
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 34

    ws.merge_cells("A2:H2")
    ws["A2"] = f"China → Baesa, Quezon City (DDP · Air Freight + LCL Sea Only)  ·  Generated {stamp}  ·  Strict One-Shot Workmate-Safe Mode"
    ws["A2"].fill = FILL_SUBTITLE
    ws["A2"].font = FONT_SUBTITLE
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 20
    ws.row_dimensions[3].height = 10

    # Row 4-5: Live Formula KPI Cards (referencing 'Active Forwarder Comparison' rows 4..max)
    act_end = max(4, 3 + len(active))
    act_sheet = "'Active Forwarder Comparison'"
    kpis = [
        ("A", "B", "ACTIVE FORWARDERS", f'=COUNTA({act_sheet}!A4:A{act_end})' if active else 0),
        ("C", "D", "QUOTED (AIR OR LCL)", f'=COUNTIFS({act_sheet}!O4:O{act_end},"<>")+COUNTIFS({act_sheet}!O4:O{act_end},"", {act_sheet}!R4:R{act_end},"<>")' if active else 0),
        ("E", "F", "FB MESSAGED (PROVEN)", f'=COUNTIF({act_sheet}!F4:F{act_end},"Sent Verified")' if active else 0),
        ("G", "H", "WHATSAPP SENT / PENDING", f'=COUNTIF({act_sheet}!H4:H{act_end},"WA Sent")' if active else 0),
    ]
    ws.row_dimensions[4].height = 18
    ws.row_dimensions[5].height = 32
    for c_start, c_end, label, formula in kpis:
        ws.merge_cells(f"{c_start}4:{c_end}4")
        ws.merge_cells(f"{c_start}5:{c_end}5")
        lbl_cell = ws[f"{c_start}4"]
        lbl_cell.value = label
        lbl_cell.font = FONT_KPI_LABEL
        lbl_cell.fill = FILL_KPI_BG
        lbl_cell.alignment = Alignment(horizontal="center", vertical="center")

        val_cell = ws[f"{c_start}5"]
        val_cell.value = formula
        val_cell.font = FONT_KPI_VAL
        val_cell.fill = FILL_KPI_BG
        val_cell.alignment = Alignment(horizontal="center", vertical="center")
        val_cell.number_format = "#,##0"

        for r in (4, 5):
            for col_l in (c_start, c_end):
                ws[f"{col_l}{r}"].border = KPI_BORDER if r == 4 else THIN_BORDER

    ws.row_dimensions[6].height = 12

    # Section A (Rows 7..13): Platform Breakdown (A..C) + Status Legend (E..H)
    ws.merge_cells("A7:C7")
    ws["A7"] = "LEADS BY PLATFORM (WHY NOT ALL ARE ON FACEBOOK)"
    ws["A7"].fill = GRP_LEAD_FILL
    ws["A7"].font = FONT_GROUP
    ws["A7"].alignment = Alignment(horizontal="left", vertical="center", indent=1)

    ws.merge_cells("E7:H7")
    ws["E7"] = "HOW TO READ OUTREACH PROOF BADGES (ZERO GUESSING)"
    ws["E7"].fill = GRP_PROOF_FILL
    ws["E7"].font = FONT_GROUP
    ws["E7"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[7].height = 24

    for ci, h in enumerate(["Platform", "Active Count", "How to Contact"], start=1):
        c = ws.cell(row=8, column=ci, value=h)
        c.fill = SUB_LEAD_FILL
        c.font = FONT_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center")
    for ci, h in enumerate(["Status Badge", "Meaning / Action"], start=5):
        if ci == 6:
            ws.merge_cells("F8:H8")
        c = ws.cell(row=8, column=ci, value=h)
        c.fill = SUB_PROOF_FILL
        c.font = FONT_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[8].height = 22

    platform_rows = [
        ("Facebook", f'=COUNTIF({act_sheet}!B4:B{act_end},"Facebook")' if active else 0, "Click Direct Page/Messenger Link or use WhatsApp"),
        ("Alibaba", f'=COUNTIF({act_sheet}!B4:B{act_end},"Alibaba")' if active else 0, "Open Alibaba Store link (NOT on Facebook Search)"),
        ("Web", f'=COUNTIF({act_sheet}!B4:B{act_end},"Web")' if active else 0, "Email, WhatsApp, or Website link"),
        ("Manual", f'=COUNTIF({act_sheet}!B4:B{act_end},"Manual")' if active else 0, "Direct phone / WhatsApp / Viber"),
        ("Excluded / Disqualified", len(excluded), "See Tab 4 (off-lane or non-forwarder)"),
    ]
    legend_rows = [
        ("Sent Verified", "Bot confirmed sent bubble in Messenger DOM — thread exists in Chats", FILL_GREEN, FONT_GREEN),
        ("No Message Button", "Bot opened FB Page & saw NO Message button — contact via WA/Viber", FILL_RED, FONT_RED),
        ("FB Restricted", "Facebook blocked non-friend messaging — contact via WhatsApp/Viber", FILL_RED, FONT_RED),
        ("Not Attempted Yet", "Harvested lead waiting in queue — NOT in Messenger Chats yet", FILL_YELLOW, FONT_YELLOW),
        ("WA Sent", "Verified One-Shot Air+LCL inquiry delivered on WhatsApp Web", FILL_GREEN, FONT_GREEN),
    ]

    for idx in range(len(platform_rows)):
        r = 9 + idx
        ws.row_dimensions[r].height = 22
        p_name, p_formula, p_tip = platform_rows[idx]
        c1 = ws.cell(row=r, column=1, value=p_name)
        c2 = ws.cell(row=r, column=2, value=p_formula)
        c3 = ws.cell(row=r, column=3, value=p_tip)
        _apply_platform_badge(c1, p_name) if p_name in ("Facebook", "Alibaba", "Web", "Manual") else None
        if p_name not in ("Facebook", "Alibaba", "Web", "Manual"):
            c1.fill, c1.font = FILL_RED, FONT_RED
            c1.alignment = Alignment(horizontal="center", vertical="center")
        c2.font = FONT_COMPANY
        c2.alignment = Alignment(horizontal="center", vertical="center")
        c2.number_format = "#,##0"
        c3.font = FONT_BODY
        c3.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        for col_i in (1, 2, 3):
            ws.cell(row=r, column=col_i).border = THIN_BORDER

        l_badge, l_desc, l_fill, l_font = legend_rows[idx]
        ws.merge_cells(f"F{r}:H{r}")
        lc1 = ws.cell(row=r, column=5, value=l_badge)
        lc1.fill, lc1.font = l_fill, l_font
        lc1.alignment = Alignment(horizontal="center", vertical="center")
        lc1.border = THIN_BORDER
        lc2 = ws.cell(row=r, column=6, value=l_desc)
        lc2.font = FONT_BODY
        lc2.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        for col_i in (6, 7, 8):
            ws.cell(row=r, column=col_i).border = THIN_BORDER

    ws.row_dimensions[14].height = 14

    # Section B: Top 10 Quoted Air + LCL Shortlist
    ws.merge_cells("A15:H15")
    ws["A15"] = "TOP QUOTED AIR & LCL FORWARDERS (INSTANT SHORTLIST)"
    ws["A15"].fill = GRP_QUOTE_FILL
    ws["A15"].font = FONT_GROUP
    ws["A15"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[15].height = 24

    shortlist_headers = [
        "Company Name",
        "Platform",
        "Score",
        "Air Rate / kg",
        "LCL Rate / CBM",
        "WhatsApp",
        "Viber",
        "Direct Link",
    ]
    ws.row_dimensions[16].height = 22
    for ci, h in enumerate(shortlist_headers, start=1):
        c = ws.cell(row=16, column=ci, value=h)
        c.fill = SUB_QUOTE_FILL
        c.font = FONT_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = HEADER_BORDER

    quoted = [
        f
        for f in _sort_active_forwarders(active)
        if getattr(f, "quote", None) and (f.quote.air_rate_per_kg or f.quote.lcl_rate_per_cbm)
    ][:10]
    for idx, fwd in enumerate(quoted):
        r = 17 + idx
        ws.row_dimensions[r].height = 22
        q = fwd.quote
        platform = infer_platform(fwd.website_url, fwd.source, getattr(fwd, "notes", None))
        wa = (getattr(fwd, "whatsapp_number", None) or "").strip()
        viber = (getattr(fwd, "viber_number", None) or "").strip()
        page_url = (fwd.website_url or "").strip() or None
        row_vals = [
            fwd.company_name,
            platform,
            int(q.compliance_score or 0),
            (f"{getattr(q, 'air_currency', None) or ''} {q.air_rate_per_kg}".strip() if getattr(q, "air_rate_per_kg", None) else ""),
            (f"{q.lcl_currency or ''} {q.lcl_rate_per_cbm}".strip() if q.lcl_rate_per_cbm else ""),
            wa,
            viber,
            _page_link_label(page_url, platform) if page_url else "",
        ]
        rfill = FILL_WHITE if idx % 2 == 0 else FILL_ZEBRA
        for ci, val in enumerate(row_vals, start=1):
            c = ws.cell(row=r, column=ci, value=val)
            c.fill = rfill
            c.font = FONT_COMPANY if ci == 1 else FONT_BODY
            c.border = THIN_BORDER
            c.alignment = Alignment(horizontal="center" if ci in (2, 3) else "left", vertical="center", wrap_text=True)
        _apply_platform_badge(ws.cell(row=r, column=2), platform)
        if wa and len(_digits_only(wa)) >= 10:
            ws.cell(row=r, column=6).hyperlink = f"https://wa.me/{_digits_only(wa)}"
            ws.cell(row=r, column=6).font = FONT_LINK
        if viber and len(_digits_only(viber)) >= 10:
            ws.cell(row=r, column=7).hyperlink = f"viber://chat?number=%2B{_digits_only(viber)}"
            ws.cell(row=r, column=7).font = FONT_LINK
        if page_url:
            ws.cell(row=r, column=8).hyperlink = page_url
            ws.cell(row=r, column=8).font = FONT_LINK

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _is_excluded(fwd: Forwarder) -> bool:
    return fwd.state in (ForwarderState.DISQUALIFIED_HARD, "DISQUALIFIED")


def generate_excel_bytes(forwarders: Sequence[Forwarder]) -> bytes:
    wb = openpyxl.Workbook()
    wb.calculation.fullCalcOnLoad = True
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    active = [f for f in forwarders if not _is_excluded(f)]
    excluded = [f for f in forwarders if _is_excluded(f)]

    ws_overview = wb.active
    ws_overview.title = "Executive Overview"
    _populate_executive_overview(ws_overview, active, excluded, stamp)

    ws_active = wb.create_sheet(title="Active Forwarder Comparison")
    _populate_active_sheet(ws_active, active, stamp)

    ws_contacts = wb.create_sheet(title="Contacts Ready (WA & Viber)")
    _populate_contacts_sheet(ws_contacts, active, stamp)

    if excluded:
        ws_excl = wb.create_sheet(title="Excluded or Disqualified")
        _populate_excluded_sheet(ws_excl, excluded, stamp)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_csv_bytes(forwarders: Sequence[Forwarder]) -> bytes:
    active = [f for f in forwarders if not _is_excluded(f)]
    rows = _sort_active_forwarders(active if active else list(forwarders))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_COLUMNS)
    for fwd in rows:
        vals, meta = _row_values(fwd)
        # In plain CSV, emit actual raw URLs instead of hyperlink display labels
        if meta["page_url"]:
            vals[3] = meta["page_url"]
        if meta["chat_url"]:
            vals[4] = meta["chat_url"]
        writer.writerow(vals)
    return buf.getvalue().encode("utf-8-sig")
