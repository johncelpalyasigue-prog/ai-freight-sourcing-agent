"""
Modular 48-Hour Polite Nudge Helper for Facebook Messenger (Max 1x per forwarder).
Keeps fb_messenger_watcher.py clean and compact.
"""
from __future__ import annotations

import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from fb_human import human_open_thread


def _parse_iso_utc(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def is_nudge_eligible(
    fwd: dict[str, Any],
    now_utc: datetime | None = None,
    min_hours: int = 48,
) -> bool:
    """
    Returns True iff forwarder has been waiting >=48h in INITIAL_SENT, PARTIAL_QUOTE_FOLLOWUP,
    or REQUESTING_WAREHOUSE_DETAILS where WE sent the last message and have 0 prior nudges.
    """
    if fwd.get("state") not in ("INITIAL_SENT", "PARTIAL_QUOTE_FOLLOWUP", "REQUESTING_WAREHOUSE_DETAILS"):
        return False
    if int(fwd.get("nudge_count") or 0) >= 1:
        return False
    if not (fwd.get("fb_thread_id") or fwd.get("fb_page_id")):
        return False
    last_contact = _parse_iso_utc(fwd.get("last_contacted_at"))
    if last_contact is None:
        return False
    last_reply = _parse_iso_utc(fwd.get("last_reply_at"))
    if last_reply is not None and last_reply > last_contact:
        # They replied AFTER our last outbound message -> Watcher should reply, NOT nudge!
        return False
    ref_now = now_utc or datetime.now(timezone.utc)
    return (ref_now - last_contact) >= timedelta(hours=min_hours)


def run_48h_nudges(
    page,
    client,
    forwarders: list[dict[str, Any]],
    state: dict[str, Any],
    send_fn: Callable[[Any, str], bool],
    log_fn: Callable[[str], None],
    save_state_fn: Callable[[dict[str, Any]], None],
    live: bool,
    max_nudges: int = 2,
    one_shot_outreach_only: bool = True,
) -> int:
    """Sends at most ONE super-short polite bump to forwarders silent for >=48 hours (disabled in one-shot mode)."""
    if one_shot_outreach_only:
        return 0
    eligible = [f for f in forwarders if is_nudge_eligible(f)][:max_nudges]
    if not eligible:
        return 0

    sent = 0
    for fwd in eligible:
        fid = fwd["id"]
        cname = fwd["company_name"]
        tid = str(fwd.get("fb_thread_id") or fwd.get("fb_page_id"))
        try:
            dr = client.post(f"/api/forwarders/{fid}/assisted-draft?channel=facebook&stage_override=nudge_48h")
            if dr.status_code != 200:
                continue
            msg = (dr.json().get("message_text") or "").strip()[:300]
            if not msg:
                continue

            if not live:
                log_fn(f"[DRY-RUN 48h NUDGE] {cname} (thread={tid}): {msg}")
                continue

            human_open_thread(page, tid, f"https://www.facebook.com/messages/t/{tid}")
            page.wait_for_timeout(random.randint(1800, 3000))
            if send_fn(page, msg, expected_company=cname, expected_tid=tid):
                sent += 1
                state.setdefault("last_outbound_by_thread", {})[tid] = msg
                save_state_fn(state)
                try:
                    client.patch(f"/api/forwarders/{fid}", json={"nudge_count": 1})
                    client.post(
                        f"/api/forwarders/{fid}/mark-assisted-sent",
                        data={"channel": "facebook", "body": msg},
                    )
                except Exception:
                    pass
                log_fn(f"[SENT 48h NUDGE] {cname} (thread={tid}): {msg}")
                if sent < len(eligible):
                    time.sleep(random.randint(30, 60))
        except Exception as exc:
            log_fn(f"48h nudge warning for {cname}: {exc}")
    return sent
