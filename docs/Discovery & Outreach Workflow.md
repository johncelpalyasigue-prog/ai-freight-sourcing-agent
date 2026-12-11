---
title: Discovery & Outreach Workflow
tags:
  - freight-agent
  - discovery
  - outreach
  - bilingual
  - whatsapp
  - wechat
---

# Discovery & Outreach Workflow

Back to [[How It Works]] · Related: [[Setup & Configuration]] · [[State Machine & Scoring Rules]]

---

## 1. Finding Forwarders (`Discovery & Import`)

### A. Automated Zero-API Web Discovery
1. Go to **Discovery & Import** in the left sidebar.
2. Review or customize the **Search Queries** (supports English & Simplified Chinese), e.g.:
   - `China to Philippines LCL DDP freight forwarder`
   - `Guangzhou to Manila sea cargo LCL airfreight door to door`
   - `China Philippines freight forwarder CBM rate warehouse`
   - `中国到菲律宾双清包税 散货拼箱 空运专线`
3. Set **Max results / query** (e.g., `5–15`).
4. Keep **Auto-queue leads with email** checked if you want email leads queued automatically.
5. Click **Run Automated Discovery**.

The crawler deduplicates domains, visits each website's homepage and `/contact` page, and extracts:
- **Primary & Secondary Emails**
- **WhatsApp Numbers** (`wa.me` / text patterns)
- **WeChat IDs** (`WeChat` / `微信` / `VX`)
- **Telegram Handles** (`t.me/`)

### B. Bulk CSV / Excel Import
Upload any `.csv` or `.xlsx` file with columns:
`company_name, email, website, whatsapp, wechat, telegram, notes`

### C. Manual Entry
Use the **Add Forwarder Manually** form to add leads referred by your supplier or found on Facebook groups.

---

## 2. Facebook Autopilot & Conversational Outreach Rules (Hermes)

Every outgoing Facebook Messenger message goes through the **6-Layer Anti-Repetition Engine (`message_diversity.py`)** + **Human Behavior Layer (`scripts/fb_human.py`)**:

1. **Cargo & Packaging Facts (Answer-First):**
   - **Product:** Lighting fixtures — unbranded (no brand), **NO batteries**, no chemicals, no liquid substances (无品牌灯具，非危险品，不含电池、化学品或液体).
   - **Packaging:** **Corrugated box packaging** (corrugated cartons).
   - **Dimensions/Weight:** No fixed dimensions or weight yet because lighting fixture sizes vary per order.
2. **Route & Delivery Address (Strict NO `"HC"` Rule):**
   - China supplier delivers to Forwarder's China warehouse → DDP Airfreight / LCL Sea / FCL (20ft/40ft/40HQ) to Forwarder's PH warehouse → **Free door-to-door delivery to our warehouse in Baesa, Quezon City, Philippines**.
   - **Confidentiality:** NEVER mention the word `"HC"` in any message (auto-rejected by `message_diversity.py`, while container size `"40HC"` remains allowed).
3. **Ultra-Short Human Texting Style:**
   - **15–40 words per message** (hard `<= 52 words` gate, NO bullet lists), **answer the forwarder's exact question first**, then ask **only 1 focused next question** per bubble (Rates → Schedule/Transit → Fragile Tape & COD → Step 4 China/PH Warehouses).
   - **Language Match:** Casual Taglish/PH-English for PH forwarders; clean English for international/Chinese `Co., Ltd.` forwarders; Simplified Chinese when they write in Chinese.
   - **Cargo Inspection Service & Fee (Required):** Always ask whether they offer cargo inspection at their China warehouse and if it is **free** (include) or **paid** (keep forwarder and request the fee quote so boss can decide). If they ask *what kind of cargo inspection*, reply simply: **open the box to check if the item is damaged and take photos (or a short video if they can offer video — photo or video)**.
   - **LCL Sea DDP Price Target (`<= PHP 7,000/CBM` / `~USD 120/CBM` / `~RMB 860/CBM`):** Current baseline is `PHP 7,000/CBM`; seek `PHP 7,000/CBM` or below. NEVER say *"sounds fair"* or accept an over-target rate — push back politely and negotiate lower.
4. **Rates, Schedule & Terms Collected:** Airfreight rate/kg + volumetric divisor, LCL rate/CBM (vs `<= PHP 7,000/CBM` target, pro-rata or min CBM), FCL 20ft/40ft/40HQ, containers/week & transit days, **cargo inspection service & fee (open-box damage photo/video)**, fragile tape/sticker labeling, DDP to **Baesa, Quezon City**, and **COD (delivery of goods first before payment / 货到付款)**.
5. **Hard Safety Gates (`scripts/fb_safety.py`) & Human Mouse Physics (`scripts/fb_human.py`):**
   - **UI-First Curved Bézier Mouse Navigation:** Moves cursor organically to Messenger icon → exact *"See all in Messenger"* → **`Unread`** tab first → sidebar thread row → returns to Home Feed (never teleports when UI is visible and never parks inside Messenger).
   - **Strict Allowlist & Pre-Send Verify:** ONLY opens threads with saved `fb_thread_id`/`fb_page_id`, closes floating mini-chats, verifies `/messages/t/` URL + active chat header matches target company, blocks Home Feed DOM (`Create story`), enforces strict language lock (no random Chinese, no Tagalog on `Co., Ltd.`), and flags angry/bot/call/legal replies as **`[NEEDS_HUMAN]`** with an instant Telegram alert.
   - **Zero-Token Organic Browsing (`scripts/fb_organic_activity.py`):** Read-only Home Feed scroll (`3–5` posts) + `1–2` muted Reels (`12–22s`) `3x/day` (`--no-agent`, 0 Qwen tokens).
6. **Autopilot Schedule (`freight-automation`):**
   - **Harvester (FB Groups + Direct Business Pages Airfreight Search + Airline/Wrong-Country Filter):** `9:00 AM` & `2:00 PM` daily.
   - **Organic Feed & Reels (`--no-agent`, 0 tokens):** `10:15 AM`, `1:15 PM`, `4:15 PM` + `--jitter`.
   - **Auto-Chatter (Human warm-up, freight page verifier, `human_type`, warm-up cap `5→8→12/day`):** `11:00 AM` & `3:00 PM` daily.
   - **Messenger Watcher (`--no-agent`, 0 tokens when idle! `Unread` tab first, dual-ID sync, Image/PDF Vision reader, `35/day` cap, polite closing on `COMPLETE_*`, 48h 1x nudge, `[NEEDS_HUMAN]` Telegram alert):** Every `5 mins` (`9 AM–8 PM`).
   - **Zero-Token Watchdog (`:8000` & `:9222`, respects Global Pause Kill-Switch):** Every `15 mins` → Telegram alerts on `@hc_freight_ph_bot`.
7. **Dual-Browser Alibaba Sourcing Agent (`:9223`):**
   - Isolated Chrome (`launch_alibaba_browser.bat` + `alibaba_lock.py`): `alibaba_harvester.py`, `alibaba_chatter.py`, `alibaba_watcher.py` using `channel=alibaba` (strict pure International English, auto-pauses 12h + Telegram alert on login/CAPTCHA).

---

## 3. Assisted Channels (WhatsApp / WeChat / Telegram)

> [!note] Why Assisted Mode?
> WeChat and personal WhatsApp aggressively ban unofficial automation bots. Assisted Mode gives you full AI speed with **zero account-ban risk**.

1. Click any forwarder in **Comparison Matrix** to open its drawer.
2. Click **Generate WA / WeChat / TG Message** — the agent drafts the exact bilingual message matching that forwarder's current stage (Initial Inquiry, Missing Fields Follow-Up, or Step 4 Warehouse Request).
3. Click **Copy Message** (or **Open WhatsApp** / **Open Telegram**), send it, and click **Mark Sent**.
4. When the forwarder replies in Chinese or English (or sends a PDF/Excel price sheet), click **Paste Reply / Upload Rate Card**:
   - **Qwen 3.8 Flash** translates it into English, extracts every rate & warehouse field, scores/flags it, and updates the **Comparison Matrix** automatically.
