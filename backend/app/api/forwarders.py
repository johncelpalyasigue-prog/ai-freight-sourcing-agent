from datetime import datetime, timedelta, timezone
import json
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.serializers import serialize_forwarder, serialize_message, serialize_quote
from app.database import get_db
from app.models import Forwarder, ForwarderState, Message
from app.schemas import (
    AssistedDraftResponse,
    BulkQueueRequest,
    ForwarderCreate,
    ForwarderDetailOut,
    ForwarderOut,
    ForwarderUpdate,
    ManualEmailSendRequest,
    MarkAlreadyContactedRequest,
    MessageOut,
    QuoteOut,
    QuoteUpdate,
    RateCardScanResponse,
)
from app.services.attachments import save_attachment_bytes
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings
from app.services.discovery import extract_root_domain
from app.services.email_engine import send_email_message
from app.services.llm_client import generate_contextual_reply_with_llm
from app.services.state_machine import (
    check_forwarder_can_contact,
    generate_assisted_draft,
    get_or_create_quote,
    process_inbound_reply,
    refresh_quote_metrics,
    send_initial_email_outreach,
)

router = APIRouter(prefix="/api/forwarders", tags=["forwarders"])


@router.get("", response_model=list[ForwarderOut])
async def list_forwarders(
    state: str | None = Query(None),
    search: str | None = Query(None),
    sort_by: str = Query("score"),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Forwarder).options(selectinload(Forwarder.quote), selectinload(Forwarder.messages))
    if state and state != "ALL":
        stmt = stmt.where(Forwarder.state == state)
    res = await db.execute(stmt.order_by(Forwarder.updated_at.desc()))
    items = list(res.scalars().all())

    if search:
        s = search.strip().lower()
        items = [
            f
            for f in items
            if s in (f.company_name or "").lower()
            or s in (f.primary_email or "").lower()
            or s in (f.domain or "").lower()
            or (f.quote and s in (f.quote.china_warehouse_address or "").lower())
            or (f.quote and s in (f.quote.ph_warehouse_address or "").lower())
        ]

    if sort_by == "score":
        items.sort(key=lambda f: (f.quote.compliance_score if f.quote else 0), reverse=True)
    elif sort_by == "recent":
        items.sort(key=lambda f: f.updated_at, reverse=True)
    elif sort_by == "name":
        items.sort(key=lambda f: f.company_name.lower())

    return [serialize_forwarder(f, include_messages=False) for f in items]


@router.post("", response_model=ForwarderDetailOut)
async def create_forwarder_manual(payload: ForwarderCreate, db: AsyncSession = Depends(get_db)):
    campaign = await get_or_create_active_campaign(db)
    cid = payload.campaign_id or campaign.id

    if payload.primary_email:
        state = ForwarderState.OUTREACH_QUEUED if payload.queue_outreach else ForwarderState.CONTACT_EXTRACTED
    elif payload.whatsapp_number or payload.viber_number or payload.wechat_id or payload.telegram_handle:
        state = ForwarderState.ASSISTED_READY
    else:
        state = ForwarderState.DISCOVERED

    cleaned_phones = [p.strip() for p in (payload.phone_numbers or []) if p and p.strip()]
    dedup_phones = list(dict.fromkeys(cleaned_phones))

    fwd = Forwarder(
        campaign_id=cid,
        company_name=payload.company_name.strip(),
        website_url=payload.website_url,
        domain=extract_root_domain(payload.website_url),
        source="manual",
        primary_email=payload.primary_email.strip() if payload.primary_email else None,
        whatsapp_number=payload.whatsapp_number.strip() if payload.whatsapp_number else None,
        viber_number=payload.viber_number.strip() if payload.viber_number else None,
        wechat_id=payload.wechat_id.strip() if payload.wechat_id else None,
        telegram_handle=payload.telegram_handle.strip() if payload.telegram_handle else None,
        phone_numbers_json=json.dumps(dedup_phones, ensure_ascii=False),
        fb_page_id=payload.fb_page_id.strip() if payload.fb_page_id else None,
        fb_thread_id=payload.fb_thread_id.strip() if payload.fb_thread_id else None,
        service_modes=payload.service_modes.strip() if payload.service_modes else None,
        fb_verified_freight=payload.fb_verified_freight,
        notes=payload.notes,
        state=state,
    )
    db.add(fwd)
    await db.flush()
    await get_or_create_quote(db, fwd)
    await db.commit()

    res = await db.execute(
        select(Forwarder)
        .options(selectinload(Forwarder.quote), selectinload(Forwarder.messages))
        .where(Forwarder.id == fwd.id)
    )
    return serialize_forwarder(res.scalar_one(), include_messages=True)


@router.get("/{forwarder_id}", response_model=ForwarderDetailOut)
async def get_forwarder(forwarder_id: int, db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(Forwarder)
        .options(selectinload(Forwarder.quote), selectinload(Forwarder.messages))
        .where(Forwarder.id == forwarder_id)
    )
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    return serialize_forwarder(fwd, include_messages=True)


@router.patch("/{forwarder_id}", response_model=ForwarderDetailOut)
async def update_forwarder_contact(
    forwarder_id: int,
    payload: ForwarderUpdate,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Forwarder)
        .options(selectinload(Forwarder.quote), selectinload(Forwarder.messages))
        .where(Forwarder.id == forwarder_id)
    )
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    data = payload.model_dump(exclude_unset=True)
    incoming_phones = data.pop("phone_numbers", None)
    for k, v in data.items():
        if isinstance(v, str):
            v = v.strip() or None
        setattr(fwd, k, v)
    if "fb_outreach_status" in data or "fb_outreach_reason" in data:
        fwd.fb_outreach_checked_at = datetime.now(timezone.utc)
    if "wa_status" in data or "wa_sent_number" in data:
        fwd.wa_last_checked_at = datetime.now(timezone.utc)
    if "ready_to_chat" in data or "pre_drafted_opener" in data or "chat_button_verified" in data:
        fwd.pre_vetted_at = datetime.now(timezone.utc)
    if incoming_phones is not None:
        try:
            existing_phones = json.loads(fwd.phone_numbers_json or "[]")
            if not isinstance(existing_phones, list):
                existing_phones = []
        except Exception:
            existing_phones = []
        merged = list(dict.fromkeys([str(p).strip() for p in (existing_phones + list(incoming_phones)) if p and str(p).strip()]))
        fwd.phone_numbers_json = json.dumps(merged, ensure_ascii=False)
    if "website_url" in data:
        fwd.domain = extract_root_domain(fwd.website_url)
    if fwd.state == ForwarderState.DISCOVERED:
        if fwd.primary_email:
            fwd.state = ForwarderState.CONTACT_EXTRACTED
        elif fwd.whatsapp_number or fwd.viber_number or fwd.wechat_id or fwd.telegram_handle:
            fwd.state = ForwarderState.ASSISTED_READY
    await db.commit()
    await db.refresh(fwd)
    return serialize_forwarder(fwd, include_messages=True)


@router.post("/bulk-queue")
async def bulk_queue_forwarders(payload: BulkQueueRequest, db: AsyncSession = Depends(get_db)):
    stmt = select(Forwarder).where(Forwarder.primary_email.is_not(None))
    if payload.forwarder_ids:
        stmt = stmt.where(Forwarder.id.in_(payload.forwarder_ids))
    else:
        stmt = stmt.where(Forwarder.state.in_([ForwarderState.CONTACT_EXTRACTED, ForwarderState.DISCOVERED]))
    res = await db.execute(stmt)
    items = list(res.scalars().all())
    queued = 0
    for f in items:
        gate = await check_forwarder_can_contact(db, f)
        if not gate["can_contact"]:
            continue
        f.state = ForwarderState.OUTREACH_QUEUED
        queued += 1
    await db.commit()
    return {"queued": queued}


@router.delete("/{forwarder_id}")
async def delete_forwarder(forwarder_id: int, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    await db.delete(fwd)
    await db.commit()
    return {"deleted": True, "id": forwarder_id}


@router.patch("/{forwarder_id}/quote", response_model=QuoteOut)
async def update_forwarder_quote(
    forwarder_id: int,
    payload: QuoteUpdate,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    quote = await get_or_create_quote(db, fwd)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(quote, k, v)
    refresh_quote_metrics(quote)
    await db.commit()
    await db.refresh(quote)
    return serialize_quote(quote)


@router.post("/{forwarder_id}/trigger-outreach", response_model=MessageOut)
async def trigger_initial_outreach(forwarder_id: int, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    if not fwd.primary_email:
        raise HTTPException(status_code=400, detail="Forwarder has no email address. Use Assisted WhatsApp/WeChat/Telegram outreach instead.")
    settings = await get_or_create_settings(db)
    campaign = await get_or_create_active_campaign(db)
    try:
        msg = await send_initial_email_outreach(db, settings, campaign, fwd)
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    return serialize_message(msg)


@router.post("/{forwarder_id}/request-warehouse", response_model=MessageOut)
async def trigger_warehouse_request(forwarder_id: int, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    if not fwd.primary_email:
        raise HTTPException(status_code=400, detail="Forwarder has no email address.")
    settings = await get_or_create_settings(db)
    campaign = await get_or_create_active_campaign(db)
    quote = await get_or_create_quote(db, fwd)
    _, _, _, m2 = refresh_quote_metrics(quote)
    body = await generate_contextual_reply_with_llm(
        settings=settings,
        campaign=campaign,
        forwarder=fwd,
        stage="stage2_warehouse",
        missing_fields=m2,
        language=fwd.detected_language or "bilingual",
    )
    subj = fwd.email_thread_subject or f"Re: Inquiry ({campaign.product_name})"
    if not subj.lower().startswith("re:"):
        subj = f"Re: {subj}"
    try:
        msg = await send_email_message(
            db=db,
            settings=settings,
            forwarder=fwd,
            subject=subj,
            body=body,
            in_reply_to=fwd.last_email_message_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    fwd.state = ForwarderState.REQUESTING_WAREHOUSE_DETAILS
    fwd.follow_up_count += 1
    fwd.next_followup_at = datetime.now(timezone.utc) + timedelta(hours=settings.followup_delay_hours)
    await db.commit()
    return serialize_message(msg)


@router.post("/{forwarder_id}/send-manual-email", response_model=MessageOut)
async def send_manual_email(
    forwarder_id: int,
    payload: ManualEmailSendRequest,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    if not fwd.primary_email:
        raise HTTPException(status_code=400, detail="Forwarder has no primary email address.")
    settings = await get_or_create_settings(db)
    subj = payload.subject or fwd.email_thread_subject or "China to Philippines Freight Inquiry"
    try:
        msg = await send_email_message(
            db=db,
            settings=settings,
            forwarder=fwd,
            subject=subj,
            body=payload.body,
            in_reply_to=fwd.last_email_message_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    return serialize_message(msg)


@router.get("/{forwarder_id}/can-contact")
async def can_contact_forwarder(forwarder_id: int, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    return await check_forwarder_can_contact(db, fwd)


@router.post("/{forwarder_id}/mark-already-contacted", response_model=ForwarderDetailOut)
async def mark_already_contacted(
    forwarder_id: int,
    payload: MarkAlreadyContactedRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Marks a forwarder as already contacted (e.g. existing workmate chat detected in Chrome) without sending/logging a bot message."""
    res = await db.execute(
        select(Forwarder)
        .options(selectinload(Forwarder.quote), selectinload(Forwarder.messages))
        .where(Forwarder.id == forwarder_id)
    )
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")

    if fwd.last_contacted_at is None:
        fwd.last_contacted_at = datetime.now(timezone.utc)
    if fwd.state in (
        ForwarderState.DISCOVERED,
        ForwarderState.CONTACT_EXTRACTED,
        ForwarderState.ASSISTED_READY,
        ForwarderState.OUTREACH_QUEUED,
    ):
        fwd.state = ForwarderState.INITIAL_SENT
    fwd.next_followup_at = None

    if payload:
        if payload.fb_page_id and not fwd.fb_page_id:
            fwd.fb_page_id = payload.fb_page_id.strip()
        if payload.fb_thread_id and not fwd.fb_thread_id:
            fwd.fb_thread_id = payload.fb_thread_id.strip()
        reason = (payload.reason or "Existing chat detected in browser").strip()
        tag = f"[ALREADY_CONTACTED: {reason}]"
        if tag not in (fwd.notes or ""):
            fwd.notes = f"{fwd.notes} | {tag}".strip(" |") if fwd.notes else tag

    await db.commit()
    await db.refresh(fwd)
    return serialize_forwarder(fwd, include_messages=True)


@router.post("/{forwarder_id}/assisted-draft", response_model=AssistedDraftResponse)
async def get_assisted_draft(
    forwarder_id: int,
    channel: str = Query("email"),
    stage_override: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    settings = await get_or_create_settings(db)
    draft = await generate_assisted_draft(db, settings, fwd, channel=channel, stage_override=stage_override)
    return AssistedDraftResponse(**draft)


@router.post("/{forwarder_id}/review-draft")
async def review_forwarder_draft(
    forwarder_id: int,
    payload: dict = Body(...),
    db: AsyncSession = Depends(get_db),
):
    """2nd-pass Pre-Send AI Critic endpoint for Alibaba/FB watchers before clicking Send."""
    from app.services.chat_reviewer import review_outbound_draft
    from app.services.llm_client import load_product_facts_from_skill

    res = await db.execute(
        select(Forwarder).options(selectinload(Forwarder.messages)).where(Forwarder.id == forwarder_id)
    )
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    settings = await get_or_create_settings(db)
    draft_text = str(payload.get("draft") or "").strip()
    inbound_text = str(payload.get("inbound") or "").strip()
    channel = str(payload.get("channel") or "alibaba").strip().lower()
    last_out = ""
    for m in reversed(list(fwd.messages or [])):
        if m.direction == "outbound":
            last_out = (m.body_original or "")[:240]
            break
    result = await review_outbound_draft(
        settings=settings,
        draft=draft_text,
        company_name=fwd.company_name,
        forwarder_latest_inbound=inbound_text,
        last_our_outbound=last_out,
        product_facts=load_product_facts_from_skill(),
        channel=channel,
    )
    return result


@router.post("/{forwarder_id}/mark-assisted-sent", response_model=MessageOut)
async def mark_assisted_sent(
    forwarder_id: int,
    channel: str = Form("whatsapp"),
    body: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")
    msg = Message(
        forwarder_id=fwd.id,
        channel=channel,
        direction="outbound",
        subject=f"[{channel.upper()} Outreach]",
        body_original=body,
        body_english=body,
        detected_language=fwd.detected_language,
        status="sent",
    )
    db.add(msg)
    if fwd.state in (
        ForwarderState.DISCOVERED,
        ForwarderState.CONTACT_EXTRACTED,
        ForwarderState.ASSISTED_READY,
        ForwarderState.OUTREACH_QUEUED,
    ):
        fwd.state = ForwarderState.INITIAL_SENT
    fwd.last_contacted_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(msg)
    return serialize_message(msg)


@router.post("/{forwarder_id}/paste-reply")
async def paste_forwarder_reply(
    forwarder_id: int,
    channel: str = Form("whatsapp"),
    reply_text: str = Form(""),
    auto_respond: bool = Form(True),
    attachment: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")

    settings = await get_or_create_settings(db)
    saved_attachments = []
    if attachment is not None and attachment.filename:
        raw = await attachment.read()
        saved = save_attachment_bytes(fwd.id, attachment.filename, raw)
        if saved is None:
            raise HTTPException(
                status_code=400,
                detail="Attachment rejected (allowed: .pdf, .xlsx, .xls, .csv, .txt, .png, .jpg, .jpeg, .webp up to 15 MB).",
            )
        from pathlib import Path
        from app.services.vision_ocr import IMAGE_EXTENSIONS, transcribe_rate_card_image

        saved_path = Path(saved["path"])
        if saved_path.suffix.lower() in IMAGE_EXTENSIONS:
            vision_text = await transcribe_rate_card_image(saved_path, settings)
            saved["extracted_text"] = vision_text[:12000]
            saved["preview"] = vision_text[:500]
        saved_attachments.append(saved)

    if not reply_text.strip() and not saved_attachments:
        raise HTTPException(status_code=400, detail="Provide reply text or attach a rate card (PDF/Excel/Image).")

    outcome = await process_inbound_reply(
        db=db,
        settings=settings,
        forwarder=fwd,
        channel=channel,
        reply_text=reply_text.strip() or "(See attached rate card)",
        subject=f"[{channel.upper()} Reply]",
        saved_attachments=saved_attachments,
        auto_respond=(auto_respond and channel == "email" and not settings.one_shot_outreach_only),
    )
    return outcome


@router.post("/{forwarder_id}/rate-card-scan", response_model=RateCardScanResponse)
async def scan_forwarder_rate_card(
    forwarder_id: int,
    source_url: str | None = Form(None),
    source_kind: str = Form("fb_page_photo"),
    attachment: UploadFile | None = File(None),
    db: AsyncSession = Depends(get_db),
):
    """Quote-only scan of a public FB rate-card image. No Message, state, or outreach side effects."""
    from pathlib import Path

    from app.services import rate_cards, vision_ocr

    res = await db.execute(select(Forwarder).where(Forwarder.id == forwarder_id))
    fwd = res.scalar_one_or_none()
    if fwd is None:
        raise HTTPException(status_code=404, detail="Forwarder not found")

    if not rate_cards.rate_card_scan_enabled():
        return {
            "ok": True,
            "ocr_ok": False,
            "reason": "scan_disabled",
            "extracted_text": "",
            "parsed_fields": {},
            "service_modes": fwd.service_modes,
            "conflicts": [],
            "ocr_model": None,
        }

    if source_kind not in ("fb_page_photo", "fb_post_photo", "fb_group_photo"):
        raise HTTPException(
            status_code=400,
            detail="source_kind must be fb_page_photo, fb_post_photo, or fb_group_photo.",
        )
    if attachment is None or not attachment.filename:
        raise HTTPException(status_code=400, detail="Provide a rate-card image attachment.")

    raw = await attachment.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Rate-card image is empty.")
    if Path(attachment.filename).suffix.lower() not in vision_ocr.IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Attachment must be a .png, .jpg, .jpeg, or .webp image.",
        )
    if vision_ocr.detect_image_mime(raw) is None:
        raise HTTPException(
            status_code=400,
            detail="Attachment is not a valid JPEG, PNG, or WEBP image.",
        )

    saved = save_attachment_bytes(fwd.id, attachment.filename, raw)
    if saved is None:
        raise HTTPException(
            status_code=400,
            detail="Attachment rejected (image up to 15 MB allowed).",
        )

    settings = await get_or_create_settings(db)
    return await rate_cards.scan_rate_card(
        db,
        settings,
        fwd,
        Path(saved["path"]),
        saved,
        source_url=(source_url or "").strip() or None,
        source_kind=source_kind,
    )
