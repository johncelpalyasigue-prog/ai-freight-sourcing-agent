---
title: State Machine & Scoring Rules
tags:
  - freight-agent
  - state-machine
  - scoring
  - step-4
---

# State Machine & Scoring Rules

Back to [[How It Works]] · Related: [[Discovery & Outreach Workflow]]

---

## 1. Autonomous Conversation Lifecycle

```mermaid
stateDiagram-v2
    [*] --> DISCOVERED
    DISCOVERED --> OUTREACH_QUEUED : Has Email
    DISCOVERED --> ASSISTED_READY : WhatsApp / WeChat / TG Only
    OUTREACH_QUEUED --> INITIAL_SENT : Bilingual Email Sent
    INITIAL_SENT --> PARTIAL_QUOTE_FOLLOWUP : Reply missing Stage 1 details
    INITIAL_SENT --> REQUESTING_WAREHOUSE_DETAILS : Stage 1 rates received (Auto Step 4)
    PARTIAL_QUOTE_FOLLOWUP --> REQUESTING_WAREHOUSE_DETAILS : Stage 1 completed (Auto Step 4)
    REQUESTING_WAREHOUSE_DETAILS --> COMPLETE_QUALIFIED : All Green + Warehouses
    REQUESTING_WAREHOUSE_DETAILS --> COMPLETE_FLAGGED : Warehouses + Yellow/Red Flags
    INITIAL_SENT --> UNRESPONSIVE : Max follow-ups reached
    INITIAL_SENT --> DISQUALIFIED_HARD : Cannot ship CN-PH DDP or lighting
```

### How Step 4 Triggers Automatically
Once a forwarder replies with meaningful Stage 1 details (LCL/Air/FCL rates, transit days, DDP, etc.) — **even if they decline COD or charge extra for fragile tape** — the agent:
1. Flags those items clearly (**Yellow** or **Red**) in the database — including **LCL vs `<= PHP 7,000/CBM` (`~USD 120/CBM`) target** and **Cargo Inspection** (🟢 Free = included; 🟡 Paid = keep forwarder and request fee quote so boss decides; 🔴 No = keep & flag Red). On chat channels, the agent asks about cargo inspection service & fee (and pushes back on over-`PHP 7,000/CBM` LCL quotes) before jumping to Step 4 warehouse details.
2. Automatically sends **Step 4** in the forwarder's reply language (PH-English/Taglish for PH forwarders, clean English for international `Co., Ltd.`, or Simplified Chinese) asking for:
   - **China warehouse address** (and China contact)
   - **Philippines warehouse address**
   - **Philippines contact person**
   - **Philippines contact number**
3. Once Step 4 details arrive, marks the forwarder **Complete**, computes the final score, sends **1 polite closing message** on Messenger so the thread is never left on Seen, and sends a **Telegram Alert** to the boss.
4. For `INITIAL_SENT` leads silent for `>= 48h` with `0` replies, sends at most **1 polite bump** (`scripts/fb_nudge.py`, `nudge_count: 0 -> 1`).

> [!info] Hard Disqualification & Confidentiality Policies
> - A forwarder is **only** stopped (`DISQUALIFIED_HARD`) if they explicitly say they **cannot ship China-to-Philippines DDP** or **refuse lighting fixtures**. Declining COD or paid fragile tape is flagged — never discarded.
> - **NEVER mention `"HC"`** in any outgoing message — always refer to our delivery address as **`Baesa, Quezon City, Philippines`** (enforced via regex hard-reject in `message_diversity.py`).

---

## 2. Attachment & Reply Processing

- **Facebook Messenger Watcher (`scripts/fb_messenger_watcher.py`)** runs every **5 minutes** (`9 AM–8 PM`, up to `35` replies/day), matches threads by exact numeric `fb_thread_id`/`fb_page_id`, ignores Away Bots, deduplicates images via SHA-256, and feeds the latest inbound burst into Qwen 3.8 Flash.
- **IMAP Poller** checks for unread email replies every **5 minutes** (and ignores bounce/auto-responder emails).
- **Rate Card Parser (`attachments.py` + `vision_ocr.py`)** automatically extracts text and tables from attached **`.pdf`**, **`.xlsx`**, **`.xls`**, **`.csv`**, AND Messenger **`.jpg` / `.png` / `.webp` rate-card screenshots** (up to 15 MB).
- **Qwen 3.8 Flash (non-thinking)** merges newly extracted fields with prior turns so nothing already confirmed is ever overwritten.
- All Chinese replies are displayed **side-by-side with English translations** in the **Bilingual Inbox**.

---

## 3. Compliance Scoring & Flagging Matrix (0–100)

| Requirement | 🟢 Green | 🟡 Yellow | 🔴 Red |
|---|---|---|---|
| **DDP to HC Warehouse** | Confirmed door-to-door (+20) | Port/warehouse only (+5) | No DDP (0) |
| **LCL Rate & Pro-Rata** | Rate + Pro-rata Yes (+20) | Rate + Min CBM / rounding (+12) | Missing / No LCL (0) |
| **Airfreight (Wt/Vol)** | Rate + Vol Divisor (+10) | Rate without divisor (+7) | Not offered (0) |
| **Containers/Wk & Days** | Both provided (+10) | One provided (+5) | Missing (0) |
| **LCL Price vs 7K Target** | `<= PHP 7,000` / `<= USD 120` / `<= RMB 860` | Within ~10% (negotiate `<= 7K`) | Over target (`> PHP 7,700` / `> USD 132`) — push back |
| **Cargo Inspection** | Free (+10, included) | Paid fee (+5, request fee quote / optional) | Not offered (0, still kept) |
| **Fragile Tape Labeling** | Free (+10) | Paid fee (+5) | Not offered (0) |
| **COD (Delivery First)** | Accepted (+15) | Negotiable / Deposit (+7) | Prepay required (0, **Flagged**) |
| **CN & PH Warehouses** | Full CN + PH + Contact (+5) | Partial (+2) | Missing (0) |

---

## 4. Exporting for Your Boss

Open **Comparison Matrix** → click **Export Excel (.xlsx)** to download a formatted spreadsheet with:
- Frozen company column & header filters
- Color-coded Green / Yellow / Red compliance cells
- All LCL/Air rates, transit schedules, China & PH warehouse addresses, contacts, and English AI summaries sorted from highest compliance score down.
