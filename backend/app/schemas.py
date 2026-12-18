from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class CampaignBase(BaseModel):
    name: str = "China to PH Lighting Fixtures DDP"
    product_name: str = "Lighting fixtures"
    product_specs: str = "No brand (unbranded), no chemicals, no batteries, no liquid substances"
    china_origin_notes: str = (
        "China supplier will deliver goods to the forwarder's China warehouse; "
        "forwarder ships DDP to PH warehouse and delivers to our Philippines warehouse."
    )
    preferred_china_hubs: str = "Guangzhou, Foshan, Zhongshan (Guzhen), Shenzhen, Yiwu"
    ph_destination_name: str = "our warehouse in Baesa, Quezon City"
    ph_destination_address: str = "Baesa, Quezon City, Philippines"
    shipping_modes: str = "LCL Sea Freight & Airfreight"
    terms_ddp: bool = True
    terms_cod: bool = True


class CampaignCreate(CampaignBase):
    pass


class CampaignUpdate(BaseModel):
    name: str | None = None
    is_active: bool | None = None
    product_name: str | None = None
    product_specs: str | None = None
    china_origin_notes: str | None = None
    preferred_china_hubs: str | None = None
    ph_destination_name: str | None = None
    ph_destination_address: str | None = None
    shipping_modes: str | None = None
    terms_ddp: bool | None = None
    terms_cod: bool | None = None


class CampaignOut(CampaignBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class QuoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    forwarder_id: int
    lcl_rate_per_cbm: str | None = None
    lcl_currency: str | None = None
    lcl_min_cbm: str | None = None
    lcl_pro_rata_status: str = "unknown"
    lcl_pro_rata_notes: str | None = None
    air_rate_per_kg: str | None = None
    air_currency: str | None = None
    air_volumetric_divisor: str | None = None
    air_notes: str | None = None
    fcl_20ft_rate: str | None = None
    fcl_40ft_rate: str | None = None
    fcl_40hq_rate: str | None = None
    fcl_demurrage_free_days: str | None = None
    fcl_notes: str | None = None
    containers_per_week: str | None = None
    lcl_transit_days: str | None = None
    air_transit_days: str | None = None
    free_inspection_status: str = "unknown"
    free_inspection_notes: str | None = None
    fragile_tape_status: str = "unknown"
    fragile_tape_notes: str | None = None
    ddp_to_hc_status: str = "unknown"
    ddp_notes: str | None = None
    cod_delivery_first_status: str = "unknown"
    cod_notes: str | None = None
    china_warehouse_address: str | None = None
    china_contact_person: str | None = None
    china_contact_number: str | None = None
    ph_warehouse_address: str | None = None
    ph_contact_person: str | None = None
    ph_contact_number: str | None = None
    compliance_score: int = 0
    flags: dict[str, str] = Field(default_factory=dict)
    missing_stage1_fields: list[str] = Field(default_factory=list)
    missing_stage2_fields: list[str] = Field(default_factory=list)
    ai_summary_en: str | None = None
    updated_at: datetime | None = None


class QuoteUpdate(BaseModel):
    lcl_rate_per_cbm: str | None = None
    lcl_currency: str | None = None
    lcl_min_cbm: str | None = None
    lcl_pro_rata_status: str | None = None
    lcl_pro_rata_notes: str | None = None
    air_rate_per_kg: str | None = None
    air_currency: str | None = None
    air_volumetric_divisor: str | None = None
    air_notes: str | None = None
    fcl_20ft_rate: str | None = None
    fcl_40ft_rate: str | None = None
    fcl_40hq_rate: str | None = None
    fcl_demurrage_free_days: str | None = None
    fcl_notes: str | None = None
    containers_per_week: str | None = None
    lcl_transit_days: str | None = None
    air_transit_days: str | None = None
    free_inspection_status: str | None = None
    free_inspection_notes: str | None = None
    fragile_tape_status: str | None = None
    fragile_tape_notes: str | None = None
    ddp_to_hc_status: str | None = None
    ddp_notes: str | None = None
    cod_delivery_first_status: str | None = None
    cod_notes: str | None = None
    china_warehouse_address: str | None = None
    china_contact_person: str | None = None
    china_contact_number: str | None = None
    ph_warehouse_address: str | None = None
    ph_contact_person: str | None = None
    ph_contact_number: str | None = None
    ai_summary_en: str | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    forwarder_id: int
    channel: str
    direction: str
    subject: str | None = None
    body_original: str
    body_english: str | None = None
    detected_language: str | None = None
    email_message_id: str | None = None
    in_reply_to: str | None = None
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    status: str
    error_message: str | None = None
    created_at: datetime


class ForwarderCreate(BaseModel):
    campaign_id: int | None = None
    company_name: str
    website_url: str | None = None
    primary_email: str | None = None
    whatsapp_number: str | None = None
    viber_number: str | None = None
    wechat_id: str | None = None
    telegram_handle: str | None = None
    phone_numbers: list[str] | None = None
    fb_page_id: str | None = None
    fb_thread_id: str | None = None
    service_modes: str | None = None
    fb_verified_freight: bool | None = None
    notes: str | None = None
    queue_outreach: bool = True


class ForwarderUpdate(BaseModel):
    company_name: str | None = None
    website_url: str | None = None
    primary_email: str | None = None
    whatsapp_number: str | None = None
    viber_number: str | None = None
    wechat_id: str | None = None
    telegram_handle: str | None = None
    phone_numbers: list[str] | None = None
    fb_page_id: str | None = None
    fb_thread_id: str | None = None
    fb_outreach_status: str | None = None
    fb_outreach_reason: str | None = None
    wa_status: str | None = None
    wa_sent_number: str | None = None
    ready_to_chat: bool | None = None
    pre_drafted_opener: str | None = None
    chat_button_verified: bool | None = None
    service_modes: str | None = None
    fb_verified_freight: bool | None = None
    nudge_count: int | None = None
    notes: str | None = None
    state: str | None = None


class BulkQueueRequest(BaseModel):
    forwarder_ids: list[int] | None = None  # None = queue all CONTACT_EXTRACTED leads with email


class ForwarderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    campaign_id: int
    company_name: str
    website_url: str | None = None
    domain: str | None = None
    source: str
    primary_email: str | None = None
    secondary_emails: list[str] = Field(default_factory=list)
    whatsapp_number: str | None = None
    viber_number: str | None = None
    wechat_id: str | None = None
    telegram_handle: str | None = None
    phone_numbers: list[str] = Field(default_factory=list)
    detected_language: str
    state: str
    email_thread_subject: str | None = None
    follow_up_count: int
    next_followup_at: datetime | None = None
    last_contacted_at: datetime | None = None
    last_reply_at: datetime | None = None
    telegram_notified: bool
    google_rating: float | None = None
    google_reviews_count: int | None = None
    maps_address: str | None = None
    fb_page_id: str | None = None
    fb_thread_id: str | None = None
    fb_outreach_status: str | None = None
    fb_outreach_reason: str | None = None
    fb_outreach_checked_at: datetime | None = None
    wa_status: str | None = None
    wa_sent_number: str | None = None
    wa_last_checked_at: datetime | None = None
    ready_to_chat: bool = False
    pre_drafted_opener: str | None = None
    pre_vetted_at: datetime | None = None
    chat_button_verified: bool | None = None
    platform: str = "Manual"
    service_modes: str | None = None
    fb_verified_freight: bool | None = None
    nudge_count: int = 0
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    quote: QuoteOut | None = None
    message_count: int = 0
    outbound_message_count: int = 0
    outreach_badge: str = "uncontacted"


class ForwarderDetailOut(ForwarderOut):
    messages: list[MessageOut] = Field(default_factory=list)


class DiscoveryRunRequest(BaseModel):
    campaign_id: int | None = None
    queries: list[str] | None = None
    max_results_per_query: int = Field(default=10, ge=1, le=100)
    auto_queue_outreach: bool = True
    discovery_mode: str = Field(default="both")  # both | maps | web | priority_only
    include_facebook: bool = True
    include_fb_groups: bool = True
    include_alibaba: bool = True
    enrich_contacts: bool = True


class DiscoveryJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    campaign_id: int
    provider: str
    queries: list[str] = Field(default_factory=list)
    status: str
    leads_found: int
    emails_found: int
    error_log: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ManualEmailSendRequest(BaseModel):
    subject: str | None = None
    body: str


class MarkAlreadyContactedRequest(BaseModel):
    reason: str | None = None
    fb_page_id: str | None = None
    fb_thread_id: str | None = None
    channel: str | None = None


class AssistedDraftResponse(BaseModel):
    forwarder_id: int
    stage: str
    language: str
    subject: str
    message_text: str
    whatsapp_url: str | None = None
    telegram_url: str | None = None
    style_used: str | None = None
    similarity_score: float | None = None
    attempts: int | None = None


class RateCardScanResponse(BaseModel):
    ok: bool
    ocr_ok: bool
    reason: str | None = None
    extracted_text: str = ""
    parsed_fields: dict[str, Any] = Field(default_factory=dict)
    service_modes: str | None = None
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    ocr_model: str | None = None


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    smtp_host: str
    smtp_port: int
    smtp_use_tls: bool
    imap_host: str
    imap_port: int
    email_address: str
    email_password: str
    sender_name: str
    telegram_bot_token: str
    telegram_chat_id: str
    telegram_enabled: bool
    search_provider: str
    search_api_key: str
    twocaptcha_api_key: str = ""
    twocaptcha_enabled: bool = True
    automation_paused: bool
    fb_enabled: bool = True
    alibaba_enabled: bool = True
    one_shot_outreach_only: bool = True
    inbox_watcher_enabled: bool = False
    active_hours_start: int = 9
    active_hours_end: int = 20
    wa_outreach_enabled: bool = False
    wa_daily_limit: int = 12
    wa_min_delay_sec: int = 90
    wa_max_delay_sec: int = 180
    channel_mode: str = "both"
    dry_run_mode: bool
    daily_email_limit: int
    max_followups: int
    followup_delay_hours: int
    imap_poll_minutes: int


class SettingsUpdate(BaseModel):
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_use_tls: bool | None = None
    imap_host: str | None = None
    imap_port: int | None = None
    email_address: str | None = None
    email_password: str | None = None
    sender_name: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    telegram_enabled: bool | None = None
    search_provider: str | None = None
    search_api_key: str | None = None
    twocaptcha_api_key: str | None = None
    twocaptcha_enabled: bool | None = None
    automation_paused: bool | None = None
    fb_enabled: bool | None = None
    alibaba_enabled: bool | None = None
    one_shot_outreach_only: bool | None = None
    inbox_watcher_enabled: bool | None = None
    active_hours_start: int | None = Field(default=None, ge=0, le=23)
    active_hours_end: int | None = Field(default=None, ge=0, le=23)
    wa_outreach_enabled: bool | None = None
    wa_daily_limit: int | None = Field(default=None, ge=1, le=60)
    wa_min_delay_sec: int | None = Field(default=None, ge=15, le=600)
    wa_max_delay_sec: int | None = Field(default=None, ge=30, le=900)
    dry_run_mode: bool | None = None
    daily_email_limit: int | None = None
    max_followups: int | None = None
    followup_delay_hours: int | None = None
    imap_poll_minutes: int | None = None


class ChannelModeRequest(BaseModel):
    mode: str | None = None  # both | fb_only | alibaba_only | paused
    fb_enabled: bool | None = None
    alibaba_enabled: bool | None = None


class TwoCaptchaSolveRequest(BaseModel):
    task: dict[str, Any]
    timeout_sec: float | None = Field(default=None, ge=10, le=240)


class DashboardStatsOut(BaseModel):
    total_forwarders: int
    by_state: dict[str, int]
    emails_sent_today: int
    daily_email_limit: int
    automation_paused: bool
    fb_enabled: bool = True
    alibaba_enabled: bool = True
    one_shot_outreach_only: bool = True
    inbox_watcher_enabled: bool = False
    active_hours_start: int = 9
    active_hours_end: int = 20
    wa_outreach_enabled: bool = False
    wa_daily_limit: int = 12
    channel_mode: str = "both"
    dry_run_mode: bool
    avg_compliance_score: float
    complete_count: int
    cod_accepted_count: int
    active_campaign: CampaignOut | None = None
