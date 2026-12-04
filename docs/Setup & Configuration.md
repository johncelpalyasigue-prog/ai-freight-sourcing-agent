---
title: Setup & Configuration
tags:
  - freight-agent
  - setup
  - qwen
  - email
  - telegram
---

# Setup & Configuration

Back to [[How It Works]]

---

## 1. Starting the Application & Dedicated Browsers

1. Open the project folder `Freight Forwarder Automation Agent`.
2. Double-click **`start.bat`** (or **`start_autopilot.bat`** for backend + Chrome + Hermes gateway together) — starts FastAPI + React UI on **`http://127.0.0.1:8000`** (`data/freight_agent.db`).
3. **Dedicated Facebook Chrome (`:9222`):** Double-click **`launch_fb_browser.bat`** → opens isolated profile `C:\SBAutomation\FreightFB` (keep hands-off while FB crons are active; ideal to use a dedicated work FB account).
4. **Dedicated Alibaba Chrome (`:9223`):** Double-click **`launch_alibaba_browser.bat`** → opens isolated profile `C:\SBAutomation\FreightAlibaba` (runs concurrently with Facebook with zero lock collisions).

---

## 2. Settings & Campaign Checklist

Open **Settings & Campaign** in the left sidebar and configure each section:

### Campaign Cargo & Destination Profile
- **Product Name:** `Unbranded indoor LED lighting fixtures`
- **Product Specs:** `No brand (unbranded), NO batteries, NO magnets, NO chemicals, NO liquid substances; corrugated box packaging; no fixed dimensions/weight/photos yet`
- **Preferred China Hubs:** `Guangzhou, Foshan, Zhongshan (Guzhen), Shenzhen, Yiwu`
- **PH Destination Name:** `our warehouse in Baesa, Quezon City` *(STRICT RULE: NEVER write `"HC"` or `"HC Warehouse"` in outgoing messages)*
- **PH Destination Address:** `Baesa, Quezon City, Philippines`
- Click **Save Campaign**.

### AI Brain — Qwen 3.8 Flash (Non-Thinking)
- **Base URL:** DashScope OpenAI-compatible endpoint (`https://dashscope-intl.aliyuncs.com/compatible-mode/v1`)
- **Model Name:** `qwen3.8-flash` (`enable_thinking=False` enforced in backend & Hermes)
- **API Key:** Paste your Qwen Cloud API key (stored locally only — never committed).
- Click **Test Qwen Connection** to confirm `OK`.

### Autonomous Email (SMTP & IMAP)
- **Gmail Recommended Setup:**
  - SMTP Host: `smtp.gmail.com` · Port: `587` (TLS)
  - IMAP Host: `imap.gmail.com` · Port: `993` (SSL)
  - Use a **16-character Google App Password** (not your normal login password) with 2-Step Verification enabled.
- Click **Test SMTP & IMAP** — both must report green before switching to Live Mode.

### Telegram Boss Alerts (Optional)
1. Message `@BotFather` on Telegram → `/newbot` → copy the **Bot Token**.
2. Send a message to your new bot (or add it to your boss's group) and grab the **Chat ID**.
3. Check **Enable instant Telegram alerts** and click **Send Test Alert**.

### Optional Discovery API (Hybrid)
- **Default:** `DuckDuckGo (Zero API Key)` — completely free, no key required.
- **Optional Upgrade:** Switch to `Serper.dev` or `Tavily` and paste a free-tier API key for higher-volume Google Search coverage.

---

## 3. Built-In Safety Guardrails

> [!warning] Dry-Run Mode Starts ON
> On first launch, **DRY-RUN MODE (Safe Simulation)** is enabled. Outbound emails are logged locally as `dry_run` without touching real inboxes until you click the top-bar badge to switch to **LIVE EMAIL MODE**.

- **Global Pause Kill-Switch (`POST /api/scheduler/pause` & `data/automation_paused.flag`):** Instantly stops ALL automation — Watchdog (`health_watchdog.py`), FB Harvester/Chatter/Watcher/Organic, and Alibaba (`:9223`) scripts will exit cleanly and **will NOT relaunch Chrome** while paused.
- **Hard Pre-Send Safety Gates (`scripts/fb_safety.py`):** Strict `fb_thread_id` allowlist, `/messages/t/` URL + active chat header verify, auto-close floating mini-chats, final outbound language/content sanity lock, and instant Telegram `[NEEDS_HUMAN]` alerts (`POST /api/export/telegram-alert`).
- **Daily Caps:** Email `20/day`; Facebook warm-up `5→8→12/day`; Alibaba `5/day`; any FB checkpoint (24h) or Alibaba login/CAPTCHA gate (12h) triggers an immediate pause + Telegram alert.

---

Next: [[Discovery & Outreach Workflow]]
