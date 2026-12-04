---
title: Session Log & Changelog — 2026-12-04 (Hermes Host Gateway Recovery & Harness² Offline Optimizer)
date: 2026-12-04
tags:
  - freight-agent
  - hermes
  - troubleshooting
  - harness2
  - changelog
  - qwen3.8-flash
status: active
---

# Session Log & Changelog — 2026-12-04

> Related notes: [[How It Works]] | [[Learned Playbook]] | [[Session Log & Changelog - 2026-12-03]] | [[Setup & Configuration]] | [[Discovery & Outreach Workflow]] | [[State Machine & Scoring Rules]]

---

## 1. Incident & Troubleshooting Runbook — Automation Stuck / Stopped (`2026-12-04`)

> [!warning] Symptom Observed
> - Dashboard (`http://127.0.0.1:8000`) and Dedicated Facebook Chrome (`:9222`, `C:\SBAutomation\FreightFB`) were both **running**, with **zero FB checkpoint/ban** (`account_pause_until: None`, `automation_paused: 0`) and all Hermes cron jobs `enabled: true`.
> - However, **no new Messenger watcher runs or 9:00 AM harvest fired** after `2026-12-03 18:35`.

### Root Causes Identified
1. **Hermes Host Gateway died uncleanly (`2026-12-03 18:35`):**
   - `hermes gateway status` reported `✗ Gateway is not running` with `Stale gateway_state.json` (previous PID `8912` exited uncleanly with no shutdown path).
   - Without the host gateway process running, no cron ticks or Telegram polling occur — even when `:8000` and `:9222` are alive.
2. **Deprecated Per-Profile Gateway Command in `start_autopilot.bat`:**
   - Running `hermes -p freight-automation gateway run` failed with:
     `✗ Profile 'freight-automation' does not get a gateway of its own. Exactly one gateway per host is the inbound process for every profile.`
   - Newer Hermes multiplexes **all profiles** (`default`, `freight-automation`, `freight-facebook-main-agent`, etc.) through **one single host gateway**: `hermes gateway run`.
3. **PowerShell vs `cmd.exe` Pitfall:**
   - Running `.\install_hermes_profiles.ps1` inside `cmd.exe` opens Notepad instead of executing the script. Always invoke via `powershell -ExecutionPolicy Bypass -File .\install_hermes_profiles.ps1`.
4. **Stale Chrome Lock Left Over:**
   - `data/fb_browser.lock` held dead PID `12808` from `2026-12-03 18:35:24`.

### Fixes Applied
- **Updated `start_autopilot.bat`:** Replaced `hermes -p freight-automation gateway run` with `hermes gateway run`.
- **Synced Hermes Profiles via PowerShell:** Ran `powershell -NoProfile -ExecutionPolicy Bypass -File .\install_hermes_profiles.ps1` so live `%LOCALAPPDATA%\hermes\profiles\freight-automation` received the updated `learning-ops/SKILL.md`.
- **Cleared Stale Lock:** Removed `data/fb_browser.lock`.

### Quick Recovery Checklist (Whenever Automation Looks Stuck)
```powershell
# 1. Check if Hermes Host Gateway is alive (must show ✓ freight-automation)
hermes gateway status
hermes gateway list

# 2. If stopped — start in foreground (keep window open/minimized):
hermes gateway run

# 3. Or install once as a persistent Windows Scheduled Task (auto-starts on login):
hermes gateway install

# 4. Sync repo skills to live Hermes profiles (from PowerShell or CMD):
powershell -NoProfile -ExecutionPolicy Bypass -File .\install_hermes_profiles.ps1
```

> [!tip] Mental Model (3 Parts Launched by `start_autopilot.bat`)
> 1. **Chrome (`:9222`)** = Hands (logged-in FB Messenger session).
> 2. **FastAPI Backend + Dashboard (`:8000`)** = SQLite DB + Qwen 3.8 Flash API + Web UI.
> 3. **Hermes Host Gateway (`hermes gateway run`)** = Manager / Autopilot (runs all cron jobs + Telegram boss commands across all profiles).

---

## 2. New Feature — Harness²-Style Offline Optimizer (`Propose → Probe → Compose`)

Built a native, **100% offline** recursive optimization & evaluation layer inspired by Google Research's `Harness²`, tailored directly to FreightAgent PH (`qwen3.8-flash` non-thinking + [[Learned Playbook]]):

### Files Added / Modified
- **New:** `backend/app/services/harness_optimizer.py`
  - Replays real Facebook threads from `data/freight_agent.db` **plus 5 curated synthetic edge-case fixtures** covering both **Facebook Messenger** and **Alibaba TradeManager** (even before Alibaba Chrome `:9223` has live chats).
  - Evaluates two unified axes:
    1. **Quote Extraction Score** (`extract_reply_with_llm` / `_heuristic_extract_reply`) — field recall + false-disqualification guard.
    2. **Reply & Negotiation Quality Score** (`generate_unique_reply_with_meta` + `chat_reviewer.deterministic_review` + `message_diversity.check_message_uniqueness`) — hard locks (`No HC`, `No inspection`, `ZERO Chinese outbound`, strict English on Alibaba, Tagalog mirroring on FB, `<= 52w`, polite COD decline).
  - Supports **0-token `--dry-run` baseline audit**, default **`qwen3.8-flash` proposer**, and optional **`--proposer gemini-cli`** coach mode.
  - Persists continual improvement history in `data/harness_runs/improvement_library.json` + timestamped `.json`/`.md` scoreboards.
  - **Human-in-the-Loop Gate:** Never auto-modifies live `SKILL.md`, Python code, or `Active Learned Rules`; winning candidates (`safety_failures == 0` AND `composite_delta >= +1.0`) are staged **only** in `### Pending Human Review` inside [[Learned Playbook]].
- **Modified:** `backend/app/services/llm_client.py`
  - Added backwards-compatible `extra_rules` / `extra_extraction_rules` parameters for offline candidate probing.
  - **Real Bug Caught by Synthetic Alibaba Fixture:** Fixed fallback replies where `channel == "alibaba"` previously fell into the bulleted email template (`"Best regards"`). Now uses concise pure-English chat fallbacks for both `"facebook"` and `"alibaba"`.
- **New CLI:** `scripts/harness_optimizer.py`
- **Modified:** `scripts/daily_learning_digest.py` — added optional `--run-harness` + `--harness-proposer` flags (**OFF by default** in 6:00 PM cron).
- **Modified:** `hermes-profiles/freight-automation/skills/learning-ops/SKILL.md` — documented offline Harness² commands for Hermes.
- **New Tests:** `backend/tests/test_harness_optimizer.py`

### Verification Proofs
- **Pytest:** `27 passed in 3.52s` (all new Harness² tests + existing suite passing).
- **Real 0-Token Offline Dry-Run (`13` cases: 8 real FB threads + 5 synthetic FB/Alibaba fixtures):**
  - Before Alibaba fallback fix: Composite `49.91` | Reply `67.85` | Safety `76.92%`
  - After Alibaba fallback fix: Composite **`76.17`** | Extraction **`94.66`** | Reply **`79.23`** | Safety **`92.31%`** (`data/harness_runs/run_20261204-103120.md`)

### Commands Reference
```powershell
# 0-token offline baseline audit
.\backend\.venv\Scripts\python.exe scripts\harness_optimizer.py --dry-run --max-cases 10

# Live offline Propose -> Probe -> Compose (qwen3.8-flash default)
.\backend\.venv\Scripts\python.exe scripts\harness_optimizer.py --max-cases 6 --post-pending

# Live offline with Gemini CLI as Coach/Proposer for Qwen
.\backend\.venv\Scripts\python.exe scripts\harness_optimizer.py --proposer gemini-cli --max-cases 6 --post-pending

# Approve a winning rule from Pending Human Review (takes effect live on next reply)
.\backend\.venv\Scripts\python.exe scripts\daily_learning_digest.py --approve 1
```

---

## 3. Dual-Browser Facebook (`:9222`) + Alibaba (`:9223`) Architecture & Activation Guide

**One Shared Brain (`Hermes: freight-automation` + `qwen3.8-flash` + `:8000` SQLite/Dashboard), Two Isolated Browser Hands:**

```mermaid
flowchart LR
    H["1 Manager: Hermes (freight-automation)<br/>Host Gateway + Qwen 3.8 Flash + Telegram"]
    API["Shared Backend & Dashboard (:8000)<br/>SQLite DB · Cross-Channel Dedupe · Excel"]

    subgraph FB["Browser #1 — Facebook (:9222) [LIVE]"]
        F1["C:\\SBAutomation\\FreightFB<br/>Lock: data/fb_browser.lock<br/>fb_group_harvester · fb_auto_chatter · fb_messenger_watcher"]
    end

    subgraph ALI["Browser #2 — Alibaba (:9223) [LIVE & SCHEDULED]"]
        A1["C:\\SBAutomation\\FreightAlibaba<br/>Lock: data/alibaba_browser.lock<br/>alibaba_harvester · alibaba_chatter · alibaba_watcher"]
    end

    H --> F1 & A1
    F1 -->|"channel=facebook (EN/Taglish mirror)"| API
    A1 -->|"channel=alibaba (Pure Intl English)"| API
```

### Live Fixes & Activated Dual-Browser Schedule (`2026-12-04`)
- **Alibaba OneTalk Iframe Fix (`scripts/alibaba_chatter.py`):** Supplier `Chat now` opens `onetalk.alibaba.com/message/weblite.htm#/` inside an `<iframe>` (`textarea.send-textarea` + `button.send-tool-button`). Patched chatter to detect both OneTalk iframes and new tabs — verified live on `#58 HONZA INTERNATIONAL LOGISTICS CO., LIMITED` (pure English opener sent, Luna Honza replied within 1 minute!).
- **Alibaba Message Center DOM Fix (`scripts/alibaba_watcher.py`):** Patched to dismiss `.conv-list-onboarding` overlay, match company names across all lines inside `.contact-item-container`, and sort `.message-item-wrapper` (`item-left`/`item-right`) by visual `rect.top` (fixing Alibaba's `flex-direction: column-reverse` DOM order). Verified dry-run parsing & Answer-First reply drafting on Luna Honza's live reply.
- **Alibaba Colleague-Handoff Retirement & Per-CID Hash Fix (`scripts/alibaba_watcher.py`):** Caught live bug where Luna Honza handed us off to colleague Yuki Honza (same company `#58`, two different `data-cid` threads), causing shared `last_hash["58"]` to overwrite and keep replying to Luna (`"You ask yuki"` → `"yuki will reply to you"`). Fixed by keying `last_hash` per `fid:cid`, adding `is_colleague_handoff()` + Alibaba transfer banner detection (`"has arranged for ... to assist you"`), and permanently muting retired rep CIDs (`state["retired_cids"]`, including Luna Honza's CID immediately).
- **FB Harvester Filter & 50/50 Balance Fix (`scripts/fb_safety.py`, `scripts/fb_group_harvester.py`):** Stopped passing search query `q` into `is_irrelevant_fb_page()`, wired `Learned Playbook.md` Custom Blocked Groups into FB Page Search, quarantined 6 off-lane leads (`#45, #46, #48, #49, #51, #53`), capped FB Pages at 50% so verified FB Groups always get 5/10 slots, and updated `freight-morning-harvest` to run 1 Airfreight + 1 LCL/FCL Sea query.
- **3 Zero-Token (`no_agent: true`) Alibaba Cron Jobs Added to Hermes (`jobs.json` — Anti-Bot Jittered Active Cadence):**
  - `freight-alibaba-harvest` — **`9:33 AM & 2:33 PM`** (`--max-leads 8 --live`, Airfreight + LCL Sea only, FCL removed; `Verified + Trade Assurance + >=2 yrs` priority)
  - `freight-alibaba-autochat` — **`10:33 AM, 1:33 PM & 4:33 PM`** (`--max-dms 2 --live`, `6/day` cap spread evenly across the day)
  - `freight-alibaba-watcher` — **Every `5m` + random `15–95s` jitter (`9 AM–8 PM`)** (`--max-replies 20 --live --jitter`, skips unnecessary full `page.goto` reload when already in live WebSocket inbox, `Unread`-first, Vision OCR rate-card reader, AI Smart Assistant guard, Inbound/RFQ auto-capture)
- **Product & Scope Cleanup:** Removed `"LED"` (strictly **`unbranded lighting fixtures`** everywhere) and removed **FCL** from all active FB/Alibaba queries, `SOUL.md`, prompts, and [[Alibaba RFQ Template]].
- **Live Verification Proof (`12:32 PM`):** Alibaba `:9223` stays parked cleanly on `message.alibaba.com` (live WebSocket, zero full reload) between scheduled harvest/autochat windows. Successfully handled **Zjarun Logistics** (`12:22 PM` & `12:32 PM` live replies with `"unbranded lighting fixtures"` + `Baesa, Quezon City, Metro Manila 1106`) while cleanly ignoring retired rep **Luna Honza** (`retired_cids`).
- **Telegram UX Overhaul:** Trimmed menu from 60 dev commands down to `/new` & `/stop`; added `scripts/quick_status.py` (`<0.3s` 1-call plain Taglish status, cutting Hermes reply time from ~3m → ~5–10s); rewrote all Telegram alerts/digests to non-technical Taglish; generated custom bot avatar (`data/freightagent_bot_avatar.jpg`).
- **Live Browser "Next Scheduled Moves" UI (`GET /api/discovery/hermes-schedule` + `LiveBrowserPage.tsx`):** Added real-time countdown panel reading Hermes `jobs.json` live (auto-filtered per `Facebook :9222` / `Alibaba :9223` tab) showing exact next run time, live countdown (`in Xm`), last run status, and `Fixed + Random Jitter` clarity.
- **New Live Negotiation Rule:** Added no-specific-CBM rule (`"depends on the type and size of lighting fixtures per order"`) to [[Learned Playbook]] and `freight-negotiation/SKILL.md`.
- **Smart Opportunistic Idle-Fill Loop (`scripts/idle_worker.py`):** Wired directly into both `freight_alibaba_watcher_job.py` and `freight_watcher_job.py`. Priority 1 always answers active replies first; when inbox is quiet (`0` replies sent), safely drip-feeds 1 human-paced cold DM (Alibaba `>=25m` cooldown, `6/day` cap; FB `>=35m` cooldown, warm-up cap) OR auto-refills searches when uncontacted queue runs low (`<3` Alibaba / `<4` FB, `>=90m/120m` cooldown, max `3` harvests/day) — eliminating dead idle gaps while staying anti-bot safe.
- **Updated `start_autopilot.bat`:** Launches both Facebook (`:9222`) + Alibaba (`:9223`) + Dashboard (`:8000`) + `hermes gateway run`.

---

## 4. Supervised Training Protocol (How the AI Learns Without Live Embarrassment)

> [!important] Why Day-1 Edge Cases Happened on Alibaba
> Before `2026-12-04 11:05`, there were **0 real Alibaba conversations** in SQLite. Putting `freight-alibaba-watcher` straight onto `--live` auto-send meant real-world Alibaba quirks (OneTalk iframe, column-reverse bubbles, auto-attached container card, AI Smart Assistant, and multi-rep colleague handoff Luna → Yuki) were discovered **live** instead of in dry-run shadow mode.

### 3-Stage Automated Training & Human Behavior Loop (100% Hands-Free)
1. **Real Human Alibaba Behavior Layer (`scripts/alibaba_human.py`):**
   - `human_alibaba_search()` — opens `alibaba.com`, curved Bézier click on search bar, `human_type` query + Enter, smooth scroll & card hover (no robotic URL teleporting!).
   - `human_read_supplier_profile()` — reads Company Profile / Verified badge / Overview (`6–11.5s` scroll & dwell) before clicking `Chat now`.
   - `human_read_inbound_dwell()` — proportional reading pause (`2.2–6.0s`) based on supplier reply length + curved Bézier clicks (`human_click_in_frame`) on rows, textarea, and `Send`.
   - `human_alibaba_between_dm_break()` — organic light scrolling & subtle mouse drift during `35–72s` DM spacing (never frozen dead tab).
2. **2-Stage Live Pre-Send Auto-Judge:** Every outbound Alibaba reply passes hard Python guards (`is_colleague_handoff`, `is_alibaba_smart_assistant`, `validate_outbound_reply`, `deterministic_review`) + `chat_reviewer.py` LLM check before sending; blocks & alerts Telegram `[NEEDS_HUMAN]` on any violation.
3. **Automated 6:00 PM Daily Self-Training (`freight_daily_learning_job.py`):** Runs `daily_learning_digest.py --live --run-harness` automatically every evening (0 tokens on quiet days; full Harness² Propose→Probe→Compose on active days), staging safety-verified winning rules into `### Pending Human Review` in [[Learned Playbook]] and messaging Telegram (`reply 'approve rule #1'`) — zero manual prompting needed!

---

## 5. Incident & Permanent Fix — Frozen Alibaba Tab (`12:55 PM`) + Live Idle-Fill Proof (`1:02 PM`)

> [!warning] Symptom Observed (`12:55 PM`)
> - Even after wiring `scripts/idle_worker.py` into `freight_alibaba_watcher_job.py`, the Alibaba browser appeared stuck on `message.alibaba.com` at `12:55 PM` (`last_status: error`, exit code `1`).

### Root Cause Found
1. **Wedged Alibaba Messenger Tab Renderer (`:9223`):** Two overlapping `uvicorn` Live Browser MJPEG stream connections (`GET /api/discovery/live-browser/stream`) remained attached to the same `message.alibaba.com` tab while `Page.captureScreenshot` fired on top of `Page.startScreencast`. That wedged the tab's renderer so Playwright's `connect_over_cdp(timeout=30000)` timed out at `12:56:50` — preventing `idle_worker.py` from running.
2. **Silent Error Swallowing:** `freight_alibaba_watcher_job.py` did not append watcher/idle errors to `data/alibaba_live.log`, and `idle_worker.py` did not print `[ALIBABA-IDLE]` / `[FB-IDLE]` status lines into the Live Activity log.

### Permanent Fixes Applied (`2026-12-04 1:00 PM`)
- **Automatic Frozen-Tab Recovery (`scripts/alibaba_human.py`):** Added `recover_wedged_cdp_tabs()` and `connect_over_cdp_with_recovery()`, wired into `alibaba_watcher.py`, `alibaba_chatter.py`, and `alibaba_harvester.py`. Whenever Playwright hits a `connect_over_cdp` timeout on a wedged Chrome tab, it connects over browser-level CDP (`/json/version`), opens a fresh tab preserving all login cookies (`Target.createTarget`), closes the hung tab (`Target.closeTarget`), and reconnects cleanly in ~3s.
- **Live Browser Single-Stream Protection (`backend/app/api/discovery.py`):**
  - Enforced a per-port single active stream slot (`_ACTIVE_STREAM_TOKEN[cdp_port]`) so opening a new Live Browser tab immediately closes older connections.
  - Added strict `6s` timeout on `live_browser_screenshot` (`asyncio.wait_for`) and stopped sending redundant `Page.captureScreenshot` calls while `Page.startScreencast` is active.
- **Full Idle-Fill & Error Visibility (`scripts/idle_worker.py`, `freight_alibaba_watcher_job.py`):** Logs every `[ALIBABA-IDLE]` / `[FB-IDLE]` auto-message or auto-search trigger (plus any non-zero exit error) directly into `data/alibaba_live.log` / `data/fb_live.log`.

### Live Verification Proof (`2026-12-04 1:01–1:02 PM`)
- **Pytest:** `28 passed in 5.29s`.
- **Live `data/alibaba_live.log`:**
  - `13:01:46` — Checked Alibaba inbox (`0` new supplier replies).
  - `13:01:48` — `[ALIBABA-IDLE] Inbox quiet -> auto-messaging 1 uncontacted Alibaba forwarder (2 in queue, 3/6 sent today).`
  - `13:01:55` — Opened & read company profile of `#55 Shenzhen Honourocean Logistics Co., Ltd.` (`szhonourocean.en.alibaba.com`).
  - `13:02:29` — **`[SENT LIVE ALIBABA] #55 Shenzhen Honourocean Logistics Co., Ltd.`** (`4/6` sent today; pure English Air + LCL DDP opener, no FCL, no LED).

---

## 6. Mid-Day Polish & Live Production Milestones (`1:07 PM – 1:42 PM`)

### Live Autopilot Results Verified
- **`13:07–13:08 PM` (Alibaba Auto Idle-Fill Harvest):** Automatically noticed uncontacted queue dropped to `1` (`<3`), ran human search bar discovery, and saved **5 fresh Verified Alibaba forwarders** (`#59 DPS Logistic`, `#60 Shenzhen Free Sea`, `#61 Tongzhi Logistics`, `#62 Pst International`, `#63 Orange Logistics`).
- **`13:31–13:34 PM` (Alibaba Daily Cap Completed — `6/6`):** Automatically messaged **`#63 Orange (guangdong) International Logistics`** (`5/6`) and **`#62 Pst International Freight Forwarders`** (`6/6`), with **`4`** fresh uncontacted suppliers queued for tomorrow and `freight-alibaba-harvest` scheduled at `2:33 PM`.
- **`13:32–13:37 PM` (Facebook Messenger Active):** Replied live to **YC Philippines Logistics** (Step 4 China warehouse address request), parsed **YDL International** (`no COD` flagged), and verified FB Idle-Fill trigger.

### Behavioral & UX Fixes Applied (`1:30 PM – 1:42 PM`)
1. **Emoji / `"I will confirm and reply"` Patience Guard (`is_ack_or_checking_only` in `scripts/fb_safety.py`, `scripts/alibaba_watcher.py`, `scripts/fb_messenger_watcher.py`):**
   - Caught live on **Zjarun Logistics (June Li)** (`13:28 PM`), where the supplier sent only `👍` / `"Okay, understood. I will confirm and reply to you"` and the bot sent another follow-up.
   - Now deterministically skips nagging on emoji-only reactions (`👍`, `👌`), short acks (`ok`, `noted po`, `thanks`), and `"checking / will confirm and reply"` holds (only when no `?` and no rate/warehouse info), waiting respectfully and allowing `idle_worker.py` to move on.
2. **FB Unmessageable Page Skip-Memory (`scripts/fb_auto_chatter.py` + `scripts/idle_worker.py`):**
   - Records Pages with no Message button (`skipped_no_message_ids`, e.g., `Tribord Logistics`) and queues `+2` backup candidates per run (while still strictly capping at `max_dms`) so a single unmessageable Page never blocks subsequent FB Idle-Fill runs.
3. **Clear Standby Reason Logging (`scripts/idle_worker.py`):**
   - Logs explicit human-readable `[ALIBABA-IDLE] Standby (0 new replies) — daily DM cap reached (6/6), 4 leads ready in queue` (or exact cooldown minutes left) into `data/alibaba_live.log` and `data/fb_harvester_live.log` so normal standby never looks frozen/stuck in Live Browser.

---

## 7. Completed UI & Alibaba Productivity Upgrades (`1:45 PM – 1:52 PM`)

### A. Bilingual Inbox & Header UI Upgrades (`ConversationsPage.tsx`, `TopControlBar.tsx`, `App.tsx`)
- [x] **Channel Filters + Active-Only Toggle + Search (`ConversationsPage.tsx`):** Added `All / Alibaba / FB` filter tabs with live counts, `Active only (>0 msgs)` default toggle (hides `0 msgs Discovered` clutter), search bar, and color-coded `Alibaba` / `Alibaba RFQ` / `Facebook` badges per thread.
- [x] **Auto-Scroll to Latest Message + 8s Live Auto-Refresh (`ConversationsPage.tsx`):** Jumps smoothly to the newest message at the bottom on thread switch / new message and polls every 8s automatically.
- [x] **Extracted Quote & Quick-Action Strip (`ConversationsPage.tsx`):** Displays Air rate, LCL rate, Transit, COD, Red/Yellow compliance flags, Email/WhatsApp/WeChat contacts, and a 1-click `Open FB / Open Page` button directly above the conversation.
- [x] **Clarified Top Bar (`TopControlBar.tsx`):** Separated **`FB & Alibaba: LIVE`** (pulsing green / red when paused) from **`Email: Dry-Run / LIVE`** and renamed `Daily Cap` → `Email Cap` so live dual-browser automation never looks paused/simulated.
- [x] **Removed `"HC"` from Sidebar (`App.tsx`):** Replaced `China → HC Warehouse` with `China → Baesa QC (DDP)`.
- [x] **Clearer Reply Footer (`ConversationsPage.tsx`):** Explicitly marks the manual textarea as Email-only override, and shows a clean autonomous-chat note on FB/Alibaba threads without email.

### B. Alibaba Auto Warm-Up + 4h Follow-Up + Productive Idle Enrichment (`alibaba_human.py`, `alibaba_chatter.py`, `idle_worker.py`)
- [x] **Auto Warm-Up Scaling (`get_alibaba_warmup_daily_cap`):** Automatically scales safe Alibaba daily outreach (`Day 1: 6/day` → `Day 2–3: 8/day` → `Day 4+: 12/day`), automatically resetting safely to `6/day` for 72h if any verification/CAPTCHA gate ever occurs.
- [x] **Smart 4-Hour Polite Follow-Up (`--followup-one`):** Sends at most **1** pure-English follow-up (`nudged_ids` tracked, max `3/day`, `45m` spacing) to `INITIAL_SENT` Alibaba suppliers silent `>= 4h` with 0 replies.
- [x] **Productive Idle Profile Enrichment (`--enrich-one`):** When daily DM cap is reached or cooling down, browses 1 un-enriched Alibaba supplier profile (`max 4/day`, `45m` spacing) to capture direct Email / WhatsApp / WeChat into SQLite while maintaining organic buyer activity.

---

## 8. AI Search Strategist & Lead Priority Judge (`2:05 PM – 2:10 PM`)

Upgraded sourcing from static keyword lists to a true **AI Brain + Python Hands** hybrid (`backend/app/services/sourcing_strategist.py`, `~180–250` tokens per call on `qwen3.8-flash` non-thinking):

- **AI Search Strategist (`POST /api/discovery/ai-search-queries`):**
  - Reads real SQLite outcomes (responsive/quoting winners vs. disqualified/junk losers + last 8 used queries) and asks `qwen3.8-flash` to brainstorm fresh, high-intent **China→Philippines Airfreight + LCL Sea DDP** search terms for Facebook and Alibaba.
  - Protected by hard deterministic guardrails (`validate_ai_search_query`: rejects `FCL`, `20ft/40ft/40HQ`, `LED/lighting`, `HC`, `inspection`, off-country lanes; enforces PH-lane + freight keywords) with automatic rotating PH-only fallback (`pick_rotating_fb_queries`).
  - Wired into both `scripts/fb_group_harvester.py` and `scripts/alibaba_harvester.py` (and `freight-morning-harvest` in `jobs.json`).
- **AI Lead Priority Judge (`POST /api/discovery/ai-rank-leads`):**
  - Before spending scarce daily DM quota (`5/day` FB, `6–12/day` Alibaba), sends up to 12 uncontacted candidates to `qwen3.8-flash` to rank the strongest China→PH Air/LCL DDP forwarders first (0 tokens when only 1 candidate exists).
  - Wired into both `scripts/fb_auto_chatter.py` and `scripts/alibaba_chatter.py`.
- **Verification:** `32 passed` in `pytest` (`backend/tests/test_sourcing_strategist.py` + full suite) + live `qwen3.8-flash` smoke test verified against real SQLite data.
