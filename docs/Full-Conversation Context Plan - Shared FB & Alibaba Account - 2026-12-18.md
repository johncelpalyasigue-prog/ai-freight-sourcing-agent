---
title: Full-Conversation Context Plan (Shared FB & Alibaba Account)
date: 2026-12-18
tags:
  - freight-agent
  - conversation-context
  - alibaba
  - facebook
  - shared-account
  - ai-agent
  - plan
status: proposed
---

# Full-Conversation Context Plan — Shared FB & Alibaba Account

Back to [[How It Works]] · Related: [[Alibaba Agent - How It Works]] · [[Alibaba Auto-Chat Review - 2026-12-18]] · [[Facebook Lane & Export Review - 2026-12-18]] · [[Parallel Scrape & Ready-to-Chat Pipeline Plan]] · [[Setup & Configuration]] · [[Session Log & Changelog - 2026-12-18]]

> [!info] Goal
> Give the AI drafter / reviewer the **whole conversation** on Facebook and Alibaba — including messages written by the workmate on the shared account — **without** clearing unread badges, marking workmate chats as read, or auto-replying on threads a human is handling.

> [!warning] Why it doesn't work today (code-verified)
> 1. **Only the last 4 messages reach the AI.** `generate_assisted_draft()` loads `limit(4)` (`state_machine.py:808-818`), and the prompt only renders `history[-4:]` with each line cut to 320 chars (`llm_client.py:600-605`).
> 2. **Workmate messages are invisible to the agent.** Both platforms use one shared login, so every outbound bubble appears as "You" / right-side (`fb_messenger_watcher.py:151-155`). Only messages our bot logged in SQLite exist; workmate replies/quotes are not captured, or worse are mistaken for ours.
> 3. **Inbox watchers are OFF** (`inbox_watcher_enabled = 0`) — they exit before opening anything (`fb_messenger_watcher.py:407-409`, `alibaba_watcher.py:370-372`). Opening a thread in the UI marks it read/seen and clears the unread badge the workmate relies on.
> 4. **Even with a watcher ON, one-shot mode blocks replies:** `one_shot_outreach_only = 1` → parses inbound read-only and sends zero auto-replies (`fb_messenger_watcher.py:825-829`, `alibaba_watcher.py:771-774`).
> 5. **The browser transcript is never stored whole.** FB reads only the last 14 bubbles (`fb_messenger_watcher.py:238`); Alibaba saves only the newest inbound burst (`alibaba_watcher.py:670`). Alibaba thread mapping (`cid_to_fwd`) lives only in `data/alibaba_freight_state.json`, not in SQLite.

> [!warning] Account risk verdict (Facebook / Alibaba) — low, not zero; passive capture first
> - **Passive CDP network capture:** **~zero new account risk** — only listens to responses the browser already gets; sends no requests, opens no threads.
> - **Read-only internal queries (GraphQL / TradeManager API) from the logged-in tab:** **low risk, not zero** — same session and read queries the web UI uses, but non-UI request timing/volume can trip rate limits or a checkpoint if unthrottled. Shared account → any restriction hits the workmate too.
> - **UI watcher ON:** low ban risk (same UI actions as the existing bot), but clears the workmate's unread badges — rejected on **operational**, not account, grounds.
> - **Dedicated bot account / profile:** isolates the workmate's FB account completely if a Page role or Alibaba sub-account with inbox access exists; the new account carries its own warm-up risk.
> - **Plan order updated:** Phase 2A = passive capture only (zero new requests); Phase 2B = throttled read-only probe with hard caps + kill switch; never copy cookies outside the browser, never run on a new IP/profile.

---

## 0. Account Risk Assessment — Facebook & Alibaba

### 0.1 Risk by option

| Option | New requests sent to platform? | What can trigger a flag / restriction | Relative account risk |
|---|---|---|---|
| **C. Passive CDP network capture** on `:9222` / `:9223` | **No** — reads response bodies the browser already received | Only our own attach wrapper misbehaving (navigation/reload). No clicks, no fetches, no typing | **~Zero incremental** (local CDP listen only) |
| **B. Read-only query** in logged-in tab (FB GraphQL / Alibaba TradeManager read endpoints) | Yes — query-only calls with session cookies | Non-UI request cadence, burst volume, repeated errors/retries, expired query hashes retried aggressively; platform rate-limit or checkpoint | **Low with hard caps**, medium if unbounded/polled fast |
| **A. UI watcher ON** (current `fb_messenger_watcher.py` / `alibaba_watcher.py`) | Yes — opens threads, reads, (when one-shot=0) types/sends | Same automation surface the bot already uses; no extra mechanism, but messages sent = spam-report/collision surface | **Low–existing baseline**; operational risk to shared inbox is **high** |
| **D. Dedicated bot account / FB Page inbox role / Alibaba sub-account** | Yes, under separate identity | Warm-up risk on the new account only; workmate's personal account untouched | **Isolates risk** (best if available) |
| **E. Manual export / copy-paste** | No | None | **Zero** |

### 0.2 Shared-account multiplier

- One checkpoint, temporary action block, or feature limit on the shared FB login hits **both** the automation and the workmate. Risk tolerance is therefore lower than for a solo bot account.
- The FB account on `:9222` and Alibaba account on `:9223` **already run daily Playwright UI automation** (harvester, chatter, watcher when enabled) from the same Chrome profile and IP. The marginal risk added by **passive capture is effectively zero**; the marginal risk added by **low-volume read-only queries** is small but real.
- **Never** export/copy session cookies into a standalone script, separate browser profile, or different IP/VPS — that changes the login fingerprint and is far riskier than throttled in-tab reads. Stay inside the existing logged-in browser session.
- No sending, reacting, typing, mark-read, or thread-open actions in sync. Sends remain exclusively bot-owned thread replies under the existing guards.

### 0.3 Hard limits for the Phase 2B query path (non-negotiable)

- **Phase 2A passive capture ships first** — no new requests; if it proves enough coverage over a few days, skip 2B entirely.
- Phase 2B probe: **1 bot-owned thread**, manual run, unread snapshot before/after, recorded raw request/response.
- Steady-state caps: **≤5 threads per 10–15 min**, sequential requests only, **3–5 s spacing**, max 50 messages/thread on backfill, no parallel fetches, no retry storm.
- **Auto-disable + Telegram alert on any of:** HTTP 429 / 368, checkpoint or security prompt, login redirect, any unread-count delta, 3 consecutive errors, query-hash failure. Do not brute-force rotated FB query doc_ids — fall back to passive capture.
- Alibaba read calls can trigger the same Baxia slider gate the scraper already hits; every gate adds a risk signal, so Alibaba stays **passive-first** and any query polling is capped below harvester cadence.
- Kill switch `conversation_sync_enabled` default **OFF**; sync job holds its own lock and never navigates/reloads the active workmate tab.

---

## 1. Target Architecture — Read-Only Sync → Full Thread Store → AI Context Builder

```mermaid
flowchart LR
    subgraph SHARED["Shared account (workmate + bot)"]
        FB["FB Messenger :9222"]
        ALI["Alibaba TradeManager :9223"]
    end

    FB -->|"in-page fetch / GraphQL query\n(never opens thread UI)"| SYNC["Read-only Thread Sync\nscripts/thread_sync.py"]
    ALI -->|"TradeManager read endpoints /\npassive CDP network capture"| SYNC

    SYNC -->|"unread snapshot == unread snapshot\nguard: abort + alert on change"| DB[("SQLite\nconversation_threads\n+ messages\nsender_kind: supplier | bot | human")]

    DB --> CTX["get_thread_context()\nfull transcript + facts summary\nlabels: SUPPLIER / US-BOT / US-WORKMATE"]
    CTX --> DRAFT["assisted-draft\nreview-draft\nAI judge"]
    CTX --> POLICY{"Thread owner?"}
    POLICY -->|"bot_owned"| SEND["Watcher / auto-reply allowed\n(only when one_shot=0)"]
    POLICY -->|"human_owned"| HOLD["Draft only + Telegram ping\nbot stands down"]
```

**One sentence:** sync the shared inbox **read-only** into SQLite, tag each message as supplier / bot / workmate, and build the prompt from the **entire thread** instead of the last 4 DB rows.

---

## 2. Data Model — additive schema

### 2.1 `messages` — add columns (keep existing rows untouched)

| Column | Purpose |
|---|---|
| `external_id TEXT NULL` | Platform message id / bubble hash for dedupe across sync runs |
| `sender_kind VARCHAR(20) DEFAULT 'supplier'` | `supplier` · `bot` · `human` (workmate) · `system` |
| `source VARCHAR(20) DEFAULT 'app'` | `bot_send` · `oneshot_chatter` · `watcher_parse` · `thread_sync` · `passive_capture` |
| `sent_at DATETIME NULL` | Platform timestamp when available; sort key (fallback `created_at`) |
| `content_hash VARCHAR(64) NULL` | `sha256(channel|thread_id|sender_kind|normalized_body|sent_at bucket)` — idempotent sync |
| Index | `(forwarder_id, channel, sent_at)` |

### 2.2 New `conversation_threads`

| Column | Purpose |
|---|---|
| `id` | PK |
| `forwarder_id` FK nullable | Lead link; nullable for auto-captured unknown inbound |
| `channel` | `facebook` · `alibaba` |
| `external_thread_id` | FB numeric thread id / Alibaba `cid` |
| `display_name` | Thread header seen in browser |
| `owner_state` | `bot_owned` · `human_owned` · `unassigned` |
| `last_message_at`, `last_synced_at` | Recency + incremental cursor |
| `sync_cursor_json` | Oldest/newest fetched ids for next page |
| `last_unread_snapshot_json` | Guard proof: unread counts before/after each sync |
| Unique | `(channel, external_thread_id)` |

**Migration:** move `forwarders.fb_thread_id` and `data/alibaba_freight_state.json → cid_to_fwd` into `conversation_threads`; keep old fields mirroring for compatibility. Backfill existing `messages`: script-sent outbound → `sender_kind='bot'`; inbound → `supplier`.

---

## 3. Context Builder — `get_thread_context(forwarder_id, channel)`

New `backend/app/services/conversation_context.py`; used by `generate_assisted_draft`, `review_outbound_draft` and the chat prompts.

1. **Fetch full history** for the thread (all `sender_kind` values), ordered by `sent_at` / `created_at`, deduped by `external_id` / `content_hash`.
2. **Label every line:**
   - `[SUPPLIER — 2026-12-18 10:37] ...`
   - `[US · BOT — 2026-12-18 10:37] ...`
   - `[US · WORKMATE — 2026-12-18 10:41] ...`
   - `[SYSTEM] ...`
3. **Token budget:** no hard 4-message cutoff. Concrete rule: always include latest inbound + last 20 messages full (≤1,500 chars each); keep first 4 messages (initial ask / first rates); messages in between collapse into a deterministic **Thread Facts** block:
   - rates quoted (Air/kg, LCL/CBM, currency, transit days, warehouse addresses)
   - what we already told them (cargo facts, destination, payment/PHP 7,000 CBM target)
   - questions already asked **by bot or workmate** (so AI never re-asks)
   - commitments/promises made by workmate (AI must not contradict)
   - colleague handoff names
4. **Anti-repetition gate** (`check_message_uniqueness` + `recent_outbound`) compares against bot **and** workmate outbound lines too.
5. **Reviewer (`chat_reviewer.py`)** gets the transcript + Thread Facts, not only `latest_inbound`: catches contradiction with something the workmate already promised.
6. **Prompt rule added:** *"Continue the existing thread. Never repeat a question already asked by US (bot or workmate). Never contradict a rate, term or promise made by WORKMATE; build on it. If workmate already answered the supplier's last question, do not answer it again."*
7. New read endpoint `GET /api/forwarders/{id}/conversation?channel=` returns the stored transcript + owner_state for dashboard / debugging.

---

## 4. Shared-Account Ingestion — options and the safe route

| Option | Sees workmate msgs | Touches unread / read receipts | Coverage | Verdict |
|---|---|---|---|---|
| A. Turn current UI watcher ON (`inbox_watcher_enabled=1`) | Yes | **Yes** — opening threads marks read/seen and clears unread badges | Full | **No** for shared account unless workmate accepts losing unread cues |
| B. **Read-only API sync** via logged-in CDP tab: in-page `fetch()` / GraphQL query with existing session; never navigate/click threads; never call read-receipt mutations | Yes | No — if query-only, verified by unread snapshot before/after | Full, incremental | **Recommended** |
| C. **Passive CDP network capture** on `:9222`/`:9223`: record thread-message responses as browser/workmate opens conversations | Yes | No — zero extra actions | Partial at first, grows over time | **Complement / fallback** |
| D. Dedicated bot account / separate browser profile (FB Page role or Alibaba sub-account with shared inbox) | Only what account can see | No shared unread impact | Good if platform supports sub-account inbox | **Long-term option** |
| E. Manual forward/export of thread | Yes | No | One thread at a time | Fallback only |

### 4.1 Recommended: C (passive) first, then B (throttled read-only) — with a hard safety guard

- **Phase 2A — passive capture only:** attach CDP listeners on the active `:9222`/`:9223` tabs and store thread-message responses as the browser/workmate opens conversations. Sends **zero** new requests, clicks nothing, opens nothing, needs no endpoint reverse-engineering. Coverage starts partial and grows as threads are opened; backfill for untouched tracked threads can stay manual until 2B is approved.
- **Phase 2B — read-only query path (only if passive coverage is not enough):**
- **Thread fetch:** query messages by `external_thread_id` / `cid` only, bounded per run (e.g. max 10 threads, 50 messages each, cursor in `conversation_threads.sync_cursor_json`). Backfill old → new; then incremental.
- **Do not guess endpoints:** Phase 2 starts with a monitored capture session on a **bot-owned** test thread to record the exact request names/shapes. Until captured, those names are `FILL: verify live`.
- **Guardrails, all mandatory:**
  1. **Allowlist only tracked threads** (forwarders + known inbound suppliers). Never touch personal/workmate chats.
  2. **Unread snapshot before and after** each run (per-thread `unread` + total badge count). Any delta → abort sync, write Telegram alert, disable job, keep logs.
  3. **Never send UI clicks, navigation to a thread URL, typing, or mouse movement**; no `markRead` / `seen` / `typing` / `MARK_CONVERSATION_READ` mutations. Wrapper only permits GETs plus explicit query-name allowlist for GraphQL POSTs.
  4. **Dedicated background tab + sync lock**, never reuse the workmate's active foreground tab; skip when scraper lock busy.
  5. **Kill switch:** `conversation_sync_enabled` setting default **false**; job no-ops when off; auto-disable after 3 consecutive failures or one unread delta.
  6. **Owners vs pipeline risk:** sync writes only to local SQLite — never triggers sends itself.

### 4.2 Workmate message classification (the key trick)

Same account ⇒ every sent bubble is right-aligned / "You". The browser cannot tell bot from workmate by bubble side, so classify by reconciliation:

1. Outbound bubble matches a bot send logged in `messages` (`sender_kind='bot'`, body prefix + timestamp window) → bot.
2. Outbound bubble **not** in our bot log → **`human` (workmate)**, saved as `[US · WORKMATE]` with `source='thread_sync'`.
3. Inbound bubble from supplier side → `supplier`.
4. No match in either → keep raw; thread marked `human_owned` until reviewed.

This also feeds the existing scroll-guards: `ALREADY_MESSAGED_IN_BROWSER` (`alibaba_chatter.py`) and FB's prior-bubble check stay as they are, now backed by a real sender label.

---

## 5. Shared-Account Ownership & Reply Policy

| Thread state | Trigger | AI behaviour |
|---|---|---|
| `bot_owned` | Opened by bot; no `human` messages; latest inbound needs answer | Full transcript context; auto-reply **only** if `one_shot_outreach_only = 0` and automation enabled; otherwise draft/parse only |
| `human_owned` | Any `human` (workmate) message present in synced transcript | **Never auto-send, never open thread UI** (avoids read receipts/collision). Draft optional; Telegram: "workmate replied — bot standing down." Stays paused until manual re-enable |
| `unassigned` | Unknown inbound / unmatched sender | Capture only; no auto-reply; existing inbound lead gate decides whether to create forwarder |

- **Human-takeover check** runs on every context build: if a new `human` outbound landed after the bot's last message, abort the pending auto-reply and log `[WORKMATE_TOOK_OVER] {company}`.
- **Workmate commitments** are treated as firm facts by the AI (prices, ETAs, payment terms) — the AI never undercuts/contradicts them.

---

## 6. Phased Plan

### Phase 1 — Schema + full-thread context builder (no browser risk)

Files: `backend/app/models.py`, `database.py`, `schemas.py`, `serializers.py`, new `backend/app/services/conversation_context.py`, `state_machine.py`, `llm_client.py`, `chat_reviewer.py`, `api/forwarders.py`; scripts `fb_auto_chatter.py`, `alibaba_chatter.py`, `alibaba_watcher.py`, `fb_messenger_watcher.py` (write `sender_kind='bot'` / `source` on send).

- [ ] Add columns + `conversation_threads`; migrate SQLite safely (additive, defaults).
- [ ] Backfill existing messages; migrate `fb_thread_id` + `cid_to_fwd`.
- [ ] Build `get_thread_context()` with labels, budget, Thread Facts, dedupe.
- [ ] Replace `limit(4)` in `generate_assisted_draft`; pass full history into `generate_unique_reply_with_meta`; update `chat_reviewer` inputs.
- [ ] Tests: 30-message synthetic thread renders full context; >4 messages visible; workmate question blocks duplicate; workmate promise blocks contradiction; budget truncation keeps first 4 + last 20 + facts.
- **Done when:** `GET /api/forwarders/{id}/conversation` returns labeled transcript and assisted-draft prompt includes the whole thread for a synthetic fixture; all existing tests pass.

### Phase 2 — Read-only thread sync (prove safety before scheduling)

Files: new `scripts/thread_sync.py` (+ `scripts/fb_thread_reader.py` / `scripts/alibaba_thread_reader.py` if split), `backend/app/api/sync.py` or route under forwarders, `config.py` / `app_settings` flag `conversation_sync_enabled`, `cloud_scheduler.py` job (disabled by default).

- [ ] **2A (zero new requests):** passive CDP network capture on `:9222`/`:9223` only — attach response listener, no `goto`, no `reload`, no fetch; parse thread-message responses into `conversation_threads`/`messages`; sync lock + kill switch.
- [ ] **2B (only if 2A coverage insufficient, after approval):** one-time monitored capture of exact FB GraphQL / Alibaba read endpoints (bot-owned test thread; record request names, variables, response shape; `FILL: verify live` until then).
- [ ] Implement `--probe-thread <forwarder_id> --channel` CLI: fetch one thread read-only, store messages, print unread snapshot before/after, exit non-zero on any delta.
- [ ] Unread guard + kill switch + allowlist + sync lock + cursor/backfill caps + account-risk caps from section 0.3 (429/368/checkpoint auto-disable, 3–5 s spacing, ≤5 threads / 10–15 min).
- [ ] Run probe on one bot-owned FB thread, then one Alibaba thread; confirm workmate sees unread badges untouched.
- [ ] Backfill tracked threads (≤50 messages each), then incremental every 10–15 min as separate job (passive capture can run continuously while browser is open).
- **Done when:** passive capture stores full thread from a normally opened conversation with correct `supplier` / `bot` / `human` labels and zero new network requests; if 2B is approved, live probe passes with unread counts unchanged, no UI navigation, kill switch verified, scheduler job stays off until manually enabled.

### Phase 3 — Ownership policy + AI wiring

Files: `scripts/thread_sync.py`, `scripts/fb_messenger_watcher.py`, `scripts/alibaba_watcher.py`, `state_machine.py`, `llm_client.py`, Telegram alert helper, UI optional.

- [ ] Compute `owner_state` from synced messages; persist; show in dashboard/API.
- [ ] Auto-reply only when `owner_state == bot_owned`; add takeover check right before send.
- [ ] Wire `get_thread_context` into watcher reply path (when `one_shot_outreach_only=0`), judge, review-draft.
- [ ] Telegram alert on `human_owned` transition; no auto-send on human threads.
- [ ] Tests: workmate message in bot thread → next run aborts auto-send; assisted-draft references workmate line; no browser open for human-owned thread.
- **Done when:** synthetic shared-account scenario passes end-to-end offline; one live bot-owned thread gets a context-aware reply; human-owned thread is draft-only.

### Phase 4 — If read-only API sync breaks or is rejected

- [ ] Switch to dedicated bot account / browser profile (FB Page inbox role or Alibaba sub-account with shared company inbox) — `conversation_threads`/`get_thread_context` stay identical; only adapter changes.
- Keep manual export fallback.

---

## 7. Decisions Needed Before Phase 2

| Question | Recommended |
|---|---|
| Platform first? | **Passive capture both lanes first (2A)**; if query path is needed, **Facebook first** (GraphQL read path verifiable quickly), then Alibaba TradeManager endpoints |
| Risk tolerance for the shared FB account? | Passive capture = ~zero new risk. Query path only with section 0.3 caps + kill switch; if zero tolerance, stay passive/manual or use dedicated account (Option D) |
| Can workmate tolerate threads marked read? | If yes, watcher-ON is simpler; if no — this plan's read-only sync |
| Auto-reply on `bot_owned` threads? | Only if `one_shot_outreach_only` is turned OFF; otherwise full context is for parsing/drafts only |
| Auto-capture unknown inbound threads via sync? | Keep existing strict lead gate; allowlist tracked forwarders first |

## 8. Explicit Non-Goals / Do Not Do

- **Do not flip `inbox_watcher_enabled` on** against the shared account before the read-only path is proven — it clears unread badges and consumes the workmate's inbox.
- Do not scrape personal chats; only tracked forwarder/supplier threads.
- Do not let the AI auto-reply on any thread with a workmate message.
- Do not rely on a fixed 4-message window or body-prefix-only matching once sync lands; use `external_id` / `content_hash` + sender reconciliation.
