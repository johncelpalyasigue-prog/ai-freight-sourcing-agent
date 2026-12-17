import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote as url_quote
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import AppSettings, Campaign, Forwarder, ForwarderState, Message, Quote
from app.services.email_engine import send_email_message
from app.services.llm_client import (
    build_initial_bilingual_outreach,
    extract_reply_with_llm,
    generate_contextual_reply_with_llm,
    generate_unique_reply_with_meta,
)
from app.services.message_diversity import has_chinese
from app.services.telegram_bot import notify_forwarder_completed


def compute_quote_score_and_flags(quote: Quote) -> tuple[int, dict[str, str], list[str], list[str]]:
    score = 0
    flags: dict[str, str] = {}
    missing_stage1: list[str] = []
    missing_stage2: list[str] = []

    # 1. DDP to HC Warehouse (+20)
    if quote.ddp_to_hc_status == "yes":
        score += 20
        flags["ddp"] = "green"
    elif quote.ddp_to_hc_status == "no":
        flags["ddp"] = "red"
    else:
        flags["ddp"] = "missing"
        missing_stage1.append("ddp_to_hc_status")

    # 2. LCL Rate & Pro-Rata (+20)
    has_lcl = bool(quote.lcl_rate_per_cbm)
    if has_lcl and quote.lcl_pro_rata_status == "yes":
        score += 20
        flags["lcl_pro_rata"] = "green"
    elif has_lcl and quote.lcl_pro_rata_status in ("partial", "no"):
        score += 12
        flags["lcl_pro_rata"] = "yellow"
    elif has_lcl:
        score += 10
        flags["lcl_pro_rata"] = "yellow"
        missing_stage1.append("lcl_pro_rata_status")
    else:
        flags["lcl_pro_rata"] = "missing"
        missing_stage1.append("lcl_rate_per_cbm")
        if quote.lcl_pro_rata_status == "unknown":
            missing_stage1.append("lcl_pro_rata_status")

    # 3. Airfreight Rate (+10)
    if quote.air_rate_per_kg:
        score += 10 if quote.air_volumetric_divisor else 7
        flags["airfreight"] = "green" if quote.air_volumetric_divisor else "yellow"
    else:
        flags["airfreight"] = "missing"
        missing_stage1.append("air_rate_per_kg")

    # 4. Containers/wk & Transit Days (+10)
    has_cont = bool(quote.containers_per_week)
    has_days = bool(quote.lcl_transit_days or quote.air_transit_days)
    if has_cont and has_days:
        score += 10
        flags["schedule"] = "green"
    elif has_cont or has_days:
        score += 5
        flags["schedule"] = "yellow"
        if not has_cont:
            missing_stage1.append("containers_per_week")
        if not has_days:
            missing_stage1.append("transit_days")
    else:
        flags["schedule"] = "missing"
        missing_stage1.append("containers_per_week")
        missing_stage1.append("transit_days")

    # 5. Cargo Inspection Service & Fee (+10 Free / +5 Paid-to-quote / 0 No; REQUIRED Stage-1 ask)
    # Collect forwarder either way: Free = include, Paid = note fee quote for boss decision, No = flag Red.
    if quote.free_inspection_status == "yes":
        score += 10
        flags["free_inspection"] = "green"
    elif quote.free_inspection_status == "paid":
        score += 5
        flags["free_inspection"] = "yellow"
    elif quote.free_inspection_status == "no":
        flags["free_inspection"] = "red"
    else:
        flags["free_inspection"] = "missing"
        missing_stage1.append("free_inspection_status")

    # 6. Fragile Tape Labeling (+10)
    if quote.fragile_tape_status == "yes":
        score += 10
        flags["fragile_tape"] = "green"
    elif quote.fragile_tape_status == "paid":
        score += 5
        flags["fragile_tape"] = "yellow"
    elif quote.fragile_tape_status == "no":
        flags["fragile_tape"] = "red"
    else:
        flags["fragile_tape"] = "missing"
        missing_stage1.append("fragile_tape_status")

    # 7. COD / Delivery First Before Payment (+15)
    if quote.cod_delivery_first_status == "yes":
        score += 15
        flags["cod"] = "green"
    elif quote.cod_delivery_first_status == "negotiable":
        score += 7
        flags["cod"] = "yellow"
    elif quote.cod_delivery_first_status == "no":
        flags["cod"] = "red"
    else:
        flags["cod"] = "missing"
        missing_stage1.append("cod_delivery_first_status")

    # 8. Step 4: Warehouses & Contacts (+5)
    if not quote.china_warehouse_address:
        missing_stage2.append("china_warehouse_address")
    if not quote.ph_warehouse_address:
        missing_stage2.append("ph_warehouse_address")
    if not quote.ph_contact_person:
        missing_stage2.append("ph_contact_person")
    if not quote.ph_contact_number:
        missing_stage2.append("ph_contact_number")

    if not missing_stage2:
        score += 5
        flags["warehouses"] = "green"
    elif len(missing_stage2) < 4:
        score += 2
        flags["warehouses"] = "yellow"
    else:
        flags["warehouses"] = "missing"

    # 9. LCL Price vs Boss Target (<= PHP 7,000/CBM, ~USD 120/CBM, ~RMB 860/CBM)
    lcl_target_flag, _ = evaluate_lcl_vs_target(quote)
    if lcl_target_flag != "missing":
        flags["lcl_price_target"] = lcl_target_flag

    # 10. Alibaba / DDP Risk Guard (Low-Ball Bait Rate & Off-Platform Wire Warning)
    scam_flag = detect_quote_scam_risk(quote)
    if scam_flag != "none":
        flags["scam_risk"] = scam_flag

    return min(score, 100), flags, missing_stage1, missing_stage2


# Boss LCL Sea DDP target benchmark: currently paying PHP 7,000/CBM; seek <= PHP 7,000/CBM
LCL_TARGET_PHP = 7000.0
LCL_TARGET_USD = 120.0
LCL_TARGET_RMB = 860.0


def _parse_first_float(val: str | None) -> float | None:
    if not val:
        return None
    m = re.search(r"\d+(?:,\d{3})*(?:\.\d+)?", str(val))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def _parse_lowest_rate_float(val: str | None) -> float | None:
    """Extracts the lowest plausible price number from tiered rate strings (ignoring tiny CBM tier numbers like '1-5cbm')."""
    if not val:
        return None
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\s*[-~–]\s*\d+(?:\.\d+)?\s*cbm\b", " ", str(val), flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d+(?:\.\d+)?\s*cbm\b", " ", cleaned, flags=re.IGNORECASE)
    nums: list[float] = []
    for m in re.finditer(r"\d+(?:,\d{3})*(?:\.\d+)?", cleaned):
        try:
            v = float(m.group(0).replace(",", ""))
            if v > 0:
                nums.append(v)
        except ValueError:
            continue
    return min(nums) if nums else _parse_first_float(val)


def evaluate_lcl_vs_target(quote: Quote) -> tuple[str, str | None]:
    """
    Compares LCL Sea DDP rate against Boss's PHP 7,000/CBM (~USD 120 / ~RMB 860) ceiling:
    - 'green': <= target (<= PHP 7,000 / <= USD 120 / <= RMB 860)
    - 'yellow': within ~10% above target (negotiable down to <= PHP 7,000)
    - 'red': significantly above target (> PHP 7,700 / > USD 132 / > RMB 950) — must push back, never praise
    - 'missing': no parseable LCL rate/currency
    """
    raw_rate = getattr(quote, "lcl_rate_per_cbm", None)
    if not raw_rate:
        return "missing", None
    lcl_val = _parse_lowest_rate_float(raw_rate)
    if lcl_val is None or lcl_val <= 0:
        return "missing", None

    cur = (getattr(quote, "lcl_currency", None) or "").strip().upper()
    raw_up = str(raw_rate).upper()
    if not cur:
        if "USD" in raw_up or "$" in raw_up:
            cur = "USD"
        elif "RMB" in raw_up or "CNY" in raw_up or "¥" in raw_up or "￥" in raw_up:
            cur = "RMB"
        elif "PHP" in raw_up or "₱" in raw_up or lcl_val >= 2000:
            cur = "PHP"

    if cur == "PHP":
        if lcl_val <= LCL_TARGET_PHP:
            return "green", f"Within PHP {int(LCL_TARGET_PHP):,}/CBM target"
        if lcl_val <= LCL_TARGET_PHP * 1.10:
            return "yellow", f"Slightly above PHP {int(LCL_TARGET_PHP):,}/CBM target — negotiate <= 7,000"
        return "red", f"Over PHP {int(LCL_TARGET_PHP):,}/CBM target (PHP {lcl_val:,.0f}/CBM) — push back"
    if cur == "USD":
        if lcl_val <= LCL_TARGET_USD:
            return "green", f"Within ~PHP 7,000 (USD {int(LCL_TARGET_USD)}/CBM) target"
        if lcl_val <= LCL_TARGET_USD * 1.10:
            return "yellow", f"Slightly above USD {int(LCL_TARGET_USD)}/CBM (~PHP 7,000) target — negotiate lower"
        return "red", f"Over target (USD {lcl_val:,.1f}/CBM vs ~USD {int(LCL_TARGET_USD)} / PHP 7,000) — push back"
    if cur in ("RMB", "CNY"):
        if lcl_val <= LCL_TARGET_RMB:
            return "green", f"Within ~PHP 7,000 (RMB {int(LCL_TARGET_RMB)}/CBM) target"
        if lcl_val <= LCL_TARGET_RMB * 1.10:
            return "yellow", f"Slightly above RMB {int(LCL_TARGET_RMB)}/CBM (~PHP 7,000) target — negotiate lower"
        return "red", f"Over target (RMB {lcl_val:,.0f}/CBM vs ~RMB {int(LCL_TARGET_RMB)} / PHP 7,000) — push back"
    return "missing", None


def detect_quote_scam_risk(quote: Quote) -> str:
    """
    Flags common China->PH freight scam patterns without disqualifying leads:
    - 'red': Supplier pushes personal wire/crypto/Western Union or explicitly refuses Trade Assurance.
    - 'yellow': Suspiciously low-ball Air/LCL DDP rate (bait for hidden destination/CBM inflation fees).
    - 'none': Normal market range & payment posture.
    """
    notes_blob = " ".join(
        str(x or "")
        for x in (
            getattr(quote, "cod_notes", None),
            getattr(quote, "ddp_notes", None),
            getattr(quote, "air_notes", None),
            getattr(quote, "ai_summary_en", None),
        )
    ).lower()
    if any(
        bad in notes_blob
        for bad in (
            "western union",
            "crypto",
            "usdt",
            "personal bank account only",
            "friends and family",
            "refuses trade assurance",
            "no trade assurance",
        )
    ):
        return "red"

    # Low-ball China->PH DDP outlier checks (PHP / USD / RMB)
    air_val = _parse_first_float(getattr(quote, "air_rate_per_kg", None))
    air_cur = (getattr(quote, "air_currency", None) or "").upper()
    if air_val is not None and air_val > 0:
        if (air_cur == "PHP" and air_val < 200) or (air_cur == "USD" and air_val < 3.5) or (air_cur == "RMB" and air_val < 22):
            return "yellow"

    lcl_val = _parse_first_float(getattr(quote, "lcl_rate_per_cbm", None))
    lcl_cur = (getattr(quote, "lcl_currency", None) or "").upper()
    if lcl_val is not None and lcl_val > 0:
        if (lcl_cur == "PHP" and lcl_val < 4500) or (lcl_cur == "USD" and lcl_val < 80) or (lcl_cur == "RMB" and lcl_val < 550):
            return "yellow"

    return "none"


def refresh_quote_metrics(quote: Quote) -> tuple[int, dict[str, str], list[str], list[str]]:
    score, flags, m1, m2 = compute_quote_score_and_flags(quote)
    quote.compliance_score = score
    quote.flags_json = json.dumps(flags)
    quote.missing_stage1_fields_json = json.dumps(m1)
    quote.missing_stage2_fields_json = json.dumps(m2)
    return score, flags, m1, m2


async def get_or_create_quote(db: AsyncSession, forwarder: Forwarder) -> Quote:
    res = await db.execute(select(Quote).where(Quote.forwarder_id == forwarder.id))
    quote = res.scalar_one_or_none()
    if quote is None:
        quote = Quote(forwarder_id=forwarder.id)
        refresh_quote_metrics(quote)
        db.add(quote)
        await db.flush()
    return quote


_CONTACTED_OR_TERMINAL_STATES = {
    ForwarderState.INITIAL_SENT,
    ForwarderState.PARTIAL_QUOTE_FOLLOWUP,
    ForwarderState.REQUESTING_WAREHOUSE_DETAILS,
    ForwarderState.COMPLETE_QUALIFIED,
    ForwarderState.COMPLETE_FLAGGED,
    ForwarderState.UNRESPONSIVE,
    ForwarderState.DISQUALIFIED_HARD,
}

_GENERIC_CONTACT_URLS = {
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "web.facebook.com",
    "alibaba.com",
    "www.alibaba.com",
    "message.alibaba.com",
}


def _normalize_contact_url(url: str | None) -> str:
    raw = (url or "").strip().lower()
    if not raw:
        return ""
    if "profile.php?id=" in raw:
        m = re.search(r"profile\.php\?id=(\d+)", raw)
        return f"fb_profile:{m.group(1)}" if m else ""
    clean = raw.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    clean = re.sub(r"^https?://", "", clean)
    clean = re.sub(r"^www\.", "", clean)
    if not clean or clean in _GENERIC_CONTACT_URLS:
        return ""
    # Generic FB group root URLs represent shared groups, not an individual forwarder
    if "facebook.com/groups/" in clean and "/posts/" not in clean and "/permalink/" not in clean and "/user/" not in clean:
        return ""
    return clean


async def send_initial_email_outreach(
    db: AsyncSession,
    settings: AppSettings,
    campaign: Campaign,
    forwarder: Forwarder,
    bypass_daily_cap: bool = False,
) -> Message:
    gate = await check_forwarder_can_contact(db, forwarder)
    if not gate["can_contact"]:
        raise RuntimeError(f"Blocked duplicate outreach: {gate['reason']}")

    subject, body = build_initial_bilingual_outreach(campaign, forwarder, settings.sender_name)
    msg = await send_email_message(
        db=db,
        settings=settings,
        forwarder=forwarder,
        subject=subject,
        body=body,
        bypass_daily_cap=bypass_daily_cap,
    )
    if msg.status in ("sent", "dry_run"):
        forwarder.state = ForwarderState.INITIAL_SENT
        if getattr(settings, "one_shot_outreach_only", True):
            forwarder.next_followup_at = None
        else:
            forwarder.next_followup_at = datetime.now(timezone.utc) + timedelta(hours=settings.followup_delay_hours)
        await get_or_create_quote(db, forwarder)
        await db.commit()
    return msg


def _apply_quote_updates(quote: Quote, updates: dict[str, Any]) -> None:
    allowed_fields = {
        "lcl_rate_per_cbm",
        "lcl_currency",
        "lcl_min_cbm",
        "lcl_pro_rata_status",
        "lcl_pro_rata_notes",
        "air_rate_per_kg",
        "air_currency",
        "air_volumetric_divisor",
        "air_notes",
        "fcl_20ft_rate",
        "fcl_40ft_rate",
        "fcl_40hq_rate",
        "fcl_demurrage_free_days",
        "fcl_notes",
        "containers_per_week",
        "lcl_transit_days",
        "air_transit_days",
        "free_inspection_status",
        "free_inspection_notes",
        "fragile_tape_status",
        "fragile_tape_notes",
        "ddp_to_hc_status",
        "ddp_notes",
        "cod_delivery_first_status",
        "cod_notes",
        "china_warehouse_address",
        "china_contact_person",
        "china_contact_number",
        "ph_warehouse_address",
        "ph_contact_person",
        "ph_contact_number",
    }
    for key, val in updates.items():
        if key not in allowed_fields:
            continue
        if val is None:
            continue
        if isinstance(val, str):
            cleaned = val.strip()
            if not cleaned:
                continue
            if key.endswith("_status") and cleaned.lower() == "unknown":
                continue
            setattr(quote, key, cleaned.lower() if key.endswith("_status") else cleaned)
        else:
            setattr(quote, key, str(val))


_SINGLE_CONTACT_RE = re.compile(
    r"\b(?:"
    r"contact me directly|reach me directly|call me directly|have [a-z0-9\s]{1,20} contact me|"
    r"same contact|i handle both|already (?:been )?provided|already sent (?:it |that )?above"
    r")\b",
    re.IGNORECASE,
)
_ARRIVAL_CONTACT_RE = re.compile(
    r"\b(?:"
    r"trucking company will contact you|calls? only during delivery|"
    r"someone from our side will contact you|"
    r"(?:local\s+)?(?:team|agent|driver|colleague|staff|warehouse)\s+will\s+(?:contact|call)\s+you\s+(?:once|after|when)"
    r")\b",
    re.IGNORECASE,
)


def _normalize_single_contact_and_arrival_fallback(
    quote: Quote,
    forwarder: Forwarder,
    reply_text: str,
) -> None:
    """
    Prevents infinite Step-4 loops on Alibaba/FB when a direct China forwarder:
    1. Shares their number (text or Vision OCR image) and says 'contact me directly', or
    2. States their local PH trucking team only contacts the buyer once goods arrive in Manila.
    Also syncs extracted china_contact_number into forwarder.whatsapp_number if empty.
    """
    if quote.china_contact_number and not (forwarder.whatsapp_number or "").strip():
        forwarder.whatsapp_number = quote.china_contact_number.strip()

    txt = (reply_text or "").strip()
    if not txt:
        return

    rep_phone = (quote.china_contact_number or forwarder.whatsapp_number or "").strip()
    rep_name = (quote.china_contact_person or "").strip()

    if _SINGLE_CONTACT_RE.search(txt) and (rep_phone or rep_name):
        if not (quote.ph_contact_person or "").strip():
            quote.ph_contact_person = rep_name or forwarder.company_name
        if not (quote.ph_contact_number or "").strip() and rep_phone:
            quote.ph_contact_number = rep_phone

    if _ARRIVAL_CONTACT_RE.search(txt):
        if not (quote.ph_contact_person or "").strip():
            quote.ph_contact_person = "Local delivery team (assigned on arrival)"
        if not (quote.ph_contact_number or "").strip():
            quote.ph_contact_number = rep_phone or "Provided upon arrival"


def _stage1_has_meaningful_quote(quote: Quote) -> bool:
    """True if the forwarder has shared at least a rate (LCL or Air) or multiple Stage 1 operational details."""
    answered_core = 0
    if quote.lcl_rate_per_cbm:
        answered_core += 2
    if quote.air_rate_per_kg:
        answered_core += 2
    if quote.fcl_20ft_rate or quote.fcl_40ft_rate or quote.fcl_40hq_rate:
        answered_core += 2
    if quote.containers_per_week or quote.lcl_transit_days or quote.air_transit_days:
        answered_core += 1
    if quote.ddp_to_hc_status != "unknown":
        answered_core += 1
    if quote.free_inspection_status != "unknown" or quote.fragile_tape_status != "unknown":
        answered_core += 1
    return answered_core >= 3


async def process_inbound_reply(
    db: AsyncSession,
    settings: AppSettings,
    forwarder: Forwarder,
    channel: str,
    reply_text: str,
    subject: str | None = None,
    email_message_id: str | None = None,
    in_reply_to: str | None = None,
    saved_attachments: list[dict[str, Any]] | None = None,
    auto_respond: bool = True,
) -> dict[str, Any]:
    """Ingests an inbound reply (Email or pasted WA/WeChat/TG), extracts quote via Qwen, updates state & optionally auto-replies."""
    c_res = await db.execute(select(Campaign).where(Campaign.id == forwarder.campaign_id))
    campaign = c_res.scalar_one()
    quote = await get_or_create_quote(db, forwarder)

    attachments = saved_attachments or []
    attachment_text = "\n\n".join(
        f"[{a['filename']}]\n{a.get('extracted_text', '')}" for a in attachments if a.get("extracted_text")
    )

    extraction = await extract_reply_with_llm(
        settings=settings,
        campaign=campaign,
        forwarder=forwarder,
        existing_quote=quote,
        reply_text=reply_text,
        attachment_text=attachment_text,
    )

    # Strict language detection from the forwarder's actual text (never flipped by banner logos/attachments)
    detected_lang = "zh" if has_chinese(reply_text) else "en"
    english_translation = extraction.get("english_translation") or reply_text

    inbound_msg = Message(
        forwarder_id=forwarder.id,
        channel=channel,
        direction="inbound",
        subject=subject,
        body_original=reply_text,
        body_english=english_translation,
        detected_language=detected_lang,
        email_message_id=email_message_id,
        in_reply_to=in_reply_to,
        attachments_json=json.dumps(
            [
                {
                    "filename": a["filename"],
                    "path": a["path"],
                    "size_bytes": a.get("size_bytes", 0),
                    "preview": a.get("preview", ""),
                }
                for a in attachments
            ],
            ensure_ascii=False,
        ),
        status="received",
    )
    db.add(inbound_msg)

    forwarder.detected_language = detected_lang
    forwarder.last_reply_at = datetime.now(timezone.utc)
    if email_message_id:
        forwarder.last_email_message_id = email_message_id

    _apply_quote_updates(quote, extraction.get("quote_updates") or {})
    _normalize_single_contact_and_arrival_fallback(quote, forwarder, reply_text)
    if extraction.get("ai_summary_en"):
        quote.ai_summary_en = extraction["ai_summary_en"]

    score, flags, missing_s1, missing_s2 = refresh_quote_metrics(quote)

    auto_sent_message: Message | None = None
    next_action = "none"
    one_shot_only = bool(getattr(settings, "one_shot_outreach_only", True))
    if one_shot_only:
        auto_respond = False
        forwarder.next_followup_at = None

    if extraction.get("hard_disqualify"):
        forwarder.state = ForwarderState.DISQUALIFIED_HARD
        forwarder.next_followup_at = None
        if extraction.get("hard_disqualify_reason"):
            quote.ai_summary_en = f"[Disqualified] {extraction['hard_disqualify_reason']}"
        next_action = "disqualified_hard"
    else:
        has_stage1 = _stage1_has_meaningful_quote(quote)
        has_all_stage2 = len(missing_s2) == 0

        if has_stage1 and has_all_stage2:
            has_red_or_yellow = any(v in ("red", "yellow") for v in flags.values())
            forwarder.state = (
                ForwarderState.COMPLETE_FLAGGED if has_red_or_yellow else ForwarderState.COMPLETE_QUALIFIED
            )
            forwarder.next_followup_at = None
            next_action = "completed"
        elif has_stage1 and not has_all_stage2:
            # Stage 1 details received -> Trigger Step 4 (Ask China & PH warehouse + contact)
            forwarder.state = ForwarderState.REQUESTING_WAREHOUSE_DETAILS
            next_action = "request_warehouse_details"
            if (
                auto_respond
                and channel == "email"
                and forwarder.primary_email
                and not settings.automation_paused
                and forwarder.follow_up_count <= settings.max_followups
            ):
                reply_body = await generate_contextual_reply_with_llm(
                    settings=settings,
                    campaign=campaign,
                    forwarder=forwarder,
                    stage="stage2_warehouse",
                    missing_fields=missing_s2,
                    language=detected_lang,
                )
                reply_subject = forwarder.email_thread_subject or (
                    f"Re: {subject}" if subject and not subject.lower().startswith("re:") else (subject or "Re: Freight Quote Inquiry")
                )
                if not reply_subject.lower().startswith("re:"):
                    reply_subject = f"Re: {reply_subject}"
                try:
                    auto_sent_message = await send_email_message(
                        db=db,
                        settings=settings,
                        forwarder=forwarder,
                        subject=reply_subject,
                        body=reply_body,
                        in_reply_to=forwarder.last_email_message_id,
                    )
                    forwarder.follow_up_count += 1
                    forwarder.next_followup_at = datetime.now(timezone.utc) + timedelta(
                        hours=settings.followup_delay_hours
                    )
                except Exception:
                    pass
        elif missing_s1:
            forwarder.state = ForwarderState.PARTIAL_QUOTE_FOLLOWUP
            next_action = "followup_missing_stage1"
            if (
                auto_respond
                and channel == "email"
                and forwarder.primary_email
                and not settings.automation_paused
                and forwarder.follow_up_count < settings.max_followups
            ):
                reply_body = await generate_contextual_reply_with_llm(
                    settings=settings,
                    campaign=campaign,
                    forwarder=forwarder,
                    stage="stage1_missing",
                    missing_fields=missing_s1,
                    language=detected_lang,
                )
                reply_subject = forwarder.email_thread_subject or (subject or "Freight Quote Inquiry")
                if not reply_subject.lower().startswith("re:"):
                    reply_subject = f"Re: {reply_subject}"
                try:
                    auto_sent_message = await send_email_message(
                        db=db,
                        settings=settings,
                        forwarder=forwarder,
                        subject=reply_subject,
                        body=reply_body,
                        in_reply_to=forwarder.last_email_message_id,
                    )
                    forwarder.follow_up_count += 1
                    forwarder.next_followup_at = datetime.now(timezone.utc) + timedelta(
                        hours=settings.followup_delay_hours
                    )
                except Exception:
                    pass

    await db.commit()
    await db.refresh(forwarder)
    await db.refresh(quote)

    # Fire Telegram notification upon completion
    if (
        forwarder.state in (ForwarderState.COMPLETE_QUALIFIED, ForwarderState.COMPLETE_FLAGGED)
        and not forwarder.telegram_notified
    ):
        tg_res = await notify_forwarder_completed(settings, forwarder, quote)
        if tg_res.get("ok"):
            forwarder.telegram_notified = True
            await db.commit()

    return {
        "forwarder_id": forwarder.id,
        "state": forwarder.state,
        "compliance_score": score,
        "flags": flags,
        "missing_stage1_fields": missing_s1,
        "missing_stage2_fields": missing_s2,
        "next_action": next_action,
        "auto_sent_message_id": auto_sent_message.id if auto_sent_message else None,
    }


async def check_forwarder_can_contact(
    db: AsyncSession,
    forwarder: Forwarder,
) -> dict[str, Any]:
    """
    Single-source-of-truth DB guard ensuring we NEVER re-message any forwarder that:
    1. already has last_contacted_at set,
    2. is already in a contacted/terminal state,
    3. already has ANY outbound Message row in SQLite,
    4. was rejected as non-freight, or
    5. shares page_id, thread_id, normalized URL, email, phone, WeChat, or company name with a contacted forwarder.
    """
    if forwarder.last_contacted_at is not None:
        return {"can_contact": False, "reason": "already_contacted", "duplicate_id": forwarder.id}
    if forwarder.state in _CONTACTED_OR_TERMINAL_STATES:
        return {"can_contact": False, "reason": f"already_contacted_state:{forwarder.state}", "duplicate_id": forwarder.id}
    if forwarder.fb_verified_freight is False:
        return {"can_contact": False, "reason": "rejected_non_freight", "duplicate_id": None}

    out_res = await db.execute(
        select(Message.id)
        .where(Message.forwarder_id == forwarder.id, Message.direction == "outbound")
        .limit(1)
    )
    if out_res.scalar_one_or_none() is not None:
        return {"can_contact": False, "reason": "already_has_outbound_message", "duplicate_id": forwarder.id}

    dup = await find_duplicate_contacted_forwarder(db, forwarder)
    if dup is not None:
        return {
            "can_contact": False,
            "reason": f"duplicate_of_{dup.id}:{dup.company_name}",
            "duplicate_id": dup.id,
        }
    return {"can_contact": True, "reason": "ok", "duplicate_id": None}


async def find_duplicate_contacted_forwarder(
    db: AsyncSession,
    forwarder: Forwarder,
) -> Forwarder | None:
    """Checks SQLite for another contacted forwarder sharing page/thread ID, URL, email, phone, WeChat, or name."""
    outbound_ids_res = await db.execute(
        select(Message.forwarder_id).where(Message.direction == "outbound").distinct()
    )
    outbound_ids = {row[0] for row in outbound_ids_res.fetchall()}

    stmt = select(Forwarder).where(Forwarder.id != forwarder.id)
    res = await db.execute(stmt)
    others = [
        o
        for o in res.scalars().all()
        if o.last_contacted_at is not None
        or o.state in _CONTACTED_OR_TERMINAL_STATES
        or o.id in outbound_ids
    ]

    norm_name = (forwarder.company_name or "").strip().lower()
    norm_email = (forwarder.primary_email or "").strip().lower()
    norm_wa = "".join(ch for ch in (forwarder.whatsapp_number or "") if ch.isdigit())[-10:]
    norm_viber = "".join(ch for ch in (getattr(forwarder, "viber_number", None) or "") if ch.isdigit())[-10:]
    norm_wechat = (forwarder.wechat_id or "").strip().lower()
    norm_url = _normalize_contact_url(forwarder.website_url)
    for o in others:
        if forwarder.fb_page_id and o.fb_page_id and forwarder.fb_page_id == o.fb_page_id:
            return o
        if forwarder.fb_thread_id and o.fb_thread_id and forwarder.fb_thread_id == o.fb_thread_id:
            return o
        if forwarder.fb_page_id and o.fb_thread_id and forwarder.fb_page_id == o.fb_thread_id:
            return o
        if forwarder.fb_thread_id and o.fb_page_id and forwarder.fb_thread_id == o.fb_page_id:
            return o
        if norm_url and _normalize_contact_url(o.website_url) == norm_url:
            return o
        if norm_email and o.primary_email and norm_email == o.primary_email.strip().lower():
            return o
        o_wa = "".join(ch for ch in (o.whatsapp_number or "") if ch.isdigit())[-10:]
        o_viber = "".join(ch for ch in (getattr(o, "viber_number", None) or "") if ch.isdigit())[-10:]
        if norm_wa and len(norm_wa) >= 9 and (o_wa == norm_wa or o_viber == norm_wa):
            return o
        if norm_viber and len(norm_viber) >= 9 and (o_viber == norm_viber or o_wa == norm_viber):
            return o
        if norm_wechat and len(norm_wechat) >= 4 and o.wechat_id and norm_wechat == o.wechat_id.strip().lower():
            return o
        if norm_name and len(norm_name) >= 5 and norm_name == (o.company_name or "").strip().lower():
            return o
    return None


async def generate_assisted_draft(
    db: AsyncSession,
    settings: AppSettings,
    forwarder: Forwarder,
    channel: str = "email",
    stage_override: str | None = None,
) -> dict[str, Any]:
    """Builds a freshly paraphrased, similarity-checked message using SQLite recent history + thread context."""
    c_res = await db.execute(select(Campaign).where(Campaign.id == forwarder.campaign_id))
    campaign = c_res.scalar_one()
    quote = await get_or_create_quote(db, forwarder)
    _, _, missing_s1, missing_s2 = refresh_quote_metrics(quote)

    # Load last 15 outbound messages + existing pre-drafted openers across ALL forwarders for the Anti-Repetition Gate
    recent_res = await db.execute(
        select(Message.body_original)
        .where(Message.direction == "outbound")
        .order_by(Message.created_at.desc())
        .limit(15)
    )
    recent_outbound = [row[0] for row in recent_res.fetchall() if row[0]]
    predraft_res = await db.execute(
        select(Forwarder.pre_drafted_opener)
        .where(Forwarder.ready_to_chat.is_(True), Forwarder.pre_drafted_opener.is_not(None), Forwarder.id != forwarder.id)
        .order_by(Forwarder.pre_vetted_at.desc())
        .limit(10)
    )
    for row in predraft_res.fetchall():
        if row[0] and row[0] not in recent_outbound:
            recent_outbound.append(row[0])

    # Load last 4 messages of THIS specific forwarder for conversation-aware replies
    hist_res = await db.execute(
        select(Message)
        .where(Message.forwarder_id == forwarder.id)
        .order_by(Message.created_at.desc())
        .limit(4)
    )
    thread_msgs = list(reversed(list(hist_res.scalars().all())))
    thread_history = [
        {"direction": m.direction, "body": m.body_english or m.body_original}
        for m in thread_msgs
    ]
    latest_inbound_orig = next(
        (m.body_original for m in reversed(thread_msgs) if m.direction == "inbound" and m.body_original),
        "",
    )
    is_chat_channel = channel in ("facebook", "alibaba")
    # HARD POLICY: Always reply in English (or Taglish ONLY if forwarder wrote Tagalog) on FB/Alibaba chat!
    # Qwen still reads & translates Chinese inbound replies, but NEVER sends Chinese outbound on FB/Alibaba.
    fb_reply_lang = "en"

    meta: dict[str, Any] = {"style_used": None, "similarity_score": None, "attempts": None}

    # Inject live over-target LCL price negotiation cue whenever their LCL quote exceeds PHP 7,000/CBM (~USD 120/CBM)
    lcl_target_flag, lcl_target_note = evaluate_lcl_vs_target(quote)
    draft_extra_rules: list[str] = []
    if lcl_target_flag in ("yellow", "red") and quote.lcl_rate_per_cbm:
        cur_txt = f"{quote.lcl_currency or ''} {quote.lcl_rate_per_cbm}".strip()
        draft_extra_rules.append(
            f"OVER-TARGET LCL QUOTE ({cur_txt}/CBM): This is ABOVE our PHP 7,000/CBM (~USD 120/CBM / ~RMB 860/CBM) target. "
            f"NEVER say 'sounds fair', 'looks good', or accept this price. Politely mention we currently pay PHP 7,000/CBM (~USD 120/CBM) "
            f"and are looking for PHP 7,000/CBM or lower for recurring orders, and ask if they can give a lower rate."
        )

    need_inspection_first = is_chat_channel and ("free_inspection_status" in missing_s1)

    if stage_override == "nudge_48h":
        stage = "nudge_48h"
        language = fb_reply_lang if is_chat_channel else (forwarder.detected_language or "en")
        subject = f"Follow-up ({campaign.product_name})"
        meta = await generate_unique_reply_with_meta(
            settings=settings,
            campaign=campaign,
            forwarder=forwarder,
            stage="nudge_48h",
            missing_fields=[],
            language=language,
            channel=channel,
            recent_outbound_samples=recent_outbound,
            thread_history=thread_history,
        )
        text = meta["text"]
    elif forwarder.state in (
        ForwarderState.DISCOVERED,
        ForwarderState.CONTACT_EXTRACTED,
        ForwarderState.OUTREACH_QUEUED,
        ForwarderState.ASSISTED_READY,
    ) or (is_chat_channel and not thread_history):
        if is_chat_channel:
            stage = "initial_messenger"
            language = "en"
            subject = f"Inquiry ({campaign.product_name})"
            opening_mode_use = "one_shot_all_in_one" if getattr(settings, "one_shot_outreach_only", True) else "short_2step"
            meta = await generate_unique_reply_with_meta(
                settings=settings,
                campaign=campaign,
                forwarder=forwarder,
                stage="initial_messenger",
                missing_fields=missing_s1,
                language=language,
                channel=channel,
                recent_outbound_samples=recent_outbound,
                thread_history=thread_history,
                opening_mode=opening_mode_use,
                extra_rules=draft_extra_rules or None,
            )
            text = meta["text"]
        else:
            stage = "initial_bilingual"
            language = "bilingual"
            subject, text = build_initial_bilingual_outreach(campaign, forwarder, settings.sender_name)
    elif (
        forwarder.state == ForwarderState.REQUESTING_WAREHOUSE_DETAILS
        or (_stage1_has_meaningful_quote(quote) and missing_s2)
    ) and not need_inspection_first:
        stage = "stage2_warehouse"
        language = fb_reply_lang if is_chat_channel else (forwarder.detected_language or "bilingual")
        subject = f"Re: {forwarder.email_thread_subject or 'China-PH Freight Quote'}"
        meta = await generate_unique_reply_with_meta(
            settings=settings,
            campaign=campaign,
            forwarder=forwarder,
            stage="stage2_warehouse",
            missing_fields=missing_s2,
            language=language,
            channel=channel,
            recent_outbound_samples=recent_outbound,
            thread_history=thread_history,
            extra_rules=draft_extra_rules or None,
        )
        text = meta["text"]
    else:
        stage = "stage1_missing"
        language = fb_reply_lang if is_chat_channel else (forwarder.detected_language or "bilingual")
        subject = f"Re: {forwarder.email_thread_subject or 'China-PH Freight Quote'}"
        meta = await generate_unique_reply_with_meta(
            settings=settings,
            campaign=campaign,
            forwarder=forwarder,
            stage="stage1_missing",
            missing_fields=missing_s1 or list(quote.missing_stage1_fields_json),
            language=language,
            channel=channel,
            recent_outbound_samples=recent_outbound,
            thread_history=thread_history,
            extra_rules=draft_extra_rules or None,
        )
        text = meta["text"]

    wa_url = None
    if forwarder.whatsapp_number:
        digits = "".join(ch for ch in forwarder.whatsapp_number if ch.isdigit())
        if digits:
            wa_url = f"https://wa.me/{digits}?text={url_quote(text[:1500])}"

    tg_url = None
    if forwarder.telegram_handle:
        handle = forwarder.telegram_handle.lstrip("@").strip()
        if handle:
            tg_url = f"https://t.me/{handle}"

    return {
        "forwarder_id": forwarder.id,
        "stage": stage,
        "language": language,
        "subject": subject,
        "message_text": text,
        "whatsapp_url": wa_url,
        "telegram_url": tg_url,
        "style_used": meta.get("style_used"),
        "similarity_score": meta.get("similarity_score"),
        "attempts": meta.get("attempts"),
    }
