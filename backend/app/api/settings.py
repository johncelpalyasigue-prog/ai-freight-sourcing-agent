from pathlib import Path
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.database import get_db
from app.models import Forwarder, ForwarderState
from app.schemas import CampaignOut, DashboardStatsOut, SettingsOut, SettingsUpdate
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings
from app.services.email_engine import get_today_sent_count, poll_imap_replies, test_email_connection
from app.services.llm_client import test_llm_connection
from app.services.scheduler import process_outreach_queue_tick
from app.services.telegram_bot import send_telegram_message

router = APIRouter(prefix="/api", tags=["settings-and-controls"])
PAUSE_FLAG_FILE = Path(__file__).resolve().parents[3] / "data" / "automation_paused.flag"


def _sync_pause_flag(paused: bool) -> None:
    """Keeps data/automation_paused.flag in sync with DB so Watchdog & FB/Alibaba scripts respect pause even offline."""
    try:
        PAUSE_FLAG_FILE.parent.mkdir(parents=True, exist_ok=True)
        if paused:
            PAUSE_FLAG_FILE.write_text("paused\n", encoding="utf-8")
        elif PAUSE_FLAG_FILE.exists():
            PAUSE_FLAG_FILE.unlink()
    except Exception:
        pass


@router.get("/dashboard/stats", response_model=DashboardStatsOut)
async def get_dashboard_stats(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    campaign = await get_or_create_active_campaign(db)
    res = await db.execute(select(Forwarder).options(selectinload(Forwarder.quote)))
    forwarders = list(res.scalars().all())

    by_state: dict[str, int] = {}
    scores: list[int] = []
    complete_count = 0
    cod_count = 0

    for f in forwarders:
        by_state[f.state] = by_state.get(f.state, 0) + 1
        if f.state in (ForwarderState.COMPLETE_QUALIFIED, ForwarderState.COMPLETE_FLAGGED):
            complete_count += 1
        if f.quote:
            if f.quote.compliance_score > 0:
                scores.append(f.quote.compliance_score)
            if f.quote.cod_delivery_first_status == "yes":
                cod_count += 1

    avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0
    sent_today = await get_today_sent_count(db)

    return DashboardStatsOut(
        total_forwarders=len(forwarders),
        by_state=by_state,
        emails_sent_today=sent_today,
        daily_email_limit=settings.daily_email_limit,
        automation_paused=settings.automation_paused,
        dry_run_mode=settings.dry_run_mode,
        avg_compliance_score=avg_score,
        complete_count=complete_count,
        cod_accepted_count=cod_count,
        active_campaign=CampaignOut.model_validate(campaign),
    )


@router.get("/settings", response_model=SettingsOut)
async def get_settings(db: AsyncSession = Depends(get_db)):
    return await get_or_create_settings(db)


@router.patch("/settings", response_model=SettingsOut)
async def update_settings(payload: SettingsUpdate, db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(settings, k, v)
    await db.commit()
    await db.refresh(settings)
    if "automation_paused" in updates:
        _sync_pause_flag(bool(settings.automation_paused))
    return settings


@router.post("/settings/test-llm")
async def api_test_llm(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    return await test_llm_connection(settings)


@router.post("/settings/test-email")
async def api_test_email(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    return await test_email_connection(settings)


@router.post("/settings/test-telegram")
async def api_test_telegram(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    return await send_telegram_message(
        settings,
        "<b>✅ Freight Forwarder Automation Agent Connected!</b>\nTelegram alerts for qualified China-to-PH forwarder quotes are active.",
    )


@router.post("/scheduler/pause")
async def pause_automation(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    settings.automation_paused = True
    await db.commit()
    _sync_pause_flag(True)
    return {"automation_paused": True}


@router.post("/scheduler/resume")
async def resume_automation(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    settings.automation_paused = False
    await db.commit()
    _sync_pause_flag(False)
    return {"automation_paused": False}


@router.post("/scheduler/poll-now")
async def poll_now(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    replies_processed = await poll_imap_replies(db, settings)
    queue_result = await process_outreach_queue_tick()
    return {
        "replies_processed": replies_processed,
        "outreach_sent": queue_result["sent"],
        "followups_sent": queue_result["followups_sent"],
    }
