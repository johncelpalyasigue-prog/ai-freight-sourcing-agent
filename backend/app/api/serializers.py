import json
from app.models import DiscoveryJob, Forwarder, Message, Quote
from app.schemas import DiscoveryJobOut, ForwarderDetailOut, ForwarderOut, MessageOut, QuoteOut


def _loads_safe(raw: str | None, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def serialize_quote(q: Quote | None) -> QuoteOut | None:
    if q is None:
        return None
    return QuoteOut(
        id=q.id,
        forwarder_id=q.forwarder_id,
        lcl_rate_per_cbm=q.lcl_rate_per_cbm,
        lcl_currency=q.lcl_currency,
        lcl_min_cbm=q.lcl_min_cbm,
        lcl_pro_rata_status=q.lcl_pro_rata_status,
        lcl_pro_rata_notes=q.lcl_pro_rata_notes,
        air_rate_per_kg=q.air_rate_per_kg,
        air_currency=q.air_currency,
        air_volumetric_divisor=q.air_volumetric_divisor,
        air_notes=q.air_notes,
        fcl_20ft_rate=q.fcl_20ft_rate,
        fcl_40ft_rate=q.fcl_40ft_rate,
        fcl_40hq_rate=q.fcl_40hq_rate,
        fcl_demurrage_free_days=q.fcl_demurrage_free_days,
        fcl_notes=q.fcl_notes,
        containers_per_week=q.containers_per_week,
        lcl_transit_days=q.lcl_transit_days,
        air_transit_days=q.air_transit_days,
        free_inspection_status=q.free_inspection_status,
        free_inspection_notes=q.free_inspection_notes,
        fragile_tape_status=q.fragile_tape_status,
        fragile_tape_notes=q.fragile_tape_notes,
        ddp_to_hc_status=q.ddp_to_hc_status,
        ddp_notes=q.ddp_notes,
        cod_delivery_first_status=q.cod_delivery_first_status,
        cod_notes=q.cod_notes,
        china_warehouse_address=q.china_warehouse_address,
        china_contact_person=q.china_contact_person,
        china_contact_number=q.china_contact_number,
        ph_warehouse_address=q.ph_warehouse_address,
        ph_contact_person=q.ph_contact_person,
        ph_contact_number=q.ph_contact_number,
        compliance_score=q.compliance_score,
        flags=_loads_safe(q.flags_json, {}),
        missing_stage1_fields=_loads_safe(q.missing_stage1_fields_json, []),
        missing_stage2_fields=_loads_safe(q.missing_stage2_fields_json, []),
        ai_summary_en=q.ai_summary_en,
        updated_at=q.updated_at,
    )


def serialize_message(m: Message) -> MessageOut:
    return MessageOut(
        id=m.id,
        forwarder_id=m.forwarder_id,
        channel=m.channel,
        direction=m.direction,
        subject=m.subject,
        body_original=m.body_original,
        body_english=m.body_english,
        detected_language=m.detected_language,
        email_message_id=m.email_message_id,
        in_reply_to=m.in_reply_to,
        attachments=_loads_safe(m.attachments_json, []),
        status=m.status,
        error_message=m.error_message,
        created_at=m.created_at,
    )


def infer_platform(website_url: str | None, source: str | None, notes: str | None = None) -> str:
    """Infers human-readable lead platform ('Facebook' | 'Alibaba' | 'Web' | 'Manual') from URL/source."""
    u = (website_url or "").strip().lower()
    src = (source or "").strip().lower()
    nt = (notes or "").strip().lower()
    if "alibaba.com" in u or "alibaba" in src:
        return "Alibaba"
    if "facebook.com" in u or "fb.com" in u or "m.me/" in u or "facebook" in src:
        return "Facebook"
    if u.startswith("http://") or u.startswith("https://"):
        return "Web"
    if "fb " in nt or "facebook.com" in nt or "fb group:" in nt:
        return "Facebook"
    return "Manual"


def compute_outreach_badge(f: Forwarder, outbound_count: int, total_count: int) -> str:
    """Distinguishes true bot 1-shot outreach from existing workmate chats, WA/Viber-only leads, and post-scraped leads."""
    if outbound_count > 0:
        return "sent_1shot"
    notes_low = (f.notes or "").lower()
    if "[already_contacted:" in notes_low or (f.last_contacted_at is not None and outbound_count == 0):
        return "workmate_existing"
    has_direct_phone = bool(f.whatsapp_number or getattr(f, "viber_number", None) or _loads_safe(f.phone_numbers_json, []))
    if has_direct_phone and not f.fb_thread_id:
        return "wa_viber_only"
    if total_count > 0:
        return "scraped_only"
    return "uncontacted"


def serialize_forwarder(f: Forwarder, include_messages: bool = False) -> ForwarderOut | ForwarderDetailOut:
    msgs = list(f.messages or []) if f.messages is not None else []
    outbound_count = sum(1 for m in msgs if getattr(m, "direction", "") == "outbound")
    total_count = len(msgs)
    base = dict(
        id=f.id,
        campaign_id=f.campaign_id,
        company_name=f.company_name,
        website_url=f.website_url,
        domain=f.domain,
        source=f.source,
        primary_email=f.primary_email,
        secondary_emails=_loads_safe(f.secondary_emails_json, []),
        whatsapp_number=f.whatsapp_number,
        viber_number=getattr(f, "viber_number", None),
        wechat_id=f.wechat_id,
        telegram_handle=f.telegram_handle,
        phone_numbers=_loads_safe(f.phone_numbers_json, []),
        detected_language=f.detected_language,
        state=f.state,
        email_thread_subject=f.email_thread_subject,
        follow_up_count=f.follow_up_count,
        next_followup_at=f.next_followup_at,
        last_contacted_at=f.last_contacted_at,
        last_reply_at=f.last_reply_at,
        telegram_notified=f.telegram_notified,
        google_rating=f.google_rating,
        google_reviews_count=f.google_reviews_count,
        maps_address=f.maps_address,
        fb_page_id=f.fb_page_id,
        fb_thread_id=f.fb_thread_id,
        fb_outreach_status=getattr(f, "fb_outreach_status", None),
        fb_outreach_reason=getattr(f, "fb_outreach_reason", None),
        fb_outreach_checked_at=getattr(f, "fb_outreach_checked_at", None),
        wa_status=getattr(f, "wa_status", None),
        wa_sent_number=getattr(f, "wa_sent_number", None),
        wa_last_checked_at=getattr(f, "wa_last_checked_at", None),
        ready_to_chat=bool(getattr(f, "ready_to_chat", False)),
        pre_drafted_opener=getattr(f, "pre_drafted_opener", None),
        pre_vetted_at=getattr(f, "pre_vetted_at", None),
        chat_button_verified=getattr(f, "chat_button_verified", None),
        platform=infer_platform(f.website_url, f.source, f.notes),
        service_modes=f.service_modes,
        fb_verified_freight=f.fb_verified_freight,
        nudge_count=f.nudge_count or 0,
        notes=f.notes,
        created_at=f.created_at,
        updated_at=f.updated_at,
        quote=serialize_quote(f.quote),
        message_count=total_count,
        outbound_message_count=outbound_count,
        outreach_badge=compute_outreach_badge(f, outbound_count, total_count),
    )
    if include_messages:
        return ForwarderDetailOut(**base, messages=[serialize_message(m) for m in msgs])
    return ForwarderOut(**base)


def serialize_discovery_job(j: DiscoveryJob) -> DiscoveryJobOut:
    return DiscoveryJobOut(
        id=j.id,
        campaign_id=j.campaign_id,
        provider=j.provider,
        queries=_loads_safe(j.queries_json, []),
        status=j.status,
        leads_found=j.leads_found,
        emails_found=j.emails_found,
        error_log=j.error_log,
        created_at=j.created_at,
        completed_at=j.completed_at,
    )
