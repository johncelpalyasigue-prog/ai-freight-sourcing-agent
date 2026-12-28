# AirFreight Agent (FreightAgent PH)

> **Portfolio Note:** Built as part of internal e-commerce and operations automation tooling (originally committed under company dev account `homecartelmarketing-lgtm`, mirrored here for portfolio review).

**Autonomous China-to-Philippines Airfreight & LCL Sea DDP Forwarder Sourcing, Negotiation, and Quote Comparison Agent.**

AirFreight Agent discovers China-to-Philippines freight forwarders across Facebook, Alibaba, and web search, conducts human-paced multi-channel outreach and follow-ups, parses text, screenshots, PDFs, and spreadsheets into structured rate cards using multimodal AI, collects China & Philippines warehouse details automatically, and exports ranked Excel comparisons with real-time Telegram alerts.

---

## How It Works

The system uses a **Hybrid Architecture (AI Brain + Deterministic Python Hands)**:

- **AI Brain (`Qwen 3.8 Flash` + Hermes Autopilot):** Handles judgment and language — interpreting messy supplier replies, reading rate-card screenshots and PDFs via vision OCR, drafting short, natural human replies, scoring compliance/risk flags, and learning from past negotiations.
- **Deterministic Python Hands (`scripts/` + Chrome CDP):** Handles all browser navigation, Bézier mouse movement, human-paced typing, concurrency locks, daily warm-up caps, and hard safety guardrails with zero hallucinated clicks and zero LLM tokens spent while idle.

```mermaid
flowchart TD
    SCHED["Autopilot Scheduler<br/>Hermes Gateway or cloud_scheduler.py"]

    subgraph BROWSERS["Dual Isolated Chrome Profiles (CDP)"]
        FB["Facebook Chrome (:9222)<br/>Harvester · Auto-Chatter · Messenger Watcher · Organic Browse"]
        ALI["Alibaba Chrome (:9223)<br/>Harvester · TradeManager Chatter · Inbox Watcher"]
    end

    subgraph BACKEND["FastAPI Backend (:8000 · SQLite)"]
        GATE["Anti-Repetition & Safety Gates<br/>message_diversity.py · chat_reviewer.py · fb_safety.py"]
        OCR["Attachment & Rate-Card Parser<br/>vision_ocr.py (JPG/PNG/WEBP) · attachments.py (PDF/XLSX/CSV)"]
        SM["State Machine & Scorer<br/>state_machine.py · llm_client.py<br/>0–100 Compliance Score · Green/Yellow/Red Flags · Step 4"]
        DB[("SQLite Database<br/>Leads · Threads · Quotes · Flags")]
    end

    UI["React Dashboard (:8000)<br/>Command Center · Live CDP Stream · Comparison Matrix · Bilingual Inbox"]
    TG["Telegram Bot Alerts<br/>Instant Step-4 Alerts · Daily .xlsx Digest · Pause/Resume"]
    XLSX["Excel Export (.xlsx)<br/>Color-Coded Ranked Comparison + Audit Sheet"]

    SCHED --> FB & ALI
    FB & ALI --> OCR --> SM
    FB & ALI --> GATE --> SM
    SM <--> DB
    SM --> UI & TG & XLSX
```

### End-to-End Pipeline

1. **Multi-Channel Lead Discovery**
   - Harvests China-to-Philippines Airfreight and LCL Sea DDP forwarders from Facebook Groups, Facebook Business Pages, Alibaba (prioritizing Verified / Trade Assurance suppliers), and web/maps search (DuckDuckGo zero-API default, with optional Serper/Tavily).
   - Filters out irrelevant pages, scam/off-lane groups, and duplicate leads across channels before saving to SQLite.

2. **Human-Paced Outreach & Conversation**
   - Runs two isolated Chrome profiles over Chrome DevTools Protocol (`:9222` for Facebook, `:9223` for Alibaba) protected by single-instance PID locks (`fb_lock.py`, `alibaba_lock.py`) and organic browsing/warm-up pacing.
   - Generates unique, short human messages (15–40 words, no bullet walls) checked by a 6-layer anti-repetition engine and a 2-layer pre-send reviewer before any message is typed.
   - Matches the forwarder's language (English for international B2B / Alibaba, Taglish only when a PH forwarder initiates in Tagalog) and answers the forwarder's question first before asking the next single question.
   - Supports bilingual SMTP/IMAP email outreach and reply polling alongside browser channels.

3. **Rate-Card Parsing (Text, Images, PDFs, Spreadsheets)**
   - Watches Facebook Messenger, Alibaba TradeManager, and IMAP email every 5 minutes during active hours (`9:00 AM – 8:00 PM` Asia/Manila).
   - Downloads attached rate-card images (`.jpg`, `.png`, `.webp`, deduplicated via SHA-256) and documents (`.pdf`, `.xlsx`, `.xls`, `.csv`) and extracts Airfreight per-kg rates, volumetric divisors, LCL per-CBM rates, transit days, DDP coverage, and COD terms into structured JSON.
   - Merges extracted fields turn-by-turn so previously confirmed quote details are never overwritten.

4. **Automated Step 4 & Lifecycle State Machine**
   - Follows a deterministic progression:
     `DISCOVERED` → `OUTREACH_QUEUED` → `INITIAL_SENT` → `PARTIAL_QUOTE_FOLLOWUP` → `REQUESTING_WAREHOUSE_DETAILS` (Step 4) → `COMPLETE_QUALIFIED` / `COMPLETE_FLAGGED` (or `UNRESPONSIVE` / `DISQUALIFIED_HARD`).
   - Uses a **"Collect All, Flag Gaps"** policy: forwarders are only hard-disqualified if they cannot ship China-to-Philippines DDP or refuse the cargo type. Missing perks (e.g., no COD or paid fragile labeling) are scored and flagged **Green / Yellow / Red** instead of discarding valid quotes.
   - Once Stage 1 rates arrive, automatically requests **Step 4** details (China warehouse address, Philippines warehouse address, PH contact person, and PH contact number), sends a polite closing message upon completion, and triggers an instant Telegram notification.

5. **Dashboard, Live View, Telegram & Excel Reporting**
   - **Web Dashboard (`http://127.0.0.1:8000`):** Command Center, Live Browser CDP MJPEG stream (switchable between Facebook `:9222` and Alibaba `:9223`), Comparison Matrix, Bilingual Inbox (with side-by-side EN/ZH translations), Discovery & Import, and Settings.
   - **Excel Export (`.xlsx`):** Color-coded, ranked comparison workbook with an Active Forwarders sheet and an Excluded/Disqualified audit sheet.
   - **Self-Healing & Learning:** A zero-token watchdog checks `:8000`, `:9222`, and `:9223` every 15 minutes and auto-restarts crashed services, while daily learning jobs summarize conversion metrics into `docs/Learned Playbook.md`.

---

## Built-In Safety Guardrails

- **Dry-Run Mode by Default:** Starts in safe simulation mode until explicitly switched to Live mode in the dashboard.
- **Global Pause Kill-Switch:** Toggling Pause in the UI writes `data/automation_paused.flag` and immediately halts all harvesters, chatters, watchers, and watchdog browser restarts.
- **Pre-Send Verification (`scripts/fb_safety.py`):** Verifies the active Messenger thread URL and recipient header before sending, closes floating chat popups, enforces strict content/confidentiality rules, and triggers `[NEEDS_HUMAN]` Telegram alerts on ambiguous or sensitive threads.
- **Warm-Up Caps & Checkpoint Pauses:** Enforces conservative daily outreach limits (`5 → 8 → 12/day` on Facebook, `6/day` on Alibaba) and auto-pauses for 12–24 hours if a CAPTCHA, login wall, or account checkpoint is detected.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend API** | Python 3.12, FastAPI, Uvicorn, SQLAlchemy (async), SQLite (`aiosqlite`), APScheduler |
| **AI & Document Parsing** | OpenAI-compatible LLM client (`qwen3.8-flash`), Vision OCR, `pdfplumber`, `openpyxl`, `xlrd` |
| **Browser Automation** | Playwright over Chrome DevTools Protocol (CDP `:9222` & `:9223`), BeautifulSoup, DuckDuckGo (`ddgs`) |
| **Frontend Dashboard** | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Lucide Icons |
| **Deployment** | Windows native launchers (`.bat`), Docker (multi-stage with Chromium + Xvfb + noVNC), Railway (`railway.json`) |

---

## Quick Start

### 1. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your LLM API key (plus optional SMTP/IMAP and Telegram credentials):

```bash
cp .env.example .env
```

### 2. Local Windows Launch

- **Dashboard & API only:** Double-click `start.bat` — sets up `backend/.venv`, builds `frontend/dist`, and opens `http://127.0.0.1:8000`.
- **Full Dual-Browser Autopilot:** Double-click `start_autopilot.bat` — launches dedicated Facebook Chrome (`:9222`), Alibaba Chrome (`:9223`), FastAPI + React dashboard (`:8000`), and the Hermes Gateway or built-in `scripts/cloud_scheduler.py`.

### 3. Docker / Cloud Deployment

Build and run the single-container runtime (includes FastAPI, built React UI, dual Chromium `:9222`/`:9223`, Xvfb, noVNC, and `cloud_scheduler.py`):

```bash
docker compose up --build
```

For Railway deployment steps, see [docs/Railway Cloud Deployment.md](docs/Railway%20Cloud%20Deployment.md).

---

## Project Structure

```text
.
├── backend/                  # FastAPI app, SQLAlchemy models, state machine, LLM/OCR/export services & pytest suite
├── frontend/                 # React + TypeScript + Vite dashboard (Command Center, Live Browser, Comparison Matrix)
├── scripts/                  # Dual-browser CDP automation, safety gates, watchdogs, schedulers & utilities
├── hermes-profiles/          # Slim Hermes Agent SOUL.md & modular operational skills
├── docs/                     # Architecture guides, setup checklists, state machine rules & Learned Playbook
├── docker/                   # Container entrypoint for Chromium + Xvfb + noVNC + FastAPI
├── .env.example              # Environment configuration template
├── Dockerfile                # Multi-stage production container build
├── docker-compose.yml        # Local Docker orchestration
├── start.bat                 # Local backend + dashboard launcher
└── start_autopilot.bat       # Full dual-browser + dashboard + autopilot scheduler launcher
```

---

## Documentation

- [How It Works](docs/How%20It%20Works.md) — Detailed architecture, module inventory, and daily autopilot schedule
- [Setup & Configuration](docs/Setup%20&%20Configuration.md) — Browser profiles, Qwen setup, SMTP/IMAP, Telegram, and guardrails
- [Discovery & Outreach Workflow](docs/Discovery%20&%20Outreach%20Workflow.md) — Harvesting strategy, messaging rules, and product FAQ
- [State Machine & Scoring Rules](docs/State%20Machine%20&%20Scoring%20Rules.md) — Lifecycle transitions, Step 4 trigger, and 0–100 scoring rubric
- [Railway Cloud Deployment](docs/Railway%20Cloud%20Deployment.md) — Cloud container deployment guide
