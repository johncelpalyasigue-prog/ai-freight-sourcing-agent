---
title: Discussion Summary — Freight Forwarder Automation Agent
conversation_id: 5f02bab8-b031-450f-9efa-399bc5d27b89
date: 2026-12-02
tags:
  - freight-agent
  - meeting-notes
  - logistics
  - china-to-ph
  - hermes
  - telegram
  - facebook
  - alibaba
status: active
---

# Discussion Summary — China-to-PH Freight Forwarder Automation Agent

> [!info] Session Reference
> **Conversation ID:** `5f02bab8-b031-450f-9efa-399bc5d27b89`
> **Project Workspace:** `c:\Users\User\Desktop\Freight Forwarder Automation Agent`
> **Related Notes:** [[How It Works]] · [[Setup & Configuration]] · [[Discovery & Outreach Workflow]] · [[State Machine & Scoring Rules]]

---

## 1. Original Business Requirements (Boss Brief)

1. **Goal:** Build an automation agent to find China-to-Philippines **LCL**, **Airfreight**, and *(added later)* **FCL (20ft / 40ft / 40HQ)** freight forwarders and communicate with them automatically.
2. **Stage 1 Inquiry Questions (English + Simplified Chinese):**
   - LCL rate per CBM & Airfreight weight/volume rate (actual vs. volumetric divisor)
   - Pro-rata CBM calculation (or minimum CBM / rounding rules)
   - Number of containers shipped per week & estimated transit days (Sea & Air)
3. **Value-Added Services:** Ask whether they provide **free cargo inspection** and **fragile tape / fragile sticker labeling** at their China warehouse.
4. **Conditional Step 4:** Once a forwarder provides their rate & service details, ask for their **China warehouse address**, **Philippines warehouse address**, **PH contact person**, and **PH contact number**.
5. **Product Profile:** **Lighting fixtures** — unbranded (no brand), non-hazmat (no chemicals, no batteries, no liquid substances).
6. **Route & Payment Terms:**
   - **Flow:** China supplier delivers goods to the **Forwarder's China Warehouse** → Forwarder ships **DDP (door-to-door, customs cleared)** to **Forwarder's PH Warehouse** → Delivers to **HC Warehouse (Philippines)**.
   - **Payment Term Asked:** **COD — delivery of goods first before payment** (货到付款).
   - **Qualification Policy:** Collect rates and warehouse details from **all responsive forwarders** (do **not** auto-reject if they decline COD or charge for inspection/fragile tape); score them `0–100` and clearly **flag gaps** with **🟢 Green / 🟡 Yellow / 🔴 Red** badges for the boss to decide. Only hard-disqualify if they explicitly cannot ship China-to-PH DDP or refuse lighting fixtures.

---

## 2. What Was Built & Verified in This Session

### Application (`FreightAgent PH`)
- **Form Factor:** Local-first Web App Dashboard (`http://127.0.0.1:8000`) launched via `start.bat`, backed by **FastAPI + SQLite** (PostgreSQL & Docker-ready via `docker-compose.yml`).
- **AI Brain:** OpenAI-compatible client pre-configured for **Qwen Cloud API** (`https://api.qwencloud.com/v1`, model `qwen-3.8-flash`) for Chinese ↔ English translation, structured quote extraction, and contextual follow-ups.
- **Discovery Engine (Hybrid):**
  - Default zero-API **DuckDuckGo + Website Crawler** (extracts Email, WhatsApp, WeChat, Telegram).
  - Upgraded with **Serper.dev** (API key saved in local settings) supporting:
    - **Google Web Search (`/search`)**
    - **Google Maps / Places (`/places`)** — pulls verified logistics businesses with **★ Google Star Rating, Review Count, Phone Number, Website, and Verified Maps Address** (auto-migrated SQLite schema).
    - **Public Facebook Pages (`site:facebook.com`)** — zero Facebook login required.
  - Raised **Max results / query** up to `100` (with 10x concurrent crawling) + Manual Entry & CSV/Excel bulk import.
- **Autonomous Email & Attachment Engine:**
  - Async **SMTP/IMAP** for automated bilingual outreach, 5-minute inbox reply polling, and automatic **`.pdf` / `.xlsx` / `.xls` / `.csv`** rate-card parsing.
  - Automatic missing-field follow-up (max 2) and automatic **Step 4** warehouse request trigger.
- **Assisted Multi-Channel Mode:** 1-click generated bilingual messages + Copy / Open WhatsApp / Open Telegram + **Paste Reply / Upload Rate Card** modal.
- **Guardrails:** **Dry-Run Mode** (default ON for safe testing), global **Pause/Resume**, **20 emails/day** cap, and loop/bounce protection.
- **Reporting:** **Comparison Matrix (Boss View)** with Green/Yellow/Red badges, Telegram Bot completion alerts, and 1-click **Export Excel (`.xlsx`) / CSV**.
- **Tests:** Frontend `tsc -b && vite build` passed (`0` errors); backend `pytest` suite (`3/3` integration tests) passed.

### Documentation & Visual Explainer Created
- **Technical Plan:** `plan.md`
- **Obsidian Vault (`docs/`):** [[How It Works]], [[Setup & Configuration]], [[Discovery & Outreach Workflow]], [[State Machine & Scoring Rules]], plus this summary note.
- **Kurzgesagt-Style Animated Explainer (via `claude-animation-skills` + HyperFrames + GSAP):**
  - Rendered MP4 (`1080×1920`, 30fps, 16s, 5.3 MB): `animation/freight_agent_how_it_works.mp4`
  - 6-Beat Safe-Area Contact Sheet: `animation/sheet.jpg`
  - Interactive Browser Player: `animation/preview.html`

---

## 3. Cost & API Breakdown (For Boss Budget Approval)

### Monthly Estimates
| Setup Tier | Components Included | Estimated Cost |
|---|---|---|
| **Starter / Office PC** | Qwen 3.8 Flash API (~₱60–₱300/mo) + Serper.dev (2,500 free searches) + Dedicated Gmail App Password (₱0) + Telegram Bot (₱0) | **~₱100 – ₱300 / month** |
| **Pulido 24/7 Production (Recommended)** | Above + **4 GB Cloud Linux VPS** (~₱300–₱650/mo) + **Company Domain Email** (Zoho ~₱60/mo or Google Workspace ~₱350/mo) | **~₱500 – ₱1,200 / month** |

### Specific API Notes
- **Serper.dev:** Best overall & cheapest discovery API (real Google Search + Google Maps `/places` + `site:facebook.com` + Chinese support; 2,500 free searches on signup, then ~\$50 one-time for 50,000 searches).
- **WhatsApp Business Cloud API (Official Meta):** ₱0 monthly fee; replies within 24 hours are **free (₱0)**; **first outbound template message** costs ~\$0.01–\$0.06 (~₱1–₱3.50/forwarder) and requires a dedicated SIM, Meta Business account + card, template approval, and public webhook URL.
- **SMTP/IMAP Email:** Why included — 100% free, zero paid email APIs, handles formal PDF/Excel rate cards cleanly; best started on a **separate dedicated Gmail** (with 2-Step Verification + 16-char Google App Password) before upgrading to a company domain.

---

## 4. Platform & Automation Realities (Telegram, Hermes, Facebook, Alibaba)

### End-to-End 2-Way Telegram + Multi-Channel Flow

```mermaid
flowchart TD
    A["Boss commands via Telegram / Hermes<br/>(Search FCL, LCL, Air)"] --> B["Serper.dev Discovery<br/>Facebook Pages + Alibaba + Google Maps"]
    B --> C{"Available Contact"}
    C -- "WhatsApp" --> D1["Hermes WhatsApp Gateway<br/>(Dedicated SIM + Slow Cap)"]
    C -- "Email" --> D2["Auto Bilingual Email (SMTP/IMAP)<br/>Includes t.me/YourBot?start=fwd_XX"]
    C -- "FB / Alibaba Chat Only" --> D3["Alibaba RFQ / Company FB Page Inbound<br/>or 1-Click Assisted Link"]
    D1 --> E["Qwen 3.8 Flash AI Engine<br/>Translate + Extract + Score + Flag 🟢🟡🔴"]
    D2 --> E
    D3 --> E
    E --> F["Auto Follow-Up & Auto Step 4<br/>(China & PH Warehouses + Contacts)"]
    F --> G["Boss Telegram Alert + /export Excel (.xlsx)"]
```

### Channel Automation Truth Table (Boss Alignment)

| Platform | 100% Automated Bot Safe? | Technical Reality & Best Working Approach |
|---|---|---|
| **Email (SMTP/IMAP)** | **✅ Yes (100% Auto)** | Ready today, ₱0, parses PDF/Excel rate cards, zero ban risk |
| **Telegram Bot (2-Way)** | **✅ Yes (100% Auto)** | ₱0 forever; forwarders click `t.me/YourBot?start=fwd_XX` to chat/upload PDFs; boss runs `/find`, `/status`, `/export` |
| **WhatsApp (Hermes / Cloud API)** | **✅ Yes (100% Auto)** | Native in Hermes (`Baileys` with slow daily cap on dedicated SIM, or Official Meta Cloud API) |
| **Company Facebook Page (Inbound)** | **✅ Yes (100% Auto)** | Official free Meta Messenger Page API: post LF in FB Groups → forwarders PM `m.me/YourPage` → Qwen auto-interviews 24/7 |
| **Personal Facebook Messenger (Cold DM)** | **❌ Ban / Lock Risk** | Meta has **no official API** for personal profiles; bots trigger ID/video-selfie checkpoints & permanent bans. Use Serper `site:facebook.com` → auto-contact their WhatsApp/Email, or 1-click `m.me` assisted copy |
| **Alibaba.com Internal Chat** | **❌ Slider CAPTCHA / Freeze** | No buyer chat API + strict Aliyun Slider CAPTCHA. Best legal workflow: post **1 Official Alibaba RFQ** + Serper `site:alibaba.com` → auto-read email alerts & take over via **WhatsApp/Email** |

### Personal Facebook vs. Facebook Page (Summary)
- **Personal Account:** Can post in all FB Groups and manually initiate chats with FB Pages, but **cannot** run an official/safe AI auto-reply bot.
- **Facebook Page:** Cannot cold-DM other FB Pages, but **supports official free Meta Messenger API** for 100% automated 24/7 AI chat whenever forwarder reps message your Page (shared team inbox, zero ban risk).
- **Best Combo:** Post/share your *"LF China-to-PH FCL/LCL Forwarder"* notice in FB Groups via Personal Account linking straight to **`m.me/YourCompanyPage`** (or **`t.me/YourBot`**) so the AI interviews every applicant automatically.

### Hosting Hermes Agent + FreightAgent PH (24/7)
- Both **`hermes gateway`** (via `hermes gateway install` — supporting Telegram, WhatsApp, Email, and WeCom/Weixin) and **`FreightAgent PH`** (`docker-compose.yml`) can run side-by-side 24/7 on a single **Ubuntu 24.04 · 2 vCPU · 4 GB RAM VPS** (~₱300–₱650/month) or an always-on office Mini-PC (₱0/month).

### Troubleshooting & Practical Q&A Covered
- **`Discovery error: [object Object]` fix:** Caused by entering `100` when `max_results_per_query` was capped at `20`. Raised backend/UI cap to `100`, increased concurrent crawling to `10x`, and fixed frontend validation error formatting.
- **Why newly discovered leads appear blank (`—` / `unknown`):** Normal before outreach — rates, flags, and warehouses populate only after sending an inquiry and receiving/pasting a reply. Some Chinese sites show `No contact` when they only display a WeChat QR code image on their site.
- **How to use Facebook Groups with your FB Page:** Post the LF inquiry on your Company FB Page, then share that Page post (or link `m.me/YourPage`) into PH Importer FB Groups using your Personal Account so forwarder reps message your Page directly for 100% auto AI chat.
- **Why raw API keys are omitted here:** Your Serper.dev API key was saved directly into local `app_settings` (SQLite) and intentionally kept out of markdown notes for security.

---

## 5. Pending Setup & Optional Next Upgrades

### Immediate Setup Checklist
- [ ] Restart `start.bat` to load the new **Serper Google Maps + Facebook Page** discovery engine.
- [ ] Enter **Qwen Cloud API Key** (`qwen-3.8-flash`) in **Settings & Campaign** and click **Test Qwen Connection**.
- [ ] Create a dedicated procurement **Gmail + 16-char App Password** and test **SMTP & IMAP** in Settings.
- [ ] Enter exact **PH HC Warehouse** address in Campaign settings.
- [ ] Test 1–2 leads in **Dry-Run Mode**, then switch to **Live Email Mode**.

### Ready-to-Build Upgrades (Whenever Approved by Boss)
1. **Priority Facebook + Alibaba (`site:alibaba.com`) Discovery + Auto Contact Enrichment** (with Google Maps/Web as optional checkbox).
2. **Full FCL (20ft / 40ft / 40HQ) Support** across outreach templates, Qwen extraction, Comparison Matrix, and Excel export.
3. **2-Way Telegram Bot & Hermes Agent Skill (`freight-forwarder-agent`)** for Telegram commands (`/find`, `/status`, `/export`) and forwarder auto-intake.
4. **Official Company Facebook Page Messenger Webhook** for 100% automated inbound FB Messenger interviews.
5. **24/7 Cloud Linux VPS Deployment** (Hermes Gateway + FreightAgent PH Docker stack).
