---
title: Next Implementation Roadmap — FreightAgent PH & Hermes Autopilot
date: 2026-12-03
tags:
  - freight-agent
  - roadmap
  - hermes
  - facebook
  - alibaba
  - telegram
  - fcl
status: planned
---

# Next Implementation Roadmap

Back to [[How It Works]] · Related: [[Discussion Summary - 5f02bab8-b031-450f-9efa-399bc5d27b89]] · [[Facebook Subagent Findings]]

> [!info] Purpose
> Actionable checklist of all planned upgrades to implement after the first live Hermes Facebook Group discovery run completes.

---

## Priority 1 — Permanent Real-Time Facebook Group Harvester (`10x Faster`) ✅ DONE

- [x] **Created reusable script `scripts/fb_group_harvester.py`**
- [x] **Created reusable Messenger Watcher script `scripts/fb_messenger_watcher.py`**

---

## Priority 2 — Live Activity Feed & Real-Time Dashboard UX ✅ DONE

- [x] **Live Running Sub-Agent Log Panel (in `Live Browser View`)** (`GET /api/discovery/fb-subagent-live`)
- [x] **1-Click "Run FB Group Harvester (Real-Time)" Button (in `Live Browser View`)** (`POST /api/discovery/fb-harvester/run`)
- [x] **Auto-Refreshing `Comparison Matrix`** (5-second live sync toggle)
- [x] **Forwarder Drawer Enhancements** (Inline **Edit Contact**, **1-Click Copy & Open FB Messenger (`m.me/...`)**, **Queue Contact-Ready** bulk button)

---

## Priority 3 — Full Continuous Hermes Autopilot ✅ READY

- [x] **Created 1-Click `start_autopilot.bat`** (launches Chrome `:9222` + `FreightAgent PH :8000` + `hermes -p freight-automation gateway run`)
- [x] **Hermes Cron Autopilot Jobs** (Discovery & Messenger Reply Watcher)

---

## Priority 4 — Full FCL Support + Priority Facebook & Alibaba Discovery ✅ DONE

- [x] **FCL (Full Container Load) Fields & Scoring:** `fcl_20ft_rate`, `fcl_40ft_rate`, `fcl_40hq_rate`, `fcl_demurrage_free_days`, `fcl_notes` across DB migration, bilingual prompts, Qwen extraction, Comparison Matrix, and Excel export.
- [x] **Priority Discovery Checkboxes:** Facebook Pages, Public FB Groups, Alibaba (`site:alibaba.com`), Auto-Contact Enrichment, and optional Google Maps & Web Search.

---

## Priority 5 — Production FB Human Autopilot & Telegram Boss Bot (`M0–M6`) ✅ DONE

- [x] **M0 — Modular ~1 KB Hermes `.md` Context Architecture:** Slimmed `SOUL.md` (`1.2 KB`) + 3 focused skills (`freight-ops`, `fb-human-behavior`, `freight-negotiation`) tuned for `qwen3.8-flash` (non-thinking).
- [x] **M1 — 6-Layer Anti-Repetition & Ultra-Short Human Texting (`message_diversity.py`):** Trigram Jaccard gate (`<= 0.32`), `<= 52` words cap, Answer-First rule, Taglish PH-only guard, NO `"HC"` / NO `"inspection"` hard rejects, `Baesa, Quezon City` address + corrugated packaging + no-batteries + no-fixed-dimensions facts.
- [x] **M2 — Human FB Layer (`fb_human.py`), Exact Thread IDs & Safety Guards:** Warm-up browse, Page read dwell, `human_type`, Freight Page Relevance Verifier, Away-Bot detector, SQLite `fb_page_id`/`fb_thread_id`/`service_modes`/`fb_verified_freight`/`nudge_count`, single-instance Chrome lock (`fb_lock.py`).
- [x] **M3 — Upgraded FB Harvester (`9 AM & 2 PM`):** Direct FB Business Pages Airfreight search + Group author links + comment mining + `div[role="main"]` isolation + junk-article filter.
- [x] **M4 — Messenger Image & PDF Rate-Card Vision Reader (`vision_ocr.py`):** SHA-256 deduped JPG/PNG/WEBP/PDF parsing straight into Comparison Matrix (verified live on BH Logistic `100 KB` & `153 KB` rate cards!).
- [x] **M5 — Warm-Up Cap Ramp, 48h Polite Nudge (`fb_nudge.py`) & 1-Time Polite Closing (`COMPLETE_*`):** Watcher cap raised to `35/day`, max 1x 48h bump on silent threads.
- [x] **M6 — Telegram Boss Bot (`@hc_freight_ph_bot`) & Zero-Token Watchdog (`health_watchdog.py`):** Live `.xlsx` comparison digest (`POST /api/export/telegram-digest`), instant Step-4 alerts, and every-15m `--no-agent` auto-recovery watchdog.

---

## Priority 6 — Production Hardening (Batch 1 & Batch 2) ✅ DONE

- [x] **Global Pause Kill-Switch (`data/automation_paused.flag` + `/api/scheduler/pause`):** Respected across Watchdog, Harvester, Chatter, Watcher, Organic, and Alibaba so Watchdog NEVER relaunches Chrome while paused.
- [x] **Hard FB Safety Gates (`scripts/fb_safety.py`):** Strict `fb_thread_id` allowlist, `/messages/t/` URL + active chat header verify, auto-close floating mini-chats, final outbound language/content sanity gate, `[NEEDS_HUMAN]` escalation + instant Telegram push (`POST /api/export/telegram-alert`), Messenger `Unread`-tab-first scan + dual-ID sync, and Harvester airline/wrong-country filter.
- [x] **Clean Boss Excel Export (`exporter.py`):** 2-tab workbook (`Active Forwarder Comparison` + `Excluded or Disqualified`), `Source Channel`, `Quote Evidence / Source`, renamed `DDP to Baesa QC`, removed `Free Inspection`.
- [x] **Dual-Browser Alibaba Sourcing Agent (Chrome `:9223`):**
  - `launch_alibaba_browser.bat` (`C:\SBAutomation\FreightAlibaba`, `--remote-debugging-port=9223`) + `scripts/alibaba_lock.py` (`data/alibaba_browser.lock`).
  - `scripts/alibaba_harvester.py`, `scripts/alibaba_chatter.py`, `scripts/alibaba_watcher.py` + backend `channel=alibaba` support + compact `1.1 KB` skill `skills/alibaba-sourcing/SKILL.md`.

---

## Priority 7 — Optional Next Expansions (When Ready)

- [ ] **Dedicated Work Facebook Account:** Migrate `C:\SBAutomation\FreightFB` from personal FB to a dedicated company sourcing FB account (warm-up 3–5d via `fb_organic_activity.py`).
- [ ] **Optional Email SMTP Activation:** Add Gmail App Password in **Settings & Campaign** to auto-email discovered email forwarders (`CargoBoss`, `D&Y-Cargo`, `YDL`, etc.).
- [ ] **Optional Official Company FB Page Messenger Webhook:** Official Meta Page API for automated inbound replies when reps PM your sourcing Page (`m.me/...`).
- [ ] **24/7 Cloud VPS Deployment *(Optional Later)*:**
  - Deploy `FreightAgent PH` (`docker-compose.yml`) + `hermes gateway install` together on a single Ubuntu 24.04 4 GB RAM VPS (~₱300–₱650/month).
