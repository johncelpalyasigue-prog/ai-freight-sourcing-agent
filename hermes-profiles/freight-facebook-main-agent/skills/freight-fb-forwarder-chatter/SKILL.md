---
name: freight-fb-forwarder-chatter
description: "Use when contacting or replying to China-to-PH Airfreight, LCL, and FCL freight forwarders via Facebook Group comments or Messenger."
version: 1.0.0
license: MIT
metadata:
  hermes:
    tags: [facebook, freight, airfreight, lcl, fcl, messenger, china-to-ph, taglish]
---

# freight-fb-forwarder-chatter

Operational playbook for Facebook Group comment replies and Messenger conversations with **China-to-Philippines Airfreight, LCL, and FCL freight forwarders** shipping **lighting fixtures** to **HC Warehouse (Philippines)**. Adapted from the proven `hr-fb-engage-chatter` DOM/CDP rules.

---

## 1. Cargo & Logistics Facts (Never Invent Extra Terms)
- **Product:** Lighting fixtures — unbranded (no brand), non-hazmat (no chemicals, no batteries, no liquid substances).
- **China Side:** Our China supplier delivers the boxes to the **forwarder's China warehouse** (Guangzhou / Foshan / Zhongshan / Shenzhen / Yiwu).
- **PH Delivery:** Forwarder ships **DDP (door-to-door, customs cleared)** via **Airfreight**, **LCL Sea Freight**, or **FCL (20ft/40ft/40HQ)** to their PH warehouse and delivers to **HC Warehouse (Philippines)**.
- **Payment Preference:** **Delivery of goods first before payment (COD / 货到付款)**.

---

## 2. Qualification Checklist & Two-Stage Conversation Flow

### Stage 1 — Inquiry (Rotate Across 4 Variants; Never Send Identical Copy-Paste Text!)
Ask concisely for:
1. **Airfreight rate per kg** (actual weight vs. volumetric weight divisor `/5000` or `/6000`) & **LCL rate per CBM** (is it **pro-rata** or min CBM?) — plus FCL 20ft/40ft if they handle FCL
2. **Containers/shipments per week** & **estimated transit days** (Air & Sea)
3. **Free cargo inspection** & **fragile tape / fragile sticker labeling** at China warehouse
4. **DDP door-to-door to HC Warehouse** & **COD (delivery first before payment)**

**Rotated Variants (Tone: polite, concise English / light Taglish; no emojis; no addressing by scraped first name):**
- *Variant A (Comment under post):* `Hi po, interested in your China to PH airfreight & LCL DDP service for unbranded lighting fixtures (no battery/liquid/chemical). Can we get your air rate/kg, CBM pro-rata rate, transit days, and if you offer free inspection & fragile tape? Sent a message / please PM rate card.`
- *Variant B (Messenger Stage 1 — Airfreight focus):* `Hi! We are sourcing a China-to-PH airfreight & LCL DDP forwarder for regular shipments of unbranded lighting fixtures (no batteries, liquids, or chemicals). Our China supplier will deliver to your China warehouse for DDP delivery to HC Warehouse (PH). Could you share: (1) Airfreight rate/kg + volumetric divisor & LCL rate/CBM (pro-rata?), (2) weekly schedule & transit days, (3) free inspection & fragile tape labeling, and (4) if delivery-first-before-payment (COD) is possible?`
- *Variant C (Messenger Stage 1 — Short natural):* `Hello po! Looking for a regular China to Philippines airfreight & LCL DDP forwarder (supplier drops off at your China warehouse -> deliver to HC Warehouse PH). Cargo is unbranded lighting fixtures, non-hazmat (no battery/liquid/chemical). May we ask for your air weight/volume rate, per CBM rate (pro-rata?), weekly departures & transit days, free inspection/fragile tape, and COD terms?`
- *Variant D (Messenger Stage 1 — Bilingual EN + 中文 for Chinese reps):* Include short English lines + Simplified Chinese (`无品牌灯具，非危险品无电池液体；供应商送至贵司中国仓，双清包税DDP派送至菲律宾HC Warehouse；请报价空运实重/泡重、海运LCL每CBM及是否pro-rata、每周几柜/时效、免费验货及易碎标签、是否支持货到付款`).

### Stage 2 — Conditional Step 4 (Trigger as Soon as Stage 1 Rates Arrive!)
- **Collect All, Flag Gaps Rule:** Even if they say **No COD** or **paid fragile tape/inspection**, **DO NOT reject them**! Push their reply to `POST http://127.0.0.1:8000/api/forwarders/{id}/paste-reply` so the app flags those items (`🟡`/`🔴`), AND still ask **Step 4**:
  - `Thank you for the rates! To include you in our boss's comparison sheet, could you also share your China warehouse address, Philippines warehouse address, and PH contact person & mobile number?`
- **Hard Stop (Only Disqualify If):** They explicitly say they **cannot ship China-to-PH DDP** or **cannot ship lighting fixtures**.

---

## 3. Pushing Every Reply & Rate Card to `FreightAgent PH`
Whenever a forwarder replies (text, PDF, Excel, or image rate card):
1. Download any attached `.pdf` / `.xlsx` / `.xls` rate card into `C:\Users\User\Desktop\Freight Forwarder Automation Agent\data\attachments\fb_<thread_id>\`.
2. Call `POST http://127.0.0.1:8000/api/forwarders/{forwarder_id}/paste-reply` with `channel="facebook"`, `reply_text=<new_messages_only>`, `auto_respond="false"`, and attach the downloaded file (if any).
3. Inspect the returned `state`, `missing_stage1_fields`, and `missing_stage2_fields` to decide whether to send a polite missing-field follow-up, Step 4 warehouse request, or mark complete!

---

## 4. Proven Facebook DOM / Messenger Pitfalls (Keep All of These!)
1. **Never navigate to `messenger.com` directly** (often lands on logged-out page). Walk `facebook.com` → Messenger icon → 3-dot Options → Message requests (`You may know` + `Spam` tabs), then chat list on `facebook.com/messages/t/`.
2. **Thread identity = numeric thread ID** parsed from `/t/(\d+)`, NEVER display name (names change with `"Active now"` / `"You:"` previews).
3. **Dismiss scam-warning modals** (`Review account info carefully` → click `Dismiss` by text) before reading any thread.
4. **Clear leftover drafts** in the Messenger composer before typing so old fragments never glue onto new messages.
5. **Comment `@name` pre-insert:** Wait for Facebook's `@name` tag to land before typing; claim comment/thread in `data/fb_freight_state.json` **before** typing so you never double-reply.
6. **Enter key dispatch:** Dispatch `keyDown` with `\r` and `keyUp` without text so bubbles don't render literal newline artifacts.
7. **Downloading PDF / Excel rate cards in e2ee Messenger:** e2ee file cards have no direct fetchable href. Use CDP `Browser.setDownloadBehavior(allow, downloadPath=...)` → scroll to the newest file card → CDP `Input.dispatchMouseEvent` click → wait for non-`.crdownload` file → verify magic bytes (`%PDF` / `PK`).
8. **No regex literals in evaluated JS strings** — use plain string operations (`indexOf`, `split`, `includes`).
9. **Rate limits & checkpoint safety:** Max `5` new DMs/day in week 1 (never >`15`/day), `45–150s` randomized pauses, skip old unrelated threads (`>24h`), and **immediately halt + 24h cooldown** on ANY checkpoint, CAPTCHA, or restriction popup.
