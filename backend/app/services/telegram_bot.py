from typing import Any
import httpx
from app.models import AppSettings, Forwarder, Quote


async def send_telegram_message(settings: AppSettings, text: str) -> dict[str, Any]:
    token = (settings.telegram_bot_token or "").strip()
    chat_id = (settings.telegram_chat_id or "").strip()
    if not token or not chat_id:
        return {"ok": False, "error": "Telegram bot token or chat ID is not configured."}
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                return {"ok": True}
            return {"ok": False, "error": data.get("description", resp.text)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def send_telegram_document(
    settings: AppSettings,
    filename: str,
    content: bytes,
    caption: str = "",
) -> dict[str, Any]:
    """Sends a file (e.g., boss .xlsx comparison sheet) directly to Telegram."""
    token = (settings.telegram_bot_token or "").strip()
    chat_id = (settings.telegram_chat_id or "").strip()
    if not token or not chat_id:
        return {"ok": False, "error": "Telegram bot token or chat ID is not configured."}
    url = f"https://api.telegram.org/bot{token}/sendDocument"
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                url,
                data={"chat_id": chat_id, "caption": caption[:1024], "parse_mode": "HTML"},
                files={
                    "document": (
                        filename,
                        content,
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                return {"ok": True}
            return {"ok": False, "error": data.get("description", resp.text)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def notify_forwarder_completed(settings: AppSettings, forwarder: Forwarder, quote: Quote) -> dict[str, Any]:
    if not settings.telegram_enabled:
        return {"ok": False, "skipped": True}
    badge = "✅ Kumpleto & Pasado" if forwarder.state == "COMPLETE_QUALIFIED" else "📋 Kumpleto ang Quote (May Paalala)"
    cod_icon = {"yes": "🟢 Pwede COD", "negotiable": "🟡 Pag-uusapan", "no": "🔴 Walang COD"}.get(
        quote.cod_delivery_first_status, "⚪ Hindi pa sinabi"
    )
    ddp_icon = {"yes": "🟢 Oo (All-in DDP)", "no": "🔴 Hindi"}.get(
        quote.ddp_to_hc_status, "⚪ Hindi pa sinabi"
    )
    tape_icon = {"yes": "🟢 Libre", "paid": "🟡 May bayad", "no": "🔴 Wala"}.get(
        quote.fragile_tape_status, "⚪ Hindi pa sinabi"
    )
    insp_base = {
        "yes": "🟢 Libre (Included)",
        "paid": "🟡 May bayad (Papaquote)",
        "no": "🔴 Wala",
    }.get(quote.free_inspection_status, "⚪ Hindi pa sinabi")
    insp_notes = (getattr(quote, "free_inspection_notes", None) or "").strip()
    insp_icon = f"{insp_base} — {insp_notes}" if insp_notes else insp_base
    air_txt = f"{quote.air_currency or ''} {quote.air_rate_per_kg}/kg".strip() if quote.air_rate_per_kg else "Wala pa"
    lcl_txt = f"{quote.lcl_currency or ''} {quote.lcl_rate_per_cbm}/CBM".strip() if quote.lcl_rate_per_cbm else "Wala pa"
    lines = [
        f"<b>{badge} — {forwarder.company_name}</b>",
        f"✈️ <b>Airfreight:</b> {air_txt}",
        f"🚢 <b>Sea LCL:</b> {lcl_txt}",
        f"⏱ <b>Tagal ng Biyahe:</b> Sea {quote.lcl_transit_days or '—'} | Air {quote.air_transit_days or '—'}",
        f"📦 <b>DDP to Baesa QC:</b> {ddp_icon} | <b>COD:</b> {cod_icon}",
        f"🔍 <b>Cargo Inspection:</b> {insp_icon}",
        f"🏷 <b>Fragile Tape:</b> {tape_icon}",
        f"🏭 <b>China Warehouse:</b> {quote.china_warehouse_address or 'Wala pa'}",
        f"🏠 <b>PH Warehouse:</b> {quote.ph_warehouse_address or 'Wala pa'}",
        f"📞 <b>PH Contact:</b> {quote.ph_contact_person or 'Wala pa'} ({quote.ph_contact_number or '—'})",
    ]
    return await send_telegram_message(settings, "\n".join(lines))
