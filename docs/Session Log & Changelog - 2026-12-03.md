---
title: Session Log & Changelog — 2026-12-03 (Facebook Autopilot, M0–M6 & Telegram Boss Bot)
date: 2026-12-03
tags:
  - freight-agent
  - hermes
  - facebook-automation
  - changelog
  - qwen3.8-flash
---

# Session Log & Changelog — 2026-12-03

> Related notes: [[How It Works]] | [[Learned Playbook]] | [[Setup & Configuration]] | [[Discovery & Outreach Workflow]] | [[State Machine & Scoring Rules]] | [[Facebook Subagent Findings]] | [[Next Implementation Roadmap]]

---

## 1. Architecture Decisions Locked In Today

- **Hybrid Agentic Pattern (Option A):**
  - **Hermes Agent (`freight-automation`, `qwen3.8-flash` non-thinking)** acts as the autonomous orchestrator, scheduler, quote/rate-card analyst, and Telegram boss interface.
  - **Locked Deterministic Playwright Tools (`scripts/fb_*.py`)** execute routine Facebook browsing/clicking fast (~30–60s, near-zero token cost) instead of spawning 100+ turn scratch sub-agent loops.
- **Modular `~1 KB` Hermes `.md` Discipline (for `qwen3.8-flash` non-thinking):**
  - Slimmed `SOUL.md` from `7,074 B` down to `1,278 B` and split operational playbooks into 3 focused skills (`~1.0–1.2 KB` each) to prevent instruction dilution and keep token usage minimal.
- **Updated Boss Messaging & Confidentiality Rules:**
  - **Removed "cargo inspection / checking"** completely from all outreach, follow-ups, Telegram alerts, and required Stage-1 fields.
  - **Strict NO `"HC"` Confidentiality Rule:** Never mention `"HC"` or `"HC Warehouse"` in any outgoing message (updated live DB campaign + hard regex auto-reject in `message_diversity.py` while keeping `"40HC"` container size allowed).
  - **Delivery Address:** **`Baesa, Quezon City, Philippines`** (private receiving warehouse).
  - **Exact Product FAQ Facts Locked In:**
    - **Product:** Unbranded lighting fixtures (no brand, **NO batteries**, no chemicals, no liquid substances).
    - **Packaging:** **Corrugated box packaging** (corrugated cartons).
    - **Dimensions/Weight:** No fixed dimensions/weight yet since lighting fixture sizes vary per order.
    - **Shipping & Payment Terms:** DDP free door-to-door (China supplier → forwarder's China WH → forwarder's PH WH → **Baesa, Quezon City**); delivery of goods first before payment (COD).
  - **Ultra-Short Human Texting & Answer-First Rule:** `15–40 words` target (hard `<= 52 words` gate, NO bullet lists), **answer the forwarder's exact question first**, then ask **only 1 focused next question** per bubble; Taglish only for PH-local forwarders, pure English for international/Chinese `Co., Ltd.` forwarders.

---

## 2. Milestones Implemented & Verified (M0 → M6)

### M0 — Modular ~1 KB Hermes `.md` Context Architecture
- Slimmed `hermes-profiles/freight-automation/SOUL.md` (`1,278 B`) to immutable priorities, guardrails, and 3-line skill routing.
- Created/updated 3 focused skills synced via `install_hermes_profiles.ps1`:
  - `skills/freight-ops/SKILL.md` (`1,046 B`) — API routes, scripts, watchdog, Excel/Telegram export.
  - `skills/fb-human-behavior/SKILL.md` (`1,086 B`) — human FB rhythm, page verification, scam blocklist, checkpoint rules.
  - `skills/freight-negotiation/SKILL.md` (`1,235 B`) — 2-step conversational flow, anti-repetition, image/PDF rate cards, Step 4.
- Verified with live non-thinking Hermes smoke test (`qwen3.8-flash` returned exact `#1` priority and `freight-negotiation` routing).

### M1 — 6-Layer Anti-Repetition & Conversation-Aware Engine
- **New:** `backend/app/services/message_diversity.py`
  - Loads last 15 outbound messages from SQLite as negative examples.
  - Rotates 5 independent axes (register/persona, shuffled topic order, company context hint, 2-step opener mode, banned phrase blocklist).
  - Enforces deterministic uniqueness gate: trigram Jaccard `<= 0.32`, SequenceMatcher `<= 0.52`, unique opening 4 words, zero `"inspection"` / `"Dear ... Team"`.
- **Modified:** `backend/app/services/llm_client.py`, `backend/app/services/state_machine.py`, `backend/app/api/forwarders.py`, `backend/app/schemas.py`
  - Bounded 3-attempt generate → score → regenerate loop with overlap feedback.
  - Feeds each forwarder's last 4 conversation messages so replies directly acknowledge what the forwarder just said.
  - Added DB-backed cross-channel duplicate guard (`GET /api/forwarders/{id}/can-contact`).
- **Live 4-draft verification:** 4 consecutive drafts (`#31`, `#30`, `#28`, `#35`) passed with `ALL_UNIQUE=True`, `NO_INSPECTION=True`, `NO_DEAR=True`, similarity `0.030–0.119`.

### M2 — Human FB Behavior Layer, Exact Thread IDs & Safety Guards
- **New:** `scripts/fb_lock.py` — stale-PID-safe single-instance Chrome CDP (`:9222`) lock (`data/fb_browser.lock`).
- **New:** `scripts/fb_human.py` — bounded organic warm-up browse, Page dwell/reading scroll, variable keystroke cadence (`human_type`), active breaks between DMs, warm-up daily cap ramp (`5/day` Days 1–3 → `8/day` Days 4–7 → `12/day` Day 8+), **Freight Page Relevance Verifier** (`verify_freight_page`), and **Away-Bot Detector** (`detect_automated_bot_reply`).
- **Zero-Data-Loss SQLite Auto-Migrations (`backend/app/database.py`, `models.py`, `schemas.py`, `serializers.py`):**
  - Added `fb_page_id`, `fb_thread_id`, `service_modes`, `fb_verified_freight`, `nudge_count` on `forwarders`.
- **Modified:** `scripts/fb_auto_chatter.py` & `scripts/fb_messenger_watcher.py`
  - Auto-resolves real Facebook Pages when URL is blank or a generic group root; strips parenthetical notes from company names before search; scrapes Intro Email/WhatsApp/WeChat; targets direct `messages/t/<page_id>` when Page header hides `Message`; prioritizes Airfreight-capable leads first.

### M3 — Upgraded Facebook Group Harvester & Junk Filter
- **Modified:** `scripts/fb_group_harvester.py`
  - Append-only rotating `data/fb_harvester_live.log` (never wipes chatter/watcher logs).
  - Fixed URL encoding (`str(httpx.QueryParams(...))`).
  - Extracts direct `author_url` + `post_url`, expands `"View more comments"` to mine forwarder pitches, blocks known scam/off-lane groups, and tags `service_modes`.
- **Modified:** `backend/app/services/discovery.py`
  - Added `_is_junk_article` filter to stop Google blog/guide articles from entering the forwarder database.

### M4 — Messenger Image & PDF Rate-Card Reader
- **New:** `backend/app/services/vision_ocr.py` — multimodal rate-card transcription (`qwen3.8-flash` / `qwen-vl-plus` fallback) for JPG/PNG/WEBP screenshots.
- **Modified:** `backend/app/services/attachments.py`, `backend/app/api/forwarders.py`, `scripts/fb_messenger_watcher.py`
  - Accepts `.png`, `.jpg`, `.jpeg`, `.webp` alongside `.pdf`, `.xlsx`, `.xls`, `.csv`, `.txt`.
  - Watcher downloads inbound rate-card images (`>= 250x200`) and PDFs directly via Playwright authenticated context and feeds them to `/paste-reply`.

### M5 — 48-Hour Polite Nudge (Max 1x)
- **New:** `scripts/fb_nudge.py` (wired into `scripts/fb_messenger_watcher.py`)
  - Sends at most ONE short, freshly paraphrased polite follow-up (`nudge_count: 0 -> 1`) to `INITIAL_SENT` forwarders silent for `>= 48h` with `0` replies.

### M6 — Zero-Token Self-Healing Watchdog & Telegram Boss Bot
- **New:** `scripts/health_watchdog.py` + Hermes `--no-agent` shim `freight_watchdog.py`
  - Checks `:8000` (FastAPI) and `:9222` (Chrome CDP) every 15 minutes at **zero LLM token cost**; silent when healthy, auto-restarts dead local services, and alerts Telegram on recovery or FB checkpoint pause.
- **Modified:** `backend/app/services/telegram_bot.py` & `backend/app/api/export.py`
  - Added `send_telegram_document` and `POST /api/export/telegram-digest` (sends 1-screen boss summary + color-coded `.xlsx` file directly to Telegram; removed `"Inspection"` from alert cards).
- **New:** `scripts/connect_telegram_boss.ps1`
  - Connected `@hc_freight_ph_bot` (`Chat ID: 7787491984`, credentials stored strictly in local DB & Hermes `.env`, never in git/docs) and verified live `.xlsx` delivery to Telegram.

---

## 3. Bugs Caught & Fixed During Live Testing Today

| Time | What Happened | Root Cause | Fix Applied |
|---|---|---|---|
| `13:25` | 2 FB leads skipped (`no_comment_box`) | Saved URL was generic FB Group root (`/groups/<id>/`) | Added `resolve_company_fb_page()` + DB `PATCH` |
| `13:37` | False positive `dry_run_messenger_ready` on KingLogistics | Broad selector matched navbar Messenger icon outside profile | Scoped strictly to exact `"Message"` inside `div[role="main"]` + direct `messages/t/<page_id>` fallback |
| `14:00` | BH Logistic & YDL skipped (`direct_thread_no_composer`) | Messenger React composer took >3.5s to render | Replaced fixed sleep with `wait_for(state="visible", timeout=12000)` |
| `14:07` | Watcher didn't reply to KingLogistics's intro message | Watcher only replied to Step 4 (`REQUESTING_WAREHOUSE_DETAILS`), not `PARTIAL_QUOTE_FOLLOWUP`, and only ran every 30m | Wired Qwen `/assisted-draft?channel=facebook` for both `PARTIAL_QUOTE_FOLLOWUP` and Step 4 + sped cron to every `5m` |
| `15:01–15:11` | Watcher logged `Found 0 recent Messenger threads` | Messenger left sidebar hydration took >3.5s (grey skeleton circles) | Added `18s` explicit wait for `a[href*="/messages/t/"]` + direct-thread safety net for all contacted `fb_thread_id`s |
| `15:10` | `Issay Trixie Chen (...)` failed Page search | Parenthetical note in company name broke FB Page search | Stripped `(...)` annotations before querying FB Page search |
| `15:28` | Reply to YDL ignored their goods/city question & used Taglish | Prompt lacked mandatory Answer-First block & Taglish lacked PH-only guard | Added Answer-First prompt + `is_ph_local_forwarder` guard + latest-inbound-burst extraction + SHA-256 media dedupe |
| `15:33` | Replies felt too long (multiple bulleted questions in 1 bubble) | 3-item bulleted list produced 50–70 word messages | Enforced 1 focused question per bubble, removed bullet recipe, added hard `<= 52 words` gate, raised per-thread cap to `10` |
| `15:44` | Watcher neared `9/10` daily reply cap & BH Logistic stopped silently on `COMPLETE_FLAGGED` | Low `--max-replies 10` cap + no closing thank-you on completion | Raised Watcher cap to **`35/day`**, added 1-time polite closing on `COMPLETE_*`, updated Harvester to `9 AM & 2 PM` + direct FB Business Pages Airfreight search (`div[role="main"]` scoped) |
| `16:15` | Chrome sat parked inside Messenger thread & teleported directly to `/messages/t/` URLs | Watcher used `page.goto()` for inbox/threads with no Home return & no idle organic Reels/Feed activity | Upgraded `fb_human.py` with cubic Bézier mouse movement, ease-out inertial scroll, UI-click navigation (Messenger icon → *"See all in Messenger"* → sidebar row → Home icon), added zero-AI `fb_organic_activity.py` (`freight-fb-organic` `--no-agent` cron 3x/day), deduped watcher by `forwarder_id`, and added pure-English guard in `llm_client.py` |
| `16:17` | YDL received a 2nd reply in random Chinese (`收到，无电池纸箱包装...`) right after a Taglish bubble | (1) `extract_thread_messages()` only checked `"You sent"` text so our own blue bubbles were misread as `[FORWARDER]`, (2) `extract_inbound_media()` grabbed YDL's `2.4 MB` *"Follow on Facebook?"* cover banner, and (3) `state_machine.py` let banner/LLM output flip `detected_language = "zh"` | Added right-half bubble geometry + SQLite outbound cross-match in `fb_messenger_watcher.py`, filtered Page Follow banner cards from media/text, locked `detected_language` strictly to Chinese chars in forwarder's actual latest text (`state_machine.py`), tightened `is_ph_local_forwarder` (`message_diversity.py`), and reset YDL `#30` to `en` |
| `16:30` | Watcher read Home Feed Stories (`Create story ... Jayvin Marabut`) while checking YDL | Clicking Messenger dropdown matched `a[href*="/messages/t/"]` inside the popup, opening a floating mini-chat over Home Feed so `div[role="main"]` stayed on Home Stories | Paused all FB crons immediately; fixed `human_open_messenger_inbox` to click ONLY exact `"See all in Messenger"` + `wait_for_url("**/messages/**")`; built modular `scripts/fb_safety.py` (strict `fb_thread_id` allowlist, `verify_messenger_recipient` header check, `close_floating_chat_popups`, `validate_outbound_reply`, `detect_needs_human_escalation`, `is_junk_company_name`); deleted garbage DB message `#47` and quarantined 21 pre-filter junk blog rows (`DISQUALIFIED_HARD`) |
| `17:05` | Full Batch 1 + Batch 2 `/goal` Production Hardening & Dual-Browser Alibaba (`:9223`) | Needed global kill-switch, instant Telegram escalation alerts, 50+ thread Unread scaling, clean boss Excel with evidence, airline/wrong-country filter, and multi-channel resilience | Implemented Global Pause Kill-Switch (`data/automation_paused.flag` synced with Settings + Watchdog/all scripts), `POST /api/export/telegram-alert`, Watcher `Unread`-tab scan + dual-ID sync, 2-tab clean Excel (`Active Forwarder Comparison` + `Excluded or Disqualified` + `Quote Evidence / Source` + removed `Free Inspection`), Harvester airline/wrong-country filter + quarantined 3 extra Chinese SEO rows, and full Dual-Browser Alibaba Sourcing Agent (`:9223`: `launch_alibaba_browser.bat`, `alibaba_lock.py`, `alibaba_harvester.py`, `alibaba_chatter.py`, `alibaba_watcher.py`, backend `channel=alibaba`, compact `alibaba-sourcing/SKILL.md`) |
| `17:45–17:55` | Messenger DOM `div[role="article"]` fix + English-first mirroring + **2-Layer Pre-Send Chat Reviewer** | (1) New Messenger UI uses `div[role="article"]` (`Message sent ... by You/Sender:`) not `div[role="row"]`, (2) replying in Chinese to YDL's `"你是中国人吗？"` caused `"我是中国买家"` + arguing on COD, and (3) guessing Tagalog from `"Philippines"` in YC's Page name caused Tagalog replies to an English-speaking Chinese agent + repeated `"no batteries"` | Upgraded `fb_messenger_watcher.py` to visible `div[role="main"]` + `div[role="article"]`; enforced **ZERO Chinese outbound** on FB/Alibaba, **English-first Msg #1** + **strict Tagalog mirroring** (only if forwarder wrote Tagalog), *"Never Argue, Just Note & Flag"*, no repeating answered facts; created `backend/app/services/chat_reviewer.py` + compact `skills/chat-reviewer/SKILL.md` |
| `18:06` | Truncated long Messenger replies (~130c), `Unread` tab miss, silent 10-turn stop, & partial-quote 48h nudge gap | `div[role="article"]` accessible summary truncated YC's chargeable-weight formula at `height (`; broad `Unread` selector missed left Chats column; hitting 10 turns had no Telegram alert; `fb_nudge.py` only checked `INITIAL_SENT` | Combined `div[role="article"]` sender ownership with full visible `div[dir="auto"]` bubble text; scoped `Unread`/`All` pills strictly to left column (`x < 340`); added 1x Telegram `[MAX_TURNS — NEEDS_HUMAN]` alert; extended `fb_nudge.py` to silent `PARTIAL_QUOTE_FOLLOWUP` & `REQUESTING_WAREHOUSE_DETAILS` (`last_contacted_at >= last_reply_at`) |
| `18:30` | **Obsidian-Native 4-Loop Self-Learning Engine** (tuned strictly for `qwen3.8-flash` non-thinking) | Needed continuous learning without model upgrades, token bloat, or rule-drift contamination | Created `[[Learned Playbook]]` (`<!-- BEGIN/END AUTO -->` markers preserving human rules), `backend/app/services/learning_engine.py`, live wiring in `llm_client.py` + `message_diversity.py` (80/20 weighted openers) + `fb_group_harvester.py` (custom blocked groups), `scripts/daily_learning_digest.py` + 6:00 PM `freight-daily-learning` cron (`0` tokens on quiet days, max `1` `qwen3.8-flash` reflection -> `Pending Human Review` only), seeded `memories/MEMORY.md` & `USER.md`, and added compact `skills/learning-ops/SKILL.md` for Telegram/Obsidian rule approval |

---

## 4. Verified Live Runs & Test Results

- **Automated Test Suite (`pytest`):** **`9 passed`** (`test_agent_pipeline.py` + `test_message_diversity.py` + `test_phase2_ops.py`).
- **Live Facebook Outreach, Vision Rate-Card Parsing & Autonomous Replies Observed Today:**
  - `14:01` — **KingLogistics Visayas Philippines**: live Stage-1 sent → replied → auto-parsed (`score=20`) → live contextual follow-up sent (`14:10`).
  - `15:04–15:55` — **BH Logistic Philippines**: verified China-PH freight page (`air,lcl`), live 2-step opener sent → replied + sent **2 rate-card images (`100 KB` & `153 KB`)** parsed automatically via Qwen Vision → extracted **Air `PHP 400/kg`**, **LCL `PHP 7,900/CBM` (`min 0.5 CBM`)**, China WH (`Guangzhou, Shenzhen, Yiwu`), PH WH (`Quezon City, Valenzuela, Tondo, Paco, Bulacan`), PH Contact (`0975-5090-653`) → **`COMPLETE_FLAGGED` (`47/100`)** → polite closing sent (`15:55`).
  - `15:07–15:54` — **YDL International Freight Forwarding Co., Ltd.**: auto-scraped email (`amandi7209@163.com`), verified China-PH freight page (`air,lcl`) → multi-turn chat → quoted **`PHP 7,200/CBM`** Guangzhou→Manila sea (`15:53`) → Hermes answered live with NO batteries, corrugated box packaging, DDP to **Baesa, Quezon City**, and COD (`15:54`).
  - `15:51` — **Direct FB Business Pages Airfreight Harvest:** Saved 3 fresh China→PH Airfreight Business Pages (`#40`, `#41 HonestyShipping`, `#43 YC Philippines Logistics`) in 31 seconds.
- **Live Telegram Boss Delivery:** Verified live `.xlsx` comparison export delivered to `@hc_freight_ph_bot` (`Chat ID: 7787491984`).

---

## 5. Active Hermes Autopilot Schedule (`freight-automation`)

| Job Name | Job ID | Schedule | Mode | Delivery |
|---|---|---|---|---|
| `freight-morning-harvest` | `e628c51c92a2` | `0 9,14 * * *` (9:00 AM & 2:00 PM daily) | LIVE Groups + FB Business Pages Airfreight (`fb-human-behavior`, `freight-ops`) | `telegram:7787491984` |
| `freight-fb-autochat` | `9125a2af905b` | `0 11,15 * * *` (11 AM & 3 PM) | LIVE + `--jitter` (`fb-human-behavior`, `freight-ops`) | `telegram:7787491984` |
| `freight-messenger-watcher` | `76b8679d26da` | `*/5 9-20 * * *` (Every 5m, 9 AM–8 PM) | `--no-agent` (0 tokens when idle!) LIVE `--max-replies 35` + Mouse UI Nav + Polite Closing + 48h Nudge | `local` *(instant Telegram alert fires via FreightAgent PH on Step-4 completion)* |
| `freight-fb-organic` | `58939803832d` | `15 10,13,16 * * *` (10:15 AM, 1:15 PM & 4:15 PM) | `--no-agent` (0 LLM tokens!) Read-only Feed + Reels + `--jitter` | `telegram:7787491984` *(checkpoint alerts only)* |
| `freight-health-watchdog` | `fbcf04992345` | `*/15 * * * *` (Every 15m) | `--no-agent` (0 LLM tokens, silent if healthy) | `telegram:7787491984` |

---

## 6. Next Planned Expansion (When Ready)

- **Dual-Browser Alibaba Sourcing Agent (`:9223`):**
  - Separate Chrome profile `C:\SBAutomation\FreightAlibaba` (`--remote-debugging-port=9223`) + `alibaba_browser.lock` running side-by-side with Facebook (`:9222`).
  - `scripts/alibaba_harvester.py`, `scripts/alibaba_chatter.py`, `scripts/alibaba_watcher.py` + `~1 KB` Hermes skill `skills/alibaba-sourcing/SKILL.md` feeding into the same FreightAgent PH Comparison Matrix, Anti-Repetition Engine, Excel export, and Telegram bot.
- **Optional Email SMTP Activation:** Add Gmail App Password in Settings (`http://127.0.0.1:8000`) to auto-email the `17` discovered email forwarders.
