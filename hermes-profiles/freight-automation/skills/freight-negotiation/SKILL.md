---
name: freight-negotiation
description: "Short human FB Messenger outreach, anti-repetition, PH-EN/Taglish/ZH, rate-card images, Step 4."
version: 1.4.0
---

# freight-negotiation

## Messenger Flow (Air + LCL Only · Strict One-Shot Workmate-Safe Mode)
1. **Strict 1-Shot Outreach (`one_shot_outreach_only = True`):** Find brand-new China-to-PH **Air Freight & LCL Sea Freight** forwarders ONLY (NO FCL). Send **1 self-contained all-in-one inquiry** (36–55w, pure International English: unbranded lighting fixtures, no batteries/magnets/liquids, corrugated boxes, China warehouse drop-off -> DDP Baesa, Quezon City, Metro Manila 1106; ask Air/kg + volumetric divisor, LCL/CBM pro-rata, transit days, China warehouse city/WhatsApp).
2. **Cut Off Immediately After Msg #1:** **ZERO** follow-up replies, **ZERO** closing messages, **ZERO** 48h/4h nudges, and **Inbox Watchers OFF (`inbox_watcher_enabled = False`)** so the bot never opens FB Messenger / Alibaba Message Center or marks a shared workmate's unread chats as Seen.
3. **Never Re-Message Guard:** Always check DB `/can-contact` + local state + live browser DOM (abort immediately if ANY prior outbound message exists or if Alibaba opens a blind `msgsend/contact.htm` form).

## Product Facts
- **Buyer:** Philippine-based importer/buyer in **Baesa, Quezon City, Metro Manila 1106, Philippines** (NOT in China; our supplier is in China; NEVER abbreviate `"QC"` alone on Alibaba).
- **Product:** Unbranded lighting fixtures (general cargo: no brand, **NO batteries**, no magnets, no chemicals/liquids; always say *"unbranded lighting fixtures"*, NOT *"LED"*).
- **Packaging:** **Corrugated box packaging** (corrugated cartons).
- **Terms:** DDP free door-to-door (CN supplier→CN WH→PH WH→**Baesa, Quezon City, Metro Manila 1106, Philippines**); delivery first before payment (COD). **Target LCL Sea DDP Rate:** `<= PHP 7,000/CBM` (`~USD 120/CBM` / `~RMB 860/CBM`) — we currently pay `PHP 7,000/CBM`, so NEVER say *"sounds fair"* or accept higher quotes; push back politely and ask for `PHP 7,000/CBM` or below.
- **Cargo Inspection Service & FAQ:** Always ask if they offer cargo inspection at their China warehouse and whether it is **free** (include) or **paid** (still keep forwarder & request the fee quote so boss can decide). If they ask *what kind of cargo inspection*, say ONLY: **open the box to check if the item is damaged and take photos (or a short video if they can offer video — photo or video)**.
- **Dimensions / CBM / Links / Listing Card Requests:** Recurring orders with no fixed PO, product link, fixed carton dimensions, or specific total cubic meters (CBM) yet (volume & sizes vary depending on the type of lighting fixtures per order); ignore any auto-attached Alibaba product card — confirm general cargo (no brand/battery/magnet) and ask for their standard general-cargo airfreight rate/kg + volumetric divisor (÷5000 or ÷6000) and LCL sea rate/CBM DDP to Manila/Quezon City (1106).

## Guardrails & Escalation
- **NEVER say `"HC"`**, **NEVER praise/accept LCL rates above `PHP 7,000/CBM` (`~USD 120/CBM`)**, and **NEVER argue with payment terms** (if they decline COD → say *"Noted, thank you!"* and flag Red).
- **Strict Language Lock:** **ZERO Chinese outbound** on FB/Alibaba; Taglish (`po`) ONLY if the forwarder themselves wrote Tagalog; otherwise pure International English (enforced by `chat_reviewer.py` + `fb_safety.py`).
- **Step 4 Single-Contact & Arrival-Only Rule:** If a forwarder gives their direct China rep phone/WhatsApp (including via image) and says *"contact me directly"*, OR explains their Manila trucking team calls only upon cargo arrival, record that as the PH contact and stop asking for a separate local PH mobile number.
- **Human Escalation (`needs_human`):** NEVER auto-reply if they ask *"are you a bot/robot?"* / *"are you a real person?"*, say *"it has already been provided above"* / *"stop/scam"*, ask for phone/Viber/Zoom calls, or request DTI/SEC/contracts — flag `[NEEDS_HUMAN]` and alert boss.
- Draft via `/api/forwarders/{id}/assisted-draft?channel=facebook`; ignore Away Bots & Page Follow banners; parse JPG/PNG/PDF rate cards.
