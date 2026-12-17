---
title: Parallel Scrape & Ready-to-Chat Pipeline Plan
date: 2026-12-17
tags:
  - freight-agent
  - parallel-pipeline
  - alibaba
  - facebook
  - scraper
  - architecture
  - plan
status: completed
---

# Parallel Scrape & Ready-to-Chat Pipeline Plan

Back to [[How It Works]] · Related: [[Alibaba Air & LCL Optimization Plan]] · [[Facebook Air & LCL Optimization Plan]] · [[Discovery & Outreach Workflow]] · [[Session Log & Changelog - 2026-12-17]]

> [!info] Problem Solved
> Previously, both Alibaba (`:9223`) and Facebook (`:9222`) used a single exclusive browser lock per channel (`alibaba_browser.lock` / `fb_browser.lock`). Whenever `alibaba_harvester.py` ran, `alibaba_watcher.py` and `alibaba_chatter.py` skipped (`"Chrome CDP is currently busy"`), and `alibaba_chatter.py` still had to spend time visiting profiles, scraping `/contactinfo.html`, checking for `Chat now`, and calling Qwen to draft openers before sending a single DM.

---

## 1. Agreed Architecture (`/grill-me` Finalized Decisions)

| Pillar | Agreed Design |
|---|---|
| **1. Parallel Scope & Account Safety** | **Alibaba-Only Parallel 2-Worker Pipeline** (Logged-in Alibaba Chat/Watcher on `:9223` + Dedicated Alibaba Scraper/Pre-Vetter on `:9224`). Facebook (`:9222`) stays completely untouched in its proven single-lock safe mode. |
| **2. Dedicated Scraper Browser** | **Isolated Chrome Profile (`:9224`, `C:\SBAutomation\FreightScraper`)** with its own PID lock (`data/scraper_browser.lock`) — 100% independent from Alibaba Chat (`:9223`) and FB (`:9222`). Visible window so if Alibaba search ever pops a slider CAPTCHA, you can slide it cleanly without interrupting `:9223` chats. |
| **3. Full Pre-Vetted `READY_TO_CHAT` Pipeline** | While `:9223` chats & replies non-stop, `:9224` handles ALL heavy prep ahead of time: (1) Air+LCL search & Full Human Vetting (`Verified`, `Trade Assurance`, `>=4.2★`, China hub), (2) deep scrape of `company_profile.html` + `/contactinfo.html` (WA/Viber/Email/Phone), (3) live `Chat now` button verification (pre-retires unreachable storefronts so `:9223` never wastes a click!), and (4) **pre-generates a unique Qwen Stage-1 opener** saved in SQLite (`ready_to_chat=True`). When `:9223` Chatter runs, it just **opens → types the pre-drafted opener → sends immediately!** |
| **4. Smart Auto-Refill Buffer & Dashboard Visibility** | **Target Buffer: `10–30` `READY_TO_CHAT` leads.** Whenever ready Alibaba leads drop below **`10`** (checked every `10 mins` or right after a chatter run), `:9224` automatically refills & pre-preps up to **`30`** max (avoids wasting Qwen draft tokens on huge unused backlogs). Live Dashboard shows **Scraper `:9224` Health** + **`Ready-to-Chat` Queue Meter**. |

```mermaid
flowchart LR
    subgraph SCRAPER["Dedicated Alibaba Scraper Chrome (:9224 · scraper_browser.lock)"]
        S1["1. Alibaba Air+LCL Harvest<br/>(Suppliers + Products tabs)"]
        S2["2. Pre-Vet & Contact Scrape<br/>(company_profile + /contactinfo.html<br/>+ verify Chat now button)"]
        S3["3. Pre-Draft Unique Opener<br/>(Qwen 3.8 Flash -> SQLite)"]
    end

    DB[("SQLite Queue<br/>ready_to_chat = 1<br/>pre_drafted_opener<br/>Buffer: 10..30 leads")]

    subgraph CHAT["Logged-in Alibaba Chat Chrome (:9223 · alibaba_browser.lock)"]
        C1["alibaba_watcher.py (Every 3m)<br/>Replies + Vision OCR + AI Critic<br/>NEVER blocked by scraping!"]
        C2["alibaba_chatter.py (Every 10m)<br/>Picks ready_to_chat=1 FIRST<br/>Instant open -> type -> send!"]
    end

    S1 --> S2 --> S3 --> DB
    DB --> C2
    C1 -. "100% Concurrent" .- S1
```

---

## 2. Detailed Engineering Workstreams

### Workstream A — Dedicated Scraper Browser (`:9224`), Lock & Watchdog (`scripts/scraper_lock.py`, `launch_scraper_browser.bat`, `scripts/health_watchdog.py`)
- [x] **`scripts/scraper_lock.py`:** Independent PID-verified stale-safe lock (`data/scraper_browser.lock`) so `:9224` never contends with `alibaba_browser.lock` (`:9223`) or `fb_browser.lock` (`:9222`).
- [x] **`launch_scraper_browser.bat`:** Launches isolated Chrome on `--remote-debugging-port=9224` with `--user-data-dir=C:\SBAutomation\FreightScraper` (also auto-started & self-healed by `health_watchdog.py` and `launcher.py` / `.exe`).
- [x] **Safe Fallback:** If `:9224` is unavailable, `alibaba_harvester.py` falls back cleanly or triggers watchdog auto-launch; `cloud_scheduler.py` passes `--cdp http://127.0.0.1:9224` for harvesting & pre-vetting while keeping `:9223` exclusively for `alibaba_watcher.py` and `alibaba_chatter.py`.

### Workstream B — SQLite `READY_TO_CHAT` Queue Schema & API (`backend/app/models.py`, `backend/app/database.py`, `backend/app/schemas.py`, `backend/app/api/serializers.py`, `backend/app/api/forwarders.py`, `backend/app/api/discovery.py`)
- [x] **Zero-Data-Loss SQLite Migration (`database.py` + `models.py`):**
  - `ready_to_chat: bool` (indexed, default `False`) — `True` once pre-vetted, contacts scraped, `Chat now` verified, and opener pre-drafted.
  - `pre_drafted_opener: str | None` — unique Qwen Stage-1 opener ready for instant send.
  - `pre_vetted_at: datetime | None` — timestamp of last pre-vet check.
  - `chat_button_verified: bool | None` — `True` if `Chat now` CTA verified live on storefront; `False` if unreachable (auto-skips `:9223` wasted clicks).
- [x] **API Endpoints:**
  - Extend `PATCH /api/forwarders/{id}` and serializer to read/write the 4 new fields.
  - Add **`GET /api/discovery/pipeline-status`** returning:
    - `scraper_cdp_ok` (`:9224`), `alibaba_cdp_ok` (`:9223`), `fb_cdp_ok` (`:9222`)
    - `alibaba_ready_to_chat_count`, `alibaba_unvetted_count`, `fb_ready_queue_count`
    - `buffer_min` (`10`), `buffer_max` (`30`), `needs_refill` (`bool`)
    - Active lock owners (`scraper_owner`, `alibaba_chat_owner`, `fb_owner`) so the user can literally see **Scraper + Chatter running side-by-side** in real time!

### Workstream C — Parallel Pre-Vetter Worker & Fast-Path Chatter (`scripts/alibaba_prevetter.py`, `scripts/alibaba_harvester.py`, `scripts/alibaba_chatter.py`, `scripts/cloud_scheduler.py`)
- [x] **Upgrade `scripts/alibaba_harvester.py`:**
  - Support `--cdp http://127.0.0.1:9224` using `scraper_browser_lock("alibaba_harvester")` (instead of `alibaba_browser_lock`) when targeting `:9224`, so it runs **100% simultaneously** while `:9223` chats/replies!
- [x] **New `scripts/alibaba_prevetter.py` (Smart Buffer Filler & Pre-Prep Worker on `:9224`):**
  - Checks `GET /api/discovery/pipeline-status`:
    - If `alibaba_ready_to_chat_count >= 30` → exits cleanly in `<1s` (0 tokens, 0 browser load).
    - If `alibaba_ready_to_chat_count < 10` (and unvetted queue `< 5`) → triggers `alibaba_harvester.py` on `:9224` first to top up raw leads.
  - Picks unvetted Alibaba leads (`ready_to_chat == False`, uncontacted, not unreachable) up to `min(batch, 30 - ready_count)`:
    1. Opens storefront on `:9224`, runs `scrape_alibaba_store_contacts()` (`company_profile.html` + `/contactinfo.html` → WA/Viber/Phone/Email/WeChat).
    2. Verifies live `Chat now` / contact CTA presence (marks `chat_button_verified=False` + retires unreachable storefronts BEFORE `:9223` ever wastes time on them!).
    3. Calls `POST /api/forwarders/{id}/assisted-draft?channel=alibaba` to pre-generate a unique Qwen Stage-1 opener.
    4. Patches `ready_to_chat=True`, `pre_drafted_opener=<draft>`, `pre_vetted_at=now`, `chat_button_verified=True`.
  - Scoped strictly to **Alibaba only** (zero touch on FB `:9222`).
- [x] **Fast-Path `scripts/alibaba_chatter.py` (on `:9223`):**
  - Prioritizes `ready_to_chat == True` leads FIRST (sorted by Air+LCL balance).
  - When a lead is already `ready_to_chat` with a valid `pre_drafted_opener`: **skips redundant `/contactinfo.html` scraping AND skips Qwen drafting wait** → opens storefront directly on `:9223`, clicks `Chat now`, types `pre_drafted_opener`, verifies sent, and clears `ready_to_chat=False`! (Falls back to normal on-the-fly scrape+draft if `ready_to_chat` queue is empty.)
- [x] **Parallel Scheduler Wiring (`scripts/cloud_scheduler.py` + `FreightAgentPH.spec` + `launcher.py`):**
  - Schedule `freight-parallel-prevetter` every **`10 mins`** (immediate `+4s` on startup) using `:9224` in parallel with `freight-alibaba-watcher` (`3m`) & `freight-alibaba-autochat` (`10m`) on `:9223`!

### Workstream D — Dashboard Live Parallel Queue Meter (`frontend/src/api/client.ts`, `frontend/src/pages/LiveBrowserPage.tsx` / `CommandCenterPage.tsx`)
- [x] Add `getPipelineStatus()` in `frontend/src/api/client.ts`.
- [x] Display a crisp **Parallel Pipeline Bar** showing:
  - **Scraper `:9224`:** Online/Busy (`job name`) + **`Ready-to-Chat` Queue (`X / 10–30 target`)**
  - **Alibaba Chat `:9223`:** Online/Busy (`job name`)
  - **Facebook `:9222`:** Online/Busy (`job name`)
  - 1-click **"Refill Ready Queue Now"** button to trigger `alibaba_prevetter.py` immediately.

### Workstream E — Production Hardening (6 Necessary Guards)
- [x] **1. Split Scraper State File (`data/alibaba_scraper_state.json`):** `:9224` Harvester & Pre-Vetter NEVER write to `data/alibaba_freight_state.json` — eliminates concurrent JSON overwrite race conditions on `daily_sent` / `contacted_ids` / `thread_last_hash` and isolates per-port pause timestamps (`scraper_pause_until` on `:9224`, `pause_until` on `:9223`), with cross-port coordination handled explicitly by the shared-IP gate file below.
- [x] **2. Pre-Draft Anti-Repetition Pool + 24h TTL (`backend/app/api/forwarders.py` + `alibaba_chatter.py`):** `/assisted-draft?channel=alibaba` includes existing `pre_drafted_opener` strings in `recent_outbound_samples` so consecutive pre-drafts stay 100% unique; `:9223` re-checks `validate_outbound_reply()` and auto-regenerates if `pre_vetted_at` is older than 24h.
- [x] **3. Guest Login-Wall Fallback on `/contactinfo.html`:** `:9224` grabs all public contacts on `company_profile.html` + `/contactinfo.html`. If WA/Viber/Email already captured, `:9223` takes the instant fast-path; if `0` contacts due to Alibaba guest login gate, logged-in `:9223` performs a quick 1-second contact grab while opening chat.
- [x] **4. Shared-IP Anti-CAPTCHA Pacing (`scripts/alibaba_ip_safety.py`):** Both profiles share one public IP, so gate state is coordinated in `data/alibaba_ip_gate.json`. Cap `:9224` at **max `3` storefront pre-vets per 10-min run** with `8–15s` polite pauses. When ANY port hits a verification gate, **both** ports enter a **20-min shared-IP quiet window** (prevents `:9223` walking into the same slider). Slider pauses graduate **`2h → 4h → 6h` on `:9224`** and **`2h → 4h → 8h` on `:9223`** (no more 12h lockout for a slider); login walls still pause `:9223` `12h` + manual-check alert. Telegram alerts explicitly state the shared-IP cooldown instead of claiming `:9223` is unaffected. `alibaba_human.scrape_alibaba_store_contacts()` also stops re-navigating after a gate, and `follow-up`/`enrich` now honor `pause_until` + shared cooldown.
- [x] **5. 50/50 Air Freight + LCL Balance in `READY_TO_CHAT` Buffer:** Maintain at least **50% Air Freight** inside the `10–30` buffer (if ready Air leads `< 5`, `:9224` prioritizes Air queries & Air storefronts first).
- [x] **6. Full `idle_worker.py` + `health_watchdog.py` + `launcher.py` (`.exe`) Integration:** Redirect `idle_worker.py` off `:9223` so `:9223` never blocks itself with harvesting; auto-launch & self-heal Chrome `:9224` inside `health_watchdog.py` and the portable `.exe`.

---

## 3. Verification Criteria

- [x] Unit test suite (`backend/tests/test_parallel_pipeline.py`) covering:
  - Independent `scraper_browser_lock` vs `alibaba_browser_lock` (proves both locks can be held simultaneously without blocking each other!)
  - SQLite `ready_to_chat` / `pre_drafted_opener` / `chat_button_verified` schema & serializer + `/api/discovery/pipeline-status` buffer math (`<10` triggers refill, `>=30` caps cleanly)
  - `alibaba_prevetter.py` pre-vetting flow (saves contacts, verifies chat button, stores `pre_drafted_opener`, retires unreachable storefronts)
  - `alibaba_chatter.py` fast-path priority (picks `ready_to_chat=True` first and reuses `pre_drafted_opener` without re-scraping `/contactinfo.html`)
- [x] Full pytest suite passes (`100%`) + frontend `npm run build` passes.
- [x] Live concurrency test: Chrome `:9224` (`Scraper`) + `:9223` (`Alibaba Chat`) + `:9222` (`FB`) running simultaneously — confirm `alibaba_prevetter.py` populates `READY_TO_CHAT` leads on `:9224` **at the exact same second** `alibaba_watcher.py` / `alibaba_chatter.py` runs on `:9223` with zero lock skip!
- [x] Rebuild portable `dist/FreightAgentPH/FreightAgentPH.exe`, update Obsidian docs (`[[How It Works]]`, `[[Discovery & Outreach Workflow]]`), and push to GitHub on user's go-ahead.
