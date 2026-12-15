import asyncio
import email
import imaplib
import json
import uuid
from datetime import datetime, timezone
from email.header import decode_header
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any
import aiosmtplib
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import AppSettings, DailySendStat, Forwarder, Message
from app.services.attachments import save_attachment_bytes


def _today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


async def get_today_sent_count(db: AsyncSession) -> int:
    today = _today_str()
    res = await db.execute(select(DailySendStat).where(DailySendStat.date_str == today))
    stat = res.scalar_one_or_none()
    return stat.emails_sent_count if stat else 0


async def increment_today_sent_count(db: AsyncSession) -> int:
    today = _today_str()
    res = await db.execute(select(DailySendStat).where(DailySendStat.date_str == today))
    stat = res.scalar_one_or_none()
    if stat is None:
        stat = DailySendStat(date_str=today, emails_sent_count=1)
        db.add(stat)
    else:
        stat.emails_sent_count += 1
    await db.flush()
    return stat.emails_sent_count


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(str(chunk))
    return "".join(decoded).strip()


def _is_auto_reply_or_bounce(msg: email.message.Message, sender_addr: str) -> bool:
    sender_low = (sender_addr or "").lower()
    if any(k in sender_low for k in ["mailer-daemon", "postmaster", "no-reply", "noreply", "donotreply"]):
        return True
    auto_submitted = (msg.get("Auto-Submitted") or "").lower()
    if auto_submitted and auto_submitted != "no":
        return True
    if msg.get("X-Autoreply") or msg.get("X-Autorespond"):
        return True
    precedence = (msg.get("Precedence") or "").lower()
    if precedence in ("bulk", "junk", "auto_reply"):
        return True
    return False


async def send_email_message(
    db: AsyncSession,
    settings: AppSettings,
    forwarder: Forwarder,
    subject: str,
    body: str,
    in_reply_to: str | None = None,
    bypass_daily_cap: bool = False,
) -> Message:
    if not forwarder.primary_email:
        raise ValueError("Forwarder does not have a primary email address.")

    sent_today = await get_today_sent_count(db)
    if not bypass_daily_cap and sent_today >= settings.daily_email_limit:
        raise RuntimeError(
            f"Daily email send limit reached ({sent_today}/{settings.daily_email_limit})."
        )

    domain_part = (settings.email_address.split("@")[-1] if "@" in (settings.email_address or "") else "freight-agent.local")
    generated_msg_id = f"<{uuid.uuid4().hex}@{domain_part}>"

    msg_record = Message(
        forwarder_id=forwarder.id,
        channel="email",
        direction="outbound",
        subject=subject,
        body_original=body,
        body_english=body,
        detected_language=forwarder.detected_language,
        email_message_id=generated_msg_id,
        in_reply_to=in_reply_to,
        attachments_json="[]",
        status="dry_run" if settings.dry_run_mode else "sent",
    )

    if settings.dry_run_mode:
        db.add(msg_record)
        forwarder.email_thread_subject = forwarder.email_thread_subject or subject
        forwarder.last_email_message_id = generated_msg_id
        forwarder.last_contacted_at = datetime.now(timezone.utc)
        await increment_today_sent_count(db)
        await db.commit()
        await db.refresh(msg_record)
        return msg_record

    if not settings.email_address or not settings.email_password:
        msg_record.status = "failed"
        msg_record.error_message = "SMTP email address or password is not configured."
        db.add(msg_record)
        await db.commit()
        await db.refresh(msg_record)
        return msg_record

    mime = EmailMessage()
    mime["From"] = f"{settings.sender_name} <{settings.email_address}>"
    mime["To"] = forwarder.primary_email
    mime["Subject"] = subject
    mime["Message-ID"] = generated_msg_id
    if in_reply_to:
        mime["In-Reply-To"] = in_reply_to
        mime["References"] = in_reply_to
    mime.set_content(body, subtype="plain", charset="utf-8")

    try:
        use_tls_direct = settings.smtp_port == 465
        await aiosmtplib.send(
            mime,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.email_address,
            password=settings.email_password,
            start_tls=(settings.smtp_use_tls and not use_tls_direct),
            use_tls=use_tls_direct,
            timeout=25,
        )
        msg_record.status = "sent"
        forwarder.email_thread_subject = forwarder.email_thread_subject or subject
        forwarder.last_email_message_id = generated_msg_id
        forwarder.last_contacted_at = datetime.now(timezone.utc)
        await increment_today_sent_count(db)
    except Exception as exc:
        msg_record.status = "failed"
        msg_record.error_message = str(exc)

    db.add(msg_record)
    await db.commit()
    await db.refresh(msg_record)
    return msg_record


def _sync_fetch_unseen_emails(settings: AppSettings) -> list[dict[str, Any]]:
    if not settings.imap_host or not settings.email_address or not settings.email_password:
        return []
    fetched: list[dict[str, Any]] = []
    mail = imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port)
    try:
        mail.login(settings.email_address, settings.email_password)
        mail.select("INBOX")
        status, data = mail.search(None, "UNSEEN")
        if status != "OK" or not data or not data[0]:
            return []
        msg_nums = data[0].split()[-40:]  # safety cap per poll
        for num in msg_nums:
            st, msg_data = mail.fetch(num, "(RFC822)")
            if st != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            raw_bytes = msg_data[0][1]
            parsed = email.message_from_bytes(raw_bytes)
            _, sender_email = parseaddr(parsed.get("From", ""))
            if _is_auto_reply_or_bounce(parsed, sender_email):
                continue

            subject = _decode_mime_header(parsed.get("Subject"))
            msg_id = (parsed.get("Message-ID") or "").strip()
            in_reply_to = (parsed.get("In-Reply-To") or "").strip()
            references = (parsed.get("References") or "").strip()

            text_parts: list[str] = []
            raw_attachments: list[tuple[str, bytes]] = []

            if parsed.is_multipart():
                for part in parsed.walk():
                    ctype = part.get_content_type()
                    disp = str(part.get("Content-Disposition") or "").lower()
                    filename = part.get_filename()
                    if filename:
                        decoded_fn = _decode_mime_header(filename)
                        payload = part.get_payload(decode=True) or b""
                        raw_attachments.append((decoded_fn, payload))
                    elif ctype == "text/plain" and "attachment" not in disp:
                        payload = part.get_payload(decode=True)
                        if payload:
                            charset = part.get_content_charset() or "utf-8"
                            text_parts.append(payload.decode(charset, errors="replace"))
            else:
                payload = parsed.get_payload(decode=True)
                if payload:
                    charset = parsed.get_content_charset() or "utf-8"
                    text_parts.append(payload.decode(charset, errors="replace"))

            fetched.append(
                {
                    "sender_email": sender_email.lower().strip(),
                    "subject": subject,
                    "message_id": msg_id,
                    "in_reply_to": in_reply_to,
                    "references": references,
                    "body": "\n".join(text_parts).strip(),
                    "attachments": raw_attachments,
                }
            )
    finally:
        try:
            mail.logout()
        except Exception:
            pass
    return fetched


async def poll_imap_replies(db: AsyncSession, settings: AppSettings) -> int:
    """Polls IMAP inbox for unseen replies belonging to tracked forwarders and routes them into state machine."""
    from app.services.state_machine import process_inbound_reply

    if not settings.email_address or not settings.email_password:
        return 0

    raw_items = await asyncio.to_thread(_sync_fetch_unseen_emails, settings)
    processed = 0

    for item in raw_items:
        msg_id = item["message_id"]
        if msg_id:
            dup = await db.execute(select(Message).where(Message.email_message_id == msg_id))
            if dup.scalar_one_or_none():
                continue

        forwarder: Forwarder | None = None
        # 1. Match by In-Reply-To / References
        ref_ids = [r.strip() for r in (item["in_reply_to"] + " " + item["references"]).split() if r.strip()]
        if ref_ids:
            m_res = await db.execute(select(Message).where(Message.email_message_id.in_(ref_ids)).limit(1))
            parent_msg = m_res.scalar_one_or_none()
            if parent_msg:
                f_res = await db.execute(select(Forwarder).where(Forwarder.id == parent_msg.forwarder_id))
                forwarder = f_res.scalar_one_or_none()

        # 2. Match by sender email
        if forwarder is None and item["sender_email"]:
            f_res = await db.execute(
                select(Forwarder).where(Forwarder.primary_email.ilike(item["sender_email"])).limit(1)
            )
            forwarder = f_res.scalar_one_or_none()

        if forwarder is None:
            continue

        saved_attachments = []
        for fn, content in item["attachments"]:
            saved = save_attachment_bytes(forwarder.id, fn, content)
            if saved:
                saved_attachments.append(saved)

        await process_inbound_reply(
            db=db,
            settings=settings,
            forwarder=forwarder,
            channel="email",
            reply_text=item["body"] or "(No text body; see attached rate card)",
            subject=item["subject"],
            email_message_id=msg_id or None,
            in_reply_to=item["in_reply_to"] or None,
            saved_attachments=saved_attachments,
            auto_respond=(not getattr(settings, "one_shot_outreach_only", True)),
        )
        processed += 1

    return processed


async def test_email_connection(settings: AppSettings) -> dict[str, Any]:
    if not settings.email_address or not settings.email_password:
        return {"ok": False, "error": "Email address and password/app-password are required."}
    smtp_ok = False
    imap_ok = False
    errors: list[str] = []

    try:
        use_tls_direct = settings.smtp_port == 465
        client = aiosmtplib.SMTP(
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            use_tls=use_tls_direct,
            timeout=15,
        )
        await client.connect()
        if settings.smtp_use_tls and not use_tls_direct:
            await client.starttls()
        await client.login(settings.email_address, settings.email_password)
        await client.quit()
        smtp_ok = True
    except Exception as exc:
        errors.append(f"SMTP error: {exc}")

    def _test_imap() -> None:
        m = imaplib.IMAP4_SSL(settings.imap_host, settings.imap_port)
        try:
            m.login(settings.email_address, settings.email_password)
            m.select("INBOX")
        finally:
            try:
                m.logout()
            except Exception:
                pass

    try:
        await asyncio.to_thread(_test_imap)
        imap_ok = True
    except Exception as exc:
        errors.append(f"IMAP error: {exc}")

    return {
        "ok": smtp_ok and imap_ok,
        "smtp_ok": smtp_ok,
        "imap_ok": imap_ok,
        "error": "; ".join(errors) if errors else None,
    }
