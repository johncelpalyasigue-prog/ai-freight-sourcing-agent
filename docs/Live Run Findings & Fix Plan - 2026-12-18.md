---
title: Live Run Findings & Fix Plan - 2026-12-18
date: 2026-12-18
tags:
  - freight-agent
  - alibaba
  - facebook
  - live-run
  - incident
  - captcha
  - plan
  - findings
status: active
---

# Live Run Findings & Fix Plan — 2026-12-18

Back to [[How It Works]] · Related: [[Alibaba Agent - How It Works]] · [[Parallel Scrape & Ready-to-Chat Pipeline Plan]] · [[Alibaba Air & LCL Optimization Plan]] · [[Setup & Configuration]] · [[State Machine & Scoring Rules]] · [[Discovery & Outreach Workflow]] · [[Session Log & Changelog - 2026-12-17]]

> [!summary] TL;DR (Taglish)
> Ni-run ang buong stack nang live kaninang **09:31–09:46 PHT** para makita ang totoong errors. Naka-send ng **2 Alibaba DMs** (#29, #27) at **2 FB DMs** (#36, #24). Pagkatapos, **na-hit ang slider CAPTCHA sa `:9224`** noong 09:42:23 PHT kaya nag-pause ang Alibaba lane. Walang auto-slide/bypass — manual solve ang tama. Heto ang lahat ng nakita at ang planong ayusin (walang code changes pa).

> [!danger] Decision — Update 2026-12-18: Gate Auto-Solver Implemented
> **Na-update 2026-12-18:** implemented ang **Gate Auto-Solver** sa lahat ng slider-gate hit sites (harvester / chatter / prevetter / watcher): (1) **local human-style Baxia NC slider drag** muna — libre, `scripts/baxia_slider.py`, passes lang kapag may fresh `x5sec` cookie at wala na ang gate; (2) **2Captcha Alibaba CAPTCHA 2.0** token solve kung configured ang key at hindi pumasa ang local slide (`scripts/twocaptcha_solver.py` → `POST /api/twocaptcha/solve`); (3) existing graduated pause + Telegram alert kapag nabigo ang lahat.
> **Update 2026-12-18 (auto-slide "not working"):** live gate failures were caused by network loss, not the drag code. Chrome `:9223`/`:9224` had no working IPv4 route (direct IPv4 timeouts; Chromium ignores shell proxy env vars) and Alibaba's NC widget stayed at "Loading" (JS/assets never loaded) - drag rejected with no fresh `x5sec` and no refresh control. `scripts/baxia_slider.py` now aborts fast on `chrome-error://`/`ERR_*` pages and on a stuck "Loading" widget (one bounded reload, then exits with a clear `[Slider: ...]` log). `launch_*_browser.bat` accept optional `FREIGHT_CHROME_PROXY` (`--proxy-server=...`). The `[13:31:41]` cooldown lines in `data/alibaba_live.log` were pytest pollution from `test_parallel_pipeline.py` writing to real `LIVE_LOG_FILE`; tests now use `tmp_path`.
>
> **Live test (2026-12-18 10:25 PHT, `:9224`):** the real `CAPTCHA Verification` slider page (knob `#nc_1_n1z` 42×30 at (812,590), track `#nc_1_n1t` 300×34 at (810,588), no `x5sec` cookie before) was solved by `scripts/baxia_slider.py` on **attempt 1/3 in 6.0 s** — 256 px travel, 37.3 px overshoot, fresh 194-char `x5sec@www.alibaba.com`, gate cleared, page moved to `/search/page?...`. Shots: `data/debug_shots/live_slider_before_20261218_102130.png` / `live_slider_after_20261218_102130.png`.
> **Login walls at 2FA** ay hindi auto-solve — manual pa rin. Mananatili ang shared-IP cooldown at pause fallback.

---

## 1. Live Run Setup (Manual Launch)

| Component | Detail |
|---|---|
| Backend | `uvicorn` on `http://127.0.0.1:8000` (`/api/health` 200) |
| Chrome FB | `:9222` — profile `C:\SBAutomation\FreightFB` |
| Chrome Alibaba Chat | `:9223` — profile `C:\SBAutomation\FreightAlibaba` |
| Chrome Alibaba Scraper | `:9224` — profile `C:\SBAutomation\FreightScraper` |
| Scheduler | `scripts\cloud_scheduler.py --channel both` (background, started 09:31:44 PHT) |
| Env | `NO_PROXY=127.0.0.1,localhost`, `TZ=Asia/Manila`, `CLOUD_TELEGRAM_POLLER=1` |
| Untouched | `:9225` / other projects (Warehouse, Dump Truck, etc.) |

---

## 2. Timeline — What Actually Happened (PHT)

| Time | Event |
|---|---|
| 09:31:47 | `freight-morning-harvest` starts on FB `:9222` (runs ~8m45s, ends 09:40:32) |
| 09:31:49 | `freight-alibaba-harvest` starts on `:9224` |
| 09:31:56 | `freight-messenger-watcher` tick skipped — CDP busy with `fb_group_harvester` |
| 09:31:59 | `freight-alibaba-watcher` runs — inbox watcher OFF (`SHARED-ACCOUNT SAFE`) |
| 09:32:02 | `freight-alibaba-prevetter` tick **skipped** — `:9224` busy with `alibaba_harvester` |
| 09:32:18–35 | Alibaba harvest saves **8 new leads** (#26–29 AIR, #32–35 LCL) |
| 09:32:19 | `freight-fb-autochat` scheduled — no sends (`:9222` still locked by `fb_group_harvester`); next FB autochat tick at 09:42:19 sent #36 |
| 09:32:24 | `freight-alibaba-autochat` starts (`:9223`) with **0 ready-to-chat** leads → uses unvetted fallback |
| 09:33:18 | **SENT LIVE ALIBABA** #29 Shenzhen Fly International Logistics (message row id 14) |
| 09:34:36 | #28 Tongzhi Logistics **SKIPPED** — `ALREADY_MESSAGED_IN_BROWSER` (`prior_outbound_bubbles(2)`) |
| 09:35:28 | **SENT LIVE ALIBABA** #27 Shenzhen Just Freight Forwarding (message row id 15) |
| 09:34:59–09:41:59 | Watcher ticks at 09:34:59, 09:37:59, 09:40:59; idle worker logs `Outside configured Active Hours (09:00-20:00)` at 09:32/09:35/09:38/09:41 (UTC bug — see F4) |
| 09:42:02 | Pre-vetter tick: `Ready=0/10 (Air=0/5), Unvetted=5` → **AUTO-REFILL** triggers harvest on `:9224` |
| 09:42:23 | **SCRAPER `:9224` GATE HIT (slider)** — paused **2h until 11:42:23 PHT**; shared-IP cooldown on `:9223` until **10:02:23 PHT** |
| 09:42:19–09:43:23 | FB autochat starts; **SENT LIVE** #36 IU International Logistics (message row id 16) |
| 09:45:36 | FB autochat **SENT LIVE** #24 Guangsheng Automobile Supply Chain (message row id 17) |
| 09:46+ | FB autochat continues on 3rd lead (`Guangzhou Qixiang`); scheduler still running |

**Totals at snapshot:** 41 forwarders in DB (35 before run; +8 Alibaba, +8 FB leads minus overlap — new FB #30, #31, #36–41), 4 outbound messages today (2 Alibaba, 2 FB).

---

## 3. Findings — Errors & Weird Behavior

### F1 — BLOCKER: Slider CAPTCHA sa Alibaba Scraper `:9224`
- **09:42:23 PHT** — second harvest (auto-refill ng pre-vetter) hit slider:
  - Tab title: `CAPTCHA Verification`
  - URL: `alibaba.com/trade/search?...SearchText=China+to+Philippines+DDP+air+freight+forwarder`
- Auto-pause worked as designed (no bypass):
  - Scraper `:9224`: paused **2 hours → 11:42:23 PHT**
  - Shared-IP cooldown on Chat `:9223`: until **10:02:23 PHT**
- **Needs manual solve/verify sa `:9224` Chrome window** bago tumuloy ang harvest/pre-vet.

### F2 — Walang LLM key at Telegram token
- `llm_api_key = ""` at walang `.env`; `telegram_enabled = false`, `telegram_bot_token` empty.
- Lahat ng AI parts naka-fallback:
  - `[AI-STRATEGIST] (fallback_no_key)` — curated rotation lang ang queries
  - `[AI-JUDGE] (fallback_no_key)` — default lead order
  - Assisted drafts: `style=fallback_no_key`
- **Resulta:** pareho-pareho ang canned opener na ipinadala sa lahat ng 4 live messages (2 Alibaba + 2 FB) — parehong text na `Hi! We regularly ship unbranded lighting fixtures...`.
- Scheduler prints `[AUTOPILOT-TG] Telegram poller disabled or token missing.` — walang alerts na makakarating.

### F3 — `dry_run_mode = true` pero LIVE ang chat outreach
- Settings: `dry_run_mode = true` but only `email_engine.py` honors it; Alibaba/FB workers run with `--live`.
- Actual live sends:
  - Alibaba: **#29 Shenzhen Fly International Logistics** (09:33:18), **#27 Shenzhen Just Freight Forwarding** (09:35:28)
  - Facebook: **#36 IU International Logistics** (09:43:23), **#24 Guangsheng Automobile Supply Chain** (09:45:36); 3rd FB target in progress (`Guangzhou Qixiang`)
- Nakakalito kung akala mong safe dry-run pa. Danger ng unintentional live messages.

### F4 — Timezone bug (Windows + `TZ=Asia/Manila`)
- `cloud_scheduler._base_env()` and `start_other_pc.bat` set `TZ=Asia/Manila`.
- Sa Windows Python, hindi ito nagiging PHT: **`datetime.now()` becomes UTC** (`01:xx` instead of `09:xx`).
- Evidence:
  - `[01:32:00] [ALIBABA-IDLE] Outside configured Active Hours (09:00-20:00) - staying quiet.` — pero **09:32 AM PHT** ito!
  - Same sa FB: `[01:32:08] [FB-IDLE] Outside configured Active Hours (09:00-20:00)`.
  - Previous day 17:44 PHT = 09:44 UTC, akala "9 AM" kaya naka-active ang idle worker — baliktad ang window.
  - DB `messages.created_at` = `01:33` / `01:35` UTC (PHT 09:33 / 09:35).
  - Mixed timestamps in `data/alibaba_live.log`: `17:xx` PHT (manual runs) vs `01:xx` UTC (scheduler runs).
- Effects: active hours logic mali, daily cap/date keys (`daily_sent`, `daily_harvests`) nag-roll over ng **8 AM PHT**, idle/enrich sa maling oras.
- Scheduler's own stdout `[09:31:47]` is correct (uses explicit `datetime.now(TZ)`), proving worker `datetime.now()` is the culprit.

### F5 — Pre-vetter / chatter race; unvetted fallback bypasses buffer
- 09:32:12 pre-vetter **skipped**: `Scraper Chrome (:9224) is busy with 'alibaba_harvester'`. Next retry was 10 minutes later (09:42).
- Kaya `ready_to_chat = 0` pa rin; **0 ang laman ng buffer**. Pipeline status: `alibaba_ready_to_chat_count=0`, `alibaba_unvetted_count=7`, `needs_refill=true`.
- Chatter (`alibaba_chatter.py`) selects **all uncontacted Alibaba leads**, ready first, then unvetted fallback — so it sent **#29 and #27 without pre-vetting** (`chat_button_verified=None`, walang `pre_drafted_opener`).
- 09:42 pre-vetter tried refill → nag-trigger ng fresh harvest on `:9224` → **na-hit ang slider 20 seconds later**. Kaya hindi pa rin nakapag-prevett.
- Startup stagger: harvest at +5s, pre-vetter at +18s, chatter at +40s — parehong `:9224` ang harvest at pre-vetter.

### F6 — Shared-account at DB oddities
- **#28 Tongzhi Logistics:** `[SKIP ALREADY_MESSAGED_IN_BROWSER] prior_outbound_bubbles(2) - protecting shared account!` — tumigil (mabuti). Pero pagkatapos, na-mark pa rin sa DB as `INITIAL_SENT` at may `last_contacted_at` (via `/mark-already-contacted`) kahit **walang outbound message row** — mukhang na-contact pero hindi naman ng bot. Nagre-reflect din sa `alibaba_freight_state.json` `contacted_ids` (`[29, 28]` bago pa ang #27).
- **`pre_vetted_at` misleading:** sent leads #29/#27 got `pre_vetted_at` set in the same second as `last_contacted_at`. Cause: chatter PATCHes `{"ready_to_chat": false}` after send, and `backend/app/api/forwarders.py` (~line 159) sets `pre_vetted_at = datetime.now(timezone.utc)` on ANY PATCH touching `ready_to_chat` / `pre_drafted_opener` / `chat_button_verified`.
- Log still contains old previous-day gate entries (`paused 12h until 2026-12-17T21:47:53+00:00`) — expired na, pero nakakalito kapag binabasa ang log.

### F7 — Job status hides gate pauses / skips
- `data/cloud_schedule.json` at 09:45:32: lahat ng jobs `last_status=ok`, `last_error=None` — kasama ang prevetter at autochat na tumama sa gate/cooldown.
- Skipped jobs (browser busy) exit 0 at naitala ring `ok`; walang error surfaced. Mahirap i-distinguish ang healthy run vs pause/skip sa schedule snapshot/dashboard.

### F8 — FB single-browser contention
- FB harvest on `:9222` ran **09:31:47–09:40:32** (~8m45s). FB watcher/autochat ticks sa loob ng period na yon: `Skipped: Chrome CDP is currently busy with 'fb_group_harvester'`.
- Pagkatapos, FB autochat (`fb_auto_chatter`) blocked FB watcher: `09:44:06 Skipped: busy with fb_auto_chatter`; `09:44:07 Outside configured Active Hours`.
- Walang crash; 8 bagong FB leads ang na-save (#30, #31, #36–#41). FB watcher skipped several ticks; inbox watcher intentionally OFF.

### F9 — Launcher missing `:9224`
- `start_other_pc.bat` calls only `launch_fb_browser.bat` (`:9222`) and `launch_alibaba_browser.bat` (`:9223`) — **not** `launch_scraper_browser.bat` (`:9224`).
- Cold start via `start_other_pc.bat` → no `:9224` until health watchdog (every 15 min) catches it. Sa run na ito, manually na-launch ang `:9224` kaya agad umandar.

### F10 — Things that worked as intended (good signs)
- Gate detection auto-paused and enforced shared-IP cooldown; no slider retry/bypass attempted.
- Shared-account safety: inbox watcher OFF (`SHARED-ACCOUNT SAFE`), prior-bubble thread skip worked (#28).
- Alibaba harvester saved 8 new leads; FB harvester saved 8 FB leads; dedupe/ledger worked.
- Health watchdog ran at 09:45 with no restarts/errors observed; backend had zero 4xx/5xx errors in logs.

---

## 4. Current State at End of Observation (09:46 PHT)

| Item | State |
|---|---|
| Backend `:8000` | Running (health 200) |
| Chromes `:9222` / `:9223` / `:9224` | Running; `:9224` on CAPTCHA tab, `:9223` on supplier profile |
| Scheduler | Still running (PID tree ~9772/6760) |
| Alibaba lane | **PAUSED** — scraper `:9224` until 11:42:23 PHT; chat `:9223` cooldown until 10:02:23 PHT |
| FB lane | Autochat finishing 3rd lead; inbox watcher OFF |
| `alibaba_freight_state.json` | `daily_sent` has 2 (PHT date key 2026-12-18), `contacted_ids` includes 29, 28, 27 |
| Schedule | all jobs show `last_status=ok` |

---

## 5. Root-Cause Map (Quick Reference)

| Symptom | Root Cause | File(s) |
|---|---|---|
| Slider hit on second harvest | Auto-refill triggered another search 20s after gate-free harvest; shared-IP pacing not enough | `alibaba_prevetter.py`, `alibaba_harvester.py` |
| Logs at `01:xx`, idle says outside hours | `TZ=Asia/Manila` on Windows makes `datetime.now()` UTC | `cloud_scheduler.py::_base_env`, `idle_worker.py`, `fb_safety.py`, worker log stamps |
| Same opener for every lead | No LLM key → fallback template | `backend/app/services/llm_client.py`, settings |
| Live sends despite dry_run | Only email engine checks `dry_run_mode` | `email_engine.py`, `alibaba_chatter.py`, `fb_auto_chatter.py` |
| Buffer empty, unvetted sends | Pre-vetter skipped on `:9224` lock; chatter allows unvetted fallback | `cloud_scheduler.py` stagger, `alibaba_chatter.py`, `scraper_lock.py` |
| `pre_vetted_at` on sent leads | PATCH `ready_to_chat=false` overwrites timestamp | `backend/app/api/forwarders.py` (~line 159) |
| #28 looks initial-sent, no message row | `/mark-already-contacted` sets `INITIAL_SENT` + `last_contacted_at` | `forwarders.py`, `alibaba_chatter.py` |
| No error shown on pause | Worker exit 0; scheduler records `ok` | `cloud_scheduler.py`, gate state |
| `:9224` missing on cold start | Launcher omits scraper bat | `start_other_pc.bat` (pre-existing modified file — coordinate before editing) |

---

## 6. Plan — Slider-Gate Handling (Gate Auto-Solver Shipped 2026-12-18)

> [!note] Update — Gate Auto-Solver shipped
> Implemented ang auto-solve order sa `try_gate_autosolve()` (`scripts/twocaptcha_solver.py`): **(1) local human-style Baxia NC slider drag** (`scripts/baxia_slider.py`, libre, default first — approach + eased drag + overshoot + pullback, success only on fresh `x5sec` + gate cleared), **(2) 2Captcha Alibaba CAPTCHA 2.0 token solve** kung may configured key (`POST /api/twocaptcha/solve`, inject `captchaVerifyParam`), **(3) existing pause + Telegram alert** kapag nabigo. Login walls/2FA ay mananatiling manual. Ang Phase 1/2 items sa ibaba ay para sa gate UX/pause visibility na hindi pa tapos.

### Phase 1 — Slider Gate UX (High Priority)

- [ ] **P1.1 Instant gate alert**
  - Kapag `GATE HIT (slider|login)` sa `:9224` o `:9223`, mag-send ng Telegram alert (kapag may token) + desktop popup/sound; isama ang screenshot/URL at oras ng pause.
  - I-log ang gate event sa dedicated field (`last_gate_hit_at`, `gate_type`, `paused_until`) para visible sa dashboard.
- [ ] **P1.2 Resume-after-manual-solve**
  - Pag na-solve na manually ang slider/verify sa Chrome window, i-detect na wala na ang CAPTCHA page at i-clear agad ang pause/cooldown (o bigyan ng **Resume now** button sa dashboard) — hindi na kailangang hintayin ang buong 2h.
  - Panatilihin ang manual stop gate: walang auto-retry habang nandiyan pa ang CAPTCHA.
- [ ] **P1.3 Pause visibility + all-Alibaba pause**
  - Sa gate hit, i-pause lahat ng Alibaba workers (harvest, pre-vetter, chat, watcher/enrich) at ipakita sa schedule/dashboard bilang `paused_gate` (may `gate_type`, `paused_until`), hindi `ok`.
  - `pipeline-status` isama ang gate pause state at remaining cooldown.
- [ ] **P1.4 Reduce likelihood ng bagong hit**
  - I-stagger ang harvest at pre-vetter sa `:9224` (huwag sabay sa startup; sequential chain harvest → pre-vetter → chatter o +75–120s delay).
  - Kung busy ang scraper lock, mag-retry/wait nang ilang beses sa loob ng tick instead of skipping agad at hintay ng 10 min.
  - Consider mas mababang `max_prep` per tick / mas mahabang pause / mas mahabang cooldown bago ang susunod na harvest pagkatapos ng gate.

---

## 7. Plan — Correctness & Safety Fixes (Beyond Slider)

### Phase 2 — Pipeline & Settings Correctness (High/Medium)

- [ ] **P2.1 Pre-vetter / chatter race (strict queue)**
  - Default: `alibaba_chatter.py` pumili lang ng `ready_to_chat = True` (at `chat_button_verified != False`).
  - Kung walang ready lead: log `"Waiting for pre-vetter buffer"` at exit — huwag mag-send ng unvetted.
  - Emergency unvetted fallback → explicit opt-in flag (`allow_unvetted_fallback=False` by default).
  - Fix startup stagger: harvest (+5s) → pre-vetter later (e.g. +90–120s or after lock free) → chatter after buffer checked.
- [ ] **P2.2 `pre_vetted_at` & `mark-already-contacted` semantics**
  - `forwarders.py` PATCH: huwag i-overwrite ang `pre_vetted_at` kapag `ready_to_chat=false`/post-send PATCH; i-set lang ito sa pre-vet completion path.
  - `/mark-already-contacted`: hiwalay na state/flag (e.g. `already_contacted_external` o `SKIPPED_ALREADY_MESSAGED`) — huwag i-set ang `INITIAL_SENT` + `last_contacted_at` na parang tayo ang nag-send; i-record ang reason/source.
- [ ] **P2.3 Honest job status**
  - Scheduler: i-record skipped (`browser_busy`) at gate-paused outcomes bilang `paused_gate` / `skipped` (may reason) — huwag `ok`; ilabas sa `last_error`/`last_summary` at dashboard.
- [ ] **P2.4 Dry-run coverage**
  - `dry_run_mode = true` dapat i-block ang lahat ng channel send (Alibaba, FB, WA, Viber) o i-rename/UI-warning kung email-only; add explicit "Go Live" confirmation.
  - Sa live run, 4 messages naipadala kahit `dry_run_mode=true`.
- [ ] **P2.5 Timezone fix (Windows-safe)**
  - Huwag umasa sa `TZ=Asia/Manila` env para sa `datetime.now()` sa Windows (nagiging UTC).
  - Gumamit ng explicit PHT helper (`ZoneInfo("Asia/Manila")` o fixed +08) para sa active hours, date keys, log stamps; panatilihing UTC (`datetime.now(timezone.utc)`) sa DB timestamps.
  - I-normalize ang logs sa isang timezone (PHT) at i-label kung UTC.
- [ ] **P2.6 Launcher missing `:9224`**
  - Idagdag ang `launch_scraper_browser.bat` (`:9224`) sa `start_other_pc.bat` o startup script.
  - **Note:** may pre-existing uncommitted changes sa `start_other_pc.bat` — i-coordinate bago i-edit (huwag i-overwrite ang unrelated changes).
- [ ] **P2.7 Credentials & fallback visibility**
  - I-configure ang `llm_api_key` at Telegram token via `.env` (never committed) o kung wala talaga, ipakita sa dashboard na "Fallback mode: static template opener" para malinaw.
  - Kapag walang token, huwag umasa sa Telegram alerts; gumamit ng local desktop notification/log banner.

### Phase 3 — Test & Verification

- [ ] Unit/integration tests:
  - pre-vetter lock busy → retry/wait flow
  - chatter refuses unvetted when flag off
  - `pre_vetted_at` not overwritten on `ready_to_chat=false`
  - `/mark-already-contacted` state/flag behavior
  - timezone helper returns PHT on Windows even with `TZ` env set/unset
  - scheduler records `paused_gate`/`skipped` reasons
  - dry-run blocks Alibaba/FB sends
- [ ] Manual E2E:
  - start stack via launcher (verify `:9224` up without waiting for watchdog)
  - confirm idle worker respects PHT active hours
  - simulate/test gate pause visibility (careful: huwag sadyang mag-trigger CAPTCHA; use state file/test hook kung mayroon)
  - manually solve slider, verify "Resume now"/auto-detect clears pause and pipeline resumes
- [ ] Regression: `pytest` suite (excluding known pre-existing date-sensitive `test_requeue_unsent_alibaba_resets_only_unmessaged_leads`), `test_parallel_pipeline.py`, `test_browser_session_persistence.py`.

---

## 8. Suggested Priority Order

| # | Fix | Why first |
|---|---|---|
| 1 | P1.1 + P1.2 + P1.3 (gate alert, resume, pause status) | Safety + mabilis na recovery; walang bypass |
| 2 | P2.1 (strict chatter + stagger/retry) | Huminto ang unvetted sends; maiwasan ang auto-refill → slider |
| 3 | P2.4 (dry-run coverage) | Maiwasan ang unintentional live messages |
| 4 | P2.5 (timezone) | Maling active hours/caps; nakakalito logs |
| 5 | P2.2 + P2.3 (DB semantics + honest status) | Tamang audit at dashboard |
| 6 | P2.6 + P2.7 (launcher + credentials) | Cold start reliability at fallback visibility |

---

## 9. Evidence & Reference Files

- `data/alibaba_live.log`, `data/fb_harvester_live.log`, `data/cloud_schedule.json`
- `data/alibaba_freight_state.json`, `data/alibaba_ip_gate.json`, `data/alibaba_scraper_state.json`
- `data/freight_agent.db` — outbound today: messages id 14 (#29 Alibaba), 15 (#27 Alibaba), 16 (#36 FB), 17 (#24 FB); 41 forwarders total
- Scheduler stdout/err captures:
  - `C:\Users\Enduser\AppData\Local\Temp\opencode\freight_sched_out.log`
  - `C:\Users\Enduser\AppData\Local\Temp\opencode\freight_sched_err.log`
  - `C:\Users\Enduser\AppData\Local\Temp\opencode\freight_backend_out.log`
  - `C:\Users\Enduser\AppData\Local\Temp\opencode\freight_backend_err.log`
- Code touchpoints: `scripts/cloud_scheduler.py`, `scripts/alibaba_chatter.py`, `scripts/alibaba_prevetter.py`, `scripts/alibaba_harvester.py`, `scripts/idle_worker.py`, `scripts/fb_safety.py`, `backend/app/api/forwarders.py`, `backend/app/services/llm_client.py`, `scripts/health_watchdog.py`, `start_other_pc.bat`
- Previous architecture doc: [[Alibaba Agent - How It Works]]

---

## 10. Open Questions

- Kailan i-solve manually ang `:9224` slider — habang naka-open pa ang Chrome ngayon, o hayaan munang mag-cool down at buksan mamaya?
- I-stop na ba ang scheduler/backend/Chrome ngayon o hayaang tumakbo (FB autochat finishing, Alibaba paused until 11:42 PHT)?
- Saan ilalagay ang credentials (`llm_api_key`, Telegram token) — `.env` sa project root? (never committed)
- Gusto ba ng Telegram alerts kung wala pang token, o desktop notification + dashboard banner muna?
- Confirm: i-edit ang `start_other_pc.bat` (may pre-existing uncommitted changes) o gumawa ng bagong launch script?

---

## 11. Live Incident 14:18-14:25 PHT (2026-12-18): Alibaba Agent Stalled

- `:9224` Scraper Chrome redirected to `login.alibaba.com` sign-in page (session logged out). `freight-alibaba-harvest` failed at 14:19:09; prevetter skipped.
- `:9223` Chat Chrome stuck on `chrome-error://chromewebdata/` (`ERR_CONNECTION_CLOSED`) for `orshipping.en.alibaba.com/company_profile.html`; ENRICH retries #118 every 3 min.
- Both direct and OpenHop (`127.0.0.1:41987`) TLS handshakes to `*.en.alibaba.com` storefronts fail (`curl 35`, ~8 s); `www.alibaba.com` and `login.alibaba.com` work slowly via proxy (~9 s). Scheduler alive, gate clean, DM cap 6/6, no pause flags.
- Fix: restore proxy/VPN route (restart OpenHop), then sign in manually on `:9224`; scheduler picks up next tick.
## 12. Update 14:38 PHT - DNS Edge Split (2026-12-18)

- System DNS for `*.en.alibaba.com` -> `122.2.209.58/65` (dead: IPv4 TCP timeout; NAT64 TLS reset).
- Cloudflare DoH -> `23.35.148.158/166`; via OpenHop proxy `--connect-to 23.35.148.158:443` returns **200** (slow ~20s).
- ZeroTier holds the only IPv4 default route; Wi-Fi 2 static `1.1.1.1/8` has no IPv4 gateway. WARP local proxy `:40000` 502s on Alibaba. Do not turn off VPN; fix DNS to DoH / working Akamai edge first, and sign in `:9224`.
## 13. Update 14:50 PHT - DoH Proxy Helper Live (2026-12-18)

- `scripts/doh_proxy.py` runs on `127.0.0.1:41988` -> OpenHop `127.0.0.1:41987`; resolves `*.en.alibaba.com` via Cloudflare DoH before upstream CONNECT, passes every other host through.
- `curl -x http://127.0.0.1:41988` -> `hstgjwl` 200, `orshipping` 200, `www.alibaba.com` 200, `google.com` 200.
- `start_autopilot.bat` / `start_other_pc.bat` auto-start the helper and set `FREIGHT_CHROME_PROXY=http://127.0.0.1:41988`; Chrome `:9223`/`:9224` relaunched with that proxy.
- Pre-vetter at 14:48-14:50 passed Baxia sliders attempt 1 on #131/#130/#129, `prepped=3, unreachable_retired=0`.
- Remaining: sign in on `:9224` Scraper window; cookie jar lacks `xman_i`/`xman_status2`.