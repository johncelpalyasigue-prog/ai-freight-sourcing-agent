# FreightAgent PH — Implementation Plan: WhatsApp Web One-Shot Outreach, Full Viber Capture & Manual-Search / Excel Link Fixes

**Date:** 2026-12-17  
**Mode:** Air Freight + LCL Sea Freight Only · Strict One-Shot Outreach · Portable `.exe` Compatible

---

## Part 0 — Verified Root-Cause Audit ("Hindi Makita sa Facebook Search pero Nasa Excel")

Verified directly against the exported Excel workbook (`75` active rows) and `data/freight_agent.db`:

1. **34 / 75 active rows (45%) are Alibaba suppliers — NOT Facebook pages — but `Source Channel` displays `manual`.**
   - Examples: `Shenzhen Yucheng International Transport Co., Ltd`, `Zjarun Logistics Technology Co., Ltd.`, `Shenzhen Yulong...`, `HONZA...`, `Pst International...`, `Muwei...`, etc.
   - Their URL is `https://*.en.alibaba.com/company_profile.html`, buried in **Column AI (`Website`)** off-screen. Searching these names on Facebook naturally yields 0 results.
2. **21 / 34 Facebook rows are numeric `profile.php?id=615...` / `facebook.com/615...` pages or Chinese/English hybrid names.**
   - Facebook Search frequently hides new `615...` business pages, overseas pages, and mixed Chinese/English names (e.g. `DH Logistics - 广州德华国际供应链`, `盛航国际Guangzhou Shenghang...`, `广州泽优国际xuying`), even though their **direct URL opens immediately**.
   - In the current Excel export (`backend/app/services/exporter.py`), `Website` is at Column AI and is **plain text (not a clickable hyperlink)** with no direct Messenger chat link.
3. **3 Facebook leads have missing or Group-Post-only URLs or polluted names:**
   - `Issay Trixie Chen (China-Philippines sea freight promoter)` — no URL saved + parenthetical suffix makes FB Search fail.
   - `Import Cargo Visayas Philippines` — no URL saved (originated from a FB Group post).
   - `KF21 Logistic Services` — saved URL is a FB Group post (`facebook.com/groups/.../posts/...`), not a searchable FB Page.
4. **A few non-PH / non-forwarder legacy leads remain active from before the stricter filter:**
   - `AirSea Freight Forwarder` (`airseaindia.com`), `China to SA Shipping DDP Door to Door`, `Gulf Star Shipping service`, `Shenzhen Cargo Dry Desiccant Co.,Ltd`.

---

## Part 1 — Agreed Design: WhatsApp Web One-Shot Outreach

Based on `/grill-me` decisions:

| Decision | Spec |
|---|---|
| **Outreach Channel** | **WhatsApp Web** via Playwright + dedicated Chrome profile (`data/wa_chrome_profile`), completely isolated from FB `:9227` and Alibaba Chrome. Zero screen/keyboard takeover. |
| **Account & Mode** | **Dedicated WhatsApp account** + **Strict One-Shot Air + LCL Only** inquiry (no FCL, no auto-reply/follow-up; humans take over replies). |
| **Target Numbers** | Try all normalized E.164 numbers (`whatsapp_number` → `viber_number` → `phone_numbers_json`), deduplicated. If WhatsApp reports `"Phone number shared via url is invalid"`, mark `wa_status = "not_on_whatsapp"` and skip cleanly. |
| **Eligibility** | **Immediate (`0 hr`) parallel reach** for any lead with ≥1 valid phone/WA/Viber number that is NOT `DISQUALIFIED_HARD`, NOT `COMPLETE_*`, NOT actively replying (`last_reply_at`, `REQUESTING_WAREHOUSE_DETAILS`, `PARTIAL_QUOTE_FOLLOWUP`), and NOT already checked/sent on WhatsApp. |
| **3-Layer Fail-Closed Guard** | (1) SQLite `wa_status` + `messages(channel="whatsapp", direction="outbound")`, (2) `data/wa_state.json` normalized-phone blocklist (1-shot per unique phone number globally), (3) **Live WhatsApp Web DOM check** (if chat already has ANY existing message bubble → abort & mark `wa_status = "already_chatted"`). |
| **Post-Send Verification** | Confirm the newly sent outbound message bubble + checkmark renders in DOM before recording `wa_status = "sent"` and logging the `Message` row. |
| **Message Style** | Clear **English** (universal for `+63` PH and `+86` China) with **4–5 natural rotating Air + LCL One-Shot variations** + company greeting (zero FCL, zero HC). |
| **Anti-Ban Pacing & Controls** | Configurable in Settings: default **12 new numbers/day** (`wa_daily_limit`), **90–180s** random inter-send delay, **Active Hours** (`active_hours_start..active_hours_end`, default 9 AM–8 PM), **WhatsApp Outreach ON/OFF** toggle (`wa_outreach_enabled`), 1-click **"Connect WhatsApp QR"** button, manual **"Run WA Batch"** button, and auto-pause on QR/logout/warning banner. |

---

## Part 2 — Full Viber Number Capture & Backfill (No Viber Desktop Automation)

1. **Multi-Source Viber Extraction**
   - Reuse & extend `scripts/fb_contacts.py` (`parse_contacts_from_text_and_links`) across:
     - **Facebook Deep Scraper** (already wired: Bio/Intro, Posts, CTA links, `About -> Contact Info`).
     - **Alibaba Harvester & Chatter** (`scripts/alibaba_harvester.py`, `scripts/alibaba_chatter.py`): scan supplier profile text/descriptions for `viber` / `+63` / `wa.me` numbers and persist to `viber_number` / `whatsapp_number`.
     - **Website Crawler / Discovery** (`backend/app/services/crawler.py` or equivalent): extract `viber://` links and `Viber:` labeled phone numbers into `viber_number`.
2. **One-Time DB Backfill (`scripts/backfill_contacts_and_urls.py`)**
   - Scan all existing leads (`notes`, `messages`, `phone_numbers_json`) to populate missing `viber_number`, normalize `whatsapp_number` to E.164 (`+63...` / `+86...`), extract any hidden FB group/page URLs from `notes`, and clean parenthetical suffixes from `company_name` (moving descriptors to `notes`).

---

## Part 3 — Fix Manual Facebook Search & Excel Usability

1. **Human-Readable `Platform` Column & Clickable Links Near Front of Excel (`backend/app/services/exporter.py`)**
   - Infer accurate platform label from `website_url` + `source`: **`Facebook`**, **`Alibaba`**, **`Web`**, or **`Manual (No URL)`** instead of raw `manual` for everything.
   - Move **`Direct Page / Store Link`** (clickable Excel hyperlink!) and **`Direct Chat Link`** (`https://www.facebook.com/messages/t/<id>` for FB numeric pages, `https://wa.me/<digits>` for WhatsApp, `viber://chat?number=<e164>` for Viber) near the front columns — NOT hidden at Column AI.
   - Add **`FB Chat Status`** & **`FB Exact Reason`** columns populated from **deterministic bot observations (zero guesswork)**:
     - `SENT_VERIFIED` (confirmed outbound bubble in Messenger DOM + timestamp)
     - `ALREADY_IN_MESSENGER` (existing thread detected — workmate-safe skip)
     - `NO_MESSAGE_BUTTON` (page opened, exact CTA observed e.g. `WhatsApp button only` / `Add Friend only` / `Follow only`)
     - `NON_FRIEND_RESTRICTED` (exact Facebook DOM banner e.g. `"You can't message this account"` / disabled composer)
     - `PAGE_UNAVAILABLE` (`"This content isn't available"` / dead link)
     - `NO_FB_PAGE_URL` (group post only or no FB URL)
     - `NOT_ATTEMPTED_YET` (queued, not visited yet)
     - `N/A (Alibaba/Web)`
   - Save optional proof screenshot (`data/fb_runs/fb_proof_<id>.png`) on `NO_MESSAGE_BUTTON` / `NON_FRIEND_RESTRICTED` / `PAGE_UNAVAILABLE` so the team has visual evidence instead of guesses.
   - Add **`WA Status`** column (`WA Sent` / `Not on WA` / `Already Chatted` / `Pending WA`) to both `Active Forwarder Comparison` and `Contacts Ready (WA & Viber)` tabs.
   - Keep `Contacts Ready (WA & Viber)` focused on leads with actionable WhatsApp, Viber, Phone, WeChat, or clickable Direct Link.
2. **Prevent Unsearchable FB Leads Going Forward (`scripts/fb_group_harvester.py`)**
   - Never save a Facebook lead without a valid canonical URL (Page URL, `profile.php?id=...`, or Group Post URL fallback clearly tagged).
   - Strip noisy parenthetical notes from `company_name` at harvest time so Facebook names match the actual page title.
   - Optional 1-click **"Verify FB Links"** check that flags dead/unavailable FB URLs (`This content isn't available`) so the team doesn't waste time searching deleted pages.
3. **Clean Legacy Non-PH / Non-Forwarder Rows**
   - Review/disqualify obvious non-PH / non-forwarder legacy rows (`AirSea Freight Forwarder` India, `China to SA Shipping`, `Gulf Star Shipping`, `Shenzhen Cargo Dry Desiccant Co.,Ltd`) with clear audit reason in `notes`.

---

## Part 4 — File-by-File Implementation Checklist

### Database & Backend (`backend/app/`)
- `models.py` & `database.py`:
  - Add columns on `forwarders`:
    - `wa_status` (`String(32)`, nullable: `sent`, `not_on_whatsapp`, `already_chatted`, `failed`, `None`), `wa_last_checked_at` (`DateTime`), `wa_sent_number` (`String(32)`).
    - `fb_outreach_status` (`String(32)`, nullable: `SENT_VERIFIED`, `ALREADY_IN_MESSENGER`, `NO_MESSAGE_BUTTON`, `NON_FRIEND_RESTRICTED`, `PAGE_UNAVAILABLE`, `NO_FB_PAGE_URL`, `NOT_ATTEMPTED_YET`), `fb_outreach_reason` (`Text`), `fb_outreach_checked_at` (`DateTime`).
  - Add columns on `app_settings`: `wa_outreach_enabled` (`Boolean`, default `False` until QR connected), `wa_daily_limit` (`Integer`, default `12`), `wa_min_delay_sec` (`Integer`, default `90`), `wa_max_delay_sec` (`Integer`, default `180`).
  - Safe additive SQLite `ALTER TABLE` migrations in `database.py` (preserves all existing data).
- `schemas.py`, `api/settings.py`, `api/serializers.py`, `api/forwarders.py`:
  - Expose `wa_status`, `wa_sent_number`, `wa_last_checked_at`, and inferred `platform` (`Facebook` / `Alibaba` / `Web`).
  - Expose WA settings fields.
- `api/discovery.py`:
  - Add `POST /api/discovery/wa-connect-qr` (opens visible Chrome to `web.whatsapp.com` using `data/wa_chrome_profile`).
  - Add `POST /api/discovery/wa-run-batch` (triggers `wa_chatter` worker via `build_worker_cmd`, works both in dev venv and frozen `.exe`).
  - Add `GET /api/discovery/wa-status` (returns session readiness, today's WA sent count, eligible queue count).
- `services/exporter.py`:
  - Accurate `Platform` column (`Facebook` / `Alibaba` / `Web`).
  - Clickable hyperlinks for `Direct Page / Store Link`, `Direct Chat / WA Link`, and `Viber` + `WA Status` column.
- `services/crawler.py` (if present): extract `viber_number` via `parse_contacts_from_text_and_links`.

### Scripts (`scripts/`)
- `scripts/wa_lock.py`: Single-instance process lock for WhatsApp Chrome profile.
- `scripts/wa_chatter.py`:
  - Supports `--connect-qr` (interactive QR scan), `--dry-run`, `--limit N`, and live batch mode.
  - Uses Playwright persistent context at `DATA_DIR / "wa_chrome_profile"` (minimized/background after QR login).
  - Enforces Active Hours, daily cap (`wa_daily_limit`), 3-layer fail-closed guard (`wa_status` + `wa_state.json` normalized phone set + live DOM existing-chat check), invalid-number detection (`not_on_whatsapp`), 4–5 rotating English Air+LCL One-Shot templates, human typing + 90–180s delay, post-send checkmark verification, and auto-pause on QR/logout/warning.
- `scripts/backfill_contacts_and_urls.py`:
  - Backfills Viber/WA normalized numbers & URLs from existing DB `notes`/`messages`, cleans polluted names, and flags legacy non-PH/non-forwarder leads.
- `scripts/alibaba_harvester.py` & `scripts/fb_group_harvester.py`:
  - Add Viber extraction on Alibaba text; enforce canonical FB URL + clean name on FB harvest.
- `scripts/idle_worker.py` & `scripts/cloud_scheduler.py`:
  - Schedule `wa_chatter` during Active Hours when `wa_outreach_enabled` is ON.

### Frontend (`frontend/src/`)
- `api/client.ts`: Add WA settings fields + `connectWhatsAppQR()`, `runWhatsAppBatch()`, `getWhatsAppStatus()`.
- `pages/SettingsPage.tsx`: Add **WhatsApp Web Outreach** card (ON/OFF toggle, Daily Cap input, **Connect WhatsApp QR** button, **Run WA Batch Now** button, live session/quota indicator).
- `pages/ComparisonPage.tsx` & `components/ForwarderDrawer.tsx`:
  - Show clear `Platform` pill (`Facebook` / `Alibaba` / `Web`) + clickable Page/Store link.
  - Show `WA Status` badge (`WA Sent`, `Not on WA`, `Already Chatted`, `Pending WA`).
  - Show saved `Viber` number with 1-click Copy + `viber://chat?number=...` button.

### Packaging & Verification
- `launcher.py`, `FreightAgentPH.spec`, `build_exe.bat`:
  - Register `wa_chatter` and `backfill_contacts_and_urls` in `launcher.py` frozen worker dispatch.
  - Ensure `build_exe.bat` preserves `dist/FreightAgentPH/data/` (including `wa_chrome_profile` and `freight_agent.db`) on rebuild.
- Tests (`backend/tests/test_whatsapp_outreach.py`):
  - Unit tests for phone normalization, 0-hr eligibility filter, 3-layer deduplication, rotating Air+LCL templates (no FCL / no HC), invalid-number handling, existing-chat abort, and Excel `Platform` + clickable links export.
  - Run full pytest suite + frontend `npm run build` + `build_exe.bat` smoke test.
