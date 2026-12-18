---
title: How It Works — China to PH Freight Forwarder Automation Agent
date: 2026-12-04
tags:
  - freight-agent
  - logistics
  - automation
  - china-to-ph
  - hermes
  - facebook-automation
  - documentation
aliases:
  - FreightAgent PH Guide
  - Home
status: active
---

# FreightAgent PH + Hermes Autopilot — How It Works

> [!info] What This System Does
> **FreightAgent PH + Hermes (`freight-automation`)** is a local-first **Dual-Browser Hybrid Agentic Automation System** that autonomously discovers China-to-Philippines **Airfreight & LCL Sea Freight DDP** forwarders across Facebook Groups, Facebook Business Pages, Serper/Google Maps, and Alibaba; chats with them naturally like a real human buyer on **Facebook Messenger (`:9222`)** and **Alibaba TradeManager (`:9223`)**; automatically fills quiet inbox gaps via opportunistic outreach & lead search (`scripts/idle_worker.py`); reads text replies, **rate-card screenshots (JPG/PNG)**, and **PDF/Excel rate cards** via **Qwen 3.8 Flash (non-thinking)**; automatically requests **China & Philippines warehouse addresses (Step 4)**; sends a polite closing once complete; reports in plain Taglish on **Telegram (`@hc_freight_ph_bot`)**; self-heals crashed services & frozen browser tabs; and exports color-coded **Excel (`.xlsx`)** comparisons for your boss.

> [!success] Latest Facebook Update — FCL/ACL + Photo Rate-Cards + Stealth Guard (`2026-12-18`)
> Phases 1–4 code + unit tests shipped. FB detects/stores `air`, `lcl`, `fcl` (`ACL` = Air + LCL; **Alibaba stays strict Air + LCL**), balanced English+Chinese query bank with reachability ranking, FCL export columns, and frontend chips/filter. New `scripts/fb_media.py` opens Page/group photos with trusted CDP clicks, downloads/validates/SHA-256-dedupes rate-card images, and submits quote-only scans to `POST /api/forwarders/{id}/rate-card-scan` (flag `FREIGHT_FB_RATE_CARD_SCAN` default off). New `scripts/fb_stealth_guard.py` pauses FB on checkpoint/limit walls with 1h→4h→12h backoff + Telegram alert; `scripts/fb_stealth_probe.py` checks fingerprint/`isTrusted`; static click gate `scripts/test_fb_no_synthetic_clicks.py` passes. Shared-account guard intact (watcher OFF, no unread clears). Live `:9222` verification/rollout pending — see [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]] and [[Session Log & Changelog - 2026-12-18]] §13.

---

## 1. Hybrid End-to-End Architecture

**Why Hybrid (AI Brain + Python Hands)?**
- **The Brain — Hermes Agent & Qwen 3.8 Flash (`freight-automation`, non-thinking):** Handles everything that needs judgment and creativity — parsing messy supplier chats, rate-card screenshots/PDFs, writing unique human replies, scoring compliance/scam risks, auditing daily mistakes (6 PM Harness²), and **generating fresh PH-lane search keywords & ranking uncontacted lead quality** (`backend/app/services/sourcing_strategist.py`) from real SQLite conversion data.
- **The Hands — Locked Deterministic Scripts (`scripts/fb_*.py`, `scripts/alibaba_*.py`):** Execute routine clicking, scrolling, typing, anti-bot pacing, locks, and hard safety guardrails (`No HC`, `No LED`, Alibaba-only `No FCL`; FB supports Air/LCL/FCL, CAPTCHA pause) fast (~30–60s, 0 LLM tokens) with zero hallucinated clicks or runaway loops.
- **Core Rule:** Never make the AI do repetitive mouse clicks (slow/expensive), and never make fixed Python lists do long-term sourcing strategy (gets stale) — **AI decides *what* to search & say; Python safely executes *how* to click & send.**

```mermaid
flowchart TD
    HERMES["Hermes Autopilot (freight-automation)<br/>Slim ~1 KB SOUL.md + 3 Modular Skills<br/>Qwen 3.8 Flash (enable_thinking=False)"]

    subgraph CHROME["Dedicated Work Chrome CDP (:9222) + fb_lock.py"]
        H["1. fb_group_harvester.py (9 AM & 2 PM)<br/>FB Groups + Direct FB Business Pages<br/>Author links · Comment mining · Scam block"]
        C["2. fb_auto_chatter.py (11 AM & 3 PM)<br/>fb_human.py (Warm-up · Read · human_type)<br/>Freight Page Verifier · Warm-up Cap 5→8→12/day"]
        W["3. fb_messenger_watcher.py (Every 5m)<br/>Exact fb_thread_id · Away-Bot Filter<br/>Image/PDF Download · Polite Closing · 48h Nudge"]
    end

    subgraph API["FreightAgent PH FastAPI Backend (:8000 · SQLite)"]
        DIV["message_diversity.py<br/>6-Layer Anti-Repetition Gate<br/>(≤52w · Trigram ≤0.32 · No HC)"]
        VIS["attachments.py + vision_ocr.py<br/>PDF / XLSX / CSV + JPG/PNG Rate Cards"]
        SM["state_machine.py + llm_client.py<br/>Answer-First Replies · Quote Scoring<br/>Green/Yellow/Red Flags · Step 4 Trigger"]
        DB[("SQLite DB<br/>fb_page_id · fb_thread_id<br/>service_modes · FCL/LCL/Air")]
    end

    WD["health_watchdog.py (Every 15m)<br/>Zero-Token Auto-Restart (:8000 / :9222)"]
    TG["Telegram Boss Bot (@hc_freight_ph_bot)<br/>Live Summaries · Step-4 Alerts · .xlsx Export"]
    UI["React Dashboard (http://127.0.0.1:8000)<br/>Live CDP MJPEG Stream · Comparison Matrix"]

    HERMES --> H & C & W & WD
    H --> SM
    C --> DIV --> SM
    W --> VIS --> SM
    W --> DIV
    SM <--> DB
    SM --> TG & UI
    WD --> TG
```

---

## 2. Locked Business, Product FAQ & Confidentiality Rules

| Parameter | Active Production Rule |
|---|---|
| **Product** | **Unbranded lighting fixtures** (strictly NO `"LED"` phrasing, **NO batteries**, **NO chemicals**, **NO liquid substances**) |
| **Packaging** | **Corrugated box packaging** (corrugated cartons) |
| **Dimensions / Weight / CBM** | **No fixed dimensions, weight, or total CBM** — varies depending on the type and size of lighting fixtures per order |
| **Shipping Flow** | China supplier drops off at **Forwarder's China Warehouse** → **DDP (Door-to-Door, Customs Cleared)** via **Airfreight + LCL Sea Freight + FCL on the Facebook lane** *(FCL restored 2026-12-18; Alibaba stays Air + LCL)* to Forwarder's PH Warehouse → **Free door-to-door delivery to our warehouse in Baesa, Quezon City, Metro Manila 1106, Philippines** |
| **Payment Term Asked** | **COD — Delivery of goods first before payment** (`货到付款`) |
| **Step 4 (Conditional)** | Once Stage-1 rates arrive → automatically ask **China warehouse address**, **Philippines warehouse address**, **PH contact person**, and **PH contact number** |
| **LCL Sea DDP Price Target** | Currently paying **`PHP 7,000/CBM`** (`~USD 120/CBM` / `~RMB 860/CBM`); actively seek **`<= PHP 7,000/CBM`**. NEVER say *"sounds fair"* or accept higher rates — negotiate politely toward `<= PHP 7,000/CBM` |
| **Cargo Inspection Service & FAQ** | **Always ask** if they offer cargo inspection at their China warehouse and whether it is **free** (include) or **paid** (keep forwarder & request fee quote so boss can decide). If asked *what kind of cargo inspection*, say ONLY: **open the box to check if the item is damaged and send photos (or a short video if available)** |
| **Strict Exclusions** | **NEVER mention `"HC"`** (hard regex reject; `"40HC"` container size still allowed). **NEVER praise/accept LCL quotes above `PHP 7,000/CBM`.** |
| **Messaging Style** | Ultra-short human texting (**15–40 words**, hard `<= 52 words`, **NO bullet lists**), **Answer-First** (always answer the forwarder's exact question first), **1 focused question per bubble**; Taglish only for PH forwarders, clean English for international `Co., Ltd.`, Chinese if they write Chinese |
| **Qualification Policy** | **Collect All, Flag Gaps** (Green / Yellow / Red). Hard-disqualify only if they explicitly cannot ship China→PH DDP or refuse lighting fixtures |

---

## 3. Complete Inventory of All Modules & Functions Built

### A. Hermes Brain & Modular ~1 KB `.md` Files (`hermes-profiles/freight-automation/`)
Tuned strictly to `~1.0–1.2 KB` each so **`qwen3.8-flash` (non-thinking)** never suffers instruction dilution:
- **`SOUL.md` (`1.2 KB`)** — Immutable North Star priority order, hard guardrails, and 3-line skill routing table.
- **`skills/freight-ops/SKILL.md` (`1.0 KB`)** — FastAPI routes, script CLI commands, watchdog, Excel & Telegram digest routes.
- **`skills/fb-human-behavior/SKILL.md` (`1.1 KB`)** — Organic warm-up rhythm, Page dwell, freight relevance check, scam blocklist, warm-up caps, and 24h checkpoint halt.
- **`skills/freight-negotiation/SKILL.md` (`1.2 KB`)** — Ultra-short 2-step conversational flow, Answer-First product FAQ, language matching, Away-Bot filter, image rate cards, and Step 4.
- **`skills/chat-reviewer/SKILL.md` (`1.4 KB`)** — 2-Layer Pre-Send QA Reviewer (0-token deterministic checks + lightweight `qwen3.8-flash` non-thinking review).
- **`skills/alibaba-sourcing/SKILL.md` (`1.1 KB`)** — Dual-browser Alibaba `:9223` discovery, inquiry & reply watcher.
- **`skills/learning-ops/SKILL.md` (`1.1 KB`)** — Obsidian-Native 4-Loop Self-Learning bridge (`[[Learned Playbook]]` + Telegram `approve rule #1` / `add rule` / `block group` commands).
- **`install_hermes_profiles.ps1`** — Syncs repo profiles into `AppData\Local\hermes\profiles` while preserving `.env` keys and `state.db`.

### B. Facebook Automation & Human Simulation Scripts (`scripts/`)
- **`scripts/fb_lock.py`**
  - `fb_browser_lock(job_name)` — Windows PID-verified, stale-safe (`20m`) single-instance lock (`data/fb_browser.lock`) so scheduled runs and UI clicks never collide on Chrome `:9222`.
- **`scripts/fb_safety.py`** *(Hard Pre-Send & Anti-Wrong-Send Safety Gates — 0 LLM tokens)*
  - `is_automation_paused(api_base, channel=None)` — Global + Per-Channel Kill-Switch checking `data/automation_paused.flag`, `data/fb_paused.flag`, `data/alibaba_paused.flag`, and `/api/settings` (`automation_paused`, `fb_enabled`, `alibaba_enabled`) — enables independent **FB-Only**, **Alibaba-Only**, **Both**, or **Paused** mode across Watchdog, Scheduler, Dashboard, Telegram, and Hermes (`POST /api/scheduler/channel-mode`).
  - `send_telegram_alert(api_base, title, detail)` — Instant Telegram alert via `POST /api/export/telegram-alert` for `[NEEDS_HUMAN]`, `[BLOCKED_BY_SANITY_GATE]`, and FB/Alibaba checkpoints.
  - `close_floating_chat_popups(page)`, `verify_messenger_recipient`, `validate_outbound_reply`, `detect_needs_human_escalation`, `is_junk_company_name`, `is_irrelevant_fb_page` (blocks airlines & wrong-country pages).
- **Dual-Browser Alibaba Sourcing Agent (`:9223`, Zero Collision with FB `:9222`):**
  - `launch_alibaba_browser.bat` (`C:\SBAutomation\FreightAlibaba`, `--remote-debugging-port=9223`) + `scripts/alibaba_lock.py` (`data/alibaba_browser.lock`). Launches with `--restore-last-session` so session-only login cookies (e.g. Alibaba's "Continue with Google" token) survive Chrome restarts. When a previous Chrome session exists on disk, the launcher omits the start URL so Chrome reopens the saved tabs without appending duplicates; `runtime_paths.chrome_launch_args()` keeps `launcher.py` and `health_watchdog.py` in sync for `:9222`/`:9223` (guest scraper `:9224` never restores).
  - `scripts/alibaba_human.py` — Full human behavior layer (Bézier search-bar typing, `6–11.5s` company profile read dwell, proportional inbox read dwell, organic between-DM scroll breaks) **plus `connect_over_cdp_with_recovery()` auto-unfreeze protection** if an Alibaba tab ever hangs.
  - `scripts/alibaba_harvester.py`, `scripts/alibaba_chatter.py`, `scripts/alibaba_watcher.py` + compact `1.1 KB` skill `skills/alibaba-sourcing/SKILL.md` sharing FreightAgent PH's Anti-Repetition Engine (`channel=alibaba`, pure English), Quote Matrix, colleague-handoff retirement (`retired_cids`), Excel export, and plain-Taglish Telegram alerts. Shared-IP gate coordination lives in `scripts/alibaba_ip_safety.py` (`data/alibaba_ip_gate.json`): 20-min cross-port quiet window on any gate, graduated slider cool-downs (`2h→4h→6h` scraper `:9224`; `2h→4h→8h` chat `:9223`), and 12h + manual login alert for login walls. **Gate Auto-Solver** now runs before any pause on slider hits (harvester/chatter/prevetter/watcher): free local human-style Baxia NC slider drag first (`scripts/baxia_slider.py`; passes only on a fresh `x5sec` cookie + cleared gate), then 2Captcha Alibaba CAPTCHA 2.0 token solve if configured (`scripts/twocaptcha_solver.py` + `POST /api/twocaptcha/solve`), then the existing graduated pause + Telegram alert. Login walls never auto-solve.
- **`scripts/idle_worker.py` (Smart Opportunistic Idle-Fill):**
  - Wired into both `freight_alibaba_watcher_job.py` and `freight_watcher_job.py`. Priority 1 always answers active replies first; when inbox is quiet (`0` replies), safely drip-feeds `1` human-paced cold DM (Alibaba `>=25m` cooldown, `6/day` cap; FB `>=35m` cooldown, warm-up cap) OR auto-refills searches when queue is low (`<3` Alibaba / `<4` FB, `>=90m/120m` cooldown, max `3/day`).
- **`scripts/quick_status.py` (Instant Plain-Taglish Telegram Updates):**
  - `<0.3s` 1-call snapshot of pipeline stats, live Alibaba/FB quotes, and today's caps so asking `"update"` on Telegram replies fast in plain Taglish without multi-minute tool chains.
- **`scripts/fb_human.py`** *(0 LLM tokens, bounded mission budgets)*
  - `human_move_to(page, tx, ty)` & `human_click_locator(page, loc)` — Cubic Bézier curved mouse paths with ease-in-out velocity, off-center target clicks, and hover dwell (never straight-line snapping or JS `.click()`).
  - `human_open_messenger_inbox(page)`, `human_open_thread(page, tid, href)`, `human_open_reels(page)`, `human_return_home(page)` — Real UI-first mouse navigation (clicks top-right Messenger icon → *"See all in Messenger"* → left-sidebar chat row → returns to Home Feed instead of abrupt URL teleports or idling inside a chat thread).
  - `human_scroll(page)` & `human_idle(page)` — Ease-out inertial mouse-wheel deceleration with ~16% brief upward re-read and subtle reading cursor drift.
  - `human_warmup_browse(page)`, `human_read_page(page)`, `human_type(page, text)`, `human_between_dm_break(page)`, `human_search_facebook(page, query, surface)`, `HumanSessionPacer(max_actions, session_min_s, session_max_s)` — Organic warm-up, Page dwell, variable keystroke cadence (`24–72ms`/char), active scroll breaks, and L2 typed-search/pacing controls.
  - `verify_freight_page`, `detect_service_modes`, `detect_fb_service_modes` (FCL enabled via `FREIGHT_FB_INCLUDE_FCL` default 1), `detect_air_lcl_modes` (`include_fcl=False`, Alibaba lane), `detect_automated_bot_reply`, `get_warmup_daily_cap` (`5→8→12/day`).
- **`scripts/fb_media.py`** *(new 2026-12-18 — photo rate-card pipeline, 0 LLM tokens)*
  - `collect_photo_candidates` (avatar/logo filters, scope caps, srcset highest-res), `open_photo_human`/`close_photo_human` (trusted Bézier clicks, dialog wait/dwell, Escape close), `download_rate_card` (content-type/magic-byte check, 8 KB–10 MB, SHA-256 + URL dedupe), `scan_rate_cards_on_page` (per-run caps, 22s time budget, `page_health` callback, quote-only submit to `POST /api/forwarders/{id}/rate-card-scan`). Wired into harvester + chatter; flag `FREIGHT_FB_RATE_CARD_SCAN` default off until live verified.
- **`scripts/fb_stealth_guard.py`** *(new 2026-12-18)*
  - `check_page_health`/`guard_page` detect login/checkpoint/limit walls, write `data/fb_paused.flag`, log `[STEALTH_GUARD]`, send Telegram alert, escalate cooldown `1h→4h→12h`, return stop reason; kill switch `FREIGHT_FB_STEALTH_GUARD` default on. Wired into harvester, chatter, watcher (when enabled), organic activity. `scripts/fb_stealth_probe.py` is a manual read-only CDP fingerprint + `isTrusted` event probe writing `data/fb_stealth_probe.jsonl`. Static gate `scripts/test_fb_no_synthetic_clicks.py` blocks synthetic `.click()` in `scripts/fb_*.py` (only `fb_human.py` whitelisted).
- **`scripts/fb_organic_activity.py`** + Hermes `--no-agent` shim `freight_organic_job.py` *(0 LLM tokens)*
  - Runs 3x/day with random `--jitter` (`30–420s`): clicks Home Feed → scrolls `3–5` posts with reading pauses → clicks Reels → watches `1–2` muted Reels (`12–22s` each) → clicks back to Home Feed. **Strictly read-only** (never likes, comments, shares, adds friends, or clicks ads).
- **`scripts/fb_group_harvester.py`**
  - Searches **both** Facebook Groups (`575245383668298`, `720646466815995`, `552215355718485` + live queries) **and Direct Facebook Business Pages** for China→PH Airfreight/LCL/FCL forwarders (`detect_fb_service_modes`; balanced English+Chinese LCL/FCL query bank; fair source fan-out across groups, page search, post search, Ad Library; reachability pre-check/ranking; per-source mode metrics; photo rate-card scans; trusted typed search + session pacer; stealth guard).
  - Scoped strictly to `div[role="main"]` (ignores Messenger chat popups), extracts direct `author_url` + `post_url`, expands `"View more comments"` to mine forwarder pitches via trusted clicks, filters scam/off-lane groups, appends rotating logs (`<= 1,500` lines), and streams leads live to `POST /api/forwarders`.
- **`scripts/fb_auto_chatter.py`**
  - Airfreight-first queue across all uncontacted FB/local leads (including blank-URL leads), DB duplicate check (`/can-contact`), startup `--jitter` (`15–75s`), strips parenthetical notes before resolving FB Pages (`resolve_company_fb_page`), verifies freight relevance, scrape Intro Email/WhatsApp/WeChat, clicks profile `Message` inside `div[role="main"]` or falls back to direct `facebook.com/messages/t/<page_id>` (`12s` composer wait), saves exact `fb_page_id` & `fb_thread_id`, types unique messages via `human_type`, runs pre-DM rate-card photo scans (non-blocking), and uses `HumanSessionPacer` + typed page search + stealth guard.
- **`scripts/fb_messenger_watcher.py`**
  - **OFF under shared-account guard** (`inbox_watcher_enabled=0`, `one_shot_outreach_only=1`). When enabled: opens `facebook.com/messages/t/` (`18s` sidebar wait + direct-thread safety net), matches threads by exact numeric `fb_thread_id`/`fb_page_id` first, filters our own outbound bubbles/Away Bots, extracts latest inbound burst, downloads JPG/PNG/WEBP/PDF rate cards (SHA-256 dedupe), pushes to `/paste-reply` for Qwen extraction, sends short Answer-First replies (`<=10` turns/thread, `35/day`), 1 polite closing on `COMPLETE_*`; trusted modal/composer clicks + stealth guard wired on thread/inbox navigation.
- **Backend rate-card scan + stealth note (`2026-12-18`):** `backend/app/services/rate_cards.py` quote-only helper (no Message/state transition/auto-reply), `POST /api/forwarders/{id}/rate-card-scan` multipart (flag-gated), structured `vision_ocr.transcribe_rate_card_image` result `{ok, reason, text, model}` with `qwen-vl-plus` fallback; `Forwarder.attachments_json` stores saved image hashes/paths. Live OCR verification waits on `llm_api_key` (currently empty).
- **`scripts/fb_messenger_watcher.py`**
  - Opens `facebook.com/messages/t/` (`18s` sidebar wait + direct-thread safety net for all contacted IDs), matches threads by exact numeric `fb_thread_id`/`fb_page_id` first, filters out our own outbound bubbles and Away Bots, extracts only the **latest inbound burst**, downloads **JPG/PNG/WEBP rate-card photos & PDFs** (deduped by **SHA-256** hash), pushes to `/paste-reply` for Qwen extraction, sends short Answer-First replies (`PARTIAL_QUOTE_FOLLOWUP` & `REQUESTING_WAREHOUSE_DETAILS`, up to `10` turns/thread, `35` replies/day), and sends **1 polite closing message** on `COMPLETE_QUALIFIED` / `COMPLETE_FLAGGED`.
- **`scripts/fb_nudge.py`**
  - `is_nudge_eligible` & `run_48h_nudges` — Sends at most **1 polite bump** (`nudge_count: 0 -> 1`) to `INITIAL_SENT` leads silent for `>= 48 hours`.
- **`scripts/health_watchdog.py`** + Hermes shim `freight_watchdog.py`
  - Checks `:8000` (FastAPI) and `:9222` (Chrome CDP) every 15 minutes at **0 LLM tokens**; silent when healthy, auto-restarts crashed services, and alerts Telegram on recovery or FB checkpoint pause.
- **`scripts/connect_telegram_boss.ps1`**
  - 1-command connector saving Telegram Bot Token + Chat ID locally into FreightAgent PH settings & Hermes `.env`, then verifying with a live `.xlsx` delivery.

### C. FreightAgent PH Backend Services (`backend/app/services/`)
- **`message_diversity.py`** & **`chat_reviewer.py`** — 6-Layer Anti-Repetition Engine + **2-Layer Pre-Send Chat Reviewer** (`0` tokens when idle; `~150` tokens right before a real send): English-first opener (never guesses Tagalog from `"Philippines"` in Page name), strict Tagalog mirroring (only if forwarder wrote Tagalog), **ZERO Chinese outbound** on FB/Alibaba, *"Never Argue, Just Note & Flag"*, no repeating answered facts, Philippine Quezon City buyer identity, hard `<= 52w`, hard reject on `"HC"`, and context-aware Layer-2 enforcement of the `<= PHP 7,000/CBM` target & cargo inspection FAQ from Hermes Skills / Obsidian Playbook.
- **`llm_client.py`** — `qwen3.8-flash` (`enable_thinking=False`) client for structured JSON quote extraction (Air/LCL/FCL + Step 4 warehouses + bilingual EN/ZH translation) and bounded 3-attempt unique Answer-First reply generation (`generate_unique_reply_with_meta`).
- **`vision_ocr.py`** & **`attachments.py`** — Multimodal image rate-card transcription (`qwen3.8-flash` / `qwen-vl-plus` fallback) for `.png/.jpg/.jpeg/.webp` plus `pdfplumber` / `openpyxl` / `xlrd` / CSV extractors.
- **`state_machine.py`** — Compliance scoring (`0–100`), Green/Yellow/Red flagging, Step 4 state transitions, cross-channel SQLite duplicate detection (`find_duplicate_contacted_forwarder`), and automatic Telegram completion notifications.
- **`discovery.py`** — Serper Google Search + Google Maps + Facebook Pages/Groups + Alibaba + DuckDuckGo zero-API fallback + `_is_junk_article` blog filter + Playwright contact crawler.
- **`telegram_bot.py`** & **`api/export.py`** — `send_telegram_message`, `send_telegram_document`, `notify_forwarder_completed`, and `POST /api/export/telegram-digest` (1-screen summary + color-coded `.xlsx` attachment).
- **`exporter.py`**, **`email_engine.py`**, **`scheduler.py`** — Color-coded 2-tab Excel workbook (`Active Forwarder Comparison` + `Excluded or Disqualified` audit sheet, `Source Channel`, `LCL vs 7K Target`, `Cargo Inspection` free/paid-quote notes, `Quote Evidence / Source`, `"DDP to Baesa QC"`), bilingual SMTP/IMAP engine, and APScheduler polling.
- **`database.py`** — Zero-data-loss SQLite auto-migrations (`google_rating`, `maps_address`, `fcl_*`, `fb_page_id`, `fb_thread_id`, `service_modes`, `fb_verified_freight`, `nudge_count`).

### D. Web Dashboard (`frontend/src/pages/` — `http://127.0.0.1:8000`)
- **Command Center** — Live pipeline stats, daily cap meter, Dry-Run/Live email toggle.
- **Live Browser View** — Real-time native Chrome CDP MJPEG screencast with single-stream port protection (prevents tab freezes), `Facebook :9222` ↔ `Alibaba :9223` toggle, Tab Switcher, live **`Next Moves (Autopilot)`** countdown schedule (`GET /api/discovery/hermes-schedule`), 1-click manual triggers, and live streaming terminal (`fb_live.log` / `alibaba_live.log`).
- **Comparison Matrix** — 5s auto-refresh ranked table with Air/LCL/FCL rates, Green/Yellow/Red compliance flags, inline contact edit, `m.me` quick open, and 1-click `.xlsx`/`.csv` export.
- **Discovery & Import**, **Bilingual Inbox**, and **Settings & Campaign**.

---

## 4. Daily Autopilot Schedule (`hermes -p freight-automation`)

| Time / Interval | Hermes Cron Job | What It Does | Telegram Output |
|---|---|---|---|
| **9:00 AM & 2:00 PM** | `freight-morning-harvest` | Harvests fresh China→PH Airfreight leads (FB Groups + FB Business Pages) | Summary to `@hc_freight_ph_bot` |
| **11:00 AM & 3:00 PM** | `freight-fb-autochat` | Warm-up browse, verifies Pages, sends up to 3 unique human-typed openers (`--jitter`) | Sent/rejected summary to `@hc_freight_ph_bot` |
| **Every 5m (9 AM–8 PM)** | `freight-messenger-watcher` | `--no-agent` (0 tokens when idle!); clicks Messenger icon → sidebar threads, parses replies/images/PDFs (`max 35/day`), sends short Answer-First replies, Step 4, polite closings & 48h nudges, then clicks Home | Silent normally; **instant Telegram alert** on Step-4 completion |
| **10:15 AM, 1:15 PM & 4:15 PM** | `freight-fb-organic` | `--no-agent` (0 tokens!); read-only Home Feed scroll (`3–5` posts) + watches `1–2` muted Reels (`12–22s`) with `--jitter` then clicks Home | Silent normally; alerts Telegram only on FB checkpoint |
| **Every 15m (24/7)** | `freight-health-watchdog` | Zero-token (`--no-agent`) check & auto-restart of `:8000`, FB Chrome `:9222` & Alibaba Chrome `:9223` | Silent if healthy; alerts only on recovery or checkpoint/gate pause |
| **9:33 AM & 2:33 PM** | `freight-alibaba-harvest` | `--no-agent` (0 tokens!); searches Alibaba Airfreight + LCL Sea DDP forwarders (`Verified + Trade Assurance + >=2 yrs` priority) | Summary when new leads saved or gate hit |
| **10:33 AM, 1:33 PM & 4:33 PM** | `freight-alibaba-autochat` | `--no-agent`; sends up to `2` pure-English B2B openers/run (`6/day` cap) via OneTalk iframe (`:9223`) | Summary when DMs sent or gate hit |
| **Every 5m + jitter (9 AM–8 PM)** | `freight-alibaba-watcher` | `--no-agent` (0 tokens when idle!); `15–95s` anti-bot jitter, zero unnecessary full reload, `Unread`-first, Vision OCR rate-card reader, AI Smart Assistant guard & Inbound/RFQ auto-capture | Silent normally; instant Telegram alert on Step-4 or `needs_human` |
| **6:00 PM Daily** | `freight-daily-learning` | 0-token SQLite ROI refresh + `Learned Playbook.md` + Hermes `MEMORY.md` + Boss `.xlsx` Telegram digest | Daily Excel + Pending Rule review to `@hc_freight_ph_bot` |

---

## 5. Linked Vault Notes

- [[Alibaba Agent - How It Works]] — Plain-language walkthrough of the `:9224` scraper/pre-vetter → `READY_TO_CHAT` queue → `:9223` fast-path chat/watcher pipeline, shared-IP gates, and current safe-mode settings
- [[Live Run Findings & Fix Plan - 2026-12-18]] — Live-run errors & oddities (slider CAPTCHA on `:9224`, timezone bug, dry-run gap, pre-vetter race, LLM/Telegram missing) and the safe no-auto-solver fix plan
- [[Runbook - Continuous Automation]] — What to run for 24/7 operation: portable EXE vs `setup_and_run.bat` / `start_autopilot.bat`, Task Scheduler auto-start, sleep settings, scheduler auto-restart, health checks, and pause/stop controls
- [[Parallel Scrape & Ready-to-Chat Pipeline Plan]] — Completed Alibaba Parallel 2-Worker Pipeline (`:9224` Dedicated Scraper/Pre-Vetter + `10–30` `READY_TO_CHAT` SQLite buffer + `:9223` Fast-Path Chat/Watcher + live Dashboard Parallel Pipeline Bar)
- [[Session Log & Changelog - 2026-12-17]] — Full changelog for WhatsApp/Viber handoff, Executive 4-tab Excel, PHT schedule fix, Human-Grade Alibaba & Facebook Air+LCL agents, 24/7 Flight Recorder, `/freight-doctor`, portable `.exe`, and GitHub push (`81d023a`)
- [[Alibaba Air & LCL Optimization Plan]] — Completed 4-workstream Alibaba Air+LCL vetting, `/contactinfo.html` scraping, image-only OCR fix, Pre-Send AI Critic, Telegram mirror, and 24/7 Flight Recorder
- [[Facebook Air & LCL Optimization Plan]] — Earlier 4-source FB Air+LCL discovery plan (`Groups` + `Pages` + `Search Posts` + `Ad Library`); its strict FCL-stripping scope is superseded on the Facebook lane by [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]] (Alibaba lane unchanged)
- [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]] — Shipped Phases 1–4: Facebook FCL/ACL (`air`,`lcl`,`fcl`), photo rate-card OCR pipeline, quote-only scan endpoint, stealth guard/probe, trusted clicks + pacing; live `:9222` verification pending
- [[Session Log & Changelog - 2026-12-18]] — Full 2026-12-18 log: 2Captcha + local slider solver, readiness audit, L2 human discovery, plain-English walkthrough, and §13 Phases 1–4 implementation + tests
- [[Flight Recorder Log]] — Daily 24/7 Chrome failure screenshots, error streaks, and channel health digest (paired with custom `/freight-doctor` skill)
- [[Session Log & Changelog - 2026-12-04]] — Hermes single-host gateway recovery runbook (`hermes gateway run`), `start_autopilot.bat` fix, and Harness² offline optimizer build
- [[Alibaba RFQ Template]] — Ready-to-paste Alibaba RFQ (`rfq.alibaba.com`) to attract 10+ inbound China→PH DDP forwarders straight into `alibaba_watcher.py`
- [[Session Log & Changelog - 2026-12-03]] — Complete chronological build log, live bugs fixed, and real quote proofs
- [[Discovery & Outreach Workflow]] — Detailed FB harvesting, ultra-short messaging rules, and product FAQ
- [[State Machine & Scoring Rules]] — Lifecycle diagram, Step 4 trigger, Vision rate-card parsing, and scoring rubric
- [[Setup & Configuration]] — Launchers (`start.bat`, `launch_fb_browser.bat`, `start_autopilot.bat`), Qwen 3.8 Flash, and Telegram setup
- [[Facebook Subagent Findings]] — Verified active China→PH FB Groups and scam/off-lane blocklists
- [[Next Implementation Roadmap]] — Completed `M0–M6` checklist + upcoming Dual-Browser **Alibaba Agent (`:9223`)** & 50+ scale optimizations
