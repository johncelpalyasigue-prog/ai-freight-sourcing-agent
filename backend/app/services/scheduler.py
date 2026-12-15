from datetime import datetime, timedelta, timezone
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.models import Forwarder, ForwarderState
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings
from app.services.email_engine import get_today_sent_count, poll_imap_replies, send_email_message
from app.services.llm_client import generate_contextual_reply_with_llm
from app.services.state_machine import (
    check_forwarder_can_contact,
    get_or_create_quote,
    refresh_quote_metrics,
    send_initial_email_outreach,
)

scheduler = AsyncIOScheduler()


async def process_outreach_queue_tick() -> dict[str, int]:
    """Sends at most 1 queued outbound email per tick (provides natural 2-3 min spacing) respecting daily cap & pause."""
    sent = 0
    followups_sent = 0
    async with AsyncSessionLocal() as db:
        settings = await get_or_create_settings(db)
        if settings.automation_paused:
            return {"sent": 0, "followups_sent": 0}

        today_count = await get_today_sent_count(db)
        if today_count >= settings.daily_email_limit:
            return {"sent": 0, "followups_sent": 0}

        campaign = await get_or_create_active_campaign(db)

        # 1. Pick next queued initial outreach lead
        q_res = await db.execute(
            select(Forwarder)
            .where(
                Forwarder.state == ForwarderState.OUTREACH_QUEUED,
                Forwarder.primary_email.is_not(None),
            )
            .order_by(Forwarder.created_at.asc())
            .limit(1)
        )
        lead = q_res.scalar_one_or_none()
        if lead is not None:
            gate = await check_forwarder_can_contact(db, lead)
            if not gate["can_contact"]:
                lead.state = (
                    ForwarderState.DISQUALIFIED_HARD
                    if gate["reason"] == "rejected_non_freight"
                    else ForwarderState.INITIAL_SENT
                )
                lead.next_followup_at = None
                await db.commit()
                return {"sent": 0, "followups_sent": 0}
            try:
                await send_initial_email_outreach(db, settings, campaign, lead)
                sent += 1
                return {"sent": sent, "followups_sent": 0}
            except Exception:
                return {"sent": 0, "followups_sent": 0}

        # 2. Check due follow-ups for non-responsive leads (disabled in one-shot outreach mode)
        if getattr(settings, "one_shot_outreach_only", True):
            return {"sent": sent, "followups_sent": 0}
        now = datetime.now(timezone.utc)
        f_res = await db.execute(
            select(Forwarder)
            .where(
                Forwarder.state.in_(
                    [
                        ForwarderState.INITIAL_SENT,
                        ForwarderState.PARTIAL_QUOTE_FOLLOWUP,
                        ForwarderState.REQUESTING_WAREHOUSE_DETAILS,
                    ]
                ),
                Forwarder.primary_email.is_not(None),
                Forwarder.next_followup_at.is_not(None),
                Forwarder.next_followup_at <= now,
            )
            .order_by(Forwarder.next_followup_at.asc())
            .limit(1)
        )
        due = f_res.scalar_one_or_none()
        if due is not None:
            if due.follow_up_count >= settings.max_followups:
                due.state = ForwarderState.UNRESPONSIVE
                due.next_followup_at = None
                await db.commit()
                return {"sent": 0, "followups_sent": 0}

            quote = await get_or_create_quote(db, due)
            _, _, m1, m2 = refresh_quote_metrics(quote)
            stage = "stage2_warehouse" if due.state == ForwarderState.REQUESTING_WAREHOUSE_DETAILS else "stage1_missing"
            missing = m2 if stage == "stage2_warehouse" else m1
            body = await generate_contextual_reply_with_llm(
                settings=settings,
                campaign=campaign,
                forwarder=due,
                stage=stage,
                missing_fields=missing,
                language=due.detected_language or "bilingual",
            )
            subj = due.email_thread_subject or f"Follow-up: China-PH Freight Quote ({campaign.product_name})"
            if not subj.lower().startswith("re:"):
                subj = f"Re: {subj}"
            try:
                await send_email_message(
                    db=db,
                    settings=settings,
                    forwarder=due,
                    subject=subj,
                    body=body,
                    in_reply_to=due.last_email_message_id,
                )
                due.follow_up_count += 1
                due.next_followup_at = now + timedelta(hours=settings.followup_delay_hours)
                await db.commit()
                followups_sent += 1
            except Exception:
                pass

    return {"sent": sent, "followups_sent": followups_sent}


async def poll_inbox_tick() -> int:
    async with AsyncSessionLocal() as db:
        settings = await get_or_create_settings(db)
        if settings.automation_paused or not getattr(settings, "inbox_watcher_enabled", False):
            return 0
        return await poll_imap_replies(db, settings)


def start_scheduler() -> None:
    if scheduler.running:
        return
    scheduler.add_job(
        process_outreach_queue_tick,
        trigger="interval",
        minutes=2,
        jitter=45,
        id="outreach_queue_job",
        replace_existing=True,
    )
    scheduler.add_job(
        poll_inbox_tick,
        trigger="interval",
        minutes=5,
        id="imap_poll_job",
        replace_existing=True,
    )
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
