# Master Implementation Plan — Production-Grade Facebook Airfreight/LCL/FCL Hermes Automation

## Executive Summary & Goal

Upgrade **FreightAgent PH + Hermes (`freight-automation`)** from a working v1 prototype into a **polished, hands-free, production-grade Facebook Airfreight / LCL / FCL Forwarder Automation System**.

Based on a full audit of the live codebase (`scripts/fb_*.py`, `backend/app/`, `hermes-profiles/freight-automation/`) and real failures observed during live Facebook runs, this master plan breaks down **every improvement needed** into **7 clean, independently testable milestones (M0 → M6)** — including **Modular `.md` Context Engineering for `qwen3.8-flash` (non-thinking)** and a **Real Human Facebook Behavior Layer (`scripts/fb_human.py`)**.

### Core Business Rules Enforced Everywhere
- **Cargo:** Unbranded lighting fixtures (non-hazmat: no batteries, liquids, or chemicals).
- **Flow:** China supplier drops off at **Forwarder's China Warehouse** → Forwarder ships **Airfreight / LCL Sea / FCL (20ft/40ft/40HQ) DDP (door-to-door, customs cleared)** → **Forwarder's PH Warehouse** → **HC Warehouse (Philippines)**.
- **Stage 1 Questions:** Airfreight rate/kg + volumetric divisor, LCL rate/CBM (pro-rata or min CBM), FCL 20ft/40ft/40HQ (if offered), containers shipped/week & transit days, fragile tape/sticker labeling, DDP to HC Warehouse, and COD (delivery first before payment / 货到付款).
- **Hard Exclusion:** **NO cargo inspection / checking** questions in any outreach or follow-up.
- **Conditional Step 4:** Once Stage 1 rates arrive, automatically request **China warehouse address**, **Philippines warehouse address**, **PH contact person**, and **PH contact number**.
- **Collect All, Flag Gaps:** Never drop a responsive forwarder for declining COD or charging for fragile tape — collect their quote + warehouses and display **Green / Yellow / Red** flags. Disqualify only if they explicitly cannot ship China→PH DDP or refuse lighting fixtures.
- **Model Discipline:** `qwen3.8-flash` (`alibaba-token-plan`, `enable_thinking: false`, `reasoning_effort: none`) across both FreightAgent PH and Hermes.

---

## Decisions Needed Before Execution

> [!IMPORTANT]
> Confirm these 3 preferences (or reply `"approve default"` to use all Recommended choices):
> 1. **Facebook Message #1 Length:**
>    - **1A (Recommended):** **Short 2-Step Human Opener** — Message #1 is short & natural (25–45 words: asks if they handle China→PH DDP unbranded lighting fixtures + Air/LCL/FCL rates); once they reply, Message #2 asks schedule, fragile tape, COD, and Step 4. Highest reply rate & lowest FB spam risk.
>    - **1B:** **All Stage-1 Questions in Message #1** (shuffled order + uniquely paraphrased + similarity-checked).
> 2. **Language Mix on Facebook Messenger:**
>    - **2A (Recommended):** **Natural PH-English + Casual Taglish mix** (*"Hi po, mag-inquire sana..."*) for PH pages, pure English for international pages, and Simplified Chinese when the page/reply is in Chinese.
>    - **2B:** **English only** (+ Simplified Chinese when they write in Chinese).
> 3. **Execution Scope:**
>    - **3A (Recommended):** Build **Phase 1 (M0 + M1 + M2 + M3 + M4)** first — Modular `.md` for Qwen 3.8 Flash, 6-layer anti-repetition, human FB typing/browsing (`fb_human.py`), verified targeting, exact thread matching, and image/PDF rate-card reading — then **Phase 2 (M5 + M6)** for Warm-Up/48h Nudge + Telegram Boss Bot & Watchdog.
>    - **3B:** Build **M0 + M1** first (Slim `.md` + Anti-Repetition Engine) and test live before continuing.

---

## End-to-End Target Architecture

```mermaid
flowchart TD
    HERMES["Hermes Autopilot (freight-automation)<br/>Hybrid Brain + Cron Scheduler + Telegram Boss Bot"]

    subgraph TOOLS["Locked Single-Instance Chrome CDP (:9222) Tools"]
        H["1. fb_group_harvester.py<br/>• Extracts Author FB Page URL + Post Permalink<br/>• Mines 'LF forwarder' Comments<br/>• Blocks Bad/Scam Groups & Tags Air vs Sea"]
        C["2. fb_auto_chatter.py<br/>• Verifies Page Is Real China→PH Freight<br/>• Scrapes Intro Email/WA/WeChat<br/>• Calls Anti-Repetition Engine<br/>• Saves Exact fb_page_id & fb_thread_id<br/>• Warm-Up Daily Cap + Random Jitter"]
        W["3. fb_messenger_watcher.py (Every 5m)<br/>• Exact Numeric fb_thread_id Match<br/>• Filters Out Own Outbound & Welcome/Away Bots<br/>• Downloads Image/PDF Rate Cards<br/>• Conversation-Aware Replies + Step 4 + 48h Nudge"]
    end

    subgraph API["FreightAgent PH Backend (:8000, SQLite + Qwen 3.8 Flash)"]
        DIV["message_diversity.py<br/>6-Layer Anti-Repetition<br/>(5-Axis Recipe + Trigram Gate + Retry)"]
        VIS["attachments.py + Vision/OCR<br/>Reads JPG/PNG Screenshots + PDF/XLSX"]
        SM["state_machine.py<br/>Quote Scoring + Flags + Step 4 + Dedupe"]
        DB[("SQLite DB<br/>+ fb_page_id, fb_thread_id,<br/>service_modes, fb_verified_freight")]
    end

    HERMES --> H & C & W
    H --> SM
    C --> DIV --> SM
    W --> VIS --> SM
    W --> DIV
    SM <--> DB
    SM -->|"Completed Quote / Checkpoint Alert / Excel"| HERMES
```

---

## Detailed Milestone Breakdown

---

### Milestone 0 (M0) — Modular `.md` Architecture for Qwen 3.8 Flash (Zero Instruction Dilution)
**Problem solved:** Currently `hermes-profiles/freight-automation/SOUL.md` is **7,074 bytes (64 dense lines)** and mixes mission priorities, API routes, logistics rules, and operational details in one file. Because **`qwen3.8-flash` runs with `enable_thinking: false`**, oversized system prompts cause **instruction dilution** ("lost in the middle"), forgotten priorities, and unnecessary token burn on every 5-minute cron tick.

**Design Principle (Progressive Disclosure — 1 Slim `SOUL.md` + 3 Focused Skills):**
- Do **NOT** fragment into 10+ tiny `.md` files (which causes non-thinking models to waste tool calls searching).
- Keep **exactly 4 clean, sharp files** synced via `install_hermes_profiles.ps1`:
  1. **[SLIM] `hermes-profiles/freight-automation/SOUL.md` (`< 2.5 KB`, ~35–40 crisp lines):**
     - Holds ONLY the **immutable North Star Priority Hierarchy** (#1 Find real China→PH Airfreight/LCL/FCL forwarders for unbranded lighting fixtures → #2 Human-safe Facebook outreach → #3 Parse quotes/images & ask Step 4 → #4 Report & export to boss), **Hard Guardrails** (no cargo inspection question, daily warm-up caps, 24h checkpoint stop, zero credential leaks), and a 3-line **Skill Routing Table** telling `qwen3.8-flash` which single skill to load per job.
  2. **[KEEP & REFINE] `skills/freight-ops/SKILL.md` (`~3 KB`):**
     - FastAPI routes, script CLI commands, SQLite health checks, and Excel `.xlsx` export.
  3. **[NEW] `skills/fb-human-behavior/SKILL.md` (`~2.5 KB`):**
     - Human Facebook operating playbook: organic session warm-up, dwell-before-message, bounded browsing budget (never wander off-mission), page relevance verification, warm-up ramp, and checkpoint protocol.
  4. **[NEW] `skills/freight-negotiation/SKILL.md` (`~2.5 KB`):**
     - Conversational playbook: 2-step human opener, Taglish/PH-English/ZH tone adaptation, anti-repetition enforcement, NO cargo inspection rule, Welcome/Away bot handling, image/PDF rate card intake, and Stage-1 → Step-4 progression.

#### M0 Acceptance Criteria
- `freight-automation/SOUL.md` is strictly `< 2,600` bytes and synced cleanly via `install_hermes_profiles.ps1`.
- Smoke test `hermes -p freight-automation chat -Q -q "List your top 3 priorities and which skill handles Messenger replies"` returns accurate priorities and names `freight-negotiation` in 1 crisp non-thinking turn.

---

### Milestone 1 (M1) — 6-Layer Anti-Repetition & Natural Conversation Engine
**Problem solved:** Even with `temperature=0.85`, Qwen produces similar sentence skeletons across consecutive DMs (`"We're looking to ship regular..."`), risks Facebook spam detection, and writes generic follow-ups without reading the forwarder's actual reply.

#### Schema & Module Changes
- **[NEW] `backend/app/services/message_diversity.py`**
  - **Layer 1 — Rolling Negative Memory:** Queries the last `15` outbound messages from SQLite (`messages` table) and feeds their openings + key clauses to Qwen as strict negative examples (`DO NOT reuse`).
  - **Layer 2 — 5-Axis Structural Recipe Rotation:** Tracks last used recipes so consecutive sends never repeat the same combo:
    1. *Register:* PH-English casual / Taglish natural (if `2A`) / Crisp direct importer / Short bulleted inquiry / Ultra-short prose opener / Bilingual EN+ZH (auto if Chinese detected).
    2. *Shuffled Topic Order:* Randomly permutes `rates_air_lcl_fcl`, `schedule_transit`, `fragile_tape`, `ddp_hc_cod` every send.
    3. *Company Context Hook:* Incorporates hints from `company_name`, `notes`, or `maps_address` (e.g., Cebu/Visayas vs Manila, or FB group context).
    4. *Opening Mode:* Supports `short_2step` (`1A`) vs `full_stage1` (`1B`).
    5. *Hard Banned Phrase List:* Blocks `"inspection"`, `"cargo checking"`, `"Dear ... Team"`, `"Thank you for your previous message"`, `"We are looking to ship regular"`, `"Could you share your current"`.
  - **Layer 3 — Deterministic Similarity Gate (`check_message_uniqueness`):**
    - Word 3-gram Jaccard similarity `<= 0.32`
    - `difflib.SequenceMatcher` ratio `<= 0.52`
    - Opening 4-word collision check against last `10` outbound messages
    - Banned phrase regex check
    - Returns `(passed, max_similarity, reason, overlapping_phrases)`.
- **[MODIFY] `backend/app/services/llm_client.py`**
  - Inject `recent_outbound_samples`, `thread_history` (last 4 messages of THIS forwarder), and selected `recipe` into `generate_contextual_reply_with_llm`.
  - Bounded **generate → score → regenerate loop (max 3 attempts)** passing exact overlapping phrases on retry.
  - Apply the same uniqueness engine to Email initial outreach when enabled.
- **[MODIFY] `backend/app/services/state_machine.py` & `backend/app/api/forwarders.py`**
  - Wire `generate_assisted_draft` to query SQLite history (both global last-15 outbound and per-forwarder last-4 messages).
  - Return optional diagnostics (`style_used`, `similarity_score`, `attempts`) on `POST /api/forwarders/{id}/assisted-draft`.
  - Add DB-backed cross-channel duplicate lock (`has_duplicate_contacted`) checking `forwarder_id`, `fb_page_id`, `whatsapp_number`, `primary_email`, and normalized company name.

#### M1 Acceptance Criteria
- Unit tests (`backend/tests/test_message_diversity.py`) confirm near-duplicate drafts and `"inspection"` / `"Dear ... Team"` are rejected.
- Generating 5 consecutive Facebook drafts across 5 different forwarders achieves pairwise trigram Jaccard `< 0.35`, 5 distinct openings, and 0 banned terms.

---

### Milestone 2 (M2) — Exact Thread Identity, Page Relevance Guard & Welcome-Bot Filter
**Problem solved:** Prevents three real bugs already observed live:
1. Messaging wrong lookalike pages (e.g., `"Import King"` resolving to a Brazilian watch store with 11 followers).
2. Watcher missing replies when a Page's Messenger display name differs from its DB company name (or uses Chinese characters).
3. Watcher looping against instant Facebook Welcome/Away auto-responder bots.

#### Database Migration (Zero-Data-Loss in `backend/app/database.py` & `models.py` & `schemas.py`)
Add 5 nullable/defaulted columns on `forwarders`:
- `fb_page_id` (`VARCHAR(64)`) — numeric Facebook Page ID (e.g. `61594101150602`)
- `fb_thread_id` (`VARCHAR(64)`) — exact numeric `/messages/t/<thread_id>` ID
- `service_modes` (`VARCHAR(64)`) — comma-separated detected modes (`air,lcl,fcl` | `air` | `sea_only`)
- `fb_verified_freight` (`BOOLEAN DEFAULT NULL`) — `True` if Page passed freight relevance check, `False` if rejected lookalike
- `nudge_count` (`INTEGER DEFAULT 0`) — tracks 48h "Seen / No Reply" nudges (strict max `1`)

#### Script & Backend Upgrades
- **[NEW] `scripts/fb_human.py` — Human Facebook Behavior Engine (0 LLM Tokens, Bounded Mission Budget)**
  - **`human_warmup_browse(page)`:** On session start, opens Facebook Home or a verified Group feed for a strictly bounded `12–25s`, performs 1–2 smooth variable-speed scrolls and small curved mouse movements (mimics a real human opening Facebook before messaging — never wanders off-mission!).
  - **`human_read_page(page, min_s=5, max_s=11)`:** Scrolls smoothly down a forwarder's Page Intro and top 1–2 posts with natural reading pauses (simultaneously powering `verify_freight_page` and `scrape_page_contacts`!).
  - **`human_type(page, text)`:** Replaces instant 0ms `keyboard.insert_text(entire_paragraph)` with **variable human keystroke cadence** (`30–85ms` per character, natural `180–420ms` pauses at commas/periods/newlines, occasional brief thinking pause mid-message) so Facebook's client telemetry sees realistic typing instead of robotic clipboard pasting.
  - **`human_between_dm_break(page, min_s=45, max_s=120)`:** Instead of freezing dead on an empty tab during anti-spam spacing, performs 1–2 light human-like scrolls/idle pauses while counting down the randomized break.
- **[MODIFY] `scripts/fb_auto_chatter.py`**
  - **Page Relevance Verifier (`verify_freight_page(page, company_name)`):** Before sending ANY message, inspects the Page's Intro/About/recent posts for China↔PH freight relevance (must match freight/cargo/logistics/shipping/airfreight/CBM + Philippines/China signals, and NOT match non-freight or off-lane red flags like watch stores, Nigeria, Pakistan, Europe). If failed → marks `fb_verified_freight=False`, logs `[REJECTED_IRRELEVANT]`, and skips cleanly!
  - **Smart Page Search Query:** Appends `"freight"` or `"cargo Philippines"` when searching generic names (e.g. `"Import King"` → searches `"Import King cargo Philippines"` first).
  - **Exact ID Persistence:** Saves `fb_page_id` AND the resolved `fb_thread_id` (from `page.url` after navigating to `/messages/t/...`) via `PATCH /api/forwarders/{id}` the instant a message is sent!
  - **Airfreight Priority Sorting:** Sorts eligible targets so leads tagged with `air` capability (`service_modes` or notes mentioning airfreight/air cargo) are engaged FIRST.
- **[MODIFY] `scripts/fb_messenger_watcher.py`**
  - **Primary Match by Exact `fb_thread_id` / `fb_page_id`** (100% accuracy regardless of display name or Chinese characters), falling back to normalized name overlap only for legacy threads.
  - **Automated Welcome / Away Bot Detector:** Checks for common FB auto-responder patterns (*"currently away"*, *"automated response"*, *"thanks for reaching out, we will get back to you"*, *"choose a question below"*, or quick-reply menu buttons).
    - If pure Away Message → log `[AUTO_AWAY_DETECTED]`, do NOT count as a real reply, do NOT waste a follow-up — wait patiently for a human reply!
    - If interactive FAQ menu with a `"Talk to an agent"` / `"Chat with us"` / `"Rates"` button → click once or send 1 concise human message, never loop.

#### M2 Acceptance Criteria
- Searching `"Import King"` never messages a watch store (rejected by `verify_freight_page`).
- Sending to a forwarder stores both `fb_page_id` and `fb_thread_id` in SQLite; Watcher resolves that thread by ID even if display name differs.
- Simulated Away Message triggers `auto_away_skipped` without sending a duplicate bot reply.

---

### Milestone 3 (M3) — Upgraded FB Group Harvester (Author Links, Comment Mining & Junk Cleanup)
**Problem solved:** Fixes 4 harvester limitations found in our audit of `scripts/fb_group_harvester.py`:
1. Line 172 currently overwrites (`""`) `data/fb_harvester_live.log`, wiping chatter & watcher history.
2. Line 221 has the unencoded `QueryParams` bug on group searches.
3. Only saves generic group root URLs instead of capturing the **post author's direct FB Page/Profile URL** and **active agent comments**.
4. Blog articles (`"Top 10 Best Forwarders..."`, `"2026 Guide"`) and off-lane scam groups (`+447`, USA/Pakistan/Europe) clutter the database.

#### Changes
- **[MODIFY] `scripts/fb_group_harvester.py`**
  - **Append-Only Log Rotation:** Never truncate `fb_harvester_live.log`; rotate cleanly if `> 2,000` lines.
  - **Fix URL Encoding:** Use `str(httpx.QueryParams({"q": q}))`.
  - **Direct Author Page + Post Permalink Extraction:** In `extract_posts_from_page`, capture `author_url` (from the post header `<a href>` excluding `/groups/<id>/user/` when a direct Page URL is present, or preserving the author profile link) AND `post_url`.
  - **Active Comment-Pitch Mining:** On posts asking *"LF China to PH airfreight / forwarder"*, expand top comments (`View more comments` once) and extract forwarder pitches containing rate/WhatsApp/WeChat/FB Page signals — huge source of active airfreight agents!
  - **Bad-Group & Scam-Signal Blocklist:** Built-in blocklist synced from `fb_freight_state.json` (`+447`, `"payment assistance"`, `"air china complaint"`, `"pakistan"`, `"freetown"`, `"usa fba"`, `"hiring"`, `"job"`).
  - **Automatic `service_modes` Tagging:** Detects `air`, `lcl`, `fcl` keywords on harvest and persists `service_modes` so Airfreight-capable forwarders rank first.
- **[MODIFY] `backend/app/services/discovery.py`**
  - Add blog/article junk filter (`"top 10"`, `"guide"`, `"how to ship"`, `"2026 guide"`, `"wikipedia"`, `"reddit"`) so web discovery only saves actual freight forwarder companies.
- **[ONE-TIME CLEANUP SCRIPT] `scripts/cleanup_junk_leads.py` (dry-run preview first!)**
  - Lists existing non-company blog article rows among `#1`–`#27` so user can approve archiving/deleting them cleanly without touching any real forwarders.

#### M3 Acceptance Criteria
- Harvester runs without wiping `fb_harvester_live.log`.
- Newly harvested leads capture `author_url`/`post_url` and `service_modes` (`air`, `lcl`, `fcl`), while scam/off-lane posts are skipped.

---

### Milestone 4 (M4) — Messenger Image & PDF Rate-Card Reader
**Problem solved:** ~70% of PH and China freight forwarders reply on Facebook Messenger with a **JPG/PNG screenshot of their rate card table** or a **PDF attachment** instead of typing prices. Currently, `attachments.py` rejects image extensions and `fb_messenger_watcher.py` only reads text.

#### Changes
- **[MODIFY] `backend/app/services/attachments.py`**
  - Expand `ALLOWED_EXTENSIONS` to include `{".png", ".jpg", ".jpeg", ".webp"}`.
  - Add `extract_text_from_image(path, settings)` using the configured Qwen multimodal/vision endpoint (test whether `qwen3.8-flash` on Alibaba DashScope accepts `image_url` data URIs; if not, configure `qwen-vl-plus` / `qwen2.5-vl-7b-instruct` or local lightweight OCR fallback) to transcribe rate-card tables (Airfreight/kg, volumetric divisor, LCL/CBM, FCL 20ft/40ft/40HQ, transit days, China/PH warehouse addresses) into structured text.
- **[MODIFY] `scripts/fb_messenger_watcher.py`**
  - Inside each active forwarder thread, detect new inbound `<img>` attachments (excluding small avatars/emojis: `naturalWidth >= 250 && naturalHeight >= 200`) and downloadable `.pdf` / `.xlsx` links inside the message grid.
  - Download via Playwright's authenticated browser request context (`page.context.request.get(src)` — no cookie copying needed!) and submit directly to `POST /api/forwarders/{id}/paste-reply` as `attachment` multipart upload!
  - Dedupe downloaded image URLs in `state["seen_media_hashes"]` so the same screenshot is never re-parsed twice.

#### M4 Acceptance Criteria
- Uploading a sample rate-card PNG/JPG to `POST /api/forwarders/{id}/paste-reply` extracts LCL/Airfreight rates into `Quote` and updates `compliance_score` + flags.
- Live watcher detects and downloads an inbound Messenger photo cleanly without crashing on avatars/stickers.

---

### Milestone 5 (M5) — Account Longevity, Warm-Up Pacing & 48h Polite Nudge
**Problem solved:** Protects the work Facebook account from bans/checkpoints over weeks of continuous Hermes operation, and gracefully handles `"Seen / No Reply"` leads without spamming.

#### Changes
- **[MODIFY] `scripts/fb_auto_chatter.py`**
  - **Warm-Up Daily Cap Curve:** Tracks `first_live_date` in `fb_freight_state.json`:
    - Days 1–3: max `5` new DMs/day
    - Days 4–7: max `8` new DMs/day
    - Day 8+: max `12` new DMs/day (hard ceiling, never exceeded)
  - **Human Startup Jitter:** Adds a randomized `15–120s` delay when launched by cron (`--jitter`) so Facebook never sees exact `:00:00` automated timestamps.
  - **Active Browsing Behavior:** Short natural mouse scroll + 2–5s pause on Page Intro before opening Messenger thread.
- **[MODIFY] `scripts/fb_messenger_watcher.py`**
  - **48-Hour Polite Nudge (Max 1x):** For forwarders in `INITIAL_SENT` where `last_contacted_at` is `>= 48 hours` ago, `last_reply_at` is `None`, and `nudge_count == 0`, send ONE short, freshly paraphrased polite bump via `message_diversity.py` (increment `nudge_count = 1`), then stop permanently if still no reply.
- **[MODIFY] `hermes-profiles/freight-automation/SOUL.md` & Cron Jobs**
  - Pass `--jitter` on scheduled cron jobs and keep `freight-messenger-watcher` at every `5 mins` (`9 AM–8 PM`), `freight-fb-autochat` at `11 AM` & `3 PM`, and `freight-morning-harvest` at `9 AM`.

#### M5 Acceptance Criteria
- Warm-up ramp enforces Day 1–3 (`5/day`), Day 4–7 (`8/day`), Day 8+ (`12/day`) in unit tests.
- 48h nudge fires at most ONCE per forwarder (`nudge_count == 1`) and never repeats.

---

### Milestone 6 (M6) — 2-Way Telegram Boss Bot & Self-Healing Watchdog
**Problem solved:** Makes Hermes truly **set-and-forget**: you control everything from your phone, get instant alerts when a forwarder gives rates/warehouses (or if FB needs re-login), and Windows restarts never leave the system silently dead.

#### Changes
- **Telegram Gateway on Hermes (`freight-automation`)**
  - Connect the user's Telegram Bot Token & Boss Chat ID into `C:\Users\User\AppData\Local\hermes\profiles\freight-automation\.env` and `FreightAgent PH` settings.
  - Switch Hermes cron delivery from `--deliver local` to `--deliver telegram` (for actionable digests/alerts only — silent when nothing new happened so your phone isn't spammed!).
  - Boss Telegram commands handled natively by Hermes `freight-automation`:
    - *"status"* → 1-screen pipeline summary (`Discovered / Contacted / Replied / Step 4 / Complete`)
    - *"export excel"* → generates `data/latest_comparison.xlsx` and sends the `.xlsx` file right in Telegram
    - *"pause fb"* / *"resume fb"* → pauses/resumes FB cron jobs immediately
    - *"harvest airfreight now"* → runs immediate harvest + reports top airfreight leads
- **[NEW] `scripts/health_watchdog.py` + Hermes Watchdog Cron (`every 15m`)**
  - Checks `http://127.0.0.1:8000/api/dashboard/stats` and `http://127.0.0.1:9222/json/version`.
  - If FastAPI `:8000` is down → automatically restarts `uvicorn` cleanly in background.
  - If Chrome `:9222` is closed → automatically relaunches `launch_fb_browser.bat`.
  - If Facebook session is logged out or hit a checkpoint → **never attempts to bypass**; pauses FB jobs for 24h and sends an immediate Telegram alert so the user can log in manually.
  - Optional: register Hermes gateway auto-start on Windows login (`hermes gateway install`).

#### M6 Acceptance Criteria
- Stopping `uvicorn` on `:8000` triggers watchdog auto-recovery within 1 tick and restores `/api/dashboard/stats` 200 OK.
- Telegram test message & `.xlsx` comparison export arrive cleanly on the boss's phone.

---

## Execution Order & Summary Table

| Phase | Milestone | Core Deliverable | Est. Risk |
|---|---|---|---|
| **Phase 1** | **M0** | Slim `SOUL.md` (`<2.5 KB`) + 3 Focused Skills (`freight-ops`, `fb-human-behavior`, `freight-negotiation`) for Qwen 3.8 Flash | Low |
| **Phase 1** | **M1** | 6-Layer Anti-Repetition + Conversation-Aware Replies + No-Inspection Guard | Low |
| **Phase 1** | **M2** | `scripts/fb_human.py` (Human Typing/Warmup/Scroll) + `fb_page_id`/`fb_thread_id` DB Columns + Freight Page Verifier + Welcome-Bot Filter | Low |
| **Phase 1** | **M3** | Harvester Author Links + Comment Mining + Log Rotation + Junk Filter | Low |
| **Phase 1** | **M4** | Messenger Image (JPG/PNG) & PDF Rate-Card Reader | Medium (verify vision model endpoint) |
| **Phase 2** | **M5** | Warm-Up Cap Curve + Cron Jitter + 48h Polite Nudge (1x max) | Low |
| **Phase 2** | **M6** | 2-Way Telegram Boss Bot + Auto-Healing Watchdog (`:8000` / `:9222`) | Low |

---

## Global Verification Plan

After each milestone:
1. **Syntax & Static Checks:**
   ```powershell
   backend\.venv\Scripts\python.exe -m py_compile scripts\*.py backend\app\services\*.py backend\app\api\*.py
   ```
2. **Automated Test Suite:**
   ```powershell
   Push-Location backend; .venv\Scripts\pytest.exe -q; Pop-Location
   ```
3. **Hermes Profile Sync:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install_hermes_profiles.ps1
   ```
4. **Live Smoke Test (Dry-Run First, Then Live):**
   - Verify 5 generated drafts pass uniqueness gate (`sim < 0.35`, zero `"inspection"`).
   - Verify irrelevant page rejection + exact `fb_thread_id` persistence.
   - Verify `http://127.0.0.1:8000` dashboard & `hermes -p freight-automation cron list` stay green.
