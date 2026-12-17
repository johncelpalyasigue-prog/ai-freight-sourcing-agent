"""
Ultra-fast (<0.3s, 0 LLM tokens) 1-shot plain-Taglish status snapshot for Hermes Telegram replies.
Prevents Hermes (qwen3.8-flash) from spending 10-15 tool calls exploring SQLite & logs when
the boss simply asks 'update' or 'status'.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PHT = ZoneInfo("Asia/Manila")

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
DB_PATH = DATA_DIR / "freight_agent.db"
FB_STATE = DATA_DIR / "fb_freight_state.json"
ALI_STATE = DATA_DIR / "alibaba_freight_state.json"


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def main() -> int:
    if not DB_PATH.exists():
        print("Wala pang database (freight_agent.db).")
        return 0

    now_pht = datetime.now(PHT)
    today = now_pht.strftime("%Y-%m-%d")
    fb_st = _load_json(FB_STATE)
    ali_st = _load_json(ALI_STATE)
    # Daily counters live in the bot state files, but they are NOT incremented by every
    # send path (watcher replies / nudges bypass daily_dms) -> trust the messages table.
    fb_dms_today = None
    ali_dms_today = None

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        s_cols = {r[1] for r in conn.execute("PRAGMA table_info(app_settings)").fetchall()}
        if "fb_enabled" in s_cols and "alibaba_enabled" in s_cols:
            srow = conn.execute("SELECT automation_paused, fb_enabled, alibaba_enabled FROM app_settings LIMIT 1").fetchone()
            paused = bool(srow[0]) if srow else False
            fb_on = bool(srow[1]) if srow else True
            ali_on = bool(srow[2]) if srow else True
        else:
            paused = bool((conn.execute("SELECT automation_paused FROM app_settings LIMIT 1").fetchone() or [0])[0])
            fb_on, ali_on = True, True
        if (ROOT / "data" / "automation_paused.flag").exists():
            paused = True
        if (ROOT / "data" / "fb_paused.flag").exists():
            fb_on = False
        if (ROOT / "data" / "alibaba_paused.flag").exists():
            ali_on = False

        fwds = conn.execute(
            """
            SELECT f.id, f.company_name, f.source, f.website_url, f.state,
                   f.last_contacted_at, f.last_reply_at,
                   q.air_rate_per_kg, q.air_currency, q.lcl_rate_per_cbm, q.lcl_currency,
                   q.cod_delivery_first_status, q.ddp_to_hc_status, q.compliance_score
            FROM forwarders f
            LEFT JOIN quotes q ON q.forwarder_id = f.id
            WHERE f.state NOT IN ('DISQUALIFIED_HARD', 'DISQUALIFIED')
            ORDER BY COALESCE(q.compliance_score, 0) DESC, f.updated_at DESC
            """
        ).fetchall()

        total = len(fwds)
        contacted = sum(1 for r in fwds if r["last_contacted_at"])
        replied = sum(1 for r in fwds if r["last_reply_at"])
        completed = sum(1 for r in fwds if r["state"] in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED"))
        ali_total = sum(
            1
            for r in fwds
            if (r["source"] or "").startswith("alibaba") or "alibaba.com" in (r["website_url"] or "").lower()
        )
        fb_total = total - ali_total

        quoted = [r for r in fwds if r["air_rate_per_kg"] or r["lcl_rate_per_cbm"]]

        recent_in = conn.execute(
            """
            SELECT f.company_name, m.channel, m.body_original
            FROM messages m
            JOIN forwarders f ON f.id = m.forwarder_id
            WHERE m.direction = 'inbound' AND substr(m.created_at, 1, 10) = ?
            ORDER BY m.id DESC
            LIMIT 4
            """,
            (today,),
        ).fetchall()
        conn_sent = {
            (r["channel"], r["d"]): r["n"]
            for r in conn.execute(
                """
                SELECT channel, substr(created_at, 1, 10) AS d, COUNT(*) AS n
                FROM messages
                WHERE direction = 'outbound' AND status = 'sent' AND substr(created_at, 1, 10) = ?
                GROUP BY channel, d
                """,
                (today,),
            ).fetchall()
        }
    finally:
        conn.close()

    if fb_dms_today is None:
        fb_dms_today = conn_sent.get(("facebook", today), 0)
    if ali_dms_today is None:
        ali_dms_today = conn_sent.get(("alibaba", today), 0)

    if paused or (not fb_on and not ali_on):
        status_txt = "⏸️ Naka-PAUSE"
    elif fb_on and ali_on:
        status_txt = "🟢 Tumatakbo (FB + Alibaba)"
    elif fb_on:
        status_txt = "🔵 Tumatakbo (Facebook ONLY)"
    else:
        status_txt = "🟠 Tumatakbo (Alibaba ONLY)"
    lines = [
        f"📊 FreightAgent PH Update ({now_pht.strftime('%I:%M %p').lstrip('0')} PHT)",
        f"• Status: {status_txt}",
        f"• Active Forwarders: {total} (Facebook: {fb_total} | Alibaba: {ali_total})",
        f"• Na-message na: {contacted} | Nag-reply na: {replied} | Kumpleto na: {completed}",
        f"• Na-send Today: Facebook {fb_dms_today} DMs | Alibaba {ali_dms_today}/6 DMs",
        "",
        "💰 Mga May Quote Na (Air & Sea LCL):",
    ]
    if quoted:
        for r in quoted[:6]:
            ch = "Alibaba" if ((r["source"] or "").startswith("alibaba") or "alibaba.com" in (r["website_url"] or "").lower()) else "FB"
            air = f"{r['air_currency'] or ''} {r['air_rate_per_kg']}/kg".strip() if r["air_rate_per_kg"] else "—"
            lcl = f"{r['lcl_currency'] or ''} {r['lcl_rate_per_cbm']}/CBM".strip() if r["lcl_rate_per_cbm"] else "—"
            cod = {"yes": "COD ✅", "negotiable": "COD 🟡", "no": "No COD"}.get(r["cod_delivery_first_status"] or "", "")
            lines.append(f"• {r['company_name']} ({ch}) — Air: {air} | LCL: {lcl}" + (f" | {cod}" if cod else ""))
    else:
        lines.append("• Wala pang rates na na-save.")

    if recent_in:
        lines.append("")
        lines.append("💬 Pinakabagong Replies Today:")
        seen_names = set()
        for r in recent_in:
            if r["company_name"] in seen_names:
                continue
            seen_names.add(r["company_name"])
            ch = "Alibaba" if (r["channel"] or "").lower() == "alibaba" else "FB"
            snip = " ".join((r["body_original"] or "").split())[:95]
            lines.append(f"• {r['company_name']} ({ch}): \"{snip}\"")

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
