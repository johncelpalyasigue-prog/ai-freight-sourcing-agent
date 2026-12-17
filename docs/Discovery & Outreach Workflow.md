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
2. **Route & Delivery Address (Air + LCL Only · Strict NO `"HC"` Rule):**
   - China supplier delivers to Forwarder's China warehouse → **100% ALL-IN DDP Airfreight (per kg, min kg, volumetric divisor `÷5000`/`÷6000`) & LCL Sea Freight (per CBM, min CBM, pro-rata)** to Forwarder's PH warehouse → **Free door-to-door delivery to our warehouse in Baesa, Quezon City, Philippines** (NO FCL).
   - **Confidentiality:** NEVER mention the word `"HC"` in any message (auto-rejected by `message_diversity.py`).
3. **Ultra-Short Human Texting Style:**
   - **15–40 words per message** (hard `<= 52 words` gate, NO bullet lists), **answer the forwarder's exact question first**, then ask **only 1 focused next question** per bubble (Rates → Schedule/Transit → Fragile Tape & COD → Step 4 China/PH Warehouses).
   - **Language Match:** Casual Taglish/PH-English for PH forwarders; clean English for international/Chinese `Co., Ltd.` forwarders; Simplified Chinese when they write in Chinese.
   - **Cargo Inspection Service & Fee (Required):** Always ask whether they offer cargo inspection at their China warehouse and if it is **free** (include) or **paid** (keep forwarder and request the fee quote so boss can decide). If they ask *what kind of cargo inspection*, reply simply: **open the box to check if the item is damaged and take photos (or a short video if they can offer video — photo or video)**.
   - **LCL Sea DDP Price Target (`<= PHP 7,000/CBM` / `~USD 120/CBM` / `~RMB 860/CBM`):** Current baseline is `PHP 7,000/CBM`; seek `PHP 7,000/CBM` or below. NEVER say *"sounds fair"* or accept an over-target rate — push back politely and negotiate lower.
4. **Rates, Schedule & Terms Collected:** Airfreight DDP rate/kg (min kg + volumetric divisor `÷5000`/`÷6000`, general vs sensitive lighting), LCL Sea DDP rate/CBM (vs `<= PHP 7,000/CBM` target, pro-rata or min CBM, zero hidden port/customs/trucking fees), weekly sailings & transit days, **cargo inspection service & fee (open-box damage photo/video)**, fragile tape/sticker labeling, 100% all-in DDP to **Baesa, Quezon City**, and **COD / Trade Assurance**.
5. **Hard Safety Gates (`scripts/fb_safety.py`), Pre-Send AI Critic (`chat_reviewer.py`) & 24/7 Flight Recorder (`scripts/flight_recorder.py`):**
   - **Pre-Send AI Critic + Real-Time Telegram Mirror (FB + Alibaba Parity):** 2nd-pass critic validates factual accuracy, natural human PH/CN tone, and zero hallucination before sending on BOTH Facebook Messenger and Alibaba, mirroring `"Supplier -> Bot"` snippets to Telegram (and auto-holding red flags).
   - **4-Source FB Air+LCL Discovery & Zero-Loop Hygiene (`fb_group_harvester.py`, `fb_auto_chatter.py`, `fb_messenger_watcher.py`):** Discovers China→PH Air+LCL leads across freight-only **FB Groups**, **Business Pages**, **FB Search Posts** (live rate cards), and **FB Ad Library** (active PH ads); blocks duty-free/travel/non-PH pages (`DISQUALIFIED_HARD`), skips dead pages (`>90 days`), captures deep contacts + `Send WhatsApp` CTAs + posted rates for automatic **WhatsApp Web** handoff (zero public comment spam), retires `#84`-style duplicates and dead `"Facebook user"` threads cleanly, and enforces a safe **20 new FB DMs/day** cap.
   - **24/7 Flight Recorder & `/freight-doctor`:** Captures PNG failure screenshots + JSONL traces (`data/debug_shots/flight_recorder.jsonl`) across FB (`:9222`), Alibaba (`:9223`), and WhatsApp Web, alerts Telegram on `>= 3` consecutive failures or login/CAPTCHA gates, and logs daily summaries to [[Flight Recorder Log]].
6. **Autopilot Schedule (`scripts/cloud_scheduler.py` — Immediate Startup + Minute-Based Intervals, No Warmup):**
   - **FB & Alibaba Harvesters (Air + LCL 50/50 split, Suppliers + Products tabs, Full Human Vetting):** Immediate on startup (`+3s`/`+5s`), then every **`20 mins`**.
   - **FB & Alibaba Inbox Watchers (Auto-Reply + Image/PDF/Quote-Card OCR + Pre-Send Critic + Telegram Mirror):** Every **`3 mins`**.
   - **FB & Alibaba Auto-Chatters (Deep `company_profile` + `/contactinfo.html` WA/Viber/Phone extraction + `skipped_unreachable_ids` loop guard):** Every **`10 mins`** (`max 3/run`).
   - **WhatsApp Web One-Shot Outreach (`scripts/wa_chatter.py`, dedicated `data/wa_chrome_profile`):** Every **`20 mins`** when enabled in Settings (Viber numbers always saved in DB & Excel).
   - **Daily 6 PM Learning Digest + Obsidian Sync + Watchdog:** Every `15 mins` watchdog + `6:00 PM` daily digest.
7. **Dual-Browser Alibaba Sourcing Agent (`:9223`) & Inbound RFQ:**
   - Isolated Chrome (`launch_alibaba_browser.bat` + `alibaba_lock.py`): `alibaba_harvester.py` (canonical `<shop>.en.alibaba.com` dedupe, Full Human Vetting), `alibaba_chatter.py` (deep `/contactinfo.html` contact scraping), and `alibaba_watcher.py` (image-only rate card OCR + Inbound RFQ spam filtering from [[Alibaba RFQ Template]]).

---

## 3. Assisted Channels (WhatsApp / WeChat / Telegram)

> [!note] Why Assisted Mode?
> WeChat and personal WhatsApp aggressively ban unofficial automation bots. Assisted Mode gives you full AI speed with **zero account-ban risk**.

1. Click any forwarder in **Comparison Matrix** to open its drawer.
2. Click **Generate WA / WeChat / TG Message** — the agent drafts the exact bilingual message matching that forwarder's current stage (Initial Inquiry, Missing Fields Follow-Up, or Step 4 Warehouse Request).
3. Click **Copy Message** (or **Open WhatsApp** / **Open Telegram**), send it, and click **Mark Sent**.
4. When the forwarder replies in Chinese or English (or sends a PDF/Excel price sheet), click **Paste Reply / Upload Rate Card**:
   - **Qwen 3.8 Flash** translates it into English, extracts every rate & warehouse field, scores/flags it, and updates the **Comparison Matrix** automatically.
