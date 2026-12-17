---
title: Session Log & Changelog - 2026-12-17
date: 2026-12-17
tags:
  - freight-agent
  - changelog
  - alibaba
  - facebook
  - whatsapp
  - viber
  - excel
  - flight-recorder
  - portable-exe
status: completed
---

# Session Log & Changelog — 2026-12-17

Back to [[How It Works]] · Related: [[Alibaba Air & LCL Optimization Plan]] · [[Facebook Air & LCL Optimization Plan]] · [[Flight Recorder Log]] · [[Discovery & Outreach Workflow]] · [[State Machine & Scoring Rules]] · [[Learned Playbook]]

> [!success] Release Commit (`81d023a`) — Pushed to `airfreight/feat/channel-mode-inspection-7k-target`
> - **Repository:** `https://github.com/homecartelmarketing-lgtm/AirFreight-Agent-.git` (`47 files changed`, `+5,249 / -646`)
> - **Automated Tests:** **`49/49` pytest tests** + `scripts/test_outbound_gates.py` **100% PASS**
> - **Portable Build:** Fresh `dist/FreightAgentPH/FreightAgentPH.exe` built with preserved SQLite DB (`data/freight_agent.db`)
> - **Live Stack Running:** FB Chrome `:9222` (`200`) + Alibaba Chrome `:9223` (`200`) + Dashboard `http://127.0.0.1:8000` + Immediate Autopilot Scheduler (`cloud_scheduler.py --channel both`, `Asia/Manila` PHT)

---

## 1. WhatsApp Web One-Shot Outreach, Full Viber Capture & Executive 4-Tab Excel

- **WhatsApp Web Automation (`scripts/wa_chatter.py`, `scripts/wa_lock.py`):**
  - Isolated Chrome profile (`data/wa_chrome_profile`), QR scan/status endpoint (`/api/discovery/wa-status`), settings toggle (`wa_outreach_enabled`, daily cap, pause/resume), and one-shot Air+LCL DDP outreach.
- **Full Viber & Phone Capture (`scripts/fb_contacts.py`, `backend/app/services/discovery.py`):**
  - Extracts `viber://` (including URL-encoded `%2B` hex characters), `wa.me`, `api.whatsapp.com`, `l.facebook.com` redirect unwrapping, `tel:`, PH (`+63`/`09xx`), CN (`+86`), WeChat, and Email across FB Pages, Alibaba storefronts, and websites.
  - Backfilled existing DB records via `scripts/backfill_contacts_and_urls.py`.
- **Deterministic Facebook Outreach Proof (`scripts/fb_auto_chatter.py`, `backend/app/models.py`):**
  - Replaced guessing with live DOM classification (`SENT_VERIFIED`, `NO_MESSAGE_BUTTON`, `NON_FRIEND_RESTRICTED`, `PAGE_UNAVAILABLE`, `ALREADY_IN_MESSENGER`, `DUPLICATE_SKIPPED`, `NON_FREIGHT_REJECTED`, `STALE_INACTIVE_PAGE`, `DEAD_FB_ACCOUNT`) plus proof PNG screenshots (`data/fb_runs/fb_proof_<id>.png`).
- **Redesigned Executive 4-Tab Excel Export (`backend/app/services/exporter.py`):**
  1. `Executive Overview` (live KPI Excel formulas & channel breakdown)
  2. `Active Forwarder Comparison` (color-grouped section banners, clickable FB/Alibaba/WA/Viber links, Air + LCL quotes, compliance flags)
  3. `Contacts Ready (WA & Viber)` (direct `wa.me` & `viber://` action links for manual team)
  4. `Excluded or Disqualified` (clean audit sheet)

---

## 2. Immediate Minute-Based Autopilot & Live PHT Schedule Fix

- **Immediate Execution + Zero Warmup (`scripts/cloud_scheduler.py`, `scripts/idle_worker.py`, `start_autopilot.bat`):**
  - Harvesters run immediately on startup (`+3s`/`+5s`), then every **`20 mins`**; Inbox Watchers every **`3 mins`**; Auto-Chatters every **`10 mins`**; WhatsApp Web every **`20 mins`**; Watchdog every **`15 mins`**.
  - Enabled live two-way inbox replies (`automation_paused=0`, `inbox_watcher_enabled=1`, `one_shot_outreach_only=0`) and removed idle warmup wait (`FREIGHT_DISABLE_WARMUP=1`).
- **Dashboard & Status PHT Timezone Fix (`backend/app/api/discovery.py`, `scripts/quick_status.py`):**
  - Fixed `/api/discovery/hermes-schedule` reading stale non-PHT Hermes `cron/jobs.json` instead of live `data/cloud_schedule.json`; all timestamps now format explicitly in `ZoneInfo("Asia/Manila")` (`PHT`).

---

## 3. Human-Grade Alibaba Air & LCL Agent + 24/7 Flight Recorder

Full specification: [[Alibaba Air & LCL Optimization Plan]]

- **Human-Grade Discovery & Vetting (`scripts/alibaba_harvester.py`, `backend/app/services/sourcing_strategist.py`):**
  - Canonical `<shop>.en.alibaba.com` dedupe, **Suppliers tab + Products tab** search, **50/50 Air Freight + LCL** quota split (FCL stripped), Full Human Vetting (`Verified Supplier`, `Trade Assurance`, `>= 2 yrs`, `>= 4.2★`, `<= 4h response`, China hubs), and `limit=1000`.
- **Deep Storefront Scraping & `#89` Loop Fix (`scripts/alibaba_human.py`, `scripts/alibaba_chatter.py`):**
  - Scrapes both `company_profile.html` and `/contactinfo.html` for WA/Viber/Phone/WeChat/Email on every visit; expanded `Chat now` selectors + storefront root fallback + `18s` OneTalk hydration + `skipped_unreachable_ids` loop guard.
- **Image-Only Rate Card OCR Fix + Pre-Send AI Critic + Telegram Mirror (`scripts/alibaba_watcher.py`, `backend/app/services/chat_reviewer.py`, `backend/app/api/forwarders.py`):**
  - Fixed dropped image-only rate cards (`hasLargeMedia`), added `POST /api/forwarders/{id}/review-draft` 2nd-pass Pre-Send AI Critic with Auto-Hold, Real-Time Telegram Mirror (`Supplier -> Bot`), and end-of-tick unread scan summary.
- **24/7 Chrome Flight Recorder & Custom `/freight-doctor` Skill (`scripts/flight_recorder.py`, `C:\Users\User\.agents\skills\freight-doctor\SKILL.md`):**
  - Auto-captures failure PNG screenshots + `data/debug_shots/flight_recorder.jsonl` (7-day auto-prune), fires Telegram critical alert on `>= 3` consecutive errors or login/CAPTCHA/QR gates, appends daily health summaries to [[Flight Recorder Log]], and powers the custom 6-point `/freight-doctor` diagnostic skill.

---

## 4. Human-Grade Facebook Air & LCL Agent (Full Parity)

Full specification: [[Facebook Air & LCL Optimization Plan]]

- **Live FB Account Health Verified (`:9222`):** `facebook.com/account_status/` = **"Your account looks good!"** (zero restrictions, healthy Messenger composer).
- **4-Source Air + LCL Discovery & Strict Vetting (`scripts/fb_group_harvester.py`, `scripts/fb_human.py`, `scripts/fb_safety.py`):**
  - Searches **Freight-only FB Groups** + **Business Pages** + **FB Search Posts (`search/posts`)** + **FB Ad Library (`ads/library` active PH ads)**.
  - Fixed loose `"air"` substring bug (blocks duty-free/airport/travel/sewing/expat pages & groups; disqualified `#109` Guangzhou Airport Duty Free store), stripped FCL, added dead-page vetting (`>90 days`), and raised API baseline to `limit=1000`.
- **Deep Contact/Rate Capture + Automatic WhatsApp Handoff (`scripts/fb_contacts.py`, `scripts/fb_auto_chatter.py`):**
  - Captures `Send WhatsApp` CTA, Viber, Phone, Email, WeChat, and **posted Air/kg or LCL/CBM rates** from Intro + About + top 3 posts (auto-parsed via `/paste-reply`).
  - Permanently disabled public post comment spam; routes `NO_MESSAGE_BUTTON` / `NON_FRIEND_RESTRICTED` pages with WA numbers straight to the WhatsApp Web queue.
- **Messenger Chat Parity, AI Critic & Zero-Loop Hygiene (`scripts/fb_messenger_watcher.py`, `backend/app/services/llm_client.py`):**
  - Smart **PH-Taglish vs CN-English** tone + Pro-Buyer Air+LCL DDP checklist, inbound WA/Viber extraction, **2nd-Pass Pre-Send AI Critic + Auto-Hold + Real-Time Telegram Mirror**, and end-of-tick scan summary.
  - Permanently retires `#84` duplicate loops (`DUPLICATE_SKIPPED`), non-PH lookalikes (`DISQUALIFIED_HARD`), and dead `"Facebook user"` threads (2-strike → `DEAD_FB_ACCOUNT`).
  - Removed `12–18s` warmup browse delay, wired **24/7 Flight Recorder** across FB Harvester/Chatter/Watcher, and set safe FB daily cap to **20 new DMs/day**.

---

## 5. Verification Proofs

- **Unit & Regression Tests:** `backend/tests/test_facebook_optimization.py`, `test_alibaba_optimization.py`, `test_whatsapp_outreach.py`, `test_full_polish.py`, `test_one_shot_mode.py`, `test_batch1_batch2.py`, `test_agent_pipeline.py`, `test_fb_safety.py`, `test_message_diversity.py` → **`49 passed in 6.91s`** + `scripts/test_outbound_gates.py` **PASS**.
- **Live Harvest Verification:**
  - Alibaba `:9223`: harvested `3` vetted Air + `4` vetted LCL `4.3★–4.9★` storefronts (zero FCL, zero duplicates).
  - Facebook `:9222` (`15:12 PHT`): loaded full `134` DB baseline, saved `#140 Camel Logistics Ltd`, `#141 Door 2 Door Cargo International`, `#142 Yiwu Imex Supply Chain Management Co.,Ltd`, and executed live **FB Search Posts** + **FB Ad Library** scans cleanly.
- **Portable EXE:** `dist/FreightAgentPH/FreightAgentPH.exe` rebuilt via `build_exe.bat` (exit `0`, preserved `dist/FreightAgentPH/data/freight_agent.db`).

---

## 6. Shared-IP Alibaba Slider Cascade Hotfix (`scripts/alibaba_ip_safety.py`)

- **Incident Root Cause:** At 4:06 PM `:9224` Pre-Vetter hit a slider CAPTCHA on `#136 Shenzhen Chengze` after pre-vetting 4 suppliers and paused only `:9224` for 2h while the alert claimed `:9223` was unaffected. At 4:08 PM `:9223` follow-up `#93` hit the same slider because both profiles share one internet IP, and `:9223` imposed a 12h channel-wide pause.
- **New Shared-IP Gate Module (`scripts/alibaba_ip_safety.py`):**
  - `data/alibaba_ip_gate.json` records recent gate hits and a **20-min cross-port quiet window** (`SHARED_COOLDOWN_MINUTES`) checked by every Alibaba worker (`harvester`, `prevetter`, `chatter`, `followup`, `enrich`, `watcher`) before opening a browser, so the second port never walks straight into the same slider.
  - Graduated slider cool-downs: `2h → 4h → 6h` on scraper `:9224`, `2h → 4h → 8h` on chat `:9223`; login walls on `:9223` still pause `12h` with manual-check alert. Alerts now explicitly state the shared-IP cooldown instead of promising chat is unaffected.
  - Added `"drag the slider"` / `"slider to verify"` / `"captcha"` to detection and split `detect_alibaba_gate_kind()` into `"slider"` vs `"login"`.
- **Pacing & Navigation Hygiene:** Pre-vetter capped at **3 storefronts per tick** with `8–15s` shared-IP pacing; `alibaba_human.scrape_alibaba_store_contacts()` stops and stays on the gate page (no re-navigation into flagged IP); chatter/followup/enrich now skip on shared cooldown and follow-up/enrich now honor `pause_until`; `idle_worker.py` stays quiet during shared-IP cooldown.
- **Tests:** `backend/tests/test_parallel_pipeline.py` extended to 9 tests covering shared-IP cooldown, graduated scraper/chat pauses, login-wall 12h distinction, `"drag the slider"` detection, accurate alerts, and browser-free short-circuiting of every worker during cooldown. Full suite: `79 passed` (1 pre-existing date-sensitive `requeue_unsent_alibaba` test failure from fixed Dec 7 message dates).
- **Portable EXE:** `dist/FreightAgentPH/FreightAgentPH.exe` rebuilt via `build_exe.bat` at `17:05` with `alibaba_ip_safety` bundled (`Analysis-00.toc` verified). The separate `Desktop\Air Freight Agent Exe\FreightAgentPH` runtime copy was left untouched because the stack was not running; copy the new `dist\FreightAgentPH` folder over it before restarting the live stack.

---

## 7. Persistent Browser Login Fix (`--restore-last-session`)

- **Problem:** Clicking `launch_alibaba_browser.bat` still landed on the login / `"Continue with Google"` screen even after the account had already been logged in.
- **Root Cause:** The Alibaba profile (`C:\SBAutomation\FreightAlibaba`) has persistent Google/Alibaba cookies, but Alibaba's auth token (`xman_t` family) is a **session-only cookie**. Chrome deletes session-only cookies on a normal exit unless the previous session is restored, so every clean relaunch looked logged out.
- **Fix:** Added `--restore-last-session` to `launch_alibaba_browser.bat`, `launch_fb_browser.bat`, `launcher.py` (`_launch_chrome_cdp` for ports `9222`/`9223`), and `health_watchdog.py` fallback restarts for `:9222`/`:9223`. The guest scraper `:9224` deliberately stays fresh (no restore).
- **Verified Locally:** Temporary Chrome profile test — default launch lost the session cookie (`COOKIE:`), while `--restore-last-session` preserved it (`COOKIE:sess=abc123`). Existing `FreightAlibaba` Cookies DB has 155 persistent cookies and no retained session cookies, matching the symptom.
- **Tests:** New `backend/tests/test_browser_session_persistence.py` locks the launcher/watchdog flags; docs updated in `How It Works.md` and `Setup & Configuration.md`.

### 7.1 Live Verification on Dedicated Profile + Duplicate-Tab Fix

- **Live Cookie Test (`C:\SBAutomation\FreightAlibaba`):** Set two session-only (`expires=-1`) probe cookies, gracefully closed Chrome (`Browser.close`), confirmed both were written to `Default\Network\Cookies` with `is_persistent=0`, then relaunched via `launch_alibaba_browser.bat`. After relaunch both probe cookies and Alibaba session cookies (`xman_t`, `xman_us_t`, `cookie2`, `_tb_token_`) were still present in the browser context. This confirms `--restore-last-session` preserves session-only cookies in the real profile.
- **Current Login State:** `https://message.alibaba.com/` still redirects to `https://login.alibaba.com/newlogin/icbuLogin.htm?...` with `"Continue with Google"` because the prior login had already expired/been dropped before the flag was active. One fresh manual login is still required, then close/reopen to verify Alibaba-side session retention.
- **Side Effect Found & Fixed:** Restoring the previous session while also passing the start URL added one duplicate Alibaba tab per relaunch (observed 6 tabs). `launch_alibaba_browser.bat` and `launch_fb_browser.bat` now clear `START_URL` when session files already exist; `runtime_paths.chrome_launch_args()` applies the same logic for `launcher.py` and `health_watchdog.py`. Fresh profiles still open the start URL; `:9224` guest scraper remains non-restoring.
