"""
Idempotent DB Backfill for FreightAgent PH:
1. Populates deterministic fb_outreach_status + fb_outreach_reason on existing Facebook leads
   strictly from hard evidence (SQLite outbound messages + data/fb_freight_state.json). Zero guesswork.
2. Backfills viber_number and E.164-normalized whatsapp_number from existing notes/messages/phones.
3. Recovers missing Facebook URLs from notes & strips noisy parenthetical tags from company_name.
4. Marks verified legacy non-PH / non-forwarder rows as DISQUALIFIED_HARD with clear audit notes.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from fb_contacts import normalize_phone, parse_contacts_from_text_and_links
from runtime_paths import DATA_DIR

FB_URL_IN_TEXT_RE = re.compile(r"https?://(?:www\.|m\.)?facebook\.com/[^\s\)\"']+", re.IGNORECASE)
LEGACY_NON_PH_OR_PRODUCT_RULES: list[tuple[str, str]] = [
    ("airseaindia.com", "Legacy off-lane lead (India forwarder, not China-to-PH DDP)"),
    ("china to sa shipping", "Legacy off-lane lead (Saudi Arabia / South Africa route, not PH)"),
    ("gulf star shipping", "Legacy off-lane lead (Middle East / GCC shipping, not China-to-PH)"),
    ("cargo dry desiccant", "Legacy non-forwarder product factory (desiccant manufacturer)"),
]


def _ensure_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(forwarders)").fetchall()}
    needed = [
        ("viber_number", "ALTER TABLE forwarders ADD COLUMN viber_number VARCHAR(100)"),
        ("fb_outreach_status", "ALTER TABLE forwarders ADD COLUMN fb_outreach_status VARCHAR(40)"),
        ("fb_outreach_reason", "ALTER TABLE forwarders ADD COLUMN fb_outreach_reason TEXT"),
        ("fb_outreach_checked_at", "ALTER TABLE forwarders ADD COLUMN fb_outreach_checked_at DATETIME"),
        ("wa_status", "ALTER TABLE forwarders ADD COLUMN wa_status VARCHAR(40)"),
        ("wa_sent_number", "ALTER TABLE forwarders ADD COLUMN wa_sent_number VARCHAR(64)"),
        ("wa_last_checked_at", "ALTER TABLE forwarders ADD COLUMN wa_last_checked_at DATETIME"),
    ]
    for col, ddl in needed:
        if col not in cols:
            conn.execute(ddl)


def backfill_db(db_path: Path, fb_state_path: Path | None = None, dry_run: bool = False) -> dict[str, int]:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    fb_state: dict[str, Any] = {}
    st_file = fb_state_path or (db_path.parent / "fb_freight_state.json")
    if st_file.exists():
        try:
            fb_state = json.loads(st_file.read_text(encoding="utf-8"))
        except Exception:
            fb_state = {}

    skipped_no_msg = {int(x) for x in (fb_state.get("skipped_no_message_ids") or []) if str(x).isdigit()}
    skipped_unreach = {int(x) for x in (fb_state.get("skipped_unreachable_ids") or []) if str(x).isdigit()}

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    _ensure_columns(conn)

    now_iso = datetime.now(timezone.utc).isoformat()
    stats = {
        "fb_status_backfilled": 0,
        "viber_found": 0,
        "wa_normalized": 0,
        "urls_recovered": 0,
        "names_cleaned": 0,
        "legacy_disqualified": 0,
    }

    rows = conn.execute("SELECT * FROM forwarders ORDER BY id").fetchall()
    for row in rows:
        fid = int(row["id"])
        cname = (row["company_name"] or "").strip()
        url = (row["website_url"] or "").strip()
        src = (row["source"] or "").strip()
        state = (row["state"] or "").strip()
        notes = (row["notes"] or "").strip()
        email = (row["primary_email"] or "").strip()
        wa = (row["whatsapp_number"] or "").strip()
        viber = (row["viber_number"] or "").strip()
        fb_status = (row["fb_outreach_status"] or "").strip()

        updates: dict[str, Any] = {}

        # 1. Clean noisy parenthetical promo suffix in company_name (preserve in notes)
        if "(china-philippines sea freight promoter)" in cname.lower():
            clean_name = re.sub(r"\s*\([^)]*promoter[^)]*\)\s*", "", cname, flags=re.IGNORECASE).strip()
            if clean_name and clean_name != cname:
                updates["company_name"] = clean_name
                if cname not in notes:
                    notes = f"{notes} | Original label: {cname}".strip(" |")
                    updates["notes"] = notes
                cname = clean_name
                stats["names_cleaned"] += 1

        # 2. Recover missing Facebook URL from notes if website_url is blank
        if not url and notes:
            um = FB_URL_IN_TEXT_RE.search(notes)
            if um:
                recovered = um.group(0).rstrip(".,);'")
                updates["website_url"] = recovered
                url = recovered
                stats["urls_recovered"] += 1

        # 3. Extract/backfill Viber + normalized WhatsApp from notes + message bodies
        msg_rows = conn.execute(
            "SELECT channel, direction, body_original, body_english, created_at FROM messages WHERE forwarder_id=? ORDER BY id",
            (fid,),
        ).fetchall()
        blob_parts = [notes] + [f"{m['body_original'] or ''} {m['body_english'] or ''}" for m in msg_rows]
        parsed = parse_contacts_from_text_and_links("\n".join(blob_parts), [])

        if not viber and parsed.get("viber_number"):
            updates["viber_number"] = parsed["viber_number"]
            viber = parsed["viber_number"]
            stats["viber_found"] += 1

        if wa:
            norm_wa = normalize_phone(wa)
            if norm_wa and norm_wa != wa:
                updates["whatsapp_number"] = norm_wa
                wa = norm_wa
                stats["wa_normalized"] += 1
        elif parsed.get("whatsapp_number"):
            updates["whatsapp_number"] = parsed["whatsapp_number"]
            wa = parsed["whatsapp_number"]
            stats["wa_normalized"] += 1

        # 4. Flag verified legacy non-PH / non-forwarder rows cleanly
        if state != "DISQUALIFIED_HARD":
            check_blob = f"{cname} {email} {url}".lower()
            for needle, dq_reason in LEGACY_NON_PH_OR_PRODUCT_RULES:
                if needle in check_blob:
                    updates["state"] = "DISQUALIFIED_HARD"
                    if dq_reason not in notes:
                        notes = f"{notes} | [AUTO-AUDIT DISQUALIFIED] {dq_reason}".strip(" |")
                        updates["notes"] = notes
                    state = "DISQUALIFIED_HARD"
                    stats["legacy_disqualified"] += 1
                    break

        # 5. Deterministic FB Outreach Proof backfill (zero guesswork!)
        is_fb = (
            "facebook.com" in url.lower()
            or "fb.com" in url.lower()
            or "facebook" in src.lower()
            or "fb " in notes.lower()
            or "facebook.com" in notes.lower()
        )
        if is_fb and not fb_status:
            fb_outs = [m for m in msg_rows if (m["channel"] or "").lower() == "facebook" and (m["direction"] or "").lower() == "outbound"]
            if fb_outs:
                last_ts = fb_outs[-1]["created_at"] or ""
                updates["fb_outreach_status"] = "SENT_VERIFIED"
                updates["fb_outreach_reason"] = f"Verified in DB: {len(fb_outs)} outbound Messenger message(s) (last: {str(last_ts)[:16]})"
                updates["fb_outreach_checked_at"] = now_iso
                stats["fb_status_backfilled"] += 1
            elif "[already_contacted:" in notes.lower():
                updates["fb_outreach_status"] = "ALREADY_IN_MESSENGER"
                updates["fb_outreach_reason"] = "Marked already contacted in Messenger (workmate-safe lock)"
                updates["fb_outreach_checked_at"] = now_iso
                stats["fb_status_backfilled"] += 1
            elif fid in skipped_no_msg:
                updates["fb_outreach_status"] = "NO_MESSAGE_BUTTON"
                updates["fb_outreach_reason"] = "Logged in fb_freight_state.json (skipped_no_message_ids): bot visited FB page and saw no Message button"
                updates["fb_outreach_checked_at"] = now_iso
                stats["fb_status_backfilled"] += 1
            elif fid in skipped_unreach:
                updates["fb_outreach_status"] = "NON_FRIEND_RESTRICTED" if url else "NO_FB_PAGE_URL"
                updates["fb_outreach_reason"] = "Logged in fb_freight_state.json (skipped_unreachable_ids): Messenger unreachable or restricted"
                updates["fb_outreach_checked_at"] = now_iso
                stats["fb_status_backfilled"] += 1
            elif (not url) or ("/groups/" in url.lower()):
                updates["fb_outreach_status"] = "NO_FB_PAGE_URL"
                updates["fb_outreach_reason"] = "Harvested from FB Group post only (no direct FB Page URL)"
                updates["fb_outreach_checked_at"] = now_iso
                stats["fb_status_backfilled"] += 1
            else:
                updates["fb_outreach_status"] = "NOT_ATTEMPTED_YET"
                updates["fb_outreach_reason"] = "Valid FB Page URL on file; not visited by FB chatter yet"
                updates["fb_outreach_checked_at"] = now_iso
                stats["fb_status_backfilled"] += 1

        if updates and not dry_run:
            set_clause = ", ".join(f"{k}=?" for k in updates.keys())
            conn.execute(f"UPDATE forwarders SET {set_clause} WHERE id=?", [*updates.values(), fid])

    if not dry_run:
        conn.commit()
    conn.close()
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill Viber/WA contacts, FB URLs, and deterministic FB proof statuses")
    parser.add_argument("--db", default=str(DATA_DIR / "freight_agent.db"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    stats = backfill_db(Path(args.db), dry_run=args.dry_run)
    print(json.dumps({"dry_run": args.dry_run, "db": args.db, **stats}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
