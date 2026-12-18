---
title: Facebook Air & LCL Optimization Plan
date: 2026-12-17
tags:
  - freight-agent
  - facebook
  - messenger
  - airfreight
  - lcl
  - flight-recorder
  - quality-audit
  - plan
status: completed
---

# Facebook Human-Grade Air & LCL Agent Optimization Plan

Back to [[How It Works]] · Related: [[Discovery & Outreach Workflow]] · [[Alibaba Air & LCL Optimization Plan]] · [[State Machine & Scoring Rules]] · [[Flight Recorder Log]] · [[Learned Playbook]] · [[Full-Conversation Context Plan - Shared FB & Alibaba Account - 2026-12-18]]

> [!note] Scope update shipped (`2026-12-18`) — Facebook lane widened, Alibaba unchanged
> The strict Facebook Air + LCL-only stripping recorded here is superseded on the **Facebook lane** by [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]] — Phases 1–4 code + unit tests shipped (`air`, `lcl`, `fcl` on FB; ACL = Air + LCL; photo rate-card OCR; stealth guard + probe; static click gate). Alibaba lane stays strict Air + LCL (`strip_fcl_modes`; `detect_air_lcl_modes(..., include_fcl=False)`). Live `:9222` verification/rollout remains `FILL: verify live`; full changelog in [[Session Log & Changelog - 2026-12-18]] §13.

> [!info] Live Baseline Audit (`2026-12-17 14:50 PHT`)
> - **FB Account Health (`:9222`):** `facebook.com/account_status/` = **"Your account looks good!"** (zero restrictions, Messenger composer healthy).
> - **Confirmed Live Bugs from `data/fb_harvester_live.log`:**
>   1. **Off-Topic Pages & Junk Groups:** `fb_group_harvester.py:396` matches any page containing `"air"` → saved `#109 菲拉格慕(广州机场国际出发大厅)` (Guangzhou Airport Duty Free Store), and still scans irrelevant groups (`Guangzhou Travel Guide`, `China Travel for Dummies`, `Filipinos in China`, `MURANG SEWING MACHINE Philippines`).
>   2. **Missing High-Yield FB Sources:** Only checks Groups + Business Pages — does NOT yet search **`facebook.com/search/posts/`** (live rate-card posts with `PHP/CBM` & `PHP/kg` + WA/Viber) or **`facebook.com/ads/library/`** (active paying China→PH forwarders).
>   3. **Pagination Blindness:** `fb_group_harvester.py:293` loads `/api/forwarders` (default `limit=100`) and `fb_auto_chatter.py:647` loads `limit=200` — misses older forwarders for dedupe & targeting.
>   4. **Infinite Loop on Duplicates & Rejects:** `#84 Kute` is picked #1 every 10 mins and hits `[DUPLICATE GUARD] Skipping #84: duplicate_of_83` without being retired (`fb_auto_chatter.py:735-740`). Non-PH rejects like `Door to Door Shipping Agent in China` (`china to europe`) only set `fb_verified_freight=False` instead of marking `DISQUALIFIED_HARD`.
>   5. **Dead `"Facebook user"` Messenger Threads Looping Every 3 Mins:** `#97 Guangzhou JL Logistics` (`thread=115234508201529`) and `#82 广州泽优国际xuying` (`thread=439469825926265`) fail `header_not_hydrated(Facebook user | Facebook user)` on every single watcher tick.
>   6. **Missing Parity with Upgraded Alibaba Agent:** `fb_messenger_watcher.py` lacks the **2nd-Pass Pre-Send AI Critic (`/review-draft`) + Auto-Hold + Real-Time Telegram Transcript Mirror** and **Flight Recorder** hooks; `fb_auto_chatter.py:718` still runs `12–18s` `human_warmup_browse` and still has legacy public comment fallback (`STAGE1_COMMENT_VARIANTS` with FCL).

---

## 1. Agreed Architecture (`/grill-me` Finalized Decisions)

| Pillar | Agreed Behavior |
|---|---|
| **1. Lane Scope** | **Air Freight + LCL Sea Freight ONLY** (strict parity with Alibaba & Excel — zero FCL/20ft/40ft scraping or outreach). |
| **2. FB Discovery & Vetting** | **Full 4-Source Discovery + Strict Vetting:** (a) Freight-only **FB Groups**, (b) **FB Business Pages**, (c) **FB Search Posts (`search/posts`)** for live rate cards & WA/Viber, and (d) **FB Ad Library (`ads/library`)** for active paying China→PH forwarders. Auto-block travel/duty-free/sewing/expat groups & non-PH pages (`DISQUALIFIED_HARD`), and skip dead pages (`>90 days` since last post). |
| **3. Contact Capture & No-Message Pages** | **Deep Page/Post Contact & Rate Extraction + WhatsApp Handoff (Zero Public Comments):** On every FB page visit, extract **WhatsApp (`Send WhatsApp` CTA + `wa.me` + text), Viber, Phone (`+63`/`+86`), Email, WeChat, and Posted Rates** from About/Intro + Pinned/Recent Posts. If `NO_MESSAGE_BUTTON` / `NON_FRIEND_RESTRICTED`, save contacts cleanly and auto-route to the **WhatsApp Web** queue — **zero public comment spam** to protect FB account health. |
| **4. Natural FB Chat & Reply QA** | **Full Parity with Alibaba + Smart PH/CN Tone:** Natural light **PH-English / Taglish** for PH-based forwarders (`po`, friendly Manila buyer tone) and clean **B2B English** for Chinese-run pages (`Co., Ltd.`); Full Pro-Buyer DDP Air+LCL checklist (100% all-in/no hidden port or trucking fees, Air/kg + divisor `÷5000`/`÷6000` + min kg, LCL/CBM vs `≤ PHP 7,000/CBM` target, transit days, Cargo Inspection, Fragile Tape, WA/Viber); Vision OCR on rate-card photos/PDFs; **2nd-Pass Pre-Send AI Critic (`/review-draft`) + Auto-Hold + Real-Time Telegram Mirror (`Supplier -> Bot`)**. |
| **5. Loop Cleanup, Flight Recorder & Pacing** | **Zero Loops + 24/7 Flight Recorder + Safe 20/Day Cap:** Permanently retire duplicate guards (`#84`), non-PH lookalikes (`DISQUALIFIED_HARD`), and dead `"Facebook user"` threads (after 2 consecutive `header_not_hydrated` hits); remove `12–18s` `human_warmup_browse` delay; wire **24/7 Flight Recorder** PNG screenshots + Telegram checkpoint/streak alerts into harvester, chatter, and watcher; keep safe FB daily cap at **20 new DMs/day** with natural typing/reading pauses and strict allowlist protection (never touch personal friend chats). |

---

## 2. Detailed Engineering Workstreams

### Workstream A — 4-Source Human-Grade FB Discovery & Strict Vetting (`scripts/fb_group_harvester.py`, `scripts/fb_human.py`, `scripts/fb_safety.py`, `backend/app/services/sourcing_strategist.py`)
- [x] **Strict Air + LCL Only (Strip FCL):** Remove `"fcl"`, `"20ft"`, `"40ft"`, `"40hq"` from `FREIGHT_KEYWORDS`, `detect_service_modes()`, `ROTATING_PH_QUERY_PAIRS`, and `sourcing_strategist.py` Facebook queries; enforce **50/50 Air Freight + LCL Sea Freight** query pairing.
- [x] **Fix Off-Topic `"air"` Bug & Expand Junk Blocklist:**
  - Replace loose `low.indexOf('air') !== -1` in `fb_group_harvester.py:396` with explicit freight compounds (`air cargo`, `airfreight`, `air freight`, `air express`, `cargo`, `freight`, `logistic`, `forwarder`, `shipping`, `supply chain`, `consolidat`, `ddp`, `货代`, `物流`, `空运`, `海运`, `专线`).
  - Block non-freight / off-lane groups in `is_blocked_group()` & `is_irrelevant_fb_page()`: `duty free`, `airport`, `travel`, `tourist`, `dummies`, `filipinos in china`, `expat`, `sewing machine`, `visa`, `hotel`, `airline`, `restaurant`, `real estate`, `store`, `boutique`, `ferragamo`, `菲拉格慕`, `免税`.
- [x] **Add Source #3 — Facebook Search Posts (`facebook.com/search/posts/`):**
  - Search recent China→PH Air & LCL DDP posts (`"Guangzhou Manila PHP/CBM"`, `"China to Philippines air freight per kg DDP"`), extract author Page URL, contacts (WA/Viber/Email/Phone), and auto-parse posted rates via `/paste-reply` when rate signals appear.
- [x] **Add Source #4 — Facebook Ad Library (`facebook.com/ads/library/?active_status=active&ad_type=all&country=PH&q=...`):**
  - Query active Philippines-targeted China→PH cargo/airfreight/LCL ads to surface **verified paying forwarders** (high reply rates, active Messenger/WhatsApp CTAs), deduplicated against DB by canonical Page URL & `fb_page_id`.
- [x] **Dead Page / Activity Vetting (`check_fb_page_activity`):**
  - When visiting a FB Business Page (in chatter/harvester), inspect latest visible post timestamp; if the page's newest post is older than **90 days** (or page is unavailable/closed), tag `fb_outreach_status="STALE_INACTIVE_PAGE"` / skip wasting DM slots.
- [x] **Raise Pagination Limit:** Change `/api/forwarders` → `/api/forwarders?limit=1000` in `fb_group_harvester.py`, `fb_auto_chatter.py`, and `fb_messenger_watcher.py`.
- [x] **Wire Flight Recorder into `fb_group_harvester.py`:** Record PNG + JSONL on checkpoint hits or DOM/navigation errors, and reset streak on clean run.

### Workstream B — Deep Contact & Posted Rate Extraction + WhatsApp Handoff (`scripts/fb_contacts.py`, `scripts/fb_auto_chatter.py`)
- [x] **Upgrade `scrape_fb_page_contacts_deep()` (`scripts/fb_contacts.py`):**
  - Capture `Send WhatsApp` CTA buttons (`wa.me/...`, `api.whatsapp.com/send?phone=...`, `l.facebook.com` redirect unwrapping), `viber://` / Viber text numbers, PH (`+63`/`09xx`) & CN (`+86`) phones, WeChat, and Email across **Page Intro + About/Contact Info tab + Top 3 Pinned/Recent Posts**.
  - Extract any visible **posted Air/kg or LCL/CBM rate snippet** from pinned/recent posts so Qwen can pre-populate initial quote fields via `/paste-reply` even before a DM reply arrives.
- [x] **Disable Public Comment Fallback (Zero Spam):**
  - Remove `try_comment_on_post()` execution from `fb_auto_chatter.py:916-924` (and strip `STAGE1_COMMENT_VARIANTS` FCL copy) so the agent NEVER spams public comments.
- [x] **Automatic WhatsApp Web Handoff:**
  - When a real China→PH FB forwarder hits `NO_MESSAGE_BUTTON` or `NON_FRIEND_RESTRICTED` **and** we captured a `whatsapp_number`, log `[WA_HANDOFF_READY]` and patch `fb_outreach_status="NO_MESSAGE_BUTTON"` + clear reason `"Saved WA +63.../Viber — routed to WhatsApp Web queue"` so `wa_chatter.py` picks them up cleanly with zero manual copying.

### Workstream C — Natural PH/CN Messenger Chat, Pro-Buyer DDP Checklist, 2nd-Pass AI Critic & Telegram Mirror (`scripts/fb_messenger_watcher.py`, `backend/app/services/llm_client.py`, `backend/app/services/chat_reviewer.py`)
- [x] **Smart PH-Taglish vs CN-English Tone Selection (`llm_client.py` + `fb_auto_chatter.py`):**
  - Detect whether the FB forwarder is **PH-based / Filipino-speaking** (PH phone `+63`, PH page cues, Tagalog/Taglish inbound like `po`, `ma'am/sir`, `magkano`, `pwede`) vs **China-based English** (`Co., Ltd.`, `Shenzhen/Guangzhou/Yiwu International Logistics`, pure English).
  - PH forwarders get natural, warm Manila buyer PH-English / light Taglish (`"Hi! Ask ko lang po all-in Air & LCL Sea DDP rates niyo from Guangzhou/Yiwu to Baesa, QC..."`); Chinese pages get crisp, polite B2B English — zero robotic corporate templates, zero Chinese outbound, zero `"HC"`.
- [x] **Pro-Buyer Air + LCL DDP Checklist Parity:**
  - Ensure FB openers & follow-ups systematically confirm:
    1. **100% ALL-IN DDP** to Baesa, Quezon City 1106 (zero hidden Manila port THC, arrastre, customs brokerage, or local trucking fees)
    2. **Air Freight:** standard rate/kg, volumetric divisor (`÷5000` vs `÷6000`), minimum kg, general vs lighting rate, transit days
    3. **LCL Sea Freight:** rate/CBM (benchmark `≤ PHP 7,000/CBM`), min CBM & pro-rata billing, weekly sailings, transit days
    4. **Value-Added & Trust:** Cargo Inspection (free vs paid), Fragile Tape handling, COD / payment terms, China + PH warehouse addresses, and WhatsApp/Viber contact
- [x] **Extract Contacts from Inbound Messenger Replies:**
  - On every inbound Messenger reply in `fb_messenger_watcher.py`, run `parse_contacts_from_text_and_links()` and patch newly shared **WhatsApp, Viber, Phone, Email, WeChat** directly onto the forwarder record.
- [x] **2nd-Pass Pre-Send AI Critic (`/api/forwarders/{id}/review-draft`) + Auto-Hold:**
  - Wire the exact same `POST /api/forwarders/{id}/review-draft` gate from `alibaba_watcher.py` into `fb_messenger_watcher.py` before calling `send_messenger_reply()`.
  - If Critic returns `approved=False` → do NOT send, mark `needs_human_forwarders`, record Flight Recorder event, and alert Boss on Telegram with the supplier message, blocked draft, and critic reason.
- [x] **Real-Time Telegram Transcript Mirror (`Supplier -> Bot`):**
  - On every live Messenger reply sent, send a concise Telegram mirror:
    `💬 FB Messenger Reply — <Company>`
    `Supplier: "<inbound snippet>"`
    `Bot: "<sent reply>"`
- [x] **Unread / Inspected Diagnostic Summary Log:**
  - Log a clear end-of-tick summary on every `fb_messenger_watcher.py` run: `Scan summary: N threads -> X matched DB, Y skipped (ours/away/checking), Z dead retired, W replied, H held by critic`.

### Workstream D — Loop Fixes, Dead-Thread Retirement, Warmup Removal & Safe 20/Day Pacing (`scripts/fb_auto_chatter.py`, `scripts/fb_messenger_watcher.py`, `scripts/fb_human.py`)
- [x] **Fix `#84` Duplicate Infinite Loop (`fb_auto_chatter.py:735-740`):**
  - When `/can-contact` returns `can_contact=False` (`duplicate_of_*` / already contacted), immediately persist `fid` into `state["skipped_unreachable_ids"]` AND patch `fb_outreach_status="DUPLICATE_SKIPPED"` so it is never picked again.
- [x] **Auto-Disqualify Non-PH / Irrelevant Lookalikes (`fb_auto_chatter.py:807-814`):**
  - When `verify_freight_page()` rejects a page (`china to europe`, duty-free store, non-freight), patch `fb_verified_freight=False`, `state="DISQUALIFIED_HARD"`, and `fb_outreach_status="NON_FREIGHT_REJECTED"`, plus add to `skipped_unreachable_ids` so it leaves the active comparison table and stops burning slots.
- [x] **Auto-Retire Dead `"Facebook user"` Threads (`fb_messenger_watcher.py:541-544`):**
  - Track consecutive `header_not_hydrated` (`Facebook user`) failures per `thread_id` in `state["dead_thread_strikes"]`; after **2 consecutive hits**, add to `state["retired_dead_threads"]`, patch `fb_outreach_status="DEAD_FB_ACCOUNT"`, and stop opening that thread every 3 minutes.
- [x] **Remove `12–18s` `human_warmup_browse` Delay (`fb_auto_chatter.py:718-720`):**
  - Respect `FREIGHT_DISABLE_WARMUP=1` (and `disable_warmup=True` default in autopilot) so `fb_auto_chatter.py` starts messaging immediately instead of idling on Home Feed.
- [x] **Safe FB Daily Cap (`20 new DMs/day`) + Natural Typing/Reading Pauses (`scripts/fb_human.py`):**
  - Cap FB daily new DMs at **`20/day`** (via `FREIGHT_FB_DAILY_CAP`, default `20`; Alibaba remains `30/day`) while preserving human typing cadence (`human_type`), page dwell (`human_read_page`), and between-DM pauses so the FB account stays in *"Your account looks good!"* health.
- [x] **Wire Flight Recorder into `fb_messenger_watcher.py`:**
  - Record PNG + JSONL on checkpoint hits, composer-not-found, recipient-mismatch aborts, and API/DOM exceptions; reset streak on clean replies.
- [x] **Sync Obsidian Docs:** Update [[Discovery & Outreach Workflow]] to document the 4-source FB discovery, WhatsApp handoff, PH/CN tone + AI Critic parity, and 20/day FB safety cap.

---

## 3. Verification Criteria

- [x] New unit test suite (`backend/tests/test_facebook_optimization.py`) covering:
  - Strict Air+LCL keyword/mode filtering (blocks `CDFG Guangzhou Airport Duty Free Store`, `Guangzhou Travel Guide`, `MURANG SEWING MACHINE`, and strips FCL)
  - 4-source URL builders/parsers (`search/posts` + `ads/library` + dead-page `>90 days` detector)
  - Deep contact extraction (`Send WhatsApp` CTA, `viber://`, E.164 phones, posted rates) & WhatsApp handoff status
  - Duplicate guard (`#84`) & lookalike (`DISQUALIFIED_HARD`) retirement (zero repeat loops)
  - Dead `"Facebook user"` thread 2-strike retirement
  - Pre-send AI Critic pass (with Telegram mirror) vs Auto-Hold (`approved=False`)
  - FB `20/day` cap + `FREIGHT_DISABLE_WARMUP=1` warmup bypass
- [x] Full pytest suite passes (`100%`) + `scripts/test_outbound_gates.py` passes.
- [x] Live smoke test on Facebook Chrome `:9222`:
  - Harvester runs 4-source discovery cleanly, blocks junk/travel/duty-free pages, saves vetted Air+LCL PH leads.
  - Auto-Chatter skips warmup, retires `#84` duplicate + non-PH lookalikes cleanly, extracts deep contacts, and verifies safe 20/day cap.
  - Messenger Watcher retires dead `"Facebook user"` threads cleanly and logs full end-of-tick scan summary.
- [x] Rebuild portable `dist/FreightAgentPH/FreightAgentPH.exe` (also bundling the live PHT schedule fix from `discovery.py` & `quick_status.py`) and restart live daemons cleanly.
