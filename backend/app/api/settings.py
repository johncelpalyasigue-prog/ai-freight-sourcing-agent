from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.config import DATA_DIR
from app.database import get_db
from app.models import Forwarder, ForwarderState
from app.schemas import (
    CampaignOut,
    ChannelModeRequest,
    DashboardStatsOut,
    SettingsOut,
    SettingsUpdate,
    TwoCaptchaSolveRequest,
)
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings
from app.services.email_engine import get_today_sent_count, poll_imap_replies, test_email_connection
from app.services.llm_client import test_llm_connection
from app.services.scheduler import process_outreach_queue_tick
from app.services.telegram_bot import send_telegram_message
from app.services.twocaptcha import (
    MAX_SOLVE_WAIT_SEC,
    TwoCaptchaError,
    solve_task,
    test_twocaptcha_connection,
)

router = APIRouter(prefix="/api", tags=["settings-and-controls"])
PAUSE_FLAG_FILE = DATA_DIR / "automation_paused.flag"
FB_PAUSE_FLAG_FILE = DATA_DIR / "fb_paused.flag"
ALIBABA_PAUSE_FLAG_FILE = DATA_DIR / "alibaba_paused.flag"


def _write_or_remove_flag(path: Path, active: bool, label: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if active:
            path.write_text(f"{label}\n", encoding="utf-8")
        elif path.exists():
            path.unlink()
    except Exception:
        pass


def _sync_pause_flag(paused: bool) -> None:
    """Keeps data/automation_paused.flag in sync with DB so Watchdog & FB/Alibaba scripts respect pause even offline."""
    _write_or_remove_flag(PAUSE_FLAG_FILE, paused, "paused")


def _sync_channel_flags(paused: bool, fb_enabled: bool, alibaba_enabled: bool) -> None:
    """Keeps master and per-channel offline pause flags in sync with DB settings."""
    _write_or_remove_flag(PAUSE_FLAG_FILE, paused, "paused")
    _write_or_remove_flag(FB_PAUSE_FLAG_FILE, not fb_enabled, "fb_paused")
    _write_or_remove_flag(ALIBABA_PAUSE_FLAG_FILE, not alibaba_enabled, "alibaba_paused")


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
        fb_enabled=bool(settings.fb_enabled),
        alibaba_enabled=bool(settings.alibaba_enabled),
        one_shot_outreach_only=bool(getattr(settings, "one_shot_outreach_only", True)),
        inbox_watcher_enabled=bool(getattr(settings, "inbox_watcher_enabled", False)),
        active_hours_start=int(getattr(settings, "active_hours_start", 9)),
        active_hours_end=int(getattr(settings, "active_hours_end", 20)),
        wa_outreach_enabled=bool(getattr(settings, "wa_outreach_enabled", False)),
        wa_daily_limit=int(getattr(settings, "wa_daily_limit", 12)),
        channel_mode=settings.channel_mode,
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
    if any(k in updates for k in ("automation_paused", "fb_enabled", "alibaba_enabled")):
        _sync_channel_flags(
            bool(settings.automation_paused),
            bool(settings.fb_enabled),
            bool(settings.alibaba_enabled),
        )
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


@router.post("/settings/test-twocaptcha")
async def api_test_twocaptcha(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    return await test_twocaptcha_connection(settings)


@router.post("/twocaptcha/solve")
async def api_twocaptcha_solve(payload: TwoCaptchaSolveRequest, db: AsyncSession = Depends(get_db)):
    """Solves a 2Captcha task with the stored key and returns the solution object.

    Scripts post page-derived task dicts here; the API key never leaves the backend.
    """
    settings = await get_or_create_settings(db)
    key = (getattr(settings, "twocaptcha_api_key", "") or "").strip()
    if not bool(getattr(settings, "twocaptcha_enabled", True)) or not key:
        return {
            "ok": False,
            "disabled": True,
            "solution": None,
            "error": "2Captcha auto-solver is disabled or API key is not set",
        }
    try:
        solution = await solve_task(key, payload.task, max_wait_sec=payload.timeout_sec or MAX_SOLVE_WAIT_SEC)
    except TwoCaptchaError as exc:
        return {
            "ok": False,
            "disabled": False,
            "solution": None,
            "error": str(exc),
            "code": exc.code,
            "error_code": exc.error_code,
        }
    return {"ok": True, "disabled": False, "solution": solution, "error": None}


@router.post("/scheduler/pause")
async def pause_automation(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    settings.automation_paused = True
    await db.commit()
    _sync_channel_flags(True, bool(settings.fb_enabled), bool(settings.alibaba_enabled))
    return {
        "automation_paused": True,
        "fb_enabled": bool(settings.fb_enabled),
        "alibaba_enabled": bool(settings.alibaba_enabled),
        "channel_mode": settings.channel_mode,
    }


@router.post("/scheduler/resume")
async def resume_automation(db: AsyncSession = Depends(get_db)):
    settings = await get_or_create_settings(db)
    settings.automation_paused = False
    if not settings.fb_enabled and not settings.alibaba_enabled:
        settings.fb_enabled = True
        settings.alibaba_enabled = True
    await db.commit()
    _sync_channel_flags(False, bool(settings.fb_enabled), bool(settings.alibaba_enabled))
    return {
        "automation_paused": False,
        "fb_enabled": bool(settings.fb_enabled),
        "alibaba_enabled": bool(settings.alibaba_enabled),
        "channel_mode": settings.channel_mode,
    }


@router.post("/scheduler/channel-mode")
async def set_channel_mode(payload: ChannelModeRequest, db: AsyncSession = Depends(get_db)):
    """Switch independently between 'both', 'fb_only', 'alibaba_only', and 'paused'."""
    settings = await get_or_create_settings(db)
    if payload.mode is not None:
        mode = payload.mode.strip().lower()
        if mode == "both":
            settings.automation_paused = False
            settings.fb_enabled = True
            settings.alibaba_enabled = True
        elif mode in ("fb_only", "fb", "facebook", "facebook_only"):
            settings.automation_paused = False
            settings.fb_enabled = True
            settings.alibaba_enabled = False
        elif mode in ("alibaba_only", "alibaba", "ali", "ali_only"):
            settings.automation_paused = False
            settings.fb_enabled = False
            settings.alibaba_enabled = True
        elif mode == "paused":
            settings.automation_paused = True
        else:
            raise HTTPException(status_code=400, detail=f"Invalid channel mode: {payload.mode}")
    else:
        if payload.fb_enabled is not None:
            settings.fb_enabled = bool(payload.fb_enabled)
        if payload.alibaba_enabled is not None:
            settings.alibaba_enabled = bool(payload.alibaba_enabled)
        if settings.fb_enabled or settings.alibaba_enabled:
            settings.automation_paused = False
        else:
            settings.automation_paused = True

    await db.commit()
    await db.refresh(settings)
    _sync_channel_flags(
        bool(settings.automation_paused),
        bool(settings.fb_enabled),
        bool(settings.alibaba_enabled),
    )
    return {
        "automation_paused": bool(settings.automation_paused),
        "fb_enabled": bool(settings.fb_enabled),
        "alibaba_enabled": bool(settings.alibaba_enabled),
        "channel_mode": settings.channel_mode,
    }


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
