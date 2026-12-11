---
name: alibaba-sourcing
description: "Dual-browser Alibaba (:9223) China-to-PH DDP forwarder harvester, chatter, and TradeManager watcher."
version: 2.0.0
---

# alibaba-sourcing

Isolated Chrome profile (`launch_alibaba_browser.bat` → `C:\SBAutomation\FreightAlibaba`, CDP `:9223`, lock `data/alibaba_browser.lock`) — runs concurrently with Facebook (`:9222`) with zero collisions.

## Scripts (`$env:NO_PROXY="127.0.0.1,localhost"`)
- Harvest: `scripts\alibaba_harvester.py --max-leads 8 --live`
- Auto-Chat: `scripts\alibaba_chatter.py --max-dms 3 --live` (default dry-run; warm-up cap `6→8→12/day`)
- Watch Replies: `scripts\alibaba_watcher.py --max-replies 20 --live` (reads text + JPG/PNG/PDF rate cards via Vision OCR, `Unread`-first, `data-cid` persistence, auto-saves WhatsApp/WeChat/Email)

## Alibaba B2B Etiquette & Rules
- Draft strictly via `POST /api/forwarders/{id}/assisted-draft?channel=alibaba` (**crisp B2B International English ONLY**, zero Tagalog, zero Chinese, never `"HC"`, never `"Dear Sir/Madam"`, never `"sounds fair"` on LCL quotes above `PHP 7,000/CBM` / `~USD 120/CBM`).
- **LCL Target & Cargo Inspection:** Target **`<= PHP 7,000/CBM` (`~USD 120/CBM` / `~RMB 860/CBM`)** — push back politely if quoted higher. Always ask about **China warehouse cargo inspection service & fee** (free = include; paid = keep forwarder & request fee quote). If asked what kind of inspection: **open the box to check if the item is damaged and send photos (or a short video if available)**.
- **Full Destination (NEVER write `"QC"` alone on Alibaba):** Always say **`Baesa, Quezon City, Metro Manila 1106, Philippines`**.
- **Auto-Attached Listing Card Confusion:** Alibaba often attaches a random product card when opening chat. Clarify immediately: *"Please ignore the attached listing — we only need China-to-Philippines DDP freight forwarding for unbranded lighting fixtures (general cargo) delivered by our China supplier to your China warehouse."*
- **Colleague Handoff Retirement:** When Rep A's own text tells you to ask Rep B (e.g., *"My colleague Yuki will assist you"*, *"Please ask Yuki"*), immediately retire/mute Rep A's `data-cid` (`retired_cids`) even if no sibling thread is tracked yet — NEVER reply to Rep A again. Only keep a single live thread open if ONLY Alibaba's system transfer banner matched.
- **Single-Contact & Arrival-Only PH Delivery Rule:** If a direct China rep shares their phone/WhatsApp (text or image OCR) and says *"contact me directly"* — OR states their local PH trucking team only calls once goods arrive in Manila — treat PH contact as satisfied and NEVER keep asking for a separate PH mobile number.
- **Emoji / Checking Patience & Escalation:** Wait patiently on emoji-only bubbles (`👍`, `😊`) or *"Please wait a moment / will confirm"* holds. If a supplier asks *"Are you a robot?"* / *"Are you a real person?"* OR says *"It has already been provided above"*, halt auto-replies immediately (`needs_human`) and alert boss on Telegram.
- **Alibaba AI Smart Assistant Guard:** If the supplier's AI assistant replies asking for product links/quantity/auto-quote, give 1 crisp general-cargo summary + postal code `1106` and ask for their **standard Air/kg + LCL/CBM DDP rate sheet or a human logistics specialist** (never ping-pong with AI bots!).
- **All-In DDP & Zero Hidden Fees Check:** Explicitly confirm rates are **100% all-in DDP** (customs duties, Manila port THC/arrastre, and final trucking to Baesa, Quezon City 1106 — zero hidden destination fees) and check free storage days.
- **Alibaba Trade Assurance & On-Platform Paper Trail:** Keep all written quotes and terms inside Alibaba chat; ask if they support **Alibaba Trade Assurance** (or PH COD/corporate bank). Auto-capture WhatsApp/WeChat for contact, but NEVER agree to personal wire/crypto off-platform payments.
- **Credibility & Low-Ball Vetting:** Harvester prioritizes `Verified Supplier` + `Trade Assurance` + `>= 2 yrs` storefronts and flags `< 1 yr` / unverified or suspiciously low-ball rates for review.
- Respect Global Pause Kill-Switch (`data/automation_paused.flag` / Settings).
- Any Alibaba login/slider/CAPTCHA gate → **immediate 12h pause + Telegram alert** (never bypass CAPTCHAs).
