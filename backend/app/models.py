from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ForwarderState:
    DISCOVERED = "DISCOVERED"
    CONTACT_EXTRACTED = "CONTACT_EXTRACTED"
    OUTREACH_QUEUED = "OUTREACH_QUEUED"
    ASSISTED_READY = "ASSISTED_READY"
    INITIAL_SENT = "INITIAL_SENT"
    PARTIAL_QUOTE_FOLLOWUP = "PARTIAL_QUOTE_FOLLOWUP"
    REQUESTING_WAREHOUSE_DETAILS = "REQUESTING_WAREHOUSE_DETAILS"
    COMPLETE_QUALIFIED = "COMPLETE_QUALIFIED"
    COMPLETE_FLAGGED = "COMPLETE_FLAGGED"
    UNRESPONSIVE = "UNRESPONSIVE"
    DISQUALIFIED_HARD = "DISQUALIFIED_HARD"


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), default="China to PH Lighting Fixtures DDP")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    product_name: Mapped[str] = mapped_column(String(200), default="Lighting fixtures")
    product_specs: Mapped[str] = mapped_column(
        Text,
        default="No brand (unbranded), no chemicals, no batteries, no liquid substances",
    )
    china_origin_notes: Mapped[str] = mapped_column(
        Text,
        default="China supplier will deliver goods to the forwarder's China warehouse; forwarder ships DDP to PH warehouse and delivers to our warehouse in Baesa, Quezon City.",
    )
    preferred_china_hubs: Mapped[str] = mapped_column(
        String(300),
        default="Guangzhou, Foshan, Zhongshan (Guzhen), Shenzhen, Yiwu",
    )
    ph_destination_name: Mapped[str] = mapped_column(String(200), default="Our warehouse in Baesa, Quezon City")
    ph_destination_address: Mapped[str] = mapped_column(
        String(400),
        default="Baesa, Quezon City, Philippines",
    )
    shipping_modes: Mapped[str] = mapped_column(
        String(150),
        default="LCL Sea Freight & Airfreight",
    )
    terms_ddp: Mapped[bool] = mapped_column(Boolean, default=True)
    terms_cod: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    forwarders: Mapped[list["Forwarder"]] = relationship(
        back_populates="campaign", cascade="all, delete-orphan"
    )


class Forwarder(Base):
    __tablename__ = "forwarders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(50), default="manual")
    primary_email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    secondary_emails_json: Mapped[str] = mapped_column(Text, default="[]")
    whatsapp_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    viber_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    wechat_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    telegram_handle: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone_numbers_json: Mapped[str] = mapped_column(Text, default="[]")
    detected_language: Mapped[str] = mapped_column(String(20), default="bilingual")
    state: Mapped[str] = mapped_column(String(50), default=ForwarderState.DISCOVERED, index=True)
    email_thread_subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    last_email_message_id: Mapped[str | None] = mapped_column(String(300), nullable=True)
    follow_up_count: Mapped[int] = mapped_column(Integer, default=0)
    next_followup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    telegram_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    google_rating: Mapped[float | None] = mapped_column(nullable=True)
    google_reviews_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    maps_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    fb_page_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    fb_thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    fb_outreach_status: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    fb_outreach_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    fb_outreach_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wa_status: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    wa_sent_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    wa_last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ready_to_chat: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    pre_drafted_opener: Mapped[str | None] = mapped_column(Text, nullable=True)
    pre_vetted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    chat_button_verified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    service_modes: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fb_verified_freight: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    nudge_count: Mapped[int] = mapped_column(Integer, default=0)
    attachments_json: Mapped[str] = mapped_column(Text, default="[]")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    campaign: Mapped["Campaign"] = relationship(back_populates="forwarders")
    quote: Mapped["Quote | None"] = relationship(
        back_populates="forwarder", uselist=False, cascade="all, delete-orphan"
    )
    messages: Mapped[list["Message"]] = relationship(
        back_populates="forwarder",
        cascade="all, delete-orphan",
        order_by="Message.created_at.asc()",
    )


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    forwarder_id: Mapped[int] = mapped_column(
        ForeignKey("forwarders.id", ondelete="CASCADE"), unique=True, index=True
    )

    # Rates & Capacity
    lcl_rate_per_cbm: Mapped[str | None] = mapped_column(String(150), nullable=True)
    lcl_currency: Mapped[str | None] = mapped_column(String(20), nullable=True)
    lcl_min_cbm: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lcl_pro_rata_status: Mapped[str] = mapped_column(String(20), default="unknown")
    lcl_pro_rata_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    air_rate_per_kg: Mapped[str | None] = mapped_column(String(150), nullable=True)
    air_currency: Mapped[str | None] = mapped_column(String(20), nullable=True)
    air_volumetric_divisor: Mapped[str | None] = mapped_column(String(100), nullable=True)
    air_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # FCL (Full Container Load) Rates
    fcl_20ft_rate: Mapped[str | None] = mapped_column(String(150), nullable=True)
    fcl_40ft_rate: Mapped[str | None] = mapped_column(String(150), nullable=True)
    fcl_40hq_rate: Mapped[str | None] = mapped_column(String(150), nullable=True)
    fcl_demurrage_free_days: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fcl_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    containers_per_week: Mapped[str | None] = mapped_column(String(150), nullable=True)
    lcl_transit_days: Mapped[str | None] = mapped_column(String(150), nullable=True)
    air_transit_days: Mapped[str | None] = mapped_column(String(150), nullable=True)

    # Value-Added Services & Terms
    free_inspection_status: Mapped[str] = mapped_column(String(20), default="unknown")
    free_inspection_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    fragile_tape_status: Mapped[str] = mapped_column(String(20), default="unknown")
    fragile_tape_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    ddp_to_hc_status: Mapped[str] = mapped_column(String(20), default="unknown")
    ddp_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    cod_delivery_first_status: Mapped[str] = mapped_column(String(20), default="unknown")
    cod_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Step 4: Warehouse & Contact Details
    china_warehouse_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    china_contact_person: Mapped[str | None] = mapped_column(String(200), nullable=True)
    china_contact_number: Mapped[str | None] = mapped_column(String(150), nullable=True)

    ph_warehouse_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    ph_contact_person: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ph_contact_number: Mapped[str | None] = mapped_column(String(150), nullable=True)

    # Scoring & Flags
    compliance_score: Mapped[int] = mapped_column(Integer, default=0)
    flags_json: Mapped[str] = mapped_column(Text, default="{}")
    missing_stage1_fields_json: Mapped[str] = mapped_column(Text, default="[]")
    missing_stage2_fields_json: Mapped[str] = mapped_column(Text, default="[]")
    ai_summary_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    forwarder: Mapped["Forwarder"] = relationship(back_populates="quote")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    forwarder_id: Mapped[int] = mapped_column(ForeignKey("forwarders.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(30), default="email")
    direction: Mapped[str] = mapped_column(String(20))  # outbound | inbound
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    body_original: Mapped[str] = mapped_column(Text)
    body_english: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email_message_id: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    in_reply_to: Mapped[str | None] = mapped_column(String(300), nullable=True)
    attachments_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(30), default="sent")  # draft|dry_run|sent|received|failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    forwarder: Mapped["Forwarder"] = relationship(back_populates="messages")


class AppSettings(Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    llm_base_url: Mapped[str] = mapped_column(
        String(300), default="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    )
    llm_api_key: Mapped[str] = mapped_column(String(300), default="")
    llm_model: Mapped[str] = mapped_column(String(120), default="qwen3.8-flash")

    smtp_host: Mapped[str] = mapped_column(String(200), default="smtp.gmail.com")
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_use_tls: Mapped[bool] = mapped_column(Boolean, default=True)
    imap_host: Mapped[str] = mapped_column(String(200), default="imap.gmail.com")
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    email_address: Mapped[str] = mapped_column(String(255), default="")
    email_password: Mapped[str] = mapped_column(String(255), default="")
    sender_name: Mapped[str] = mapped_column(String(200), default="Procurement Team")

    telegram_bot_token: Mapped[str] = mapped_column(String(300), default="")
    telegram_chat_id: Mapped[str] = mapped_column(String(100), default="")
    telegram_enabled: Mapped[bool] = mapped_column(Boolean, default=False)

    search_provider: Mapped[str] = mapped_column(String(50), default="duckduckgo")
    search_api_key: Mapped[str] = mapped_column(String(300), default="")

    twocaptcha_api_key: Mapped[str] = mapped_column(String(200), default="")
    twocaptcha_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    automation_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    fb_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    alibaba_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    one_shot_outreach_only: Mapped[bool] = mapped_column(Boolean, default=True)
    inbox_watcher_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    active_hours_start: Mapped[int] = mapped_column(Integer, default=9)
    active_hours_end: Mapped[int] = mapped_column(Integer, default=20)
    wa_outreach_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    wa_daily_limit: Mapped[int] = mapped_column(Integer, default=12)
    wa_min_delay_sec: Mapped[int] = mapped_column(Integer, default=90)
    wa_max_delay_sec: Mapped[int] = mapped_column(Integer, default=180)
    dry_run_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    daily_email_limit: Mapped[int] = mapped_column(Integer, default=20)
    max_followups: Mapped[int] = mapped_column(Integer, default=2)
    followup_delay_hours: Mapped[int] = mapped_column(Integer, default=48)
    imap_poll_minutes: Mapped[int] = mapped_column(Integer, default=5)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    @property
    def channel_mode(self) -> str:
        if self.automation_paused or (not self.fb_enabled and not self.alibaba_enabled):
            return "paused"
        if self.fb_enabled and self.alibaba_enabled:
            return "both"
        if self.fb_enabled:
            return "fb_only"
        return "alibaba_only"


class DiscoveryJob(Base):
    __tablename__ = "discovery_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(50), default="duckduckgo")
    queries_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(30), default="running")  # running|completed|failed
    leads_found: Mapped[int] = mapped_column(Integer, default=0)
    emails_found: Mapped[int] = mapped_column(Integer, default=0)
    error_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DailySendStat(Base):
    __tablename__ = "daily_send_stats"

    date_str: Mapped[str] = mapped_column(String(10), primary_key=True)  # YYYY-MM-DD
    emails_sent_count: Mapped[int] = mapped_column(Integer, default=0)
