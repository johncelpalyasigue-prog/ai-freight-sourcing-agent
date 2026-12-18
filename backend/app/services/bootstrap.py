from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import env_settings
from app.models import AppSettings, Campaign


async def get_or_create_settings(db: AsyncSession) -> AppSettings:
    result = await db.execute(select(AppSettings).where(AppSettings.id == 1))
    settings = result.scalar_one_or_none()
    if settings is None:
        settings = AppSettings(
            id=1,
            llm_base_url=env_settings.llm_base_url,
            llm_api_key=env_settings.llm_api_key,
            llm_model=env_settings.llm_model,
            smtp_host=env_settings.smtp_host,
            smtp_port=env_settings.smtp_port,
            smtp_use_tls=env_settings.smtp_use_tls,
            imap_host=env_settings.imap_host,
            imap_port=env_settings.imap_port,
            email_address=env_settings.email_address,
            email_password=env_settings.email_password,
            sender_name=env_settings.sender_name,
            telegram_bot_token=env_settings.telegram_bot_token,
            telegram_chat_id=env_settings.telegram_chat_id,
            telegram_enabled=env_settings.telegram_enabled,
            search_provider=env_settings.search_provider,
            search_api_key=env_settings.search_api_key,
            twocaptcha_api_key=env_settings.twocaptcha_api_key,
            twocaptcha_enabled=env_settings.twocaptcha_enabled,
            automation_paused=env_settings.automation_paused,
            fb_enabled=env_settings.fb_enabled,
            alibaba_enabled=env_settings.alibaba_enabled,
            one_shot_outreach_only=env_settings.one_shot_outreach_only,
            inbox_watcher_enabled=env_settings.inbox_watcher_enabled,
            active_hours_start=env_settings.active_hours_start,
            active_hours_end=env_settings.active_hours_end,
            wa_outreach_enabled=env_settings.wa_outreach_enabled,
            wa_daily_limit=env_settings.wa_daily_limit,
            wa_min_delay_sec=env_settings.wa_min_delay_sec,
            wa_max_delay_sec=env_settings.wa_max_delay_sec,
            dry_run_mode=env_settings.dry_run_mode,
            daily_email_limit=env_settings.daily_email_limit,
            max_followups=env_settings.max_followups,
            followup_delay_hours=env_settings.followup_delay_hours,
            imap_poll_minutes=env_settings.imap_poll_minutes,
        )
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
        return settings

    # Backfill empty DB credentials from .env without overwriting user-configured UI values
    dirty = False
    for attr in (
        "llm_api_key",
        "llm_base_url",
        "llm_model",
        "telegram_bot_token",
        "telegram_chat_id",
        "email_address",
        "email_password",
        "twocaptcha_api_key",
    ):
        cur = (getattr(settings, attr, None) or "").strip()
        env_val = (getattr(env_settings, attr, None) or "").strip()
        if not cur and env_val:
            setattr(settings, attr, env_val)
            dirty = True
    if not settings.telegram_enabled and env_settings.telegram_enabled and (settings.telegram_bot_token or "").strip():
        settings.telegram_enabled = True
        dirty = True
    if dirty:
        await db.commit()
        await db.refresh(settings)
    return settings


async def get_or_create_active_campaign(db: AsyncSession) -> Campaign:
    result = await db.execute(select(Campaign).where(Campaign.is_active.is_(True)).limit(1))
    campaign = result.scalar_one_or_none()
    if campaign is None:
        result_any = await db.execute(select(Campaign).limit(1))
        campaign = result_any.scalar_one_or_none()
    if campaign is None:
        campaign = Campaign(
            name="China to PH Lighting Fixtures DDP",
            is_active=True,
            product_name="Lighting fixtures",
            product_specs="No brand (unbranded), no chemicals, no batteries, no liquid substances",
            china_origin_notes=(
                "China supplier will deliver goods to your China warehouse; "
                "your company ships DDP to your Philippines warehouse and delivers to our warehouse in Baesa, Quezon City."
            ),
            preferred_china_hubs="Guangzhou, Foshan, Zhongshan (Guzhen), Shenzhen, Yiwu",
            ph_destination_name="Our warehouse in Baesa, Quezon City",
            ph_destination_address="Baesa, Quezon City, Philippines",
            shipping_modes="LCL Sea Freight & Airfreight",
            terms_ddp=True,
            terms_cod=True,
        )
        db.add(campaign)
        await db.commit()
        await db.refresh(campaign)
    return campaign
