import csv
import io
import json
from typing import Sequence
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import inspect as sa_inspect
from app.models import Forwarder, ForwarderState

FILL_HEADER = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
FONT_HEADER = Font(color="FFFFFF", bold=True, size=10)
FILL_GREEN = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
FILL_YELLOW = PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid")
FILL_RED = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

EXPORT_COLUMNS = [
    "Company Name",
    "Source Channel",
    "Status",
    "Compliance Score",
    "Google Rating",
    "Verified Maps Address",
    "Email",
    "Phone",
    "WhatsApp",
    "Viber",
    "WeChat",
    "Telegram",
    "LCL Rate / CBM",
    "LCL vs 7K Target",
    "Min CBM",
    "Pro-Rata",
    "Airfreight Rate / kg",
    "Air Vol Divisor",
    "FCL 20ft Rate",
    "FCL 40ft / 40HQ Rate",
    "Containers / Week",
    "LCL Transit Days",
    "Air Transit Days",
    "Cargo Inspection",
    "Fragile Tape",
    "DDP to Baesa QC",
    "COD (Delivery First)",
    "China Warehouse Address",
    "China Contact",
    "PH Warehouse Address",
    "PH Contact Person",
    "PH Contact Number",
    "AI Summary (EN)",
    "Quote Evidence / Source",
    "Website",
]

CONTACTS_EXPORT_COLUMNS = [
    "Company Name",
    "Source Channel",
    "Status",
    "WhatsApp",
    "Viber",
    "Phone / Mobile",
    "WeChat",
    "Email",
    "Airfreight Rate / kg",
    "LCL Rate / CBM",
    "Page / Store URL",
]

COL_FLAG_MAP = {
    EXPORT_COLUMNS.index("LCL vs 7K Target") + 1: "lcl_price_target",
    EXPORT_COLUMNS.index("Pro-Rata") + 1: "lcl_pro_rata",
    EXPORT_COLUMNS.index("Cargo Inspection") + 1: "free_inspection",
    EXPORT_COLUMNS.index("Fragile Tape") + 1: "fragile_tape",
    EXPORT_COLUMNS.index("DDP to Baesa QC") + 1: "ddp",
    EXPORT_COLUMNS.index("COD (Delivery First)") + 1: "cod",
}


def _extract_quote_evidence(fwd: Forwarder) -> str:
    """Builds a concise audit trail (attached rate-card filenames + latest inbound quote snippet)."""
    try:
        state = sa_inspect(fwd)
        if "messages" in state.unloaded:
            return ""
        msgs = list(fwd.messages or [])
    except Exception:
        msgs = list(getattr(fwd, "messages", None) or [])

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
        parts.append(f"Latest reply: \"{snippet}\"")
    return " | ".join(parts)


def _format_lcl_target(flags: dict[str, str], q) -> str:
    if not q or not getattr(q, "lcl_rate_per_cbm", None):
        return ""
    f = flags.get("lcl_price_target")
    if f == "green":
        return "<= PHP 7,000 Target (OK)"
    if f == "yellow":
        return "Near 7K Target (Negotiate)"
    if f == "red":
        return "Over PHP 7,000 Target (High)"
    return ""


def _format_inspection(q) -> str:
    if not q:
        return "unknown"
    status = (getattr(q, "free_inspection_status", None) or "unknown").lower()
    notes = (getattr(q, "free_inspection_notes", None) or "").strip()
    if status == "yes":
        return f"Free (Included){' — ' + notes if notes else ''}"
    if status == "paid":
        return f"Paid — Quote Fee{' (' + notes + ')' if notes else ''}"
    if status == "no":
        return f"No{' — ' + notes if notes else ''}"
    return "unknown"


def _row_values(fwd: Forwarder) -> tuple[list[str], dict[str, str]]:
    q = fwd.quote
    flags = json.loads(q.flags_json) if (q and q.flags_json) else {}
    phones = json.loads(fwd.phone_numbers_json) if fwd.phone_numbers_json else []
    rating_str = (
        f"{fwd.google_rating:.1f} ({fwd.google_reviews_count or 0} reviews)"
        if fwd.google_rating is not None
        else ""
    )
    vals = [
        fwd.company_name,
        fwd.source or "",
        fwd.state,
        str(q.compliance_score if q else 0),
        rating_str,
        fwd.maps_address or "",
        fwd.primary_email or "",
        ", ".join(phones[:3]) if phones else "",
        fwd.whatsapp_number or "",
        getattr(fwd, "viber_number", None) or "",
        fwd.wechat_id or "",
        fwd.telegram_handle or "",
        (f"{q.lcl_currency or ''} {q.lcl_rate_per_cbm}".strip() if (q and q.lcl_rate_per_cbm) else ""),
        _format_lcl_target(flags, q),
        (q.lcl_min_cbm or "") if q else "",
        (q.lcl_pro_rata_status or "unknown") if q else "unknown",
        (q.air_rate_per_kg or "") if q else "",
        (q.air_volumetric_divisor or "") if q else "",
        (q.fcl_20ft_rate or "") if q else "",
        " / ".join(x for x in [(q.fcl_40ft_rate or ""), (q.fcl_40hq_rate or "")] if x) if q else "",
        (q.containers_per_week or "") if q else "",
        (q.lcl_transit_days or "") if q else "",
        (q.air_transit_days or "") if q else "",
        _format_inspection(q),
        (q.fragile_tape_status or "unknown") if q else "unknown",
        (q.ddp_to_hc_status or "unknown") if q else "unknown",
        (q.cod_delivery_first_status or "unknown") if q else "unknown",
        (q.china_warehouse_address or "") if q else "",
        f"{q.china_contact_person or ''} {q.china_contact_number or ''}".strip() if q else "",
        (q.ph_warehouse_address or "") if q else "",
        (q.ph_contact_person or "") if q else "",
        (q.ph_contact_number or "") if q else "",
        (q.ai_summary_en or "") if q else "",
        _extract_quote_evidence(fwd),
        fwd.website_url or "",
    ]
    return vals, flags


def _flag_fill(flag: str | None) -> PatternFill | None:
    if flag == "green":
        return FILL_GREEN
    if flag == "yellow":
        return FILL_YELLOW
    if flag == "red":
        return FILL_RED
    return None


def _populate_sheet(ws, rows: Sequence[Forwarder]) -> None:
    ws.append(EXPORT_COLUMNS)
    for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = FILL_HEADER
        cell.font = FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row_idx, fwd in enumerate(rows, start=2):
        vals, flags = _row_values(fwd)
        ws.append(vals)
        for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
            c = ws.cell(row=row_idx, column=col_idx)
            c.alignment = Alignment(vertical="top", wrap_text=True)
            flag_key = COL_FLAG_MAP.get(col_idx)
            if flag_key:
                fill = _flag_fill(flags.get(flag_key))
                if fill:
                    c.fill = fill

    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions

    for col in ws.columns:
        max_len = 12
        col_letter = col[0].column_letter
        for cell in col:
            val_len = len(str(cell.value or ""))
            if val_len > max_len:
                max_len = val_len
        ws.column_dimensions[col_letter].width = min(max_len + 4, 44)


def _is_excluded(fwd: Forwarder) -> bool:
    return fwd.state in (ForwarderState.DISQUALIFIED_HARD, "DISQUALIFIED")


def _populate_contacts_sheet(ws, rows: Sequence[Forwarder]) -> None:
    ws.append(CONTACTS_EXPORT_COLUMNS)
    for col_idx in range(1, len(CONTACTS_EXPORT_COLUMNS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = FILL_HEADER
        cell.font = FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for fwd in rows:
        phones = json.loads(fwd.phone_numbers_json) if getattr(fwd, "phone_numbers_json", None) else []
        wa = getattr(fwd, "whatsapp_number", None) or ""
        viber = getattr(fwd, "viber_number", None) or ""
        wechat = getattr(fwd, "wechat_id", None) or ""
        email = getattr(fwd, "primary_email", None) or ""
        if not (wa or viber or phones or wechat or email):
            continue
        q = getattr(fwd, "quote", None)
        ws.append(
            [
                fwd.company_name,
                fwd.source or "",
                fwd.state,
                wa,
                viber,
                ", ".join(phones[:3]),
                wechat,
                email,
                (q.air_rate_per_kg or "") if q else "",
                (f"{q.lcl_currency or ''} {q.lcl_rate_per_cbm}".strip() if (q and q.lcl_rate_per_cbm) else ""),
                fwd.website_url or "",
            ]
        )
        r_idx = ws.max_row
        for c_idx in range(1, len(CONTACTS_EXPORT_COLUMNS) + 1):
            ws.cell(row=r_idx, column=c_idx).alignment = Alignment(vertical="top", wrap_text=True)

    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    for col in ws.columns:
        max_len = 12
        col_letter = col[0].column_letter
        for cell in col:
            val_len = len(str(cell.value or ""))
            if val_len > max_len:
                max_len = val_len
        ws.column_dimensions[col_letter].width = min(max_len + 4, 44)


def generate_excel_bytes(forwarders: Sequence[Forwarder]) -> bytes:
    wb = openpyxl.Workbook()
    active = [f for f in forwarders if not _is_excluded(f)]
    excluded = [f for f in forwarders if _is_excluded(f)]

    ws_active = wb.active
    ws_active.title = "Active Forwarder Comparison"
    _populate_sheet(ws_active, active)

    ws_contacts = wb.create_sheet(title="Contacts Ready (WA & Viber)")
    _populate_contacts_sheet(ws_contacts, active)

    if excluded:
        ws_excl = wb.create_sheet(title="Excluded or Disqualified")
        _populate_sheet(ws_excl, excluded)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_csv_bytes(forwarders: Sequence[Forwarder]) -> bytes:
    active = [f for f in forwarders if not _is_excluded(f)]
    rows = active if active else list(forwarders)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_COLUMNS)
    for fwd in rows:
        vals, _ = _row_values(fwd)
        writer.writerow(vals)
    return buf.getvalue().encode("utf-8-sig")
