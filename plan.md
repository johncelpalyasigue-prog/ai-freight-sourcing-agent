# Implementation Plan — Full Polish: Deep FB WhatsApp/Viber/Phone Scraper + 5 Core Agent Upgrades + Portable `.exe` Rebuild

## 1. Goal & Context

Make **FreightAgent PH** truly production-ready for daily shared-account Air + LCL 1-shot sourcing by combining:

1. **Deep Facebook Contact Extraction (WhatsApp + Viber + Phone/Mobile)** — separate columns in SQLite, Dashboard, Excel, and Telegram handoff alerts, captured even when an FB Page has **no Messenger button** (without bypassing private profile privacy walls).
2. **5 Core Automation Agent Reliability Upgrades** (fixing real issues observed in live DB & logs):
   - Fix **infinite retry waste** on unreachable/personal leads (`KF21`, `Issay Trixie Chen` wasting 2/3 target slots every run).
   - Add **Post-Send Delivery Verification on Facebook Messenger** (confirm composer cleared or new `"by You:"` bubble rendered before marking `INITIAL_SENT` — parity with Alibaba).
   - Tighten **Non-Forwarder / Product-Factory Filter** (prevent messaging product manufacturers like `Shenzhen Cargo Dry Desiccant Co.,Ltd`).
   - Add **Configurable Active Hours Window + 1-Click "Sync Workmate Chats" UI Button** (avoid simultaneous workmate clicks & FB checkpoints).
   - Add **Auto Daily SQLite Backup + Clear Outreach Proof Badges** (`Sent 1-Shot`, `Workmate Existing`, `WA/Viber Only`, `Scraped Only`).
3. **Safe DB-Preserving Portable `.exe` Rebuild (`dist\FreightAgentPH\FreightAgentPH.exe`)** — keeping all contact & outreach data in persistent `data\freight_agent.db` with automatic `.bak` backup and schema migration.

---

## 2. Target Architecture

```mermaid
flowchart TD
    CFG["Settings & Active Hours Guard<br/>one_shot_outreach_only · inbox_watcher_enabled<br/>active_hours_start / active_hours_end (PHT)"]
    HARV["Air + LCL Harvesters + Strict Non-Forwarder Filter<br/>Rejects product factories (desiccant/machinery/packaging)<br/>Captures WA / Viber / Phone from public FB posts upfront"]
    CHAT["FB Auto-Chatter (1-Shot Air + LCL)<br/>1. Skip skipped_unreachable_ids (no infinite retries)<br/>2. Open Page -> Deep Contact Scrape (Intro + Links + About/Contact Info)<br/>   Saves WhatsApp, Viber, Phone (+63 / +86) EVEN IF no Message button<br/>3. 3-Layer Workmate-Safe Guard (DB + State + Live DOM prior-outbound)<br/>4. Send 1-Shot Air+LCL Opener (asks for WhatsApp/Viber too)<br/>5. Post-Send Delivery Confirmation (composer cleared / bubble verified)"]
    DB[("SQLite DB (data/freight_agent.db)<br/>+ viber_number column<br/>+ Auto Daily Backup (data/backups/, 7-day retention)")]
    OUT["Team & Workmate Visibility<br/>• Dashboard: Outreach Proof Badges + WA/Viber/Phone 1-click Copy + Sync Button<br/>• Excel (.xlsx): Full Matrix (with Viber col) + Dedicated 'Contacts Ready (WA/Viber)' Tab<br/>• Telegram: 1-Shot Handoff Alert with WA/Viber/Phone attached"]
    EXE["Portable dist/FreightAgentPH/FreightAgentPH.exe<br/>Safe DB migration + .bak backup on rebuild"]

    CFG --> HARV --> DB
    CFG --> CHAT --> DB
    DB --> OUT
    DB --> EXE
```

---

## 3. Proposed Changes

### A. Database, Settings, API & Duplicate Guard (`viber_number`, `outbound_count`, Active Hours, Auto-Backup)

#### [MODIFY] `backend/app/models.py`, `backend/app/database.py`, `backend/app/schemas.py`, `backend/app/api/serializers.py`
- **`Forwarder` model & migration:**
  - Add `viber_number: Mapped[str | None] = mapped_column(String(100), nullable=True)` with `ALTER TABLE forwarders ADD COLUMN viber_number VARCHAR(100)` in `init_db()`.
  - Expose `viber_number` in `ForwarderCreate`, `ForwarderUpdate`, `ForwarderOut`, and `serialize_forwarder()`.
  - Expose computed `outbound_message_count: int = 0` and `outreach_badge: str` in `ForwarderOut` (`"sent_1shot"` | `"workmate_existing"` | `"wa_viber_only"` | `"scraped_only"` | `"uncontacted"`) so Dashboard never misleads on post-scraped leads like `#39 Issay Trixie Chen`.
- **`AppSettings` model & migration:**
  - Add `active_hours_start: Mapped[int] = mapped_column(Integer, default=9)` (0–23 PHT) and `active_hours_end: Mapped[int] = mapped_column(Integer, default=20)` (0–23 PHT, supports overnight wrap e.g. `20 -> 6` for off-peak workmate safety!) with `ALTER TABLE` migrations in `database.py`.
  - Expose `active_hours_start` and `active_hours_end` in `SettingsOut` / `SettingsUpdate` / `bootstrap.py`.
- **Auto Daily SQLite Backup (`backend/app/database.py` & `launcher.py`):**
  - Add `backup_sqlite_daily(db_path, retain_days=7)` that safely uses SQLite's `sqlite3.Connection.backup()` API once per day to create `data/backups/freight_agent_YYYY-MM-DD.db` and prunes backups older than 7 days. Called automatically on FastAPI startup (`lifespan`) and `launcher.py` startup.

#### [MODIFY] `backend/app/api/forwarders.py` & `backend/app/services/state_machine.py`
- Accept `viber_number` and `phone_numbers: list[str] | None` in `POST /api/forwarders` and `PATCH /api/forwarders/{id}` (deduping & merging `phone_numbers` into `phone_numbers_json` cleanly).
- Extend `find_duplicate_contacted_forwarder()` in `state_machine.py` to ALSO check normalized `viber_number` (last 10 digits, len >= 9) so duplicate leads sharing a Viber number are never re-messaged.

#### [MODIFY] `backend/app/api/discovery.py`
- Add **`POST /api/discovery/sync-workmate-blocklist`** endpoint that launches `sync_existing_chats_blocklist.py` (`--channel both --live`) via `build_worker_cmd(...)` so the user can trigger passive sidebar sync (0 clicks, 0 Seen) directly from the Dashboard UI with 1 click!

---

### B. Deep Facebook Contact Scraper (WhatsApp, Viber, Phone `+63` / `+86`, About Tab)

#### [NEW] `scripts/fb_contacts.py` (clean, pure, unit-tested contact parser + Playwright Page scraper)
- **Smart Regex & Link Classifier (`parse_contacts_from_text_and_links(text, links)`):**
  - Supports **Philippines (`+63 9xx...`, `09xx...`, `(02) xxxx-xxxx`)** and **China (`+86 1xx xxxx xxxx`, `86-1xx...`)** numbers, normalizing cleanly (`+639...`, `+861...`).
  - Extracts from href links & CTA buttons:
    - `wa.me/<digits>` / `api.whatsapp.com/send?phone=<digits>` → `whatsapp_number`
    - `viber://chat?number=<digits>` / `viber://add?number=<digits>` → `viber_number`
    - `tel:<digits>` → `phone_numbers`
  - Extracts from labeled text lines:
    - `WhatsApp/Viber:` or `Viber/WhatsApp:` or `WA/Viber:` → populates **BOTH** `whatsapp_number` AND `viber_number`!
    - `WhatsApp:` / `WA:` → `whatsapp_number`
    - `Viber:` → `viber_number`
    - `WeChat:` / `WX:` / `VX:` / `微信:` → `wechat_id`
    - Emails (excluding `facebook.com` / `fb.com` / `example.com`) → `primary_email`
    - All remaining unlabeled mobile/phone numbers → deduplicated `phone_numbers` list (never falsely inventing Viber if unlabeled!).
- **About → Contact Info Tab Auto-Fallback (`scrape_fb_page_contacts_deep(page, page_url)`):**
  - Step 1: Scrapes visible text + `<a href>` links from the currently open FB Page (`div[role="main"]`).
  - Step 2: If **neither** `whatsapp_number` **nor** `viber_number` was found AND URL is a public FB Page (not `/groups/` and not private-locked), navigates gently to `<page_url>/about_contact_and_basic_info` (or `profile.php?id=<id>&sk=about_contact_and_basic_info`), waits ~2.2s, extracts any hidden Contact Info / WhatsApp / Viber / Phone / Email, then navigates back cleanly before deciding to message!
  - Private personal profiles: never bypasses privacy walls — gracefully skips if locked/empty.

#### [MODIFY] `scripts/fb_group_harvester.py` & `scripts/fb_auto_chatter.py`
- **`fb_group_harvester.py`:** Use `parse_contacts_from_text_and_links()` on every public FB Group post so `whatsapp_number`, `viber_number`, `phone_numbers`, `wechat_id`, and `primary_email` are saved immediately at harvest time!
- **`fb_auto_chatter.py`:**
  - Replace basic `scrape_page_contacts()` with `scrape_fb_page_contacts_deep(page, url)` and PATCH `whatsapp_number`, `viber_number`, `phone_numbers`, `primary_email`, `wechat_id` to backend **BEFORE** checking for the Messenger button — ensuring **WhatsApp/Viber-only pages (no Message button) are always saved**!
  - Include captured `WA=... | Viber=... | Tel=...` in `[SENT LIVE]` and `[CONTACTS SAVED NO-DM]` log lines so Telegram alerts show the numbers immediately!

---

### C. 5 Core Agent Reliability & Quality Upgrades

#### [MODIFY] `scripts/fb_auto_chatter.py`
1. **Fix Infinite Retry Waste (`skipped_unreachable_ids`):**
   - Persist `skipped_unreachable_ids` in `data/fb_freight_state.json` whenever a target fails with `no_fb_page_found`, `direct_thread_closed`, `direct_thread_no_composer`, `no_profile_message_button`, or `messenger_composer_not_found`, and exclude them from `eligible` targets so every run uses 100% of its DM slots on fresh leads!
2. **Post-Send Delivery Verification on Facebook (`verify_fb_message_sent(page, msg_text, before_you_count, scope)`):**
   - Right before pressing `Enter`, count existing `"by You"` / right-aligned bubbles (`before_you_count`).
   - After pressing `Enter` and waiting 1.8s, verify **either** the composer textbox is now empty (`""`) **or** `"by You"` bubble count increased (`> before_you_count`) **or** the first 24 chars of `msg_text` appear in the latest visible bubble.
   - Only return `(True, ...)` and mark `INITIAL_SENT` when delivery is confirmed! If unconfirmed, log `[FAILED_SEND_NOT_CONFIRMED]` and do NOT falsely mark sent.
3. **1-Shot FB Opener Mentions Viber Too:**
   - Update `STAGE1_DM_VARIANTS` in `fb_auto_chatter.py` and the Facebook prompt in `backend/app/services/llm_client.py` to ask for `WhatsApp/Viber` (while keeping Alibaba strictly `WhatsApp/WeChat`).

#### [MODIFY] `scripts/fb_human.py`, `scripts/fb_safety.py`, `scripts/alibaba_harvester.py`
4. **Tighter Non-Forwarder & Product-Factory Filter (Fixes `Cargo Dry Desiccant` Bug):**
   - Expand `NON_FREIGHT_RED_FLAGS` in `fb_human.py` and `_NON_FORWARDER_SELLER_CUES` in `alibaba_harvester.py` to reject product factories/commodities (`desiccant`, `silica gel`, `moisture absorber`, `container dry`, `packaging bag`, `carton manufacturer`, `led manufacturer`, `machinery co`, `equipment co`, `hardware factory`, `plastic factory`, `industrial co., ltd` without explicit logistics/forwarding/freight/supply-chain proof in the company name or core bio).
   - Also reject sea-only/FCL-only pages that explicitly only sell container equipment or non-PH lanes.
5. **Configurable Active Hours Window (`is_within_active_hours()` in `scripts/fb_safety.py`):**
   - Extend `get_automation_policy(api_base)` to also return `active_hours_start` (default `9`) and `active_hours_end` (default `20`), supporting overnight ranges too (e.g., `20` to `6`!).
   - Enforce `is_within_active_hours(start, end, now_hour)` in `cloud_scheduler.py` (`fb_harvest`, `fb_autochat`, `ali_harvest`, `ali_autochat`, `fb_organic`) and `idle_worker.py` so the bot stays completely quiet during your workmate's busy hours!

---

### D. Excel Export, Telegram Handoff & React Dashboard UI

#### [MODIFY] `backend/app/services/exporter.py`
- Add **`Viber`** column right next to **`WhatsApp`** and **`Phone`** in Tab 1 (`Active Forwarders`).
- Add a clean dedicated **Tab 2: `Contacts Ready (WA & Viber)`** containing all active forwarders that have at least one direct contact (`WhatsApp`, `Viber`, `Phone`, `WeChat`, or `Email`) with concise columns:
  `Company Name | Channel | Outreach Status | WhatsApp | Viber | Phone | WeChat | Email | Air Rate/kg | LCL Rate/CBM | Page / Store URL`
  *(Moves Quarantined/Disqualified cleanly to Tab 3 so team/workmate gets an instant call/chat directory!)*

#### [MODIFY] `scripts/cloud_scheduler.py` & `hermes-profiles/freight-automation/scripts/_freight_job_runner.py`
- Include captured `WA` / `Viber` / `Tel` in the Telegram `1-Shot Outreach` handoff message whenever available.
- Respect `active_hours_start` / `active_hours_end` from `get_automation_policy()`.

#### [MODIFY] `frontend/src/api/client.ts`, `frontend/src/components/ForwarderDrawer.tsx`, `frontend/src/pages/ComparisonPage.tsx`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/components/TopControlBar.tsx`
- **`client.ts`:** Add `viber_number`, `outbound_message_count`, `outreach_badge` to `Forwarder`; add `active_hours_start`, `active_hours_end` to `AppSettings`; add `api.syncWorkmateBlocklist()`.
- **`ForwarderDrawer.tsx`:**
  - Show separate **WhatsApp** (with `wa.me` link + 1-click Copy), **Viber** (with 1-click Copy), and **Phone/Mobile** chips + editable `viber_number` field.
  - Show clear **Outreach Proof Badge** + direct `Open Messenger Thread` button when `fb_thread_id` exists.
- **`ComparisonPage.tsx`:**
  - Display **Outreach Proof Badge** (`Sent 1-Shot`, `Workmate Existing`, `WA/Viber Only`, `Scraped Only`) + compact **WA / Viber / Phone** chips right in the table row.
  - Add quick filter chip: **`Has WA / Viber`** so workmate can instantly filter callable/WhatsApp-ready leads!
- **`SettingsPage.tsx`:**
  - Add **Active Hours Window (PH Time)** selectors (`Start Hour` → `End Hour`, e.g. `09:00` to `20:00` or off-peak `19:00` to `07:00`) + **1-Click "Sync Existing Workmate Chats (0 clicks, 0 Seen)"** button under Guardrails!
- Rebuild `frontend/dist` (`npm run build`).

---

### E. Safe DB-Preserving Portable `.exe` Rebuild

#### [MODIFY] `launcher.py`, `FreightAgentPH.spec`, `build_exe.bat`
- Include `fb_contacts` in `FreightAgentPH.spec` hiddenimports.
- Call `backup_sqlite_daily()` on `launcher.py` startup so `dist\FreightAgentPH\data\backups\` automatically keeps 7 daily backups.
- Update `build_exe.bat`:
  - Never blindly overwrite an existing `dist\FreightAgentPH\data\freight_agent.db`; create a timestamped `.bak` copy first if syncing from dev `data/`, then run automatic schema migration so `viber_number`, `active_hours_start`, `active_hours_end` are guaranteed present!
- Rebuild `dist\FreightAgentPH\FreightAgentPH.exe` and verify all workers + bundled assets.

---

## 4. Verification Plan

### Automated Tests
1. Add `backend/tests/test_full_polish.py` testing:
   - `parse_contacts_from_text_and_links()`: PH `+63`/`09xx`, China `+86`, `wa.me/` links, `viber://` links, combined `WhatsApp/Viber:` populating BOTH `whatsapp_number` & `viber_number`, unlabeled phone going to `phone_numbers`, and zero false positives on prices/dates.
   - `viber_number` & `phone_numbers` DB migration, CRUD API, `outreach_badge` accuracy (`#39`-style post-scraped lead shows `scraped_only`, NOT `sent_1shot`!), and `/can-contact` duplicate check on `viber_number`.
   - Excel export contains `Viber` column in Tab 1 AND dedicated `Contacts Ready (WA & Viber)` Tab 2.
   - Strict non-forwarder filter rejects `"Shenzhen Cargo Dry Desiccant Co.,Ltd"` and similar product factories while passing real Air + LCL forwarders.
   - `is_within_active_hours()` handles both daytime (`9 -> 20`) and overnight wrap (`20 -> 6`) cleanly.
   - `verify_fb_message_sent()` confirms delivery only when composer clears or outbound bubble count rises (rejects stuck unsent drafts).
   - `backup_sqlite_daily()` creates valid SQLite backup and prunes old backups beyond retention limit.
2. Run full backend test suite (`pytest`) + `scripts/test_outbound_gates.py`.
3. Run `cd frontend && npm run build` (0 TypeScript/Vite errors).
4. Rebuild `dist\FreightAgentPH\FreightAgentPH.exe` and smoke-test `--worker quick_status`, `--worker fb_messenger_watcher`, `--worker alibaba_watcher`, and verify `viber_number` + `active_hours_*` columns on `dist\FreightAgentPH\data\freight_agent.db`.
