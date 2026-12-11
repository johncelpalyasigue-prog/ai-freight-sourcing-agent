---
name: freight-ops
description: "Operate FreightAgent PH API (:8000), locked FB scripts, watchdog, and Excel/Telegram export."
version: 1.2.0
---

# freight-ops

Host: `http://127.0.0.1:8000` | Always set `$env:NO_PROXY = "127.0.0.1,localhost"`.
Python: `C:\FreightAgent\backend\.venv\Scripts\python.exe`

## Scripts
- Harvest: `scripts\fb_group_harvester.py --max-leads 10 --live`
- Auto-Chat: `scripts\fb_auto_chatter.py --max-dms 3 --live --jitter`
- Watch + 48h Nudge: `scripts\fb_messenger_watcher.py --max-replies 35 --live`
- Organic Feed/Reels: `scripts\fb_organic_activity.py --jitter` (0 tokens, read-only)
- Watchdog: `scripts\health_watchdog.py --verbose`

## Key API Routes
- `GET /api/dashboard/stats` — pipeline counts
- `GET /api/forwarders?limit=200` — forwarders & quotes
- `POST /api/forwarders/{id}/assisted-draft?channel=facebook` (`or alibaba`) — unique AI draft
- `POST /api/forwarders/{id}/paste-reply` — parse reply/image/PDF
- `POST /api/scheduler/pause` & `/resume` — Global Kill-Switch (`data/automation_paused.flag`)
- `POST /api/scheduler/channel-mode` — Switch channel mode: `{"mode": "fb_only" | "alibaba_only" | "both" | "paused"}` or `{"fb_enabled": bool, "alibaba_enabled": bool}` (syncs DB + `data/fb_paused.flag` / `data/alibaba_paused.flag`)
- `GET /api/export/excel` — Active + Excluded tabs + Quote Evidence
- `POST /api/export/telegram-digest` & `/telegram-alert` — boss Telegram `.xlsx` & instant alerts
