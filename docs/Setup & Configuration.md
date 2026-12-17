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
2. Choose your launch mode:
   - **Both FB + Alibaba:** Double-click **`start_autopilot.bat`** (or **`start_other_pc.bat`** on another PC).
   - **Facebook Agent ONLY (`:9222`):** Double-click **`start_fb_only.bat`** (or run `start_autopilot.bat fb`). Skips Alibaba Chrome (`:9223`) and pauses Alibaba jobs & watchdog checks.
   - **Alibaba Agent ONLY (`:9223`):** Double-click **`start_alibaba_only.bat`** (or run `start_autopilot.bat alibaba`). Skips Facebook Chrome (`:9222`) and pauses FB jobs & watchdog checks.
   - **Dashboard & API only:** Double-click **`start.bat`**.
3. You can also switch modes live at any time without restarting via the **Dashboard top bar** (`FB + ALI` | `FB ONLY` | `ALIBABA ONLY` | `PAUSED`), **Telegram** (`"fb only"`, `"fb lang"`, `"alibaba only"`, `"taobao lang"`, `"both"`, `"pause fb"`, `"pause alibaba"`), or **Hermes** (`POST /api/scheduler/channel-mode`).
4. **Dedicated Facebook Chrome (`:9222`):** `launch_fb_browser.bat` → isolated profile `C:\SBAutomation\FreightFB` (launched with `--restore-last-session` so session-only login cookies persist across restarts; reopens saved tabs without adding duplicates).
5. **Dedicated Alibaba Chrome (`:9223`):** `launch_alibaba_browser.bat` → isolated profile `C:\SBAutomation\FreightAlibaba` (launched with `--restore-last-session` so Alibaba/Google login cookies persist across restarts; reopens saved tabs without adding duplicates).

### Startup vs. Autopilot Behavior (What Happens Right When You Open the App)
- **Opening `start.bat` ONLY:** Starts the **FastAPI Backend + Dashboard (`:8000`)** only. It does **NOT** launch Facebook Chrome (`:9222`), Alibaba Chrome (`:9223`), or the Hermes/Autopilot scheduler.
- **Opening `start_autopilot.bat`** *(or having `Hermes_Gateway` Scheduled Task running + both Chrome windows open)*: Launches all 4 components, **but intentionally does NOT blast actions at second 0** — it follows the safe clock-based PH schedule (`9:00 AM – 8:00 PM`):
  - **Within 1–5 minutes** (at the next `:00 / :05 / :10 ...` mark between `9 AM – 8 PM`): both `freight-messenger-watcher` and `freight-alibaba-watcher` wake up, check replies first, and trigger Smart Idle-Fill (1 DM or auto-search if quiet and under daily cap).
  - **Outside `9:00 AM – 8:00 PM`:** Stays quietly parked until `9:00 AM` next day (unless you manually click a trigger button inside **Live Browser View**).
  - **If `Pause Agent` is active** in the Dashboard top bar: **nothing runs** until you click **Resume Agent**.

---

## 2. Settings & Campaign Checklist

Open **Settings & Campaign** in the left sidebar and configure each section:

### Campaign Cargo & Destination Profile
- **Product Name:** `Unbranded lighting fixtures` *(NO `"LED"` phrasing, NO FCL)*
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

- **Global & Per-Channel Pause Kill-Switch (`POST /api/scheduler/pause`, `POST /api/scheduler/channel-mode`, `data/automation_paused.flag`, `data/fb_paused.flag`, `data/alibaba_paused.flag`):** Instantly stops all automation OR isolates a single channel (`fb_only` / `alibaba_only`) — Watchdog (`health_watchdog.py`) and all FB/Alibaba scripts exit cleanly and **will NOT relaunch disabled Chrome ports**.
- **Hard Pre-Send Safety Gates (`scripts/fb_safety.py`):** Strict `fb_thread_id` allowlist, `/messages/t/` URL + active chat header verify, auto-close floating mini-chats, final outbound language/content sanity lock, and instant Telegram `[NEEDS_HUMAN]` alerts (`POST /api/export/telegram-alert`).
- **Daily Caps:** Email `20/day`; Facebook warm-up `5→8→12/day`; Alibaba warm-up `6→8→12/day`; any FB checkpoint (24h) or Alibaba login wall (12h) triggers an immediate pause + Telegram alert. Alibaba slider CAPTCHA gates use graduated shared-IP cool-downs (`data/alibaba_ip_gate.json`: 20-min cross-port quiet window; `2h→4h→6h` on scraper `:9224`, `2h→4h→8h` on chat/watcher `:9223`).

---

Next: [[Discovery & Outreach Workflow]]
