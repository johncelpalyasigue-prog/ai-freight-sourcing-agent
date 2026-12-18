---
title: Alibaba Auto-Chat Review - 2026-12-18
date: 2026-12-18
tags:
  - freight-agent
  - alibaba
  - autochat
  - review
  - obsidian
status: reviewed
---

# Alibaba Auto-Chat Review — 2026-12-18

Back to [[How It Works]] · Related: [[Alibaba Agent - How It Works]] · [[Session Log & Changelog - 2026-12-18]] · [[Live Run Findings & Fix Plan - 2026-12-18]] · [[Setup & Configuration]] · [[Gate Auto-Solver]]

> [!success] Verdict — okay now, works live; two things to improve
> Alibaba auto-chat is running clean: **6 DMs sent today (cap 6/6)**, the free slider autosolve cleared a real `:9223` gate mid-chat in **4.3 s**, already-messaged protection skipped 6 shared-account threads, and every send was confirmed + recorded in `messages`. **Improve:** (1) the inbox watcher is OFF, so replies to today's DMs are not being read into the DB; (2) the daily cap is pinned at 6 by the 3-day gate penalty from yesterday's *login* gate, even though slider gates now clear in ~5 s.

---

## 1. Live evidence today (2026-12-18 PHT)

| Time | Event | Detail |
|---|---|---|
| 09:32:26 → 09:33:18 | SENT LIVE #29 Shenzhen Fly International Logistics | outbound recorded (`messages` id 22) |
| 09:34:12 → 09:34:36 | #28 Tongzhi Logistics | SKIP `prior_outbound_bubbles(2)` — shared-account protection |
| 09:34:36 → 09:35:28 | SENT LIVE #27 Shenzhen Just Freight Forwarding | outbound recorded |
| 10:02:25 → 10:02:51 | #26 Shenzhen Bosheng | SKIP `prior_outbound_bubbles(4)` |
| 10:02:51 → 10:03:11 | #35 Shenzhen Honourocean | SKIP `prior_outbound_bubbles(2)` |
| 10:04:05 | SENT LIVE #34 Shenzhen Baoshihang International | outbound recorded |
| 10:12:26 → 10:13:15 | SENT LIVE #33 Yiwu Zongcheng International | outbound recorded |
| 10:14:26 → 10:15:19 | SENT LIVE #32 Shenzhen Hongyuexiang | outbound recorded |
| 10:32:26 → 10:33:28 | #54 Shenzhen Shunqi / #53 Shenzhen Senfeng / #52 Shenzhen Free Sea | SKIP `prior_outbound_bubbles(1/5/5)` |
| 10:36:40 | #61 Shenzhen Jihang | FAST-PATH: reused fresh pre-drafted opener from `:9224` prevetter |
| 10:36:56 → 10:37:00 | **Gate hit on `:9223`** | `Gate autosolve: trying local Baxia slider drag` → Slider **attempt 1/3, 256 px, 33.7 px overshoot, passed in 4.3 s** (fresh `x5sec`, gate cleared); zero 2Captcha spend |
| 10:37:41 | SENT LIVE #61 Shenzhen Jihang | outbound recorded (`messages` id 26) |
| 10:42:25 | Cap reached | `Daily Alibaba outreach cap reached (6/6).` — daily_sent `{"2026-12-18": 6}` |

**Totals in DB:** Alibaba outbound 11 messages / 10 forwarders (older 4 on Dec 15 + today's 6); Alibaba inbound 5 messages, **all from 2026-12-15** — nothing inbound recorded today. `last_reply_at` is null for all six suppliers contacted today (#61, #34, #33, #32, #29, #27).

## 2. What is working well

- **Gate autosolve inside chatter — live-proven.** `try_gate_autosolve()` in `scripts/alibaba_chatter.py` cleared the real `:9223` slider on the first slide (4.3 s) and the DM went out 41 s later. No pause, no Telegram alert, no 2Captcha spend.
- **Daily cap enforced before any browser work.** At 6/6 the 10:42 tick returned `daily_cap_reached` immediately.
- **Shared-account protection works.** 6 threads skipped because the browser already had outbound bubbles (`#54, #53, #52, #26, #35, #28`), each added to `contacted_ids` and marked `already_contacted` via API; no duplicate DM to a workmate-touched supplier.
- **Fast-path prevetter handoff works.** Prevetter pre-vetted #60/#63/#62/#61/#51 through its own gates (4.7–6.0 s each); chatter reused #61's fresh pre-drafted opener and marked the rest for the next slots.
- **Send confirmation is real.** `send_alibaba_composer_message()` must confirm delivery; only then `mark-assisted-sent` + `daily_sent` + `contacted_ids` update. Nothing logged `[FAILED SEND]` today.
- **Opener copy is clean and validated.** #61 got the 380-char pure-English boilerplate: lighting-fixtures lane, Baesa QC address, DDP terms, asks Air rate/kg + volumetric divisor, LCL rate/CBM, transit, China warehouse city or WhatsApp/WeChat.
- **Pacing between DMs** is 35–72 s (`human_alibaba_between_dm_break`), observed 1–2 min apart in the log.

## 3. What needs improvement (ranked)

### 3.1 Replies are dark — inbox watcher OFF (biggest gap)
- `app_settings.inbox_watcher_enabled = 0`; `alibaba_watcher.py` line ~370 exits with `[SHARED-ACCOUNT SAFE] Alibaba Inbox Watcher is OFF (protects workmate chats & unread badges)`.
- Consequence: replies to today's 6 DMs are **not read into SQLite**, no `last_reply_at`, no AI reply turn, no Telegram NEEDS_HUMAN ping. Last Alibaba inbound in DB is 2026-12-15. Chatter also skips the post-send `message.alibaba.com` visit because `watch_inbox` is false.
- Options: (a) flip Settings → Inbox Watcher on (it will mark/consume unread badges on the shared account); or (b) add a read-only reply poll that reads thread text without clearing unread or touching workmate chats; or (c) manual check of message center until decided.
- Priority: **high** — sending DMs without reading replies wastes the 6 DMs/day.

### 3.2 Daily cap pinned at 6 by the gate penalty
- `get_alibaba_warmup_daily_cap()` in `scripts/alibaba_ip_safety.py` returns `6` while `last_gate_hit_at` in `data/alibaba_freight_state.json` is within 3 days. That timestamp is `2026-12-17T09:47:53+00:00` — the **login-wall gate during profile enrich**, not a slider failure. So 6/day holds until **2026-12-20 09:47 UTC** even though sliders now auto-clear.
- Active-days ladder after that: 1 active day → 6; ≤3 → 8; >3 → 12.
- Options: soften the rule so a *successful autosolve* doesn't count as a gate hit (only failed pause does), or override now via `data/alibaba_freight_state.json`: `"daily_cap_override": 10` (or `"disable_warmup": true` → cap 30). Note `disable_warmup` check returns `daily_cap_override or 30`.
- Queue waiting: **12 eligible Alibaba suppliers** (5 READY: #51 Orange, #60 Golden Ant, #62 Aigocity, #63 Kaicheng, #67 Honour Ocean; 7 unvetted: #55–#58, #64–#66).

### 3.3 One-shot mode disables follow-ups
- `one_shot_outreach_only = 1` → `run_alibaba_followup()` logs `[ONE-SHOT MODE] Alibaba 4h follow-up disabled — zero follow-up messages allowed`. Deliberate safety; if follow-ups are wanted, toggle the setting off and the 4 h polite follow-up path (max 1 per supplier, `nudged_ids`) becomes active.

### 3.4 No LLM key — generic opener + fallback judge
- `[AI-JUDGE] (fallback_no_key)` keeps default order; `assisted-draft` falls back to the same validated template for every supplier. Works, but every opener is identical boilerplate. Add the LLM key in Settings for ranking/personalization when ready.

### 3.5 Minor
- Send latency: gate solved 10:37:00, DM confirmed 10:37:41 (41 s of composer typing/confirmation — normal for the human-style typing, not a bug).
- `state.contacted_ids` and DB `messages` stay in sync on success; on `ALREADY_MESSAGED` skips only `contacted_ids` + `already_contacted` API mark. Keep both paths in mind when deleting a lead manually.

## 4. Settings / state knobs

| Knob | Where | Current | Effect |
|---|---|---|---|
| `inbox_watcher_enabled` | `app_settings` / Settings UI | `0` | turns Alibaba inbox reply polling ON |
| `one_shot_outreach_only` | `app_settings` / Settings UI | `1` | disables 4h follow-ups when 1 |
| `daily_cap_override` | `data/alibaba_freight_state.json` | unset | overrides warmup cap (`30` if `disable_warmup`) |
| `disable_warmup` | `data/alibaba_freight_state.json` | unset | bypasses cap ladder |
| `last_gate_hit_at` | `data/alibaba_freight_state.json` | `2026-12-17T09:47:53Z` | triggers 6/day penalty for 3 days |
| `daily_sent` | `data/alibaba_freight_state.json` | `{"2026-12-18": 6}` | local-date keyed; resets at midnight PHT |
