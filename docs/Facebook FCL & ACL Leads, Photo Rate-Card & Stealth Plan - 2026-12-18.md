---
title: Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan
date: 2026-12-18
tags:
  - freight-agent
  - facebook
  - fcl
  - airfreight
  - lcl
  - vision-ocr
  - rate-cards
  - stealth
  - anti-bot
  - plan
status: in-progress — code + unit tests shipped (Phases 1–4); live `:9222` verification pending
---

# Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan

Back to [[How It Works]] · Related: [[Facebook Air & LCL Optimization Plan]] · [[Full-Conversation Context Plan - Shared FB & Alibaba Account - 2026-12-18]] · [[Facebook Lane & Export Review - 2026-12-18]] · [[State Machine & Scoring Rules]] · [[Setup & Configuration]] · [[Session Log & Changelog - 2026-12-18]]

> [!info] Goal
> Facebook agent gets three things right at once:
> 1. **Lead modes:** accurately detect and store **FCL** and **ACL** leads — ACL read as **Air + LCL** per ticket; all three modes (`air`, `lcl`, `fcl`) supported.
> 2. **Photos & rate cards:** actually click/open Page and group post photos like a person, download image rate cards, OCR them with the existing Qwen vision hook, and parse Air / LCL / FCL rates into quotes.
> 3. **Human-grade automation:** remove mechanical tells (JS synthetic clicks, direct `goto` chains, clockwork timing), add a stealth guard that pauses on any checkpoint/limit signal, and keep the shared-account rules intact (never clear unread badges, never auto-reply on workmate-handled threads).

> [!note] Assumptions
> - **ACL = Air + LCL** unless killywilly says otherwise.
> - Scope is **Facebook only**. Alibaba lane stays strict Air + LCL (`scripts/alibaba_harvester.py` `strip_fcl_modes`) unless a later ticket widens it. Any shared service touched (`llm_client.py`, `chat_reviewer.py`, `sourcing_strategist.py`) gets a **channel-conditional** FCL allowance.
> - Originally plan-only; **Phases 1–4 code + unit tests are now shipped** (`2026-12-18`, see [[Session Log & Changelog - 2026-12-18]] §13). Live `:9222` verification remains pending on every `FILL: verify live` item.
> - Shared-account invariant from [[Full-Conversation Context Plan - Shared FB & Alibaba Account - 2026-12-18]] still binds: `inbox_watcher_enabled=0`, `one_shot_outreach_only=1`; no opening Messenger threads, no mark-read, no auto-replies to `human_owned` threads.

> [!warning] Readiness verdict (`2026-12-18`) — current code is NOT enough for more FCL/LCL
> - **FCL: zero by design.** Detector strips FCL, no FCL in the 12 rotating queries, prompts/reviewer forbid FCL asks, export lacks FCL columns; DB has 0 `fcl` leads out of 46 FB-ish leads. Will stay near zero until Phase 1 ships.
> - **LCL: half-wired, trickle only.** Detector understands LCL/CBM and 4 of 12 rotating queries mention LCL, but only 2 queries run per pass, Ad Library reads only `queries[0]`, and Page search supplies 28/46 leads while group/search-post sources yield 4 and 2. DB mode mix: 27 `air`, 13 `lcl`, 2 `air,lcl`, 4 null, 0 `fcl`.
> - **Leakage:** 17/46 leads end `NO_MESSAGE_BUTTON`, 4 `ALREADY_IN_MESSENGER`, 1 non-freight, 1 duplicate, 1 unavailable; only 8 `SENT_VERIFIED`. Nearly 2 in 5 discovered leads cannot be DM'd — target selection wastes slots on unreachable Pages.
> - **Accuracy & media:** fallbacks (`or "air"`, `or "air,lcl"`) invent modes; FB scraping is text-only, never clicks/reads image rate cards, vision key empty, watcher OFF. Enough for an Air-heavy trickle, not enough for more FCL + LCL leads. Minimum: Phase 1 + query/source expansion + reachability pre-check, then photo OCR and stealth guard to raise throughput without burning the account.

---

## 0. Audit Snapshot (code-verified 2026-12-18)

| Area | Current behavior | Gap | Evidence |
|---|---|---|---|
| **FCL detection** | `detect_service_modes(text, include_fcl=True)` exists, but `detect_air_lcl_modes()` forces `include_fcl=False`; all FB discovery calls it | FCL is stripped from every FB lead mode tag; FCL-only pages get no `fcl` tag and are mislabelled by fallbacks (`or "air"`, `or "air,lcl"`) | `scripts/fb_human.py:424-439`; callers `scripts/fb_group_harvester.py:460,530,613,694`; `verify_freight_page` at `scripts/fb_human.py:565` |
| **Keyword/vetting lists** | `FREIGHT_CORE_WORDS` includes `fcl`; `FREIGHT_KEYWORDS` in harvester and page-name compounds do not have `fcl/20ft/40ft/40hq`; tests assert FCL stripped | FCL-only posts/pages can fail discovery keywords or test expectations | `scripts/fb_group_harvester.py:52-70`; `backend/tests/test_facebook_optimization.py:36-41` |
| **Quote schema / UI / export** | `Quote` already has `fcl_20ft_rate`, `fcl_40ft_rate`, `fcl_40hq_rate`, `fcl_demurrage_free_days`, `fcl_notes`; LLM heuristic extracts FCL lines; frontend displays FCL | Active Comparison Excel spec has no FCL columns; mode filters/labels need FCL coverage | `backend/app/models.py:146-153`; `backend/app/services/llm_client.py:293-302,453-457`; `backend/app/services/exporter.py:108-143`; `frontend/src/pages/ComparisonPage.tsx:488`; `frontend/src/components/ForwarderDrawer.tsx:518` |
| **Outbound copy & reviewer** | Facebook prompts explicitly forbid FCL: "NEVER mention FCL, 20ft, 40ft, or 40HQ", "never ask for FCL" — reviewer rule says "NO FCL asks" | Even after fixing detection, drafter/reviewer would reject FCL mentions or never ask FCL-capable leads for FCL rates | `backend/app/services/llm_client.py:638-644,722`; `backend/app/services/chat_reviewer.py:117` |
| **FB page/group text scraping** | Text + links + author extraction only (`innerText`, `a[href]`); posted-rate parser is text regex (`/kg`, `/cbm`) | **No image collection, no photo click, no image download, no vision OCR on FB Pages/groups/posts** — `rate_cards_downloaded: 0` is hard-coded. "Not clicking photos" is a missing feature, not a flaky click | `scripts/fb_contacts.py:195-263`; `scripts/fb_group_harvester.py:250-294,797`; `scripts/fb_auto_chatter.py:874-881` |
| **Only image reader** | `fb_messenger_watcher.py` downloads inbound Messenger image/PDF attachments, posts multipart to `/paste-reply`, backend saves attachment and calls `transcribe_rate_card_image` | Watcher is OFF under shared-account guard; covers inbound Messenger media only, not public Page/group posts | `scripts/fb_messenger_watcher.py:729-753`; `backend/app/api/forwarders.py:463-489`; `backend/app/services/vision_ocr.py` |
| **Vision OCR key** | `app_settings.llm_api_key` is empty (len 0); no `.env` `LLM_API_KEY`; helper returns placeholder string | OCR cannot transcribe anything until a key is configured; model vision support must be verified | `backend/app/services/vision_ocr.py:36-37,51-78`; live DB check 2026-12-18 |
| **Human behavior** | Bézier mouse/click/type, inertial scroll, dwell/idle helpers; probe shows `navigator.webdriver=false`, real GPU WebGL (RTX 5060 Ti), 5 plugins, `en-US`, 1920×1080, focused visible tab | Still synthetic tells: DOM `btn.click()` in evaluate blocks, fallback raw `.click()`, direct `page.goto` chains, plain Chrome launch flags, fixed scheduler cadence | `scripts/fb_human.py`; `scripts/fb_group_harvester.py:239`; `scripts/fb_auto_chatter.py:205,436,506,532,544,461,567,799`; `scripts/fb_group_harvester.py:383,420,496,575,653`; `launch_fb_browser.bat`; `scripts/wa_chatter.py:223`; CDP probe 2026-12-18 |

**Read in one line:** FCL is intentionally filtered out of FB lead modes and prompts, and the FB agent never opens or reads photos at all — those are two missing features, while the stealth work is behavioral hardening (trusted input events, natural navigation/timing, launch hygiene, circuit breaker), not a false-flag magic trick.

### 0.1 Readiness Verdict — Can Current Code Get More FCL & LCL Leads?

| Requirement | Current code | Enough? |
|---|---|---|
| FCL lead capture | `detect_air_lcl_modes` strips FCL; `FREIGHT_KEYWORDS`/name compounds lack FCL markers; no FCL query in `ROTATING_PH_QUERY_PAIRS`; prompts/reviewer forbid FCL; DB `service_modes` has 0 `fcl` | **No** |
| LCL lead capture | Detector recognizes `lcl`/`cbm`/`sea`; 4 of 12 rotating queries are LCL-leaning, but only 2 queries per run and Ad Library only uses `queries[0]`; `fb_group_harvester` sources: page-search 28, ad-library 12, group 4, search-posts 2 leads | **Partial — trickle** |
| Source mix / volume | `queries[:2]` for group search + search posts; Ad Library single query; AI strategist returns 2 queries under sourcing guardrails that forbid FCL | **No for targeted volume** |
| Reachability | 46 FB-ish leads → 17 `NO_MESSAGE_BUTTON`, 4 `ALREADY_IN_MESSENGER`, 1 non-freight, 1 duplicate, 1 unavailable, 8 `SENT_VERIFIED`, 14 still null; no reachability pre-check before using DM target slots | **No — leaks ~40% of leads** |
| Mode accuracy | Fallback `or "air"` / `or "air,lcl"` stores guesses as facts; generic "sea freight" can tag LCL for FCL-only companies; no marker evidence/confidence stored | **No** |
| Image rate cards | FB scraping text-only; no photo click/download/OCR; `rate_cards_downloaded: 0` literal; `llm_api_key` empty; Messenger watcher OFF | **No** |
| Reply capture | Watcher OFF and one-shot mode; no safe read-only thread sync shipped (separate plan) | **Partial — discovery only** |

**Verdict:** current code can keep finding occasional mostly-Air leads, but it cannot deliberately grow FCL and LCL volume. The minimum to move the needle: unstrip FCL + balanced LCL/FCL query bank and fair source fan-out, reachability pre-check/ranking, then photo rate-card OCR and stealth guard.

### 0.2 Plain-English Walkthrough — What the FB Agent Looks Like After Rollout

**First, the three services in normal words:**
- **FCL** — full container (20ft, 40ft, 40HQ) for large shipments.
- **LCL** — shared container; customer pays per CBM (cubic meter).
- **Air** — paid per kg.

**What one discovery run looks like:**
1. **Opens Facebook normally** in the same dedicated Chrome window and logged-in account. No new identity, no fake browser.
2. **Uses a balanced search list** — Air, LCL, and FCL queries in English and Chinese, e.g. "China to Philippines FCL 20ft 40ft container forwarder", "China to Philippines LCL per CBM consolidation", "中国到菲律宾 整柜 海运", "中国到菲律宾 拼箱". Each run mixes them instead of mostly Air; all four sources (Page search, post search, Ad Library, groups) get their share of each query type.
3. **Acts like a person hunting leads:** types the search into Facebook, scrolls results, pauses to read, opens promising Pages/posts, scrolls their recent posts, taps photos to view rate-card images, looks a few seconds, closes the photo, goes back, compares the next one. It does **not** like, react, comment, follow, join groups, share, or post. It never opens the Messenger inbox/notifications — workmate's unread chats stay untouched.
4. **Records the lead properly:**
   - Company/page name, link, post link, recent activity.
   - Mode tags from what the page actually shows: `fcl` (20ft/40ft/40HQ), `lcl` (LCL/consolidation/CBM), `air` (per kg) — combinations like `air,lcl,fcl` show up. No more fake fallback tags.
   - Contacts: WhatsApp, Viber, phone/mobile (+63/+86), WeChat, email.
   - **Image rate cards:** if a forwarder posts rates only as a picture/rate card, the agent opens it, saves the original image, reads the text with vision OCR (Qwen key configured), and fills the quote fields — e.g. Air rate/kg, LCL rate/CBM, FCL 20ft/40ft/40HQ rates, transit days, notes. It keeps the raw OCR text for audit and does **not** invent numbers; unreadable/no-key cases save the image with a note `vision unavailable` instead of junk data.
5. **Checks reachability before messaging:** if a Page has a Message button (or an existing thread), it becomes a DM candidate. If not, the agent does not waste a DM slot — it saves the WhatsApp/Viber contact and routes it to the WhatsApp queue instead. Already-messaged threads are skipped. Leads are ranked with Messenger-reachable and active-posting pages first.
6. **Sends the right questions:** if the page advertises Air + LCL + FCL, the opener asks for Air/kg, LCL/CBM, and FCL 20ft/40ft/40HQ rates. If it only advertises FCL, it asks FCL. If only Air/LCL, it asks Air/LCL. Reviewer checks the draft matches the lead's advertised modes.
7. **Stops on any warning sign:** if Facebook shows a checkpoint, login wall, "try again later", or limit message, the agent stops immediately, pauses the Facebook lane, and sends a Telegram alert. No retry hammering. Daily caps stay as they are; pacing looks like a person's session with breaks, not a clockwork script.

**Before vs after:**

| Situation | Today | After plan |
|---|---|---|
| Page says "FCL 20ft/40ft/40HQ China to Manila" | Tagged `air` / `air,lcl` or blank; FCL stripped | Tagged `fcl` (or full combination); passes vetting; FCL columns exported |
| Page posts only an image rate card | Never clicked; `rate_cards_downloaded: 0` | Photo clicked human-style, image saved, OCR fills Air/LCL/FCL rate fields |
| Search discovery | 12 rotating queries mostly Air/DDP, 0 FCL; Ad Library only gets first query | Balanced FCL/LCL/Air English+Chinese query bank spread across all sources |
| Page has no Message button | Consumes target slot, marked `NO_MESSAGE_BUTTON` | Detected earlier; not given a DM slot; contacts go to WhatsApp queue |
| Working on shared account | No photo click/OCR; watcher off | Still no inbox/thread touch; public discovery only; watcher stays off |
| Facebook shows limit/checkpoint warning | May fail and retry next scheduled run | Immediate pause + Telegram alert; clean stop |

**What it will not do (on purpose):** no likes/comments/follows/joins/posts/stories, no random personal-feed scrolling, no fake fingerprint/IP/browser, no cookie copying, no inbox/notification clicks, no messages sent from discovery browsing, no auto-DMs to workmate-handled threads, no increased daily message caps.

---

## 1. Architecture Overview

```mermaid
flowchart TD
    subgraph FB["Facebook Side (Chrome :9222, dedicated profile)"]
        HARV["fb_group_harvester.py\n4 discovery sources"]
        CHAT["fb_auto_chatter.py\npage vetting + DM"]
        CONT["fb_contacts.py\ndeep page scrape"]
    end

    subgraph MEDIA["New: scripts/fb_media.py"]
        COLLECT["collect photo candidates\n(img/srcset/photo links, size + junk filters)"]
        OPEN["human_click_locator -> photo theater\nwait, read largest currentSrc, close"]
        DL["context.request.get\ncontent-type + magic bytes + SHA-256 dedupe + caps"]
    end

    subgraph GUARD["New: scripts/fb_stealth_guard.py"]
        HEALTH["page health check\nlogin / checkpoint / limit / block text"]
        PAUSE["set fb_paused.flag + Telegram alert\nexit cleanly, no retry storm"]
    end

    subgraph API["Backend :8000"]
        SCAN["POST /api/forwarders/{id}/rate-card-scan\nsave_attachment_bytes + transcribe_rate_card_image"]
        PARSE["quote-only extraction\nAir/LCL/FCL rates + service_modes union"]
        DB[("SQLite: Quote + Forwarder.service_modes\nattachments_json + messages untouched")]
    end

    HARV --> COLLECT
    CHAT --> CONT --> COLLECT
    COLLECT --> OPEN --> DL
    DL -->|multipart image| SCAN --> PARSE --> DB
    HARV --> HEALTH
    CHAT --> HEALTH
    HEALTH -->|signal found| PAUSE
    PARSE -.->|"fills only empty/flagged quote fields"| HARV
```

**Two hard boundaries:**
- **Quote-only scan path:** public rate-card images must never be ingested as an inbound supplier message or bump outreach state. They call a quote-only endpoint, not `/paste-reply`.
- **Public surfaces only:** photo clicks and scrolling happen on public Pages, search results, Ad Library cards, and group feeds. Never click the Messenger chat dock, inbox icon, notification bell, or a Message thread outside the existing send flow.

---

## 2. Workstream 1 — FCL + ACL Lead Accuracy

### 2.1 Restore all three mode tags on Facebook

1. **Refactor detector** in `scripts/fb_human.py`:
   - Keep `detect_service_modes(text, include_fcl=True)` as the single detector; add a channel-aware helper `detect_fb_service_modes(text)` (always FCL-enabled) and leave `detect_air_lcl_modes` only for Alibaba/legacy callers.
   - Match explicit markers for each mode:
     - **Air:** `air freight`, `airfreight`, `air cargo`, `air express`, `air & sea`, `/kg`, `per kg`, `php/kg`, `空运`, `空派`, `航空`.
     - **LCL:** `lcl`, `less than container`, `consolidation`, `consolidated`, `cbm`, `php/cbm`, `拼箱`, `散货`, `散货拼箱`.
     - **FCL:** `fcl`, `20ft`, `40ft`, `40hq`, `40hc`, `20gp`, `40gp`, `20'`, `40'`, `整柜`, `20尺`, `40尺`, `货柜`.
   - Add negation guards: `no fcl` / `not fcl` / `lcl only` do not tag FCL unless an actual FCL marker is present elsewhere; similarly `fcl only` does not tag air/lcl unless explicit.
   - Return `""` when no explicit marker matches (unknown). Stop storing fallback guesses as fact in `service_modes`; keep ranking fallbacks in memory only (`has_air` priority in chatter remains separate).
2. **Replace all FB harvester callers** (`fb_group_harvester.py:460,530,613,694`) with the FCL-enabled detector; remove `or "air"` / `or "air,lcl"` fallbacks from the saved `service_modes` payload.
3. **Keyword lists / vetting:**
   - Add `fcl`, `20ft`, `40ft`, `40hq`, `40hc`, `container`, `整柜`, `20尺`, `40尺` to `fb_group_harvester.FREIGHT_KEYWORDS` and `PAGE_NAME_FREIGHT_COMPOUNDS`.
   - `fb_human.FREIGHT_CORE_WORDS` already includes `fcl`; keep `FREIGHT_KEYWORDS` aligned and include FCL markers in `verify_freight_page` scoring (no longer strips FCL via `detect_air_lcl_modes`).
   - Confirm `fb_safety.is_irrelevant_fb_page` / `is_junk_company_name` do not reject FCL-only container pages; add regression fixtures.
4. **Config flag:** `FREIGHT_FB_INCLUDE_FCL` (default `1` once Phase 1 ships; checked in mode detector + prompts). Alibaba code paths ignore it.

### 2.2 Mode-aware outreach and review (Facebook only)

- `backend/app/services/llm_client.py`:
  - Compute `fb_allow_fcl = (channel in ("facebook", "fb")) and include_fcl`.
  - Remove the unconditional "NEVER mention FCL" rule for Facebook. Replace with:
    - If lead's `service_modes` contains `fcl`: ask for **Air + LCL + FCL** rates (20ft/40ft/40HQ) cleanly; keep opener short and natural.
    - If lead has `air,lcl` or unknown: ask **Air + LCL** rates; do not demand FCL.
    - If `service_modes == "fcl"` only: ask FCL 20ft/40ft/40HQ rates; still don't ask Air/LCL if page shows only containers.
  - Keep Alibaba prompt untouched (strict Air + LCL).
- `backend/app/services/chat_reviewer.py`: change rule 7 "NO FCL asks" to channel-conditional: Alibaba still no FCL asks; Facebook allows/expects FCL asks only when lead advertises FCL or the draft answers an FCL question. Update deterministic fallback review accordingly.
- `backend/app/services/sourcing_strategist.py`: `propose_search_queries(channel="facebook")` allows FCL query intents (e.g., "FCL China to Manila forwarder", "20ft 40ft China Philippines"); Alibaba callers keep the no-FCL guardrail. Add tests for both channels.
- `state_machine.py` / `llm_client.py`: verify FCL quote extraction handles common card formats — `USD 1800/40HQ`, `20GP $950`, `40HC`, `20ft/40ft`, `PHP ... / container`, `fcl 20ft ...`; ensure parsed FCL rates get stored in the existing quote fields (already in state_machine update list at `:380-384,477`). Do not auto-send anything just because a rate parsed.

### 2.3 Display, export, and tests

- **Frontend:** confirm `service_modes` filter/chips render `fcl` and combinations (`air,lcl`, `air,lcl,fcl`, `fcl`); add FCL chip/column if the comparison table filters only Air/LCL (`ComparisonPage.tsx`, `ForwarderDrawer.tsx`, `client.ts` types already have FCL quote fields).
- **Exporter (`backend/app/services/exporter.py`):** add FCL quote columns to Active Forwarder Comparison (new section "FCL QUOTES (DDP)" or appended columns): `FCL 20ft`, `FCL 40ft`, `FCL 40HQ`, `FCL Free Days / Notes`, matching existing header/fill style. Add mode label showing `fcl` where present.
- **Tests (`backend/tests/test_facebook_optimization.py`):** replace the old "FCL must be stripped" assertions with new truth table:
  - `"China to PH Airfreight & LCL Sea Cargo"` → `air,lcl`
  - `"FCL 20ft/40ft/40HQ container shipping China to Manila"` → `fcl`
  - `"Air + LCL + FCL"` → `air,lcl,fcl`
  - `"FCL only, no LCL"` → `fcl` (negation guard)
  - `"LCL only consolidation"` → `lcl`
  - Chinese markers (`空运`, `拼箱`, `整柜`, `20尺`) → correct tags
  - Alibaba `strip_fcl_modes` + Alibaba prompt/reviewer still forbid FCL.

---

### 2.4 Discovery volume — balanced LCL/FCL query bank, source fan-out, reachability

Current supply is Air-heavy and limited:
- `ROTATING_PH_QUERY_PAIRS` has 6 pairs / 12 queries; FCL never appears. LCL appears in ~4 queries, mixed with Air and generic DDP.
- `fb_group_harvester` runs group search and search posts over `queries[:2]`; Ad Library runs only `queries[0]`. Rotation therefore feeds Ad Library mostly Air/generic queries.
- Lead yield by source: `page-search` 28, `ad-library` 12, `group` 4, `search-posts` 2. Page search is easiest to scrape but produces many Pages with no Message button (`NO_MESSAGE_BUTTON` 17/46).
- `sourcing_strategist.py` forbids FCL in query generation (channel-conditional fix in Phase 1).

Plan additions:
1. **Replace/extend query bank** with a balanced set of 10–12 pairs covering Air, LCL, FCL, and mixed, in English + Chinese:
   - FCL: `"China to Philippines FCL 20ft 40ft container forwarder"`, `"40HQ container shipping China to Manila door to door"`, `"China to Philippines FCL DDP forwarder"`, `"中国到菲律宾 整柜 海运 双清"`, `"菲律宾 20尺 40尺 货柜 海运"`.
   - LCL: `"China to Manila LCL consolidation per CBM"`, `"China to Philippines LCL sea freight door to door"`, `"Guangzhou consolidation warehouse Philippines LCL"`, `"中国到菲律宾 拼箱 海运 散货"`.
   - Air + mixed keep existing high-yield Air/DDP queries.
2. **Fair source fan-out:** each pass rotates which queries hit which source so every query type reaches group search, search posts, and Ad Library over 2–3 runs; remove the `queries[0]`-only Ad Library starvation (cap by leads/scrolls already exists). Log per-source query and lead counts.
3. **Reachability pre-check/ranking:** during Page/contact scrape detect whether a Message button/path exists or a Messenger thread already exists (`has_message_button` / `reachable_via_messenger`), store or surface it; rank reachable leads first in `fb_auto_chatter._air_priority` and stop burning DM target slots on known no-button Pages (route their saved WhatsApp/Viber contacts to WA queue as today). Track hit rate by source.
4. **Lean into active-post sources:** search posts / group posts / Ad Library surfaces show forwarders actively advertising Air/LCL/FCL rates; increase extraction depth there (bounded scrolls/posts) rather than only scraping static Page directories.
5. **Metrics to log each run:** per-source leads, mode mix (`air`/`lcl`/`fcl`/mixed/unknown), reachable vs no-button, OCR rate cards, DMs sent. Acceptance targets: FCL leads > 0 within first live sweep after P1; LCL/mixed share increases; no increase in daily send cap.

---

## 3. Workstream 2 — Photo Click & Rate-Card Reader

### 3.1 Why nothing gets clicked today

- `fb_contacts._read_page_text_and_links` (`:225-263`) runs one `page.evaluate` returning `innerText` and links; it never queries `img`, `srcset`, `a[href*="/photo"]`, or photo grids.
- `fb_group_harvester` extracts post text/author/permalink inside `div[role="main"]`; its only click is JS `btn.click()` on "View more comments" (synthetic, untrusted).
- `fb_auto_chatter` scrapes page/About/posts for contacts and text rates via regex; never opens a photo.
- Only `fb_messenger_watcher` downloads attachments, and that worker stays off until the shared-account sync plan reaches Phase 2.

### 3.2 New shared helper: `scripts/fb_media.py`

**`collect_photo_candidates(page, scope="page|posts|group", max_candidates=6) -> list[dict]`**
- Runs inside `div[role="main"]` only (never reads Messenger chat dock).
- Sources:
  - `img` elements in post articles (`div[role="article"]`, `div[data-ad-preview="message"]`), page intro/pinned area, and photo-grid links (`a[href*="/photo"]`, `a[href*="/photos/"]`).
  - Highest-res URL from `srcset` or `data-src`; fallback `currentSrc`/`src`.
  - Background-image URLs when element size meets threshold (e.g., promo rate-card banners).
- Filter out:
  - Avatars/logos/icons: rendered box < 180×180 px or natural width < 300 px, or inside header/profile link containers. Keep large post images even if square.
  - Already-seen URLs/hashes; Messenger DOM containers.
- Cap: 6 candidates per Page visit, 4 per group, 2 images per individual post.

**`open_photo_human(page, candidate) -> str | None`** (actually clicks the photo)
1. Scroll candidate into viewport with `human_scroll`/small mouse wheel; dwell 0.8–2.2 s.
2. Click image/post photo with `human_click_locator` (Bézier cursor move + `page.mouse.click`) or Playwright locator click that emits trusted CDP input — **never** `el.click()` inside `page.evaluate`.
3. Wait for photo viewer dialog (`div[role="dialog"] img` / photo theater); `FILL: verify live` exact selectors and close button.
4. Pause 1.5–3.5 s like a person reading; pick largest visible `img.currentSrc`/`src` with `naturalWidth >= 400`; if carousel dots/next arrow visible, optionally advance at most 2 slides with human clicks + pause.
5. Close with `Escape` (trusted keyboard event) or human click on close icon; confirm dialog gone; tiny mouse move away; resume scroll.
6. If click opens nothing or times out (3–4 s): log `photo_open_timeout`, skip candidate (one fallback attempt via direct URL only if image `src` is already full-resolution and high-res; no click retry loop).

**`close_photo_human(page)`**, **`human_key(page, "Escape")`** added to `fb_human.py` if not already present.

**`download_rate_card(page, candidate, forwarder_id) -> dict`**
- `page.context.request.get(url, timeout=25000)` with `Referer` set to post/page URL if needed (uses logged-in browser session/cookies; no external HTTP client).
- Validate:
  - HTTP ok; status 200; content-type `image/jpeg|png|webp` (reject html/error pages).
  - Magic bytes match JPEG (`FF D8`), PNG (`89 50 4E 47`), WEBP (`RIFF....WEBP`).
  - Size 8 KB–10 MB; dimensions reasonable (skip tracking pixels; optional `PIL` if installed — verify `PIL` absent in venv; can trust naturalWidth/content-length without adding dependency).
- SHA-256 hash; persist in `data/fb_rate_card_state.json` (`seen_hashes`, capped 500; URL+hash dedupe). Same image in Messenger watcher and page scan won't double-OCR if we share hash key? Keep separate key; watcher already has `seen_media_hashes` in `fb_freight_state.json`.
- Save locally to `ATTACHMENTS_DIR` via backend scan endpoint (script doesn't write backend dirs directly; sends multipart file).
- Limits per worker run: max 12 downloads / 6 OCR submissions; abort scan after 3 OCR errors; never block DM send more than ~20 s total (submit scan fire-and-forget with timeout 50s; if endpoint slow, log and continue).

### 3.3 Backend quote-only scan endpoint

**New:** `POST /api/forwarders/{forwarder_id}/rate-card-scan` in `backend/app/api/forwarders.py`; schema in `schemas.py`.

Request (multipart):
- `attachment`: image file (`.png/.jpg/.jpeg/.webp`, ≤15 MB per `save_attachment_bytes`; reject others 400).
- `source_url`: optional page/post URL
- `source_kind`: `fb_page_photo` | `fb_post_photo` | `fb_group_photo`

Behavior:
1. Validate forwarder exists; save via `save_attachment_bytes(fwd.id, filename, bytes)`.
2. Call hardened `transcribe_rate_card_image(path, settings)`:
   - Change helper to a structured result (or wrapper) returning `{ok: bool, reason: str, text: str}`. `reason="no_api_key"` when key empty, `reason="vision_error"` if all models fail. Preserve old string behavior for existing callers or update both callers.
   - Models: configured `settings.llm_model` first, fallback `qwen-vl-plus` (existing logic); verify current `qwen3.8-flash` accepts `image_url` on DashScope intl; if not, add `qwen-vl-plus` as primary when vision requested.
   - Timeout 45 s, max output 900 tokens; prompt already asks for Air/LCL/FCL, transit days, warehouses, contacts, DDP/COD.
3. **Quote-only parse** (no message/state side effects):
   - Extract quote parsing logic out of `process_inbound_reply` into a reusable helper (e.g., `apply_quote_extraction(db, forwarder, quote, extraction)`) or new service `backend/app/services/rate_cards.py`.
   - Call `extract_reply_with_llm(settings, campaign, forwarder, existing_quote=quote, reply_text="[Public Facebook rate card image scan]", attachment_text=vision_text)`.
   - Apply only numeric/structured quote fields (`air_rate_per_kg`, `air_volumetric_divisor`, `air_transit_days`, `lcl_rate_per_cbm`, `lcl_min_cbm`, `lcl_transit_days`, `fcl_20ft_rate`, `fcl_40ft_rate`, `fcl_40hq_rate`, `fcl_demurrage_free_days`, notes), currency/units, and union `service_modes` with modes detected from OCR text.
   - **Never insert a `Message`**, never change `Forwarder.state`, `fb_outreach_status`, or `draft_status`, never trigger reply generation or `auto_respond`.
   - Do not overwrite non-empty quote fields already confirmed by a human/supplier unless the new value differs only by whitespace; if conflict, store OCR text + mark `fcl_notes`/`notes` “rate-card conflict” flag and return both values for review. (Plan: fill empty fields first; conflict list in response.)
4. Store attachment metadata + OCR text in `forwarders.attachments_json` (append entry `{filename, path, extracted_text[:12000], source_kind, source_url, ocr_model, sha256, scanned_at}`; keep bounded e.g., last 20 entries / existing structure).
5. Return `{ok, ocr_ok, reason, extracted_text, parsed_fields, service_modes, conflicts}`. If no key: return `ocr_ok=false, reason="no_api_key"` — do not alter quote; script logs `vision_unavailable` and skips further OCR this run.

### 3.4 Wire photo scanning into all FB entry points

| Entry point | Where to scan | Behavior |
|---|---|---|
| `fb_group_harvester.py` | After each Page/group/post is opened and vetted; before/after saving forwarder | Collect candidates; open photos human-style; submit rate cards once forwarder id exists. For newly discovered leads: save lead first (existing POST), then scan and patch via `/rate-card-scan`. |
| `fb_contacts.scrape_fb_page_contacts_deep` / `fb_auto_chatter.py` | While on Page for contact scrape (`:840`) | Additive return key `photo_candidates`; chatter scans up to 4 Page photos, then composes DM (existing quote text still parsed; new OCR fills image-only rate cards). |
| `fb_group_harvester` search posts / Ad Library / group posts | Post cards in `div[role="main"]`; click post photo or open post modal? | For feed cards, click image in card if post URL is present; otherwise open post link first (human click), scan top 1–2 images; cap 4 group posts per run. |
| `fb_messenger_watcher.py` | Inbound Messenger attachments (existing `:729-753`) | Keep current path while watcher remains off; when re-enabled via shared-account plan, swap raw string placeholder handling for structured OCR result. No new clicking here. |

**Result/logging:** replace literal `"rate_cards_downloaded": 0` (`fb_group_harvester.py:797`) with real counters: `rate_card_candidates`, `photos_opened`, `rate_cards_downloaded`, `rate_cards_ocr_ok`, `rates_parsed`, `skipped`. Log one concise line per scan (`[RATE CARD] <company> photo=ok bytes=... ocr=ok parsed=air,lcl,fcl`). Save proof counter in state/result; do not print API keys.

### 3.5 OCR key setup (prerequisite)

- Configure `llm_api_key` via Settings UI or `.env` `LLM_API_KEY` (currently empty); do not commit or log the key.
- Verify with a synthetic rate-card PNG fixture before live FB run: `transcribe_rate_card_image` returns actual Air/LCL/FCL text, not placeholder.
- If no key yet when code ships: scanner stays feature-flagged off (`FREIGHT_FB_RATE_CARD_SCAN=0` default until verified); no dead loops.

---

## 4. Workstream 3 — Anti-Bot / Full-Human Automation

> [!important] Principle
> There is no guaranteed "undetectable." Detection is behavioral (velocity, graph, reports, session anomalies) plus signal inconsistency (untrusted events, direct navigation chains, automation flags). Plan removes mechanical tells and **stops on warning signals** rather than playing fingerprint whack-a-mole. Do not add random spoofing (fake UA, random timezone, canvas noise) — inconsistent spoofing is itself a tell; keep the real Chrome profile consistent.
>
> **Fidelity target: focused human researcher (Level 1 + Level 2 below), not a social butterfly.** Browse Facebook the way a person actually hunts FCL/LCL forwarders — type the search, scan results, scroll, open relevant posts/pages/photos, read captions and rate cards, close, compare, move on. Do **not** simulate likes, comments, follows, friend requests, group joins, stories, or random meme scrolling: those add risk on the shared account and produce zero leads.

### 4.0 Human-Grade Automation Fidelity Ladder — How Far Do We Go?

| Level | Behavior | Needed? | Why |
|---|---|---|---|
| **L0 — Scripted DOM** (current pieces) | `page.goto` chains, JS `btn.click()`, fixed waits, instant extraction | **No — replace** | Untrusted events and mechanical path are the clearest automation tells; also brittle when FB layout changes |
| **L1 — Trusted input & natural mechanics** | Real mouse/keyboard via CDP (`isTrusted=true`), Bézier cursor, hover before click, wheel scroll, key delays, visible headed browser, real profile | **Yes — mandatory baseline** | Removes synthetic-event/automation mechanics tells; already partly built in `fb_human.py` |
| **L2 — Focused human discovery workflow** | Type search in UI, scan/scroll results with reading dwell, open Page/Posts/About, open photos & rate cards in viewer, pause, close/back, compare candidates, skip irrelevant, irregular session lengths/breaks | **Yes — build this for FCL/LCL discovery** | Matches how a person actually sources leads on FB; gives natural velocity/dwell/navigation graph while preserving deterministic data extraction |
| **L3 — Social actor imitation** | Likes, reactions, comments, shares, follows, friend requests, group joins, stories, posting, long personal feed sessions | **No — skip** | Increases footprint and shared-account risk; pollutes workmate account; no FCL/LCL lead value. Never interact beyond viewing/scrolling/opening |
| **L4 — Identity / fingerprint spoofing** | Fake UA, canvas/WebGL noise, random timezone/locale, proxy/IP rotation, cookie copying | **No — avoid** | Inconsistent spoofing is itself a tell; real Chrome 159 profile already passes basics (`navigator.webdriver=false`, real GPU, normal plugins/locale). Keep session coherent |

**What L2 looks like for finding FCL/LCL leads:**
1. Open Facebook normally (existing restored tab or Home); type each FCL/LCL/Air query into the search box with `human_type`, short pause, Enter. No direct search-URL jumps unless UI fails.
2. Scan search/group/ad results: wheel scroll with inertia 2–5 steps, read visible snippets (dwell 2–7 s scaled to content), hover 1–2 results before deciding; do not click every result.
3. For promising results: human-click post/page, read intro/posts/About, scroll 1–3 screens, open candidate rate-card photos in the viewer, dwell 1.5–3.5 s, close with Escape/close click, resume; collect contacts/modes/rates deterministically along the way.
4. Compare and shortlist like a person: back via `page.go_back()` or click next result, vary order and time; skip junk/non-PH quickly with a brief dwell rather than robotic instant rejection.
5. End session with natural tail: finish current page, pause, close/leave tab where it started; no abrupt mid-scroll kill unless stealth guard fires.
6. Hard limits stay: never click Messenger dock/inbox/notifications, never like/react/comment/follow/share/join, never send messages from discovery browsing. Session lengths vary 4–12 min within worker caps, short breaks inside, scheduler jitter, active-hours only.

> [!tip] Practical rule
> Automate **how a person finds and reads** leads, not **how a person socializes**. If an action does not help find, verify, or read FCL/LCL pages/posts/rate cards, it does not belong in the worker — and the stealth guard protects the account when FB signals limits.

### 4.1 Launch / profile hygiene (`launch_fb_browser.bat`)

Current launch:
`chrome.exe --user-data-dir=... --remote-debugging-port=9222 --no-first-run --restore-last-session [START_URL]`

Changes:
- Keep dedicated profile `C:\SBAutomation\FreightFB`, real Chrome 159, headed window, same user/pass session; never run two Chrome instances on same profile (existing `fb_browser_lock`).
- Add consistency-safe flags only:
  - `--lang=en-US` (matches observed `navigator.languages` `["en-US","en"]`)
  - `--no-default-browser-check`
  - `--disable-blink-features=AutomationControlled` was tried and **removed**: Chrome 159 shows the unsupported-command-line-flag infobar for it; real Chrome with CDP (`--remote-debugging-port`) and no `--enable-automation` already reports `navigator.webdriver=false`.
- Do **not** add `--enable-automation`, `--headless`, spoofed `--user-agent`, `--window-size` overrides on every launch, or extension automation noise (unless separately needed/verified). Keep `--remote-debugging-port` bound to localhost only; never expose CDP on LAN.
- Confirm profile state after launch: `navigator.webdriver === false`, `window.chrome` object, `languages`, screen/window sizes unchanged vs baseline probe, no automation banner.

### 4.2 Trusted input events — kill synthetic DOM clicks

Static audit + replacements:
- `scripts/fb_group_harvester.py:239` — "View more comments" loop calls `btn.click()` inside `page.evaluate`. Replace with bounded locator click through `human_click_locator` / `page.mouse` (open up to 2 expanders, pause 1–2 s after each, stop if not found).
- `scripts/fb_auto_chatter.py:205` — modal dismiss `btn.click()`. Replace with locate dismiss control + `human_click_locator`; if not found press `Escape` via trusted keyboard with pause; never loop.
- `scripts/fb_auto_chatter.py:436,506,544` — fallback `box.click()` after `human_click_locator` fails. Replace with: one Bézier retry with adjusted target, then skip target/log `click_failed`; never raw `.click()`.
- `scripts/fb_auto_chatter.py:532` — comment button raw `.click()`. Public commenting is already removed from outreach; delete dead helper or route through human click (no comments sent).
- New helpers in `fb_human.py`:
  - `human_click_selector(page, selector, timeout_ms=4500)` wraps `human_click_locator` with hover pre-move (mouse arc to target, 120–350 ms settle, press/release).
  - `human_key(page, key)` with down/up delay 60–140 ms; `human_escape(page)`.
  - `human_wheel_scroll(page, clicks=...)` using `page.mouse.wheel` with decaying steps and micro-pauses; keep existing `human_scroll`.
  - `human_open_photo` / `human_close_photo` from Workstream 2.
- Verification: grep for `.click()` / `page.evaluate` click calls in `scripts/fb_*.py` returns only helpers; runtime probe confirms `event.isTrusted === true` on click/pointer/key events.

### 4.3 Natural navigation and timing

Replace machine-like chains:
- **Navigation paths** (`page.goto` in `fb_auto_chatter.py:461,567,799`; `fb_group_harvester.py:383,420,496,575,653`; `fb_human.py` helpers already use clicks first):
  - New helper `human_goto(page, url, referer=None, reason="...")` that pauses 0.6–1.8 s, occasionally scrolls small amount, then `page.goto` only when in-app click isn't feasible; prefer clicking visible links/tabs (`Posts`, `About`, search result, post permalink) and `page.go_back()` to return.
  - For search discovery, type queries into Facebook search UI via `human_type` + Enter when selectors are reliable (`FILL: verify live`); fallback direct search URL only after UI failure.
  - Never chain search → page → about → back → next page with zero dwell; enforce `human_dwell(page, 2.0–7.0 s)` scaled to visible text length and `human_scroll` 1–3 steps.
- **Pacing controls** (config constants in `fb_human.py`/`fb_safety.py` style):
  - Pre-action micro-pause 100–450 ms; post-navigation settle 1.2–3.0 s; reading dwell 2–7 s; photo open dwell 1.5–3.5 s; photo close settle 0.5–1.2 s.
  - Micro-break: 10% chance 8–25 s idle after a page; short break every 4–6 pageviews: 30–90 s idle (`human_idle` existing); ensure worker stays within scheduler interval (autochat 10 min, harvest 20 min; watcher 3 min stays off).
  - Keep existing between-DM 45–115 s pauses and daily caps (`FREIGHT_FB_DAILY_CAP` default 20, current warmup 12/day observed); do not increase sends in this plan.
  - Scheduler jitter in `cloud_scheduler.py` for FB jobs: add `jitter=30`–`60` seconds to `fb_harvest` / `fb_autochat` / `fb_organic` intervals so runs don't land on exact minute marks; leave Alibaba jobs unchanged.
- **Sequence variety:** rotate order of source passes already exists for queries; add per-run cap on clicks/actions (e.g., max 30 UI actions per harvest run, 12 per autochat run, 10 photo opens per harvest run). Stop worker early when budget spent instead of racing the clock.
- **No interaction pollution:** never like, react, follow, share, comment, join, save, or click notifications; public view/scroll/photo open/close only. Never click Messenger dock/inbox; all DM sends stay in existing `fb_human` flow with recipient verification.

### 4.4 Detection feedback & circuit breaker

**New `scripts/fb_stealth_guard.py`**
- `check_page_health(page) -> str | None`:
  - URL contains `/login`, `/checkpoint`, `/recover`, `/suspended`, `/disabled`.
  - Body text markers: `"temporarily blocked"`, `"we limit how often"`, `"try again later"`, `"unusual activity"`, `"confirm your identity"`, `"security check"`, `"you're restricted"`, `"your account has been locked"`, `"action blocked"`.
  - Response/network failures surfaced as repeated 4xx/5xx during browser requests (optional CDP network counters; keep simple first pass).
- On detection:
  1. Log `[STEALTH_GUARD] <reason> url=...` with timestamp.
  2. Trigger existing channel pause (`fb_safety` `FB_PAUSE_FLAG_FILE` / API pause path, whichever current scheduler checks via `_skip_if_channel_paused("facebook", ...)`); set cooldown backoff (e.g., 1 h first, then 4 h, 12 h max; never exponentially tighter).
  3. Send Telegram alert via existing `send_telegram_alert` (API base available in worker args).
  4. Raise/return stop so worker exits cleanly; **never retry through a checkpoint or hammer the same page.** Resume only after manual unpause or cooldown as existing policy allows.
- Wire guard after each navigation/click batch in `fb_group_harvester.py`, `fb_auto_chatter.py`, `fb_messenger_watcher.py` (when enabled), `fb_organic_activity.py`, and before/after photo opens.
- Add kill switch env `FREIGHT_FB_STEALTH_GUARD=1` default on; no auto slider solvers for FB (none observed; do not add aggressive captcha grinding).

### 4.5 Instrumentation — `scripts/fb_stealth_probe.py`

A read-only diagnostic script (manual run, not scheduled):
- Connects to `:9222` CDP, selects active FB tab, runs:
  - `Runtime.evaluate` fingerprint snapshot: `navigator.webdriver`, UA, languages, platform, plugins, screen/window/inner dimensions, devicePixelRatio, WebGL vendor/renderer, `document.hasFocus()`, `visibilityState`, `Notification.permission` maybe.
  - Installs a temporary capture-phase event recorder on the page: records `{type, isTrusted, detail, pointerType, x, y, time}` for `pointerdown`, `mousedown`, `mouseup`, `click`, `keydown`, `keyup`, `wheel`; dumps results via binding or `window.__fbProbeEvents` read after a dry run.
  - Performs one bounded dry sequence: scroll Page 2 steps, open one candidate photo, close it, wait; **no sending, no reacting, no inbox**.
  - Checks page health before/after; writes `data/fb_stealth_probe.jsonl` and prints summary.
- Acceptance: `webdriver=false`, all synthesised click/key/pointer events `isTrusted=true`, pointer/mouse event sequence includes `pointermove`/`mousemove` before `mousedown`, wheel events present for scroll, photo dialog opened/closed clean, no console errors, no pause flag triggered.
- Run before and after navigation/click changes to catch regressions.

---

## 5. Phased Plan (Files + Checklist)

### Phase 1 — FCL + ACL scope correction (no browser risk)

**Files:** `scripts/fb_human.py`, `scripts/fb_group_harvester.py`, `scripts/fb_auto_chatter.py`, `scripts/fb_safety.py`, `backend/app/services/llm_client.py`, `backend/app/services/chat_reviewer.py`, `backend/app/services/sourcing_strategist.py`, `backend/app/services/state_machine.py`, `backend/app/services/exporter.py`, `frontend/src/pages/ComparisonPage.tsx` (verify), `frontend/src/components/ForwarderDrawer.tsx` (verify), `backend/tests/test_facebook_optimization.py`, new tests.

- [x] Add `detect_fb_service_modes()` with Air/LCL/FCL markers + negation guards + Chinese terms; switch all FB harvester/chatter/verify callers.
- [x] Remove false fallback labels from stored `service_modes`; keep priority ranking separate.
- [x] Extend FB keyword/vetting lists with FCL markers; verify FCL-only page passes freight vetting and junk filters still reject non-freight pages.
- [x] Channel-conditional FCL prompts in `llm_client.py` (Facebook allow per advertised modes; Alibaba unchanged).
- [x] Channel-conditional reviewer rule 7 (`chat_reviewer.py`) + deterministic fallback; sourcing strategist FCL queries for Facebook only.
- [x] Build balanced LCL/FCL query bank in `ROTATING_PH_QUERY_PAIRS` (English + Chinese) and fair source fan-out across groups, search posts, Ad Library; stop `queries[0]`-only Ad Library starvation.
- [x] Add reachability pre-check/ranking (`has_message_button` / Messenger reachable) so no-button Pages do not consume DM target slots; log per-source yield/mode mix/reachability.
- [x] Verify FCL extraction regex handles `20GP`, `40GP`, `40HC`, `40HQ`, `20ft`, `40ft`, currency prefixes/units; tests for stored quote fields.
- [x] Add FCL columns to Active Comparison export; verify frontend FCL chips/filters render combinations.
- [x] Update tests; run `pytest backend/tests/test_facebook_optimization.py` and relevant state machine/LLM tests; run outbound gates script.
- [x] Update [[Facebook Air & LCL Optimization Plan]] note callout: scope change proposed/shipped.

### Phase 2 — Vision key + quote-only scan endpoint

**Files:** `backend/app/services/vision_ocr.py`, `backend/app/services/rate_cards.py` (new) or `state_machine.py` helper, `backend/app/api/forwarders.py`, `backend/app/schemas.py`, `backend/tests/test_rate_card_scan.py` (new), `.env`/Settings key (manual config, never committed).

- [ ] Configure `llm_api_key` in Settings UI or `.env` (manual config — key currently empty); verify current Qwen model accepts image input; fallback `qwen-vl-plus` cleanly. (`FILL: verify live`)
- [x] Harden `transcribe_rate_card_image` with structured result (`ok/reason/text`) and size/type checks; update `forwarders.py` caller compatibility.
- [x] Extract quote-only parse helper from `process_inbound_reply` (no Message, no state transition, no auto-reply).
- [x] Add `POST /api/forwarders/{id}/rate-card-scan` multipart endpoint with attachment save, OCR, quote-only update, mode union, attachments_json append, conflict report.
- [x] Add feature flag `FREIGHT_FB_RATE_CARD_SCAN` default off until Phase 3 verifies; kill switch on endpoint path via flag optional.
- [x] Tests: mock vision returns Air/LCL/FCL rate text → quote fields filled, `service_modes` unioned, message count unchanged, state unchanged; empty/placeholder OCR → no quote damage, 200 with `ocr_ok=false`; oversize/wrong extension → 400; existing `/paste-reply` behavior unchanged.
- [ ] Live smoke with a sample rate-card PNG: endpoint returns FCL + Air/LCL text, no message row created. (`FILL: verify live`)

### Phase 3 — FB photo click + rate-card pipeline

**Files:** `scripts/fb_media.py` (new), `scripts/fb_contacts.py`, `scripts/fb_group_harvester.py`, `scripts/fb_auto_chatter.py`, `scripts/fb_human.py` (helpers), `scripts/fb_safety.py` (maybe import guard), tests if applicable, `docs/Learned Playbook.md` note update after live formula confirmed.

- [x] Implement `collect_photo_candidates` with avatar/logo filters, scope caps, srcset highest-res URL, photo-grid anchors.
- [x] Implement `open_photo_human` / `close_photo_human` with Bézier clicks, photo viewer detection, 1.5–3.5 s dwell, max 2 slides, timeout skip, no JS `.click()`.
- [x] Implement `download_rate_card`: `context.request.get`, content-type/magic-byte check, 8 KB–10 MB bound, SHA-256 dedupe, persistent seen-hash state, per-run caps.
- [x] Wire scanning into harvester pages/posts/groups and chatter page scrape; submit multipart to `/rate-card-scan`; count real `rate_cards_downloaded`, log OCR/parse outcomes.
- [x] Ensure scan runs only on public Page/group surfaces; never opens Messenger inbox/thread; never blocks or aborts DM send on scan failure.
- [ ] Add `FREIGHT_FB_RATE_CARD_SCAN=1` after tests; verify `rate_cards_downloaded > 0` on a real image rate card in dry run. (`FILL: verify live`)
- [x] Update `fb_group_harvester` result JSON (`rate_cards_downloaded` no longer literal 0) and logs.

### Phase 4 — Stealth hardening + probe

**Files:** `launch_fb_browser.bat`, `scripts/fb_human.py`, `scripts/fb_group_harvester.py`, `scripts/fb_auto_chatter.py`, `scripts/fb_organic_activity.py`, `scripts/fb_messenger_watcher.py` (click paths only), `scripts/cloud_scheduler.py`, `scripts/fb_stealth_guard.py` (new), `scripts/fb_stealth_probe.py` (new), tests/static gate script `scripts/test_fb_no_synthetic_clicks.py` (optional).

- [x] Update `launch_fb_browser.bat` with consistency flags (`--lang=en-US`, `--no-default-browser-check`; `--disable-blink-features=AutomationControlled` removed after live Chrome 159 showed its unsupported-flag infobar); verify session/profile intact, `navigator.webdriver=false`. (flags updated; live profile + probe check `FILL: verify live`)
- [x] Replace all JS/DOM `.click()` and fallback `.click()` in FB scripts with `human_click_selector` / `human_click_locator`; add hover pre-move + micro-pauses; remove dead comment-click helper.
- [x] Add `human_goto` / prefer in-app clicks and `page.go_back()`; remove unnecessary direct `page.goto` chains; add typed search path where selectors reliable (`FILL: verify live`).
- [x] Add timing/dwell/break helpers and per-run action caps; add APScheduler jitter for FB jobs only; keep daily caps and between-DM sleeps.
- [x] Build `fb_stealth_guard.py`; wire into all FB workers; test simulated checkpoint/URL/login -> pause flag + Telegram + clean exit; verify scheduler skips paused channel.
- [x] Implement L2 focused-human discovery flow (search by typing, scroll/scan results, open Page/Posts/About/photos with dwell, close/back, compare/skip; no L3 likes/comments/follows/joins); add pacing/session-shape config per worker. (live selectors `FILL: verify live`)
- [x] Build `fb_stealth_probe.py`; capture baseline fingerprint + event trust log; run dry scroll/photo-open/close; assert all trusted and no health signals. (script built + import-checked; live run `FILL: verify live`)
- [x] Grep gate: no `btn.click()` / `box.click()` / `evaluate` click calls in `scripts/fb_*.py` except inside `fb_human.py` helpers/CDP input wrappers. (`scripts/test_fb_no_synthetic_clicks.py` passes)

### Phase 5 — Verification, rollout, rollback

- [x] Run backend test suite + FB optimization tests + outbound gates script; note known pre-existing failure `tests/test_alibaba_send.py::test_requeue_unsent_alibaba_resets_only_unmessaged_leads` if still present, not caused by this work. (117 passed, 2 pre-existing unrelated failures: that Alibaba requeue test + `test_twocaptcha.py::test_solve_endpoint_disabled_when_no_key`; static click gate passed)
- [x] Run frontend build if frontend touched. (`npm run build` passed earlier)
- [ ] Live acceptance sweep on `:9222` in a quiet window with live worker disabled for message sends (dry observation first): (`FILL: verify live`)
  - One text-only FCL Page → `service_modes` contains `fcl`.
  - One ACL Page → contains `air,lcl`.
  - One Page with image-only rate card → photo clicked/closed, downloaded, OCR parsed, quote fields populated, no duplicate on second run.
  - One Page with no key path simulated → `ocr_ok=false` logged, no quote damage.
  - Export contains FCL columns/values.
  - Unread badge snapshot before/after unchanged; Messenger watcher still off; no workmate thread touched.
- [ ] Rollout flags: `FREIGHT_FB_INCLUDE_FCL=1`, `FREIGHT_FB_RATE_CARD_SCAN=1` after verification; `FREIGHT_FB_STEALTH_GUARD=1` default on; kill switches documented. (`FILL: verify live`)
- [ ] Rollback: set flags off; endpoint additive no schema break; restore old launch bat if profile issue.

---

## 6. Acceptance Tests

| ID | Given / When | Then | Evidence |
|---|---|---|---|
| T1 | FCL-only text: "FCL 20ft/40ft/40HQ China to Manila" | `service_modes == "fcl"`; freight vetting passes; not rejected as junk | pytest + live log |
| T2 | Mixed text: "Airfreight PHP25/kg, LCL PHP6700/CBM, 40HQ FCL" | `service_modes == "air,lcl,fcl"` | pytest |
| T3 | Air-only page / LCL-only page | `"air"` / `"lcl"` respectively; negation guard blocks false tags | pytest |
| T4 | Alibaba lead / prompt / reviewer run | FCL still stripped; Alibaba no-FCL prompt unchanged | existing Alibaba tests + new channel-gate test |
| T5 | FB Page with image-only rate card in harvester/chatter | Photo opens via trusted human click, dialog closes with Escape, one image downloaded, OCR fills Air/LCL/FCL quote fields, `rate_cards_downloaded` increments | live log + DB quote + screenshots/log counters |
| T6 | Same image on rerun or same hash | Deduped; zero duplicate downloads/OCR calls | state file/log |
| T7 | Empty vision key or OCR model failure | Endpoint returns `ocr_ok=false` reason; no quote overwrite; worker continues other leads | pytest mock + live log |
| T8 | Photo click fails (no dialog) | Logs `photo_open_timeout`, skips, no retry loop; scan budget preserved | live/log or unit mock |
| T9 | Stealth probe dry sequence | `navigator.webdriver=false`; click/key/pointer events `isTrusted=true`; wheel/pointermove precede click; photo modal opens/closes; no console errors | `data/fb_stealth_probe.jsonl` |
| T10 | Simulated checkpoint/login/limit text | `fb_paused.flag` set, Telegram alert sent, worker exits cleanly, scheduler skips channel; no retry storm | unit/script test |
| T11 | FB worker run with shared account | No Messenger thread opened, unread badge count unchanged before/after, `inbox_watcher_enabled=0`, no mark-read | browser snapshot + logs |
| T12 | Excel export + Comparison UI | Active Comparison includes FCL columns; FCL chip/filter displayed for `fcl` leads | openpyxl test + frontend build |
| T13 | Full regression | `pytest backend/tests/test_facebook_optimization.py` and relevant suites pass; outbound gates pass; only known pre-existing failure allowed | test output |
| T14 | Balanced query bank + source fan-out | Every pass executes at least one FCL-targeted and one LCL-targeted query across all four sources; per-source lead/mode mix logged | run log |
| T15 | Reachability pre-check | Known no-button Pages do not consume DM target slots; Messenger-reachable leads ranked first; WA-routed contacts still saved | chatter log + DB |
| T16 | L2 human discovery flow | Search typed in UI; result/page/post/photo steps follow scroll+dwell+click path; event probe all `isTrusted=true`; zero likes/comments/follows/joins/inbox clicks in action log | run log + probe + static audit |

---

## 7. Risks & Guardrails

| Risk | Impact | Mitigation |
|---|---|---|
| Scope conflict: old plan/tests deliberately stripped FCL | Regressions, confused reviewers, Alibaba lane polluted | Channel-conditional FCL flag; update old plan note; tests assert Alibaba still strips FCL |
| Extra photo clicks/navigation increase account signal | Shared FB account warning/checkpoint | Public surfaces only, hard action/photo caps, human trusted input/timing, stealth guard pause + Telegram on any warning, never retry through block |
| Vision OCR cost / latency / wrong rate extraction | Unnecessary API calls or wrong quotes | Strict image prefilter + per-run caps + SHA-256 dedupe + require key; quote-only parse fills empty fields, keeps raw OCR text, conflict report; no auto-message on parsed rate |
| Shared-account read receipts | Workmate unread badges disappear | No Messenger inbox/thread opens outside existing one-shot send; watcher stays off; unread snapshot check in acceptance; no `paste-reply` misuse for scans |
| Synthetic event tells remain in dead code paths | Detection surface | Static grep gate + runtime `isTrusted` probe; remove dead comment helper instead of leaving raw `.click()` |
| Fingerprint spoofing inconsistency | Worse than baseline | No UA/timezone/canvas spoofing; only real Chrome profile + consistent flags; verify baseline probe before/after |
| Scheduler/worker contention | Two workers drive same Chrome tab | Existing `fb_browser_lock` stays mandatory; jitter only changes start timing; no parallel FB worker runs |
| Vision key handling | Key leak in logs/docs | Never echo key; only length/configured boolean in logs; configure via Settings/.env |

---

## 8. `FILL: verify live`

- Exact DOM selectors for FB photo theater dialog, close button, carousel next dots/arrow, and "See full size" behavior at current FB layout — currently assumed generic `div[role="dialog"] img`.
- Whether `div[role="dialog"]` photo viewer appears for Image posts in Ad Library / search posts / group feed cards or whether the card opens a permalink/modal first; record selector paths for each of the 4 sources.
- Whether `qwen3.8-flash` on DashScope intl accepts `image_url`; if not, confirm `qwen-vl-plus` fallback model and latency/cost.
- Required `Referer`/headers on `context.request.get` for `scontent.*.fbcdn.net` rate-card images.
- Actual FB Page/group photo image URL resolution from `srcset`/`currentSrc` after lazy loading and scrolling; confirm no blurred placeholder URLs are fetched.
- Current daily caps / active hours / warmup values after any scheduler changes; do not raise caps as part of this plan.
- Logged-in account health on `:9222` (account status page) before live test; back up state files (`data/fb_freight_state.json`, `data/fb_harvester_state.json` if present) and profile session before changing launch flags.

---

## 9. File Map

**New files**
- `scripts/fb_media.py` — photo candidate collection, human click/open/close, rate-card download/validation/dedupe.
- `scripts/fb_stealth_guard.py` — page health detection, pause flag + Telegram + clean stop.
- `scripts/fb_stealth_probe.py` — read-only CDP fingerprint + `isTrusted` event probe.
- `backend/app/services/rate_cards.py` — quote-only rate-card scan orchestration (or helper extracted from `state_machine.py`).
- `backend/tests/test_rate_card_scan.py` — OCR mock + no-side-effect tests.
- `backend/tests/test_fb_media.py` — Phase 3 tests: image validation, SHA-256 dedupe, scan gating/counters.
- `backend/tests/test_fb_stealth_guard.py` — simulated checkpoint/URL/limit text → pause flag + Telegram + 1h/4h/12h escalation + channel skip.
- `scripts/test_fb_no_synthetic_clicks.py` — static AST/string-literal gate for synthetic `.click()` in `scripts/fb_*.py` (whitelists `fb_human.py`).

**Modified files**
- `scripts/fb_human.py` — FCL detector helpers, trusted-click/escape/photo/goto helpers, timing utilities.
- `scripts/fb_group_harvester.py` — FCL-enabled modes, photo scan wiring, real counters, trusted comments click.
- `scripts/fb_auto_chatter.py` — FCL prompts/modes, page photo scan, modal/fallback human clicks, dwell/timing.
- `scripts/fb_contacts.py` — additive photo candidate collection in deep page scrape.
- `scripts/fb_safety.py` — FCL keyword/vetting alignment if needed.
- `scripts/cloud_scheduler.py` — FB job jitter only.
- `launch_fb_browser.bat` — safe launch flags.
- `backend/app/services/vision_ocr.py` — structured result/error reason + model fallback hardening.
- `backend/app/services/llm_client.py` — channel-conditional FCL prompts + quote extraction confirmation.
- `backend/app/services/chat_reviewer.py` — channel-conditional reviewer rule.
- `backend/app/services/sourcing_strategist.py` — Facebook-only FCL query allowance.
- `backend/app/services/state_machine.py` — reusable quote extraction helper (no behavior change for inbound).
- `backend/app/services/exporter.py` — Active Comparison FCL columns.
- `backend/app/api/forwarders.py` + `backend/app/schemas.py` — new quote-only rate-card scan endpoint.
- `frontend/src/pages/ComparisonPage.tsx`, `frontend/src/components/ForwarderDrawer.tsx` — verify/add FCL mode chip/filter if missing.
- `backend/tests/test_facebook_optimization.py` — updated FCL/ACL truth table.
- Docs: this note, [[Facebook Air & LCL Optimization Plan]] scope callout, [[Session Log & Changelog - 2026-12-18]] section 9.
