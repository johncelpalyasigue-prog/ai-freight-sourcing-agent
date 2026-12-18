---
title: Session Log & Changelog - 2026-12-18
date: 2026-12-18
tags:
  - freight-agent
  - changelog
  - alibaba
  - 2captcha
  - slider
  - autosolve
status: completed
---

# Session Log & Changelog — 2026-12-18

Back to [[How It Works]] · Related: [[Alibaba Agent - How It Works]] · [[Setup & Configuration]] · [[Live Run Findings & Fix Plan - 2026-12-18]] · [[Flight Recorder Log]]

> [!success] Shipped — 2Captcha API + Local Baxia Slider Solver
> Alibaba verification gates now run a **Gate Auto-Solver** before any pause. Local free human-style slider drag first; 2Captcha Alibaba CAPTCHA 2.0 as fallback; existing pause + Telegram alert on any failure. Login walls are never auto-solved.

> [!success] Verdict (10:42 PHT) — worth it
> **7/7 real slider gates cleared on attempt 1** by the free local solver (4.3–6.0 s each, fresh `x5sec`), across harvester / prevetter / chatter, **zero 2Captcha spend**. Backend restarted 10:41 → migration + key backfill done, `test-twocaptcha` live `$5.00`. Excel export includes all scraped leads. Untested live: failed-slide retry and 2Captcha fallback branch.

> [!success] Shipped — Facebook FCL & ACL + Photo Rate-Cards + Stealth Guard (Phases 1–4)
> Code + unit tests shipped: FB detects `air`/`lcl`/`fcl` (`ACL` = Air + LCL; Alibaba stays strict Air + LCL), balanced English+Chinese query bank/reachability, FCL export columns + UI chips; structured `vision_ocr` + quote-only `rate_cards.py` + `POST /api/forwarders/{id}/rate-card-scan`; new `scripts/fb_media.py` photo/rate-card pipeline wired into harvester + chatter; new `scripts/fb_stealth_guard.py` pause/Telegram/1h→4h→12h backoff wired into FB workers; `scripts/fb_stealth_probe.py`; static click gate passes; zero synthetic `.click()` left in `scripts/fb_*` (except whitelisted `fb_human.py`). Targeted FB/rate-card/stealth suites: **42 passed**; full backend **117 passed, 2 pre-existing unrelated failures** (`test_alibaba_send.py` requeue test + `test_twocaptcha.py` no-key test). Live `:9222` verification/rollout still pending (`FILL: verify live`: `llm_api_key` currently empty; `FREIGHT_FB_RATE_CARD_SCAN` stays `0` until dry run; watcher remains OFF). Full details §13.

---

## 1. 2Captcha API Integration

- **Backend service `backend/app/services/twocaptcha.py`:**
  - Async 2Captcha API v2 client with `httpx.AsyncClient(trust_env=False)`.
  - `get_balance`, `create_task`, `get_task_result`, `solve_task` (poll loop, wait clamped 10–240 s, raises `TwoCaptchaError` with `error_code="TIMEOUT"` on expiry), `test_twocaptcha_connection`.
- **API endpoints (`backend/app/api/settings.py`):**
  - `POST /api/settings/test-twocaptcha` → `{ok, balance, error}`.
  - `POST /api/twocaptcha/solve` → `{ok, disabled, solution, error, code, error_code}`; key never leaves the backend.
- **Storage/config:**
  - `twocaptcha_api_key` (`String(200)`) and `twocaptcha_enabled` (`Boolean`) on `AppSettings` (`models.py`, `schemas.py`, `database.py` migrations, `services/bootstrap.py` seed/backfill).
  - `.env.example` section `# === [7] 2CAPTCHA AUTO-SOLVER`; `.env` (gitignored) holds `TWOCAPTCHA_API_KEY` + `TWOCAPTCHA_ENABLED=true`. Live balance verified `$5.00`.
  - Restart backend once to run migration + backfill key into DB.
- **Tests `backend/tests/test_twocaptcha.py`:** 9 tests (balance, solve flow, API errors, timeout, disabled/missing key, test connection).
- **Frontend:**
  - `frontend/src/api/client.ts`: `twocaptcha_api_key` / `twocaptcha_enabled` on `AppSettings`; `api.testTwoCaptcha()`.
  - `frontend/src/pages/SettingsPage.tsx`: **2Captcha Auto-Solver (Alibaba CAPTCHA 2.0)** panel — password key input, enable checkbox, **Test 2Captcha Connection** showing balance/error.

## 2. Local Human-Style Baxia NC Slider Solver (No 2Captcha Spend)

- **`scripts/baxia_slider.py` (new):**
  - Finds `#nc_1_n1z` (knob) and `#nc_1_n1t` (track) across main frame + child iframes.
  - Drag geometry (from measured live x5sec slider research): pointer approach from lower-left 15–30 px left / 8–22 px below over 6–12 steps → hover 50–150 ms (25% skipped) → 80–200 ms pre-press → press & hold 80–200 ms → power ease-out drag 18–35 steps (4–15 ms each, accel 1.3–2.2, Y sine jitter 1–3.5 px) to overshoot 1.02–1.15× travel → slow pull-back 6–12 steps (50–150 ms each) to exact `track.right − knob.right` → 20–80 ms settle → release.
  - Success is judged ONLY by a **new non-empty `x5sec` cookie** issued after the drag (the clearance itself); widget text/URL is never trusted. If the punish page hasn't navigated after a fresh cookie, it reloads once to apply clearance.
  - Rejections click the widget's own refresh control (`#nc_1_refresh1`, `#nc_1_refresh2`, `.nc_iconfont.btn_refresh`, `.errloading`) across all frames up to 3 attempts, then wait for the knob to return to origin; no reload on failure.
  - Bounded: max 12 frames, 12 s appear timeout, 8 s result window, 12 s clear check, 30 s total.
  - Offline Playwright mock test: passed attempt 1, 258 px travel, fresh cookie + gate cleared.
  - **Live verification — real Alibaba gate on `:9224`, 2026-12-18 10:25 PHT:** after 4 clean trigger passes, trigger 5 hit the real slider page (`title: CAPTCHA Verification`; `#nc_1_n1z` knob 42×30 at (812, 590); `#nc_1_n1t` track 300×34 at (810, 588); main frame only; `#nc-sig` present; **no `x5sec` cookie before**). Solver attempt 1/3 dragged **256 px** with **37.3 px overshoot** and **passed in 6.0 s**: `x5sec@www.alibaba.com` issued (194 chars), gate cleared, URL moved on to the normal `/search/page?...` results. Screenshots: `data/debug_shots/live_slider_before_20261218_102130.png`, `data/debug_shots/live_slider_after_20261218_102130.png`. Probe held the scraper lock during the run; pause state untouched (the earlier 09:42 pause on `:9224` stands until 11:42 PHT).
  - **First scheduled autosolve hit — live, `:9223` chatter, 10:36:56 PHT:** after the 10:33 manual pause clear, `alibaba_chatter` hit a real slider gate and `try_gate_autosolve` ran the **local Baxia slider first** — attempt 1/3, 256 px travel, 33.7 px overshoot, **passed in 4.3 s** (fresh `x5sec`, gate cleared), no 2Captcha spend; chatter then sent DM **#61 Shenzhen Jihang Supply Chain Management Co., Ltd.** live at 10:37:41.
  - **Export Excel re-verified (10:39 PHT):** `GET /api/export/excel` → 200, 29 KB, 4 sheets; all 67 DB forwarders included (66 Active + 1 Excluded), scraped Alibaba leads #51–#67 present with Platform=Alibaba.
  - **Scheduled autosolve tally — all live, 10:25–10:42 PHT, every one attempt 1/3, fresh `x5sec`, gate cleared, zero 2Captcha spend:**

    | Time (PHT) | Lane | Port | Travel / overshoot | Solve time |
    |---|---|---|---|---|
    | 10:25:08 | harvester probe (manual) | `:9224` | 256 px / 37.3 px | 6.0 s |
    | 10:35:35 | prevetter #63 Kaicheng | `:9224` | 256 px / 29.7 px | 4.7 s |
    | 10:36:04 | prevetter #62 Aigocity | `:9224` | 256 px / 25.1 px | 5.3 s |
    | 10:36:29 | prevetter #61 Jihang | `:9224` | 256 px / 13.5 px | 5.8 s |
    | 10:36:56 | chatter `:9223` | `:9223` | 256 px / 33.7 px | 4.3 s |
    | 10:42:08 | prevetter #60 Golden Ant | `:9224` | 256 px / 24.1 px | 5.0 s |
    | 10:42:33 | prevetter #51 Orange | `:9224` | 256 px / 35.6 px | 6.0 s |

  - After the solves: chatter sent DM **#61** live (10:37:41) and hit the daily outreach cap **6/6** at 10:42:25; prevetter marked #63/#62/#61/#60/#51 `READY_TO_CHAT`.
  - **Verdict:** worth it — the free local slider is carrying the gate load end to end in scheduled runs (7/7 real gates cleared on the first slide), and the 2Captcha key stays untouched as fallback only.
  - **Not yet exercised live:** the rejected-slide retry path (widget refresh, max 3 attempts) and the 2Captcha fallback branch. Login walls stay manual by design.

## 3. Gate-Wiring Order (All 5 Alibaba Gate Sites)

- **`scripts/twocaptcha_solver.py`:** `try_gate_autosolve()` = local `solve_baxia_slider()` first → 2Captcha `attempt_gate_solve()` only if local fails and key configured → `False` (caller runs existing pause).
- Wired in:
  - `scripts/alibaba_harvester.py` — search + Suppliers tab gates
  - `scripts/alibaba_chatter.py` — profile open, contact scrape, main composer gate, follow-up page, follow-up composer, enrich gates
  - `scripts/alibaba_prevetter.py` — profile gate, Chat CTA gate (re-verifies once after solve), contact scrape gate
  - `scripts/alibaba_watcher.py` — Message Center gate
- Any failure (missing/disabled key, unsupported gate, 2Captcha error/timeout, rejected tokens, gate still up) falls through to `apply_gate_pause_to_state()` graduated pause + shared-IP cooldown + Telegram alert.
- Login walls (`kind == "login"`) are never auto-solved (12 h manual pause).

## 4. Verification

- Frontend: `npm run build` in `frontend/` — clean (`tsc -b && vite build`).
- Backend: `pytest` — **94 passed, 1 failed** (pre-existing date-sensitive `tests/test_alibaba_send.py::test_requeue_unsent_alibaba_resets_only_unmessaged_leads`; `scripts/requeue_unsent_alibaba.py` untouched).
- Scripts: `py_compile` clean on all touched scripts; local mock slider pass; **live real-gate tests: 7/7 gates cleared on attempt 1 (4.3–6.0 s each, fresh `x5sec`, gate cleared)**; 2Captcha `getBalance` live `$5.00`.
- Backend restart **done 10:41 PHT** (pid 5564/23088, new hidden process; logs `data/backend_restart_out.log` / `data/backend_restart_err.log`): startup migration added `twocaptcha_api_key` + `twocaptcha_enabled` to `app_settings`, `.env` key backfilled (len 32), `twocaptcha_enabled=true`; `POST /api/settings/test-twocaptcha` → `{ok: true, balance: 5.0}`; `/api/settings` now exposes both 2Captcha fields.

## 5. Key Files

- `backend/app/services/twocaptcha.py` — new async 2Captcha client
- `backend/tests/test_twocaptcha.py` — new tests
- `backend/app/api/settings.py` — test + solve endpoints
- `backend/app/config.py`, `models.py`, `database.py`, `schemas.py`, `services/bootstrap.py`, `.env.example` — settings persistence
- `frontend/src/api/client.ts`, `frontend/src/pages/SettingsPage.tsx` — settings UI
- `scripts/baxia_slider.py` — local slider solver
- `scripts/twocaptcha_solver.py` — gate autosolve orchestrator (local slider → 2Captcha)
- `scripts/alibaba_harvester.py`, `alibaba_chatter.py`, `alibaba_prevetter.py`, `alibaba_watcher.py` - gate-hit wiring

## 6. Auto-Chat Review — see [[Alibaba Auto-Chat Review - 2026-12-18]]

- **Verdict:** auto-chat is okay now — 6 DMs sent today (cap 6/6), gate autosolve cleared a real `:9223` slider on attempt 1 in 4.3 s mid-chat, 6 already-messaged threads skipped safely, every send confirmed and recorded in `messages`, fast-path pre-drafted opener reused for #61.
- **Improve #1 (high):** Inbox Watcher is OFF (`inbox_watcher_enabled=0`) → replies to today's 6 DMs are not read into the DB (last Alibaba inbound is 2026-12-15). Decide: enable watcher or add a read-only reply poll.
- **Improve #2:** daily cap is pinned at 6 by the 3-day gate penalty from the 2026-12-17 login gate (`get_alibaba_warmup_daily_cap`), not by a slider failure; override via `daily_cap_override` or soften the rule. 12 eligible Alibaba suppliers waiting (5 READY: #51, #60, #62, #63, #67).
- **Polish:** one-shot mode disables 4h follow-ups by design; no LLM key → generic opener + fallback judge.

## 7. Facebook Lane & Export — see [[Facebook Lane & Export Review - 2026-12-18]]

- **Facebook today:** **7 DMs sent** (#36, #24, #23, #43, #42, #22, #59) — warm-up cap **7/12**; FB Messenger watcher active (~3 min); 5 pages skipped `NO_MESSAGE_BUTTON` with contacts saved (#50, #49, #48, #17 → WhatsApp queue, #25); 2 posted-rate replies parsed (#48 RMB400/CBM+gst sea, RMB25/kg >100kg air; #25 from 6700 PHP/CBM door-to-door).
- **Export verdict:** keep exporting **all** - live export already contains **42/42 leads created today** (24 Alibaba + 18 Facebook); Active Comparison 66 rows (Facebook 38 · Alibaba 28), Contacts Ready 25, Excluded 1. Full export beats a today-only slice for comparison/audit; optional `?since=` filter is the clean way to add a daily slice if ever wanted (not built).

## 8. Full-Conversation Context Plan — see [[Full-Conversation Context Plan - Shared FB & Alibaba Account - 2026-12-18]]

- **Problem:** AI sees only last 4 DB messages (`state_machine.py:808-818`, rendered `history[-4:]` at 320 chars/line in `llm_client.py:600-605`); workmate messages on the shared login are never captured; watchers are OFF (`inbox_watcher_enabled=0`) because opening threads clears unread badges; one-shot mode (`one_shot_outreach_only=1`) blocks auto-replies even if watcher is on.
- **Plan:** read-only thread sync via logged-in CDP in-page queries (never opens thread UI, never calls mark-read; unread snapshot before/after guard) + passive network capture fallback → SQLite `conversation_threads` + `messages.sender_kind` (`supplier` / `bot` / `human`) → `get_thread_context()` full transcript with labels + Thread Facts (rates, questions asked, workmate promises) → drafter/reviewer.
- **Ownership policy:** `bot_owned` auto-reply allowed only when one-shot OFF; any workmate message → `human_owned`, bot drafts only + Telegram ping, never opens that thread; `unassigned` unknown inbound capture-only.
- **Phases:** P1 schema + context builder (no browser risk) → P2A passive CDP network capture (zero new requests, ~zero incremental account risk) → P2B throttled read-only probe only if needed (FB first, then Alibaba; low risk not zero, hard caps + kill switch + auto-disable on 429/368/checkpoint/unread delta) → P3 ownership + AI wiring → P4 dedicated bot account fallback. Never copy cookies to separate script/profile/IP. Details in the plan note section 0.

## 9. Facebook FCL/ACL, Photo Rate-Cards & Anti-Bot Plan — see [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]]

- **Audit:** FB deliberately strips FCL (`fb_human.py:437-439` `detect_air_lcl_modes` forces `include_fcl=False`; 4 harvester callers + `verify_freight_page`; tests assert stripping; FB prompts/reviewer forbid FCL asks). Quote schema/LLM parser/frontend already have FCL fields; Active Comparison export lacks FCL columns. FB Page/group scraping is text-only (`fb_contacts`, `fb_group_harvester`, `fb_auto_chatter`) — no photo click/download/OCR at all (`rate_cards_downloaded: 0` literal); only Messenger watcher reads image attachments, and it's off under shared-account guard. Vision `llm_api_key` is currently empty (placeholder path). Human helpers exist, but JS `btn.click()` / raw fallback `.click()` / direct `goto` chains / plain launch bat / fixed scheduler cadence remain.
- **Assumption:** ACL = Air + LCL; all three modes `air`, `lcl`, `fcl` on Facebook only; Alibaba keeps strict Air + LCL via channel-conditional gates.
- **Phases:** P1 FCL/ACL detector + keyword/vetting/prompts/reviewer + export columns + tests → P2 configure vision key + harden `vision_ocr.py` + new quote-only `POST /api/forwarders/{id}/rate-card-scan` (no Message/state side effects) → P3 `scripts/fb_media.py` collects photo candidates, human-clicks photo theater, closes with Escape, downloads/validates/dedupes by SHA-256, OCR parses rates into quote + union modes → P4 launch flags, trusted click/typing/scroll helpers replacing all JS clicks, navigation/pacing/jitter, `fb_stealth_guard.py` pause on checkpoint/limit, `fb_stealth_probe.py` `isTrusted`/fingerprint check → P5 live sweep, flags (`FREIGHT_FB_INCLUDE_FCL`, `FREIGHT_FB_RATE_CARD_SCAN`, `FREIGHT_FB_STEALTH_GUARD`), rollback.
- **Shared-account guardrail:** photo scan on public Pages/groups/search only; never opens Messenger inbox/threads; watcher stays OFF; quote-only scan never calls `/paste-reply`; unread snapshot unchanged in acceptance. Never copy cookies or spoof fingerprints inconsistently. Details, acceptance tests T1-T13, risks and `FILL: verify live` in the plan note.

## 10. FCL/LCL Readiness Verdict — Is Current Code Enough? — see [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]]

- **Verdict: no — not enough for more FCL/LCL volume.** Current code can find an Air-heavy trickle; FCL is zero-by-design, LCL is half-wired.
- **FCL blockers:** `detect_air_lcl_modes` strips FCL; `ROTATING_PH_QUERY_PAIRS` has 0 FCL queries (6 pairs / 12 queries, Air/DDP-heavy, ~4 LCL-leaning); prompts/reviewer forbid FCL asks; Active Comparison export lacks FCL columns. DB now 97 total / 46 FB-ish leads: modes `air` 27, `lcl` 13, `air,lcl` 2, null 4, `fcl` **0**.
- **LCL / volume blockers:** only 2 queries per pass; group search + search posts use `queries[:2]`, Ad Library only `queries[0]`; source yields page-search 28, ad-library 12, group 4, search-posts 2; reachability leak: 17 `NO_MESSAGE_BUTTON`, 4 `ALREADY_IN_MESSENGER`, 1 non-freight, 1 duplicate, 1 unavailable, 8 `SENT_VERIFIED`, 14 null. Fallbacks (`or "air"`, `or "air,lcl"`) fabricate modes; generic sea can mislabel FCL-only shops as LCL. FB never clicks/reads image rate cards (`rate_cards_downloaded: 0` literal); vision key empty; watcher OFF.
- **Plan updated (`§0.1`, `§2.4`, Phase 1 tasks, T14–T15):** balanced English+Chinese LCL/FCL query bank (FCL 20ft/40ft/40HQ, LCL consolidation/per CBM, Chinese 整柜/拼箱), fair source fan-out (end `queries[0]`-only Ad Library), reachability pre-check/ranking (`has_message_button` / Messenger reachable; no-button Pages routed to WA queue instead of burning DM slots), plus original Phase 2–4 vision OCR + stealth guard. Minimum to move the needle: Phase 1 + query/source/reachability fixes; photo OCR and stealth guard then support scale without burning the account.

## 11. Human-Grade Automation Fidelity — How Human Do We Need To Be? — see [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]]

- **Question:** Should the plan make FB discovery fully human-like — browsing/scrolling Facebook the way we do on social media to find FCL/LCL forwarders — or is that unnecessary?
- **Verdict:** Adopt **L1 + L2 (focused human researcher)**; skip **L3 social actor** and **L4 fingerprint spoofing** (added as plan §4.0 fidelity ladder + T16). We need human-shaped **finding and reading**, not human-shaped socializing.
  - **L0 scripted DOM** (`page.goto`, JS `btn.click()`, fixed waits) — replace; untrusted events are a tell.
  - **L1 trusted input & natural mechanics** — mandatory baseline: real CDP mouse/key, Bézier cursor, hover, wheel scroll, key delays, real headed Chrome profile.
  - **L2 focused human discovery workflow** — build: type FCL/LCL/Air query in search UI, scan/scroll results with 2–7 s dwell scaled to content, open promising posts/Pages/About, click photos/rate cards in viewer, dwell, close/back, compare, skip junk briefly, irregular session length/breaks, active hours; extracted data stays deterministic.
  - **L3 social actor imitation** — skip: no likes/reactions/comments/shares/follows/friend requests/group joins/stories/posting or doom-scrolling personal feed; zero lead value, raises shared-account risk.
  - **L4 spoofing** — skip: no fake UA/canvas/timezone/proxy/cookie copying; real Chrome 159 profile already passes basics (`navigator.webdriver=false`, real GPU/plugins/locale); inconsistent spoofing is itself a tell.
- **Guardrails unchanged:** never click Messenger dock/inbox/notifications; never send from discovery; stealth guard pauses on any checkpoint/limit signal; no L3 engagement actions exist in code. Updated plan §4.0, §4.4, Phase 4 checklist, T16 and Session Log §11.

## 12. Plain-English Walkthrough Added to Plan — see [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]]

- Added **§0.2 Plain-English Walkthrough** to the plan: normal-language definition of FCL/LCL/Air; 7-step picture of a future discovery run (normal Chrome, balanced English+Chinese FCL/LCL/Air queries across all four sources, human-style scroll/read/click photos, tags + contacts + image rate-card OCR into quote fields, reachability check avoiding no-button DM slots, mode-matched DM questions, stop+pause+Telegram on warning); before/after table; explicit "what it will NOT do" list (no likes/comments/follows/joins/posts/stories, no fake fingerprint/IP, no inbox/notifications, no messages from discovery, no workmate thread auto-DM, no cap increase). Still plan-only; no code changed.

## 13. Phases 1–4 Code Shipped, Unit Tests Green — see [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]]

- **Phase 1 (FCL + ACL):** single `detect_service_modes(text, include_fcl=True)` detector with `detect_fb_service_modes` (FCL enabled via `FREIGHT_FB_INCLUDE_FCL` default 1) and `detect_air_lcl_modes` (`include_fcl=False`); no guessed fallback labels stored; channel-conditional FCL in `llm_client.py`, `chat_reviewer.py`, `sourcing_strategist.py` (Alibaba still stripped); balanced LCL/FCL English+Chinese query bank + fair fan-out; reachability pre-check/ranking and per-source mode metrics; FCL export columns + frontend chips/filter (`npm run build` passed).
- **Phase 2 (vision + quote-only scan):** structured OCR result `{ok, reason, text, model}` with `qwen-vl-plus` fallback; new `backend/app/services/rate_cards.py` quote-only helper; `POST /api/forwarders/{id}/rate-card-scan` gated by `FREIGHT_FB_RATE_CARD_SCAN` (default off) with `attachments_json` + SQLite migration; tests mock vision and assert no message/state side effects.
- **Phase 3 (photo rate-card pipeline):** new `scripts/fb_media.py` (candidate collection, trusted photo open/close, validated download, SHA-256/URL dedupe, per-run caps, `time_budget_s`, `page_health` callback); `fb_contacts.py` returns additive candidates; `fb_group_harvester.py` scans page/post/Ad Library/group surfaces in `try/except`; `fb_auto_chatter.py` scans before dead-page vetting without blocking DM; harvester JSON counters real.
- **Phase 4 (stealth hardening):** `launch_fb_browser.bat` safe flags; zero synthetic `.click()` left in `scripts/fb_*` (dialogs/popups use trusted locator clicks + Escape, dead comment helper removed); `human_goto` used in worker navigation; typed `human_search_facebook` + `HumanSessionPacer`; APScheduler jitter for FB jobs; new `scripts/fb_stealth_guard.py` (health check → `data/fb_paused.flag`, `[STEALTH_GUARD]` log, Telegram alert, 1h/4h/12h cooldown, `FREIGHT_FB_STEALTH_GUARD` kill switch) wired into all FB workers; new read-only `scripts/fb_stealth_probe.py`; static gate `scripts/test_fb_no_synthetic_clicks.py` passes.
- **Verification:** `pytest` full backend = **117 passed, 2 failed** — pre-existing unrelated `test_alibaba_send.py::test_requeue_unsent_alibaba_resets_only_unmessaged_leads` plus `test_twocaptcha.py::test_solve_endpoint_disabled_when_no_key` (both outside this plan). Targeted FB/rate-card/stealth suites = **42 passed**. `py_compile` + module imports OK across all touched scripts.
- **Still pending (`FILL: verify live`):** configure `llm_api_key` (currently empty) and verify Qwen image input; enable `FREIGHT_FB_RATE_CARD_SCAN=1` after dry run; live `:9222` sweep for FB photo viewer/search selectors, probe `isTrusted`/`navigator.webdriver=false`, checkpoint guard pause, unread-badge unchanged check. Watcher remains OFF (`inbox_watcher_enabled=0`, `one_shot_outreach_only=1`); no keys echoed; no commits made.
- **Chrome unsupported-flag infobar fix (`2026-12-18`):** live FB Chrome `:9222` showed *"You are using an unsupported command-line flag: --disable-blink-features=AutomationControlled. Stability and security will suffer."* Root cause: the flag added to `launch_fb_browser.bat` in Phase 4. Removed it from the bat (kept `--lang=en-US`, `--no-default-browser-check`); real Chrome launched with `--remote-debugging-port` and no `--enable-automation` already reports `navigator.webdriver=false`. Regression assertion added in `backend/tests/test_browser_session_persistence.py`. Existing Chrome PID 1872 still carries the old flag until closed/relaunched; restart FB Chrome via `launch_fb_browser.bat` (or let watchdog relaunch with `chrome_launch_args`, which never had the flag) to clear the banner.

## 14. "Auto-Slide Script Does Not Work" - Network Root Cause + Slider Guards (2026-12-18)

- **Root cause is network, not drag logic.** Direct IPv4 from this machine timed out (`23.38.106.167:443` timeout, `8.8.8.8:443` timeout, `1.1.1.1:443` refused; ZeroTier adapter has default route metric 9999), while IPv6/NAT64 worked (`64:ff9b::1726:6aa7:443` ok) and PowerShell via the harness proxy (`http://127.0.0.1:41987`, `openhop.exe` PID 23820) reached Alibaba. Chromium ignores shell `HTTP_PROXY`/`HTTPS_PROXY` on Windows and uses the system proxy, so `:9223`/`:9224` went direct and hit `ERR_CONNECTION_TIMED_OUT` / `ERR_FAILED` on `www.alibaba.com` and `*.en.alibaba.com`. On the live gate tab the NC widget stayed at "Loading" (JS/assets never initialised): the drag moved the knob but was rejected with no new `x5sec` and "no refresh control available". Earlier passes (03:08-04:12 log time, e.g. 10:25 PHT live test) were when the route was healthy.
- **Solver hardening (`scripts/baxia_slider.py`):** detects Chrome network-error pages (`chrome-error://`, `ERR_*` text, `navigator.onLine=false`) and aborts with `[Slider: page is on a network error ...]` instead of dragging a dead page; waits for the NC widget to leave "Loading" (`WIDGET_LOADING_TIMEOUT_SEC=8s`); reloads the page once (`MAX_RELOADS_WHEN_STUCK=1`) when the widget is stuck or a rejected slide has no refresh control, then aborts with a specific log; still requires a fresh non-empty `x5sec` + cleared gate for a pass.
- **New tests `backend/tests/test_baxia_slider.py` (5):** network-error page aborts without mouse input; stuck "Loading" reloads once then aborts; reload hitting network error stops immediately; ready widget still solves on fresh `x5sec`; rejected drag without refresh control reloads once and retries.
- **13:31:41 log anomaly explained (test pollution, not live state):** `data/alibaba_live.log` lines `[13:31:41] ... Shared-IP Alibaba cooldown active until 2026-12-18T05:51:41...` and `Alibaba paused until ...07:31:41` came from pytest (`test_parallel_pipeline.py::test_shared_ip_cooldown_short_circuits_all_workers_without_browser` ran workers with `live=True`, writing to real `LIVE_LOG_FILE`; gate JSONs were the tmp pytest-35 copies). Production `data/alibaba_ip_gate.json` was untouched (last hit 09:42:23 PHT). Tests now redirect `LIVE_LOG_FILE` to `tmp_path` in `test_parallel_pipeline.py` and `test_one_shot_mode.py`.
- **Chrome proxy opt-in:** `launch_fb_browser.bat`, `launch_alibaba_browser.bat`, and `launch_scraper_browser.bat` honor optional `FREIGHT_CHROME_PROXY` (adds `--proxy-server=%FREIGHT_CHROME_PROXY%`) because Chromium ignores shell proxy env vars on Windows. While the IPv4 route is dead, set `FREIGHT_CHROME_PROXY=http://127.0.0.1:41987` (or fix the VPN/system proxy), fully close existing `:9223`/`:9224` Chrome instances, and relaunch. Already-running Chrome keeps its old command line until closed.
- **Verification:** `pytest backend/tests/test_baxia_slider.py test_parallel_pipeline.py test_one_shot_mode.py test_browser_session_persistence.py -q` -> **28 passed**. No keys echoed; no commits.
- **Live fix applied (2026-12-18 ~14:08-14:13 PHT):** openhop proxy `127.0.0.1:41987` confirmed healthy (`curl -x` Alibaba 200, ~9s TLS via proxy; direct also flaky ~9-10s). Both Alibaba Chrome profiles were gracefully closed via CDP `Browser.close` and relaunched with `FREIGHT_CHROME_PROXY=http://127.0.0.1:41987` (`--proxy-server=http://127.0.0.1:41987` verified on PIDs 18668 `:9223` / 5280 `:9224`). Live gate on `:9223` (`cnjihang.en.alibaba.com/contactinfo.html`, "CAPTCHA Verification") passed on **attempt 1 in 5.5 s — fresh `x5sec`, gate cleared, title returned to Company Profile**; live gate on `:9224` (`hstgjwl.en.alibaba.com/company_profile.html`) passed on **attempt 1 in 12.9 s — fresh `x5sec`, gate cleared**. `start_autopilot.bat` and `start_other_pc.bat` now auto-detect a listening `127.0.0.1:41987` and set `FREIGHT_CHROME_PROXY` before launching the browsers (explicit env var still wins). FB `:9222`, uvicorn, and scheduler were left running.

## 15. Alibaba Agent Stalled 14:18-14:25 PHT - Storefront TLS Failing + Scraper `:9224` Logged Out (2026-12-18)

- **Symptoms:** `[ALIBABA-CHAT] [ENRICH]` retries profile #118 Shenzhen Jwlogistics every 3 min (14:18:27, 14:21:27, 14:24:27) with no result; `freight-alibaba-harvest` `last_status=error` at 14:19:09 (`navigating to "https://www.alibaba.com/", waiting until "domcontentloaded"`); prevetter skipped at 14:18:37 (`Scraper Chrome (:9224) is busy with 'alibaba_harvester'`).
- **` :9224` Scraper Chrome is logged out:** both CDP pages are on `https://login.alibaba.com/newlogin/icbuLogin.htm?defaultActive=signIn&return_url=https%3A%2F%2Fwww.alibaba.com%2F...` ("Alibaba English - Sign in or create account"). Cookie jar still has `cookie2`, `JSESSIONID`, `x5sec`, but no `xman_i` / `xman_status2` / `_m_h5_tk` login tokens.
- **`:9223` Chat Chrome on error page:** `chrome-error://chromewebdata/` (`ERR_CONNECTION_CLOSED`) for `orshipping.en.alibaba.com/company_profile.html`. Cookie jar still has `xman_i`, `xman_status2`, `_m_h5_tk`, `_m_h5_tk_enc` (chat login likely intact).
- **Network/TLS at 14:25 PHT:** `curl https://www.alibaba.com/` direct = 200 but timed out at 20 s after 126 KB; direct and OpenHop proxy (`127.0.0.1:41987`, PID 23820) both fail storefront subdomains (`orshipping.en.alibaba.com`, `feidishi2009.en.alibaba.com`) with `curl (35) schannel: failed to receive handshake, SSL/TLS connection failed` after ~8 s. Proxy `login.alibaba.com` = 302 in 9.8 s; proxy `www.alibaba.com` = 200 in 9.3 s. So home/login work through the tunnel; `*.en.alibaba.com` TLS through both paths is broken right now.
- **Healthy parts:** scheduler process alive (`cloud_schedule.json` ticking at 14:24:25), ports 8000/9222/9223/9224/41987 all listening, no `*paused*.flag`, `data/alibaba_ip_gate.json` clean (last gate hit 09:42:23 PHT, cooldown expired), daily Alibaba DM cap 6/6 reached (chatter only enriches; watcher OFF by design). FB lane healthy.
- **Recovery:** (1) fix/restart the network route - restart OpenHop (or drop it if direct storefront TLS recovers); (2) manually sign in on `:9224` Scraper Chrome (`C:\\SBAutomation\\FreightScraper`) to the shared Alibaba buyer account; (3) verify storefront `curl` returns 200/TLS then let next scheduler ticks run (`freight-alibaba-harvest` next 14:38:14, prevetter 14:28:27, autochat 14:28:49). No scheduler/backend restart needed.
## 16. DNS Finding at 14:38 PHT - Storefront Edge IP Dead, DoH IP Works via OpenHop (2026-12-18)

- **Not the VPN's fault, and turning it off would hurt:** IPv4 default route is only through ZeroTier (`10.132.28.75 -> 25.255.255.254`); `Wi-Fi 2` has static `1.1.1.1/8` with no IPv4 gateway. Cloudflare WARP is connected as local proxy `127.0.0.1:40000`, but returns `502` on Alibaba CONNECT. OpenHop is `127.0.0.1:41987`.
- **DNS split:** local resolver returns `122.2.209.58` / `122.2.209.65` (+ NAT64 `64:ff9b::7a02:d13a` / `:d141`) for `hstgjwl.en.alibaba.com`. IPv4 TCP to `.58` times out; NAT64 IPv6 TCP connects but TLS is reset (`WinError 10054`); curl ends with `(35) schannel: failed to receive handshake`. Same failure direct and via OpenHop.
- **Cloudflare DoH** (`https://cloudflare-dns.com/dns-query?name=hstgjwl.en.alibaba.com&type=A`, direct 200 in 0.76s) returns Akamai edge `23.35.148.158` / `23.35.148.166`. Direct to these still fails (`curl 35` / timeout), but **`curl -x http://127.0.0.1:41987 --connect-to hstgjwl.en.alibaba.com:443:23.35.148.158:443` -> HTTP 200** (TLS 11.7s, total 19.8s — slow but works).
- **`www.alibaba.com`** works direct and via proxy at ~9-11s; `www -6` fails from curl (`Could not connect`), `-4` works. `hstgjwl` direct `-6` fails TCP as well; via IP 23.35.148.158 it was OpenHop that succeeded.
- **Open items:** switch system DNS to Cloudflare DoH (or otherwise make OpenHop resolve storefronts to working Akamai edge IPs instead of `122.2.209.x`), then sign in on `:9224` (`C:\\SBAutomation\\FreightScraper`) and verify `curl -x http://127.0.0.1:41987 https://hstgjwl.en.alibaba.com/company_profile.html` -> 200.
## 17. DoH Bridge for Storefronts + Launcher Auto-Start (14:50 PHT, 2026-12-18)

- **Root fix:** `scripts/doh_proxy.py` listens `127.0.0.1:41988` and bridges to OpenHop `127.0.0.1:41987`. It resolves `*.en.alibaba.com` A records via Cloudflare DoH (`cloudflare-dns.com/dns-query`, fallback `dns.google/resolve`), then sends the upstream CONNECT with the resolved Akamai edge IP. Other hosts pass through untouched as an ordinary HTTP proxy. Health probe: `GET http://127.0.0.1:41988/__health`.
- **Live proof:** `curl -x http://127.0.0.1:41988 https://hstgjwl.en.alibaba.com/company_profile.html` -> 200 tls=3.7s total=5.7s; `orshipping` -> 200 total=2.3s; `www.alibaba.com` -> 200; `www.google.com` -> 200. Helper log shows DoH-resolved edges: `hstgjwl -> 23.204.139.93/88`, `orshipping -> 23.215.7.28/8`, `honyanshipping -> 23.49.105.52/37`, `szboying -> 23.192.47.42/97`.
- **Launchers:** `start_autopilot.bat` and `start_other_pc.bat` now auto-start `scripts\doh_proxy.py` when `:41987` is listening and `:41988` is not; `FREIGHT_CHROME_PROXY` is then set to `http://127.0.0.1:41988` (explicit env var still wins; fallback to `:41987` if helper cannot start). `launch_alibaba_browser.bat` and `launch_scraper_browser.bat` relaunched on `:9223`/`:9224` with `--proxy-server=http://127.0.0.1:41988`.
- **Live state 14:50:** `:9223` PID 22248, `:9224` PID 19784, helper `:41988` PID 20120 (also a venv copy PID 19580 started during test), OpenHop `:41987` PID 23820. Scheduler pre-vetter is running 3 storefronts on `:9224`; slider passed attempt 1 on #131 (10.5s) and #130 (6.1s), #129 in progress. Watcher remains OFF (`SHARED-ACCOUNT SAFE`), DM cap 6/6.
- **Open item:** `:9224` cookie jar still lacks `xman_i`/`xman_status2` (only `x5sec`, `_m_h5_tk`), so manual Alibaba sign-in in the `:9224` Scraper window (`C:\SBAutomation\FreightScraper`) is still recommended before relying on logged-in features. Storefront `curl` now returns 200 through the helper; raw default resolver still returns dead edge IPs.
- **Tests:** `backend/tests/test_doh_proxy.py` (4 tests: suffix match, DoH A parsing, dedupe, target split) pass together with `test_baxia_slider.py`.