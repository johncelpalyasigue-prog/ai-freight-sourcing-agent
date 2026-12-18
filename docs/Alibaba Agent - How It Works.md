---
title: Alibaba Agent - How It Works
date: 2026-12-18
tags:
  - freight-agent
  - alibaba
  - architecture
  - pipeline
  - operations
status: active
---

# Alibaba Agent — How It Works

Back to [[How It Works]] · Related: [[Parallel Scrape & Ready-to-Chat Pipeline Plan]] · [[Alibaba Air & LCL Optimization Plan]] · [[Live Run Findings & Fix Plan - 2026-12-18]] · [[Alibaba Auto-Chat Review - 2026-12-18]] · [[Full-Conversation Context Plan - Shared FB & Alibaba Account - 2026-12-18]] · [[State Machine & Scoring Rules]] · [[Setup & Configuration]] · [[Discovery & Outreach Workflow]]

> [!summary] One-Liner
> The Alibaba agent is a **two-browser pipeline**: a dedicated scraper/pre-vetter (`:9224`) quietly fills a `READY_TO_CHAT` queue in SQLite, while the logged-in chat browser (`:9223`) sends one human-paced opener per supplier and — only if the inbox watcher is enabled — reads replies, OCRs rate cards, and drafts/sends answers.

---

## 1. The Three Browsers (Never Mix Profiles)

| Port | Chrome Profile | Purpose | Lock / State |
|---|---|---|---|
| **:9224** | `C:\SBAutomation\FreightScraper` | Guest scraper + pre-vetter (search, storefront visit, contact scrape, `Chat now` check, pre-draft opener) | `data/scraper_browser.lock`, `data/alibaba_scraper_state.json` |
| **:9223** | `C:\SBAutomation\FreightAlibaba` | Logged-in Alibaba chat: openers, inbox watcher, follow-up, enrich | `data/alibaba_browser.lock`, `data/alibaba_freight_state.json` |
| **:9222** | `C:\SBAutomation\FreightFB` | Facebook only — completely separate lane | `data/fb_browser.lock` |

`alibaba_lock.py` and `scraper_lock.py` are **independent**, so `:9224` can scrape at the same second `:9223` is chatting. The health watchdog restarts both with the same dedicated profiles.

---

## 2. The Pipeline

```mermaid
flowchart LR
    subgraph S["Scraper / Pre-Vetter — :9224 (guest)"]
        H["1. Harvest Air + LCL<br/>Suppliers + Products tabs<br/>Verified · Trade Assurance · China hub"]
        V["2. Pre-Vet Storefront<br/>company_profile + /contactinfo<br/>WhatsApp · Viber · Phone · WeChat · Email"]
        C["3. Verify 'Chat now'<br/>Retire unreachable shops"]
        D["4. Pre-Draft unique opener<br/>Qwen 3.8 Flash"]
    end

    DB[("SQLite<br/>ready_to_chat = 1<br/>pre_drafted_opener<br/>chat_button_verified<br/>pre_vetted_at")]

    subgraph CH["Chat / Watcher — :9223 (logged in)"]
        A["alibaba_chatter.py<br/>Fast-path: open → type → send"]
        W["alibaba_watcher.py<br/>Unread-first · OCR rate cards<br/>State machine · AI Critic"]
        F["follow-up / enrich / idle"]
    end

    OUT["Dashboard Pipeline Bar<br/>Telegram @hc_freight_ph_bot<br/>Excel comparison"]

    H --> V --> C --> D --> DB
    DB --> A
    A --> W
    W --> OUT
    F --> OUT
```

### Stage 1 — Harvest (`alibaba_harvester.py`, `:9224`)

- Searches Alibaba **Suppliers** and **Products** tabs for China → Philippines **Airfreight + LCL Sea DDP** forwarders.
- Keeps the **50/50 Air + LCL** balance, strips FCL from `service_modes`.
- Canonicalizes every storefront to `https://<shop>.en.alibaba.com/company_profile.html` and dedupes by shop subdomain.
- Vetting signals: **Verified Supplier**, **Trade Assurance**, `>= 2 years`, `>= 4.2★`, `<= 4h` response, China hub (Guangzhou / Shenzhen / Yiwu / Foshan / Guangdong).
- Saves raw leads through `POST /api/forwarders`; scheduler runs it with `--max-leads 8`.
- On a verification gate it runs the **Gate Auto-Solver** first (see §3): local human-style Baxia NC slider drag → 2Captcha Alibaba CAPTCHA 2.0 token solve if configured → existing graduated pause + Telegram alert. Login walls are never auto-solved.

### Stage 2 — Pre-Vet & Buffer (`alibaba_prevetter.py`, `:9224`)

- Maintains a **10–30 lead `READY_TO_CHAT` buffer**, with at least **50% Air**.
- If `ready < 10` and unvetted `< 5` (or Air ready `< 5`), it first triggers a fresh harvest.
- Pre-vets up to **3 storefronts per tick** with **8–15s** polite pauses (shared-IP safety).
- For each lead:
  1. Opens `company_profile.html` + `/contactinfo.html`; saves WA / Viber / Phone / WeChat / Email.
  2. Verifies the live **`Chat now`** button. If unreachable → `chat_button_verified = False` and retired before `:9223` wastes a click.
  3. Calls `POST /api/forwarders/{id}/assisted-draft?channel=alibaba` to pre-generate a unique opener.
  4. Patches `ready_to_chat=True`, `pre_drafted_opener`, `pre_vetted_at`, `chat_button_verified=True`.

### Stage 3 — Fast-Path Outreach (`alibaba_chatter.py`, `:9223`)

- Picks `ready_to_chat=True` leads **first**, Air Freight prioritized.
- If the pre-draft is **≤ 24h old** and passes `validate_outbound_reply()`, it reuses it: **open storefront → `Chat now` → type → send** (no re-scrape, no Qwen wait).
- Otherwise it falls back to on-the-fly contact scrape + `assisted-draft`.
- Daily warm-up cap from `get_alibaba_warmup_daily_cap()`:
  - **6/day** after a recent gate or on day 1
  - **8/day** on days 2–3
  - **12/day** once warmed up
- Scheduler runs up to **3 DMs per 10-minute tick**.
- Every send passes the anti-repetition + sanity gate; `HC` and Chinese outbound are hard-rejected.

### Stage 4 — Inbox Watcher (`alibaba_watcher.py`, `:9223`)

> [!warning] Current Safe Default
> `inbox_watcher_enabled = False` by default. The watcher exits immediately and **does not open the inbox** — this protects a workmate's shared account and unread badges. The auto-reply/OCR flow below only runs when this is enabled.

When enabled:

- Runs every **3 minutes** (scheduler `--max-replies 20`), with `15–95s` anti-bot jitter.
- Scans **Unread first**, maps threads to SQLite, ignores unrelated chats.
- Downloads image / PDF / Excel / Alibaba Quote Card attachments, SHA-256 dedupes them, and posts to `POST /api/forwarders/{id}/paste-reply`.
- Qwen 3.8 Flash extracts rates, transit days, DDP terms, warehouses, and contacts; the state machine merges only new facts.
- If `one_shot_outreach_only = False`: drafts a reply, runs the **2nd-pass AI Critic**, then sends or auto-holds for human review.
- If `one_shot_outreach_only = True`: replies are **parsed read-only** — zero second message.

### Stage 5 — Follow-up / Enrich / Idle

- `alibaba_chatter.py --followup-one`: at most **1** polite follow-up after `>= 4h` silence — **disabled while one-shot mode is on**.
- `--enrich-one`: revisits a lead to capture missing contacts/rates.
- `idle_worker.py`: when the inbox is quiet, sends at most **1** cold DM (25m cooldown) or refills searches; it never blocks `:9223` with harvesting.

---

## 3. Shared-IP Safety (`alibaba_ip_safety.py`)

Both `:9223` and `:9224` use **one public IP**, so a CAPTCHA on one can trigger the other.

| Event | Scraper `:9224` | Chat `:9223` |
|---|---|---|
| Any gate hit | **20-minute shared quiet window** for both ports | **20-minute shared quiet window** for both ports |
| Slider CAPTCHA | Pause **2h → 4h → 6h** (graduated) | Pause **2h → 4h → 8h** (graduated) |
| Login wall | — | Pause **12h** + manual verification alert |

- State lives in `data/alibaba_ip_gate.json`.
- Alerts explicitly say both ports share one IP and that the other side is cooling down.
- **Gate Auto-Solver (runs before any pause):** every gate-hit site in harvester / chatter / prevetter / watcher calls `try_gate_autosolve()` (`scripts/twocaptcha_solver.py`):
  1. **Local Baxia NC slider drag — free, default first, zero 2Captcha spend.** `scripts/baxia_slider.py` finds `#nc_1_n1z` / `#nc_1_n1t` (main frame or child iframe). Motion follows the measured live parameters: pointer enters from lower-left (15–30 px left, 8–22 px below) and walks to the knob centre over 6–12 steps; 80–200 ms hover, press, 80–200 ms hold; power ease-out drag over 18–35 steps (4–15 ms each, accel 1.3–2.2, Y sine jitter 1–3.5 px) to an overshoot of **1.02–1.15×** the travel; slow pull-back over 6–12 steps (50–150 ms each) to exact `track.right − knob.right`; 20–80 ms settle, then release. Success is judged by a **new non-empty `x5sec` cookie** issued after the drag (fresh cookie = clearance); the function then waits for the punish page to leave and reloads once if it hasn't. Rejections click the widget's own refresh control (scanning all frames; max 3 attempts) and wait for the knob to return to origin — no page reload on failure. Offline Playwright mock verification: passed attempt 1, 258 px travel, fresh cookie, gate cleared. **Live verification (real `:9224` gate, 2026-12-18 10:25 PHT): hit the real `CAPTCHA Verification` page (knob 42×30 at (812, 590), track 300×34 at (810, 588), main frame, no `x5sec` before) → attempt 1/3, 256 px travel, 37.3 px overshoot, passed in 6.0 s, fresh 194-char `x5sec@www.alibaba.com`, gate cleared and page moved to `/search/page?...`; before/after shots in `data/debug_shots/live_slider_before/after_20261218_102130.png`.**
  2. **2Captcha Alibaba CAPTCHA 2.0 fallback — only if the local slide fails and a key is configured.** `scripts/twocaptcha_solver.py` extracts `sceneId` / `prefix` / `requestInfo`, posts `AlibabaTaskProxyless` to backend `POST /api/twocaptcha/solve`, injects `solution.data.tokens` into `captchaVerifyCallback` / `input[name="captchaVerifyParam"]`, then waits for the gate signal to clear. The API key stays server-side in `AppSettings` (`.env`: `TWOCAPTCHA_API_KEY`, `TWOCAPTCHA_ENABLED`; Settings → **2Captcha Auto-Solver (Alibaba CAPTCHA 2.0)** panel; `POST /api/settings/test-twocaptcha`). Live balance check: `$5.00`.
  3. **Any failure falls back to the existing pause** — missing/disabled key, unsupported gate, 2Captcha error or timeout, rejected tokens, or gate still visible → `apply_gate_pause_to_state()` graduated pause + shared-IP cooldown + Telegram alert.
- **Login walls (`kind == "login"`) are never auto-solved** — they still pause `:9223` for 12h with the manual verification alert.

---

## 4. Schedule (Built-in Scheduler)

| Job | Interval | Worker | Port |
|---|---|---|---|
| `freight-alibaba-harvest` | Every 20 min | `alibaba_harvester.py --max-leads 8` | `:9224` |
| `freight-alibaba-prevetter` | Every 10 min | `alibaba_prevetter.py --max-prep 5` (clamped to 3) | `:9224` |
| `freight-alibaba-autochat` | Every 10 min | `alibaba_chatter.py --max-dms 3` | `:9223` |
| `freight-alibaba-watcher` | Every 3 min | `alibaba_watcher.py --max-replies 20` | `:9223` |
| `freight-health-watchdog` | Every 15 min | Restart `:8000`, `:9222`, `:9223`, `:9224` | — |
| Hermes crons | Fixed PHT times | Same workers, `--no-agent` (0 tokens) | — |

---

## 5. Data & Visibility

- **SQLite fields:** `ready_to_chat`, `pre_drafted_opener`, `pre_vetted_at`, `chat_button_verified`, plus normal `Forwarder` / `Quote` / `Message` rows.
- **API:** `GET /api/discovery/pipeline-status` returns scraper/chat/FB health, ready count, Air/LCL split, unvetted count, lock owners, and `needs_refill`.
- **Dashboard:** Parallel Pipeline Bar shows `:9224` online/busy + queue meter `X / 10–30`, `:9223` chat status, and a **Refill Ready Queue Now** button.
- **Telegram:** new leads, sent DMs, gate pauses, Step-4 completion, critic holds, and daily digest.
- **Logs:** `data/alibaba_live.log`; failure screenshots/traces in `data/debug_shots/`.
- **Excel:** color-coded Air/LCL comparison for the boss.

---

## 6. Current Live Mode (as of 2026-12-18)

| Setting | Value | Meaning |
|---|---|---|
| `alibaba_enabled` | `1` | Alibaba lane active |
| `automation_paused` | `0` | Not globally paused |
| `one_shot_outreach_only` | `1` | **One opener per lead only** — no follow-ups, no auto-replies |
| `inbox_watcher_enabled` | `0` | **Inbox watcher off** — protects shared/workmate chats |
| Active hours | `9–20` PHT | Outreach only inside this window |

> [!note] To enable full auto-reply mode
> Set `one_shot_outreach_only = 0` and `inbox_watcher_enabled = 1` in Settings. Do this only if the Alibaba account is exclusively ours; otherwise the watcher may open unread workmate threads. The OCR / state machine / AI Critic code is already wired and will activate automatically.

---

## 7. Key Files

- `scripts/alibaba_harvester.py` — search, vetting, dedupe, gate detection
- `scripts/alibaba_prevetter.py` — 10–30 buffer, contact scrape, `Chat now` verification, pre-draft
- `scripts/alibaba_chatter.py` — fast-path outreach, follow-up, enrich
- `scripts/alibaba_watcher.py` — inbox scan, attachment OCR, state machine, AI Critic
- `scripts/alibaba_human.py` — human typing/clicking/dwell, CDP recovery, storefront contact scrape
- `scripts/alibaba_ip_safety.py` — shared-IP cooldown and graduated pauses
- `scripts/baxia_slider.py` — free local human-style Baxia NC slider solver (approach + eased drag + overshoot + pullback, fresh `x5sec` check)
- `scripts/twocaptcha_solver.py` — gate autosolve orchestrator (local slider first, 2Captcha CAPTCHA 2.0 token fallback)
- `backend/app/services/twocaptcha.py` — async 2Captcha API v2 client (`getBalance`, `createTask`, `getTaskResult`, timeout)
- `backend/app/api/settings.py` — `POST /api/settings/test-twocaptcha`, `POST /api/twocaptcha/solve`
- `scripts/alibaba_lock.py` / `scripts/scraper_lock.py` — per-port PID locks
- `backend/app/api/discovery.py` — pipeline status + pre-vetter trigger
- `backend/app/services/state_machine.py` — quote parsing, Step 4, scoring
- `docs/Parallel Scrape & Ready-to-Chat Pipeline Plan.md` — design decisions
