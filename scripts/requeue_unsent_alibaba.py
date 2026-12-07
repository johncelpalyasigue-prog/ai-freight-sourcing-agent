"""
Re-queues Alibaba forwarders that were falsely marked INITIAL_SENT before the Send-button fix.

Safety rules:
- Never resets leads that have inbound replies (ali_in > 0) or non-INITIAL_SENT progression states.
- Defaults to --dry-run; requires --apply to mutate SQLite and data/alibaba_freight_state.json.
- Supports explicit --ids (e.g. 57,62,63,69,78) or optional --check-cdp to cross-check live
  message.alibaba.com "All" inbox threads so truly-messaged leads (like #55) are skipped.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "freight_agent.db"
DEFAULT_STATE = ROOT / "data" / "alibaba_freight_state.json"


def collect_inbox_company_texts(cdp_url: str) -> list[str]:
    """Reads conversation snippets from the live message.alibaba.com 'All' tab via CDP."""
    from playwright.sync_api import sync_playwright

    texts: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=15000)
        page = browser.contexts[0].pages[0]
        if "message.alibaba.com" not in (page.url or "").lower():
            page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(2000)
        all_chip = page.locator('button.conv-list-header__chip:has-text("All"), button:has-text("All")').first
        if all_chip.count() > 0 and all_chip.is_visible():
            all_chip.click(force=True, timeout=3000)
            page.wait_for_timeout(1200)
        rows = page.evaluate(
            """() => Array.from(document.querySelectorAll('.contact-item-container, [class*="session-item"], [role="listitem"]'))
            .map(el => (el.innerText || '').trim().toLowerCase()).filter(Boolean)"""
        )
        texts.extend(rows or [])
    return texts


def _matches_inbox_text(company_name: str, inbox_texts: list[str]) -> bool:
    name_low = " ".join((company_name or "").lower().split())
    if not name_low:
        return False
    stop_words = {
        "co", "ltd", "limited", "inc", "corp", "llc", "company", "group",
        "shenzhen", "guangzhou", "shanghai", "dongguan", "changsha", "guangdong", "china",
    }
    raw_tokens = [
        tok.strip(",.()[]")
        for tok in name_low.replace(",", " ").replace(".", " ").split()
    ]
    brand_tokens = [tok for tok in raw_tokens if len(tok) >= 4 and tok not in stop_words]
    prefix = name_low[:16]
    for blob in inbox_texts:
        norm_blob = " ".join(blob.split())
        if prefix and prefix in norm_blob:
            return True
        if len(brand_tokens) >= 2 and all(t in norm_blob for t in brand_tokens[:2]):
            return True
        if len(brand_tokens) == 1 and brand_tokens[0] in norm_blob:
            return True
    return False


def find_requeue_candidates(
    conn: sqlite3.Connection,
    *,
    explicit_ids: set[int] | None = None,
    inbox_texts: list[str] | None = None,
    cid_to_fwd: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Returns INITIAL_SENT Alibaba leads eligible to be safely reset to DISCOVERED."""
    known_cids_fwds = set((cid_to_fwd or {}).values())
    rows = conn.execute(
        """
        SELECT f.id, f.company_name, f.state, f.last_contacted_at, f.last_reply_at,
               (SELECT COUNT(*) FROM messages m
                WHERE m.forwarder_id = f.id AND m.channel = 'alibaba' AND m.direction = 'inbound') AS ali_in
        FROM forwarders f
        WHERE (f.website_url LIKE '%alibaba.com%' OR f.source LIKE 'alibaba%')
          AND f.state = 'INITIAL_SENT'
          AND f.last_reply_at IS NULL
        ORDER BY f.id
        """
    ).fetchall()

    candidates: list[dict[str, Any]] = []
    for row in rows:
        fid = int(row["id"])
        cname = str(row["company_name"] or "")
        if int(row["ali_in"] or 0) > 0 or fid in known_cids_fwds:
            continue
        if explicit_ids is not None and fid not in explicit_ids:
            continue
        if inbox_texts is not None and _matches_inbox_text(cname, inbox_texts):
            continue
        candidates.append(
            {
                "id": fid,
                "company_name": cname,
                "last_contacted_at": row["last_contacted_at"],
            }
        )
    return candidates


def requeue_unsent_alibaba(
    db_path: Path,
    state_path: Path,
    *,
    explicit_ids: set[int] | None = None,
    inbox_texts: list[str] | None = None,
    apply: bool = False,
    today_str: str | None = None,
) -> dict[str, Any]:
    """Finds and optionally resets un-sent INITIAL_SENT Alibaba leads so they get messaged via Chat now."""
    today = today_str or datetime.now().strftime("%Y-%m-%d")
    state: dict[str, Any] = {}
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        candidates = find_requeue_candidates(
            conn,
            explicit_ids=explicit_ids,
            inbox_texts=inbox_texts,
            cid_to_fwd=state.get("cid_to_fwd") or {},
        )
        candidate_ids = [c["id"] for c in candidates]
        if not apply or not candidate_ids:
            return {"applied": False, "requeued": candidates, "deleted_outbound_messages": 0}

        placeholders = ",".join("?" for _ in candidate_ids)
        today_out_count = conn.execute(
            f"""
            SELECT COUNT(*) FROM messages
            WHERE forwarder_id IN ({placeholders})
              AND channel = 'alibaba'
              AND direction = 'outbound'
              AND date(created_at, 'localtime') = ?
            """,
            (*candidate_ids, today),
        ).fetchone()[0]

        del_cur = conn.execute(
            f"""
            DELETE FROM messages
            WHERE forwarder_id IN ({placeholders})
              AND channel = 'alibaba'
              AND direction = 'outbound'
            """,
            candidate_ids,
        )
        conn.execute(
            f"""
            UPDATE forwarders
            SET state = 'DISCOVERED',
                last_contacted_at = NULL,
                follow_up_count = 0,
                next_followup_at = NULL,
                nudge_count = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id IN ({placeholders})
            """,
            candidate_ids,
        )
        conn.commit()
    finally:
        conn.close()

    if state_path.exists():
        id_set = set(candidate_ids)
        old_nudged = set(state.get("nudged_ids") or [])
        state["contacted_ids"] = [fid for fid in (state.get("contacted_ids") or []) if fid not in id_set]
        state["nudged_ids"] = [fid for fid in (state.get("nudged_ids") or []) if fid not in id_set]
        daily_sent = state.get("daily_sent") or {}
        if today in daily_sent and today_out_count:
            daily_sent[today] = max(0, int(daily_sent[today] or 0) - int(today_out_count))
            state["daily_sent"] = daily_sent
            state["last_idle_dm_at"] = 0
        last_followup_ts = float(state.get("last_followup_at") or 0)
        followup_today = last_followup_ts > 0 and datetime.fromtimestamp(last_followup_ts).strftime("%Y-%m-%d") == today
        if followup_today and any(fid in old_nudged for fid in candidate_ids):
            daily_followups = state.get("daily_followups") or {}
            if today in daily_followups and int(daily_followups[today] or 0) > 0:
                daily_followups[today] = max(0, int(daily_followups[today] or 0) - 1)
                state["daily_followups"] = daily_followups
            state["last_followup_at"] = 0
        state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "applied": True,
        "requeued": candidates,
        "deleted_outbound_messages": int(del_cur.rowcount or 0),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-queue unsent INITIAL_SENT Alibaba forwarders.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--ids", default="", help="Comma-separated forwarder IDs to reset (e.g. 57,62,63,69,78)")
    parser.add_argument("--check-cdp", default="", help="Optional CDP URL (e.g. http://127.0.0.1:9223) to check live inbox")
    parser.add_argument("--apply", action="store_true", help="Apply reset to SQLite DB and state JSON (default: dry-run)")
    args = parser.parse_args()

    explicit_ids = {int(x.strip()) for x in args.ids.split(",") if x.strip()} if args.ids.strip() else None
    inbox_texts = collect_inbox_company_texts(args.check_cdp) if args.check_cdp.strip() else None
    if explicit_ids is None and inbox_texts is None:
        raise SystemExit("Pass either --ids <comma-separated IDs> or --check-cdp <http://127.0.0.1:9223> so live chats are never falsely reset.")

    res = requeue_unsent_alibaba(
        args.db,
        args.state,
        explicit_ids=explicit_ids,
        inbox_texts=inbox_texts,
        apply=args.apply,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
