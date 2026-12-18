---
title: Facebook Lane & Export Review - 2026-12-18
date: 2026-12-18
tags:
  - freight-agent
  - facebook
  - export
  - excel
  - review
  - obsidian
status: reviewed
---

# Facebook Lane & Export Review — 2026-12-18

Back to [[How It Works]] · Related: [[Session Log & Changelog - 2026-12-18]] · [[Alibaba Auto-Chat Review - 2026-12-18]] · [[Alibaba Agent - How It Works]] · [[Discovery & Outreach Workflow]] · [[Setup & Configuration]]

> [!summary] TL;DR
> **Facebook today: 7 DMs sent** (warm-up cap 12 → **7/12 used**), 2 posted-rate replies parsed and saved (#48 Guangzhou xd express, #25 Kute), 5 pages with no Message button skipped but contacts saved, FB Messenger watcher running every ~3 min. **Export: keep exporting ALL leads** — the `.xlsx` already includes every lead ever scraped, including all **42 leads created today** (24 Alibaba + 18 Facebook); 42/42 found in the live export.

---

## 1. Facebook lane — live status (2026-12-18 PHT)

### DMs sent today (7)

| Time (PHT) | # | Supplier | Result |
|---|---|---|---|
| 09:43 | #36 | IU International Logistics | SENT LIVE (`messages`) |
| 09:45 | #24 | Guangsheng Automobile Supply Chain | SENT LIVE |
| 09:47 | #23 | Guangzhou Qixiang Supply Chain | SENT LIVE |
| 10:05 | #43 | Freight Forwarder Sea & Air DDP from China | SENT LIVE |
| 10:09 | #42 | DDP Shenzhen Lucky-star | SENT LIVE |
| 10:11 | #22 | Guangzhou Hengweilian Supply Chain | SENT LIVE |
| 10:44 | #59 | YH01 | SENT LIVE (`messenger_direct_sent`, thread 61554543171858; WA +8618559839868, marked INITIAL_SENT) |

- `data/fb_freight_state.json` → `daily_dms: {"2026-12-18": 7}`; log line at 10:42:20: `Found 5 uncontacted Facebook forwarders to engage (warm-up cap 6/12)` → cap is **12/day**, **5 slots left today**.
- `freight-fb-autochat` last run 10:44:31 ok, next ~10:52:19; `freight-messenger-watcher` runs every ~3 min (last 10:46:57 ok).

### Replies / rate cards today (2 inbound rows — public post extraction, not DM replies)
- **#48 Guangzhou xd express co.,ltd:** `by sea RMB400/CBM+gst · by air more than 100KG RMB25/kg · to door` — state `REQUESTING_WAREHOUSE_DETAILS`; email `leo@gzxdexpress.com`; phones `+8615918450561`, `+8613418182560`.
- **#25 Kute - Guangzhou Supply Chain Co., Ltd.:** `China to the Philippines, Manila, Cebu, Davao, Cagayan, door-to-door service from 6700 PHP/CBM` — state `REQUESTING_WAREHOUSE_DETAILS`; email `haven@kuteworld.com`; phone `+8618613089432`.
- **Important:** both pages had **no Message button** (`NO_MESSAGE_BUTTON`) → added to `skipped_unreachable_ids`; contacts already saved. These two rows are `[POSTED RATES PARSED]` extractions from the public Page, not Messenger conversation replies. No true Messenger inbound DM recorded today yet.

### Pages skipped today — no Message button (5)
| # | Page | What was saved |
|---|---|---|
| #50 | E&I Budget Cargo | skipped_unreachable; proof `fb_proof_50.png` |
| #49 | Camel Logistics Ltd | email `camel@intnet.mu`, `fb_verified_freight=True` |
| #48 | Guangzhou xd express co.,ltd | email + phones + posted rates; `REQUESTING_WAREHOUSE_DETAILS` |
| #17 | 广州FST国际物流 & GuangZhou FST Internationl logistics company | WA `+8618565550417`, email `fst@gzfstcargo.cn` → **routed to WhatsApp Web queue** |
| #25 | Kute - Guangzhou Supply Chain Co., Ltd. | email + phone + posted rates; `REQUESTING_WAREHOUSE_DETAILS` |

### Harvester
- `freight-morning-harvest` last 10:35:12 ok, next ~10:51:47. New FB pages today include #48, #49, #50; group/post/Ad Library scans ran on curated queries (`Guangzhou to Manila air cargo door to door`, `PHP/CBM China Philippines door to door`).
- FB Messenger watcher: **active** (unlike Alibaba's inbox watcher, which is off).

### FB totals in DB
- 39 Facebook-URL forwarders; 8 distinct contacted (7 today + earlier); 3 with inbound rows (two today are posted-rate parses, #14 earlier).
- `skipped_unreachable_ids`: 44, 47, 46, 45, 25, 50, 49, 48, 17 — contacts/meta were saved before skipping.

## 2. Export Excel — do we get today's scraped leads?

**Yes — verified live.** `GET /api/export/excel` (29,858 bytes) returned 4 sheets and **42/42 leads created on 2026-12-18** were found:
- **42 new today:** **24 Alibaba** (#26–29, #32–35, #51–#67) + **18 Facebook** (#30, #31, #36–#50, #59).
- Active Forwarder Comparison: **66 rows** → platform split **Facebook 38 · Alibaba 28**; Excluded: 1 (#44 Shenzhen Shipease, DISQUALIFIED_HARD).
- Export reads the DB live at click time — no date filter, no cache. Every new harvester/prevetter save shows up in the next export immediately, and it's safe to click while scraping runs (no browser lock needed).

### Export all vs. today only — recommendation
- **Keep exporting all (current behavior).** The workbook is a pipeline comparison matrix + audit trail: active quotes, stages, proof, contacts, excluded log. A today-only export would hide yesterday's `PARTIAL_QUOTE_FOLLOWUP` / `INITIAL_SENT` suppliers you still need for comparison and follow-up.
- Need a daily slice? Add an optional filter (e.g. `?since=2026-12-18` on `/api/export/excel|/api/export/csv`, or an extra "New Today" sheet) — nothing built yet; the default stays full export.
- Exports available: Dashboard **Export Excel** `/api/export/excel`, `/api/export/csv`, and boss Telegram digest `POST /api/export/telegram-digest` (same `.xlsx` attached).

## 3. Export composition snapshot (10:48 PHT)

| Sheet | Rows |
|---|---|
| Executive Overview | KPI cards + Shortlist |
| Active Forwarder Comparison | 66 active (38 Facebook + 28 Alibaba) |
| Contacts Ready (WA & Viber) | 25 |
| Excluded or Disqualified | 1 |
