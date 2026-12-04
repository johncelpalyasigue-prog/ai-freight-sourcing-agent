from datetime import datetime, timezone
from html import escape as html_escape
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.database import get_db
from app.models import Forwarder, ForwarderState
from app.services.bootstrap import get_or_create_settings
from app.services.exporter import generate_csv_bytes, generate_excel_bytes
from app.services.telegram_bot import send_telegram_document, send_telegram_message

router = APIRouter(prefix="/api/export", tags=["export"])


class TelegramAlertPayload(BaseModel):
    title: str
    detail: str


async def _load_sorted_forwarders(db: AsyncSession) -> list[Forwarder]:
    res = await db.execute(
        select(Forwarder).options(selectinload(Forwarder.quote), selectinload(Forwarder.messages))
    )
    items = list(res.scalars().all())
    items.sort(key=lambda f: (f.quote.compliance_score if f.quote else 0), reverse=True)
    return items


@router.get("/excel")
async def export_excel(db: AsyncSession = Depends(get_db)):
    items = await _load_sorted_forwarders(db)
    data = generate_excel_bytes(items)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="freight_forwarders_{stamp}.xlsx"'},
    )


@router.get("/csv")
async def export_csv(db: AsyncSession = Depends(get_db)):
    items = await _load_sorted_forwarders(db)
    data = generate_csv_bytes(items)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="freight_forwarders_{stamp}.csv"'},
    )


@router.post("/telegram-digest")
async def send_boss_telegram_digest(db: AsyncSession = Depends(get_db)):
    """Exports latest .xlsx comparison sheet and sends it + 1-screen summary directly to boss Telegram."""
    items = await _load_sorted_forwarders(db)
    settings = await get_or_create_settings(db)
    data = generate_excel_bytes(items)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    fname = f"freight_forwarders_{stamp}.xlsx"

    active_items = [f for f in items if f.state not in (ForwarderState.DISQUALIFIED_HARD, "DISQUALIFIED")]
    total = len(active_items)
    contacted = sum(1 for f in active_items if f.last_contacted_at is not None)
    replied = sum(1 for f in active_items if f.last_reply_at is not None)
    completed = sum(
        1 for f in active_items if f.state in (ForwarderState.COMPLETE_QUALIFIED, ForwarderState.COMPLETE_FLAGGED)
    )
    top3 = []
    for idx, f in enumerate(active_items[:3], start=1):
        q = f.quote
        air = f"{q.air_currency or ''} {q.air_rate_per_kg}/kg".strip() if (q and q.air_rate_per_kg) else "—"
        lcl = f"{q.lcl_currency or ''} {q.lcl_rate_per_cbm}/CBM".strip() if (q and q.lcl_rate_per_cbm) else "—"
        top3.append(f"{idx}. <b>{html_escape(f.company_name)}</b> — Air: {html_escape(air)} | Sea LCL: {html_escape(lcl)}")
    caption = (
        f"📊 <b>Daily Forwarder Update (Naka-attach ang Excel)</b>\n"
        f"• Active Forwarders: <b>{total}</b>\n"
        f"• Na-message na: <b>{contacted}</b> | Nag-reply na: <b>{replied}</b> | Kumpleto na: <b>{completed}</b>\n\n"
        f"🏆 <b>Top 3 Forwarders Ngayon:</b>\n" + ("\n".join(top3) if top3 else "• Wala pang quote ngayon.")
    )
    res = await send_telegram_document(settings, fname, data, caption=caption)
    return {"ok": res.get("ok", False), "filename": fname, "summary": caption, "detail": res}


@router.post("/telegram-alert")
async def send_instant_telegram_alert(payload: TelegramAlertPayload, db: AsyncSession = Depends(get_db)):
    """Sends an instant operational / NEEDS_HUMAN / safety alert to boss Telegram."""
    settings = await get_or_create_settings(db)
    msg = f"<b>⚠️ {html_escape(payload.title)}</b>\n{html_escape(payload.detail)}"
    res = await send_telegram_message(settings, msg)
    return {"ok": res.get("ok", False), "detail": res}
