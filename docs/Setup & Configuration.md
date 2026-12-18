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
- **Continuous/24-7 runbook:** see [[Runbook - Continuous Automation]] for the portable EXE, Task Scheduler auto-start, and scheduler auto-restart setup.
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
- **Product Name:** `Unbranded lighting fixtures` *(NO `"LED"` phrasing; Alibaba lane stays Air + LCL with no FCL asks; Facebook lane supports Air + LCL + FCL since 2026-12-18)*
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

### 2Captcha Auto-Solver + Local Slider Solver (Optional)
1. Copy `.env.example` to `.env` (gitignored) and set:
   - `TWOCAPTCHA_API_KEY=<key from https://2captcha.com/enterpage>`
   - `TWOCAPTCHA_ENABLED=true`
2. Restart the backend once — startup migration adds `twocaptcha_api_key` / `twocaptcha_enabled` to `app_settings`, and bootstrap backfills the key from `.env`.
3. Settings → **2Captcha Auto-Solver (Alibaba CAPTCHA 2.0)**: password key field, enable toggle, **Test 2Captcha Connection** (`POST /api/settings/test-twocaptcha` → `{ok, balance, error}`). The key stays in the backend; scripts call `POST /api/twocaptcha/solve` and never read it.
4. Gate order on any Alibaba slider/verification gate (harvester / chatter / prevetter / watcher):
   - **Local human-style Baxia NC slider drag first — free, no 2Captcha spend.** `scripts/baxia_slider.py` drags `#nc_1_n1z` across `#nc_1_n1t` with lower-left approach, power ease-out drag over 1.02–1.15× travel, slow pull-back and release; success is judged by a fresh non-empty `x5sec` cookie (then waits for the gate to clear / reloads once if needed). Rejected slides use the widget's own refresh control (max 3 attempts). **Live-verified on the real `:9224` gate: attempt 1/3, 6.0 s, fresh 194-char `x5sec`, gate cleared.**
   - **2Captcha Alibaba CAPTCHA 2.0 fallback** only when the local slide fails and a key is configured: extracts `sceneId` / `prefix` / `requestInfo`, creates `AlibabaTaskProxyless`, injects the returned `captchaVerifyParam` tokens, waits for the gate to clear.
   - **Existing graduated pause + Telegram alert** on any failure (missing/disabled key, unsupported gate, 2Captcha error/timeout, rejected tokens, gate still up). Login walls are never auto-solved.
   - **Network prerequisite (`2026-12-18`):** the local slider needs Alibaba's widget JS/assets to load. `baxia_slider.py` aborts fast on Chrome network-error pages (`ERR_CONNECTION_TIMED_OUT` / `ERR_FAILED` / `chrome-error://`) and on a widget stuck at "Loading" (reloads once, then logs the reason). Chromium ignores shell `HTTP_PROXY`/`HTTPS_PROXY` on Windows, so if direct IPv4 times out, set `FREIGHT_CHROME_PROXY=http://<proxy-host>:<port>` (picked up by `launch_fb_browser.bat`, `launch_alibaba_browser.bat`, `launch_scraper_browser.bat` as `--proxy-server=...`) or fix the system proxy/VPN, close existing `:9223`/`:9224` Chrome windows, and relaunch. `start_autopilot.bat` / `start_other_pc.bat` auto-detect a listening OpenHop port `127.0.0.1:41987` and set `FREIGHT_CHROME_PROXY` automatically (an explicit env var still wins). **Live-verified 2026-12-18:** with Chrome launched via `--proxy-server=http://127.0.0.1:41987`, the `:9223` gate passed attempt 1 in 5.5 s and the `:9224` gate in 12.9 s (fresh `x5sec`, gate cleared).

### Facebook FCL / Photo Rate-Card / Stealth Flags (`2026-12-18`)
- **Vision OCR key:** set `LLM_API_KEY` in `.env` or **Settings → AI Brain → API Key** (`app_settings.llm_api_key`; currently empty). Never committed; logs show only configured/not configured, never the key. Model `qwen3.8-flash` tries image input; `qwen-vl-plus` is the fallback.
- **`FREIGHT_FB_INCLUDE_FCL=1`** *(default `1`)* — Facebook lane detects/prompts `air`, `lcl`, `fcl` (`ACL` = Air + LCL). Alibaba lane ignores this flag and keeps `strip_fcl_modes` / `detect_air_lcl_modes(include_fcl=False)`.
- **`FREIGHT_FB_RATE_CARD_SCAN=0`** *(default `0` — kill switch)* — set to `1` only after live `:9222` smoke confirms image rate-card open/download/OCR. Endpoint `POST /api/forwarders/{id}/rate-card-scan` returns `reason="scan_disabled"` while off; quote-only (no Message/state transition/auto-reply).
- **`FREIGHT_FB_STEALTH_GUARD=1`** *(default `1`)* — `scripts/fb_stealth_guard.py` pauses FB on login/checkpoint/limit walls (`data/fb_paused.flag`, `[STEALTH_GUARD]` log, Telegram alert, cooldown `1h→4h→12h`, state `data/fb_stealth_guard_state.json`). Set `0`/`false`/`no`/`off` to disable. FB workers skip while paused; Alibaba channel unaffected.
- **Pending live (`FILL: verify live`):** configure `llm_api_key`, verify Qwen image input, run `scripts/fb_stealth_probe.py` against a normal FB tab on `:9222`, verify photo/search selectors + unread badges unchanged. Shared-account watcher stays OFF (`inbox_watcher_enabled=0`, `one_shot_outreach_only=1`).

---

## 3. Built-In Safety Guardrails

> [!warning] Dry-Run Mode Starts ON
> On first launch, **DRY-RUN MODE (Safe Simulation)** is enabled. Outbound emails are logged locally as `dry_run` without touching real inboxes until you click the top-bar badge to switch to **LIVE EMAIL MODE**.

- **Global & Per-Channel Pause Kill-Switch (`POST /api/scheduler/pause`, `POST /api/scheduler/channel-mode`, `data/automation_paused.flag`, `data/fb_paused.flag`, `data/alibaba_paused.flag`):** Instantly stops all automation OR isolates a single channel (`fb_only` / `alibaba_only`) — Watchdog (`health_watchdog.py`) and all FB/Alibaba scripts exit cleanly and **will NOT relaunch disabled Chrome ports**.
- **Hard Pre-Send Safety Gates (`scripts/fb_safety.py`):** Strict `fb_thread_id` allowlist, `/messages/t/` URL + active chat header verify, auto-close floating mini-chats, final outbound language/content sanity lock, and instant Telegram `[NEEDS_HUMAN]` alerts (`POST /api/export/telegram-alert`).
- **Daily Caps:** Email `20/day`; Facebook warm-up `5→8→12/day`; Alibaba warm-up `6→8→12/day`; any FB checkpoint (24h) or Alibaba login wall (12h) triggers an immediate pause + Telegram alert. Alibaba slider CAPTCHA gates use graduated shared-IP cool-downs (`data/alibaba_ip_gate.json`: 20-min cross-port quiet window; `2h→4h→6h` on scraper `:9224`, `2h→4h→8h` on chat/watcher `:9223`). Slider gates now run the **Gate Auto-Solver** first (local human-style Baxia NC slider drag → 2Captcha CAPTCHA 2.0 fallback if configured → pause + alert), per [[Setup & Configuration]].

---

Next: [[Discovery & Outreach Workflow]]

### Storefront DNS workaround (2026-12-18)

Storefront `*.en.alibaba.com` hostnames resolve to dead edge IPs through the router DNS. The bench runs `scripts/doh_proxy.py` on `127.0.0.1:41988` (upstream OpenHop `127.0.0.1:41987`): it resolves `*.en.alibaba.com` over Cloudflare DoH and tunnels the CONNECT to the live Akamai edge; all other hosts pass through to OpenHop. `start_autopilot.bat` and `start_other_pc.bat` start it automatically and point `FREIGHT_CHROME_PROXY` at `:41988`. Health check: `Invoke-RestMethod http://127.0.0.1:41988/__health`. Verify: `curl.exe -x http://127.0.0.1:41988 -o NUL -w "%{http_code}" https://hstgjwl.en.alibaba.com/company_profile.html` -> `200`.