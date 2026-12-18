---
title: Learned Playbook — FreightAgent PH Self-Learning Brain
date: 2026-12-03
tags:
  - freight-agent
  - learning
  - playbook
  - faq
  - hermes
status: active
---

# Learned Playbook (FreightAgent PH + Hermes)

Back to [[How It Works]] · Related: [[Discovery & Outreach Workflow]] · [[Session Log & Changelog - 2026-12-03]]

> [!tip] How Editing Works (Safe `<!-- BEGIN/END AUTO -->` Zone)
> - **Everything OUTSIDE the `<!-- BEGIN AUTO -->` / `<!-- END AUTO -->` block is YOURS** — scripts NEVER overwrite it.
> - Edit or add bullets under **Active Learned Rules** (max `15` rules) or approve via Telegram (`@hc_freight_ph_bot`: *"approve rule #1"* / *"add rule: ..."*) — changes apply LIVE on the very next reply!
> - Hard Python safety locks (`No HC`, `ZERO Chinese outbound`, `strict fb_thread_id allowlist`) stay in Python; business & negotiation rules (LCL `<= PHP 7,000/CBM` target, cargo inspection FAQ) live here and in Hermes Skills so they stay context-aware and editable.

---

## Active Learned Rules (Human-Approved, Max 15)
- If a forwarder asks about customs clearance or BOC import permit, clarify we want all-in DDP door-to-door where the forwarder handles customs clearance.
- If a forwarder declines COD or states payment-before-delivery terms, reply politely ("Noted on your payment terms, thank you!") and continue collecting remaining quote/warehouse details — never argue.
- If a forwarder asks about our identity or nationality, clearly state we are a Philippine-based buyer/importer in Quezon City, Metro Manila (our supplier is in China).

- If a forwarder asks how many cubic meters (CBM), total volume, or weight, clarify there is no specific CBM yet because it depends on the type and size of lighting fixtures per order, then ask for their standard rate per CBM.
- NEVER volunteer our cargo specifications — no per-carton/per-piece weight, no dimensions (cm/inch), no unit value, and no promise to send photos or packing lists. If a forwarder asks for weight/size/value, answer that it varies per order and immediately pull their standard Air/kg and LCL/CBM DDP rate band instead. The agent's only job is to collect rates.
- NEVER let a stalled thread die on repeated auto-replies — escalate the ASK itself: yes/no closed question, then anchor with our target rate (currently paying PHP 7,000/CBM / ~USD 120/CBM; seeking PHP 7,000/CBM or below), then a 2-tier choice (1-5 vs 5-10 CBM), then a genuine this-week booking deadline, then a smaller ask (rate band / WhatsApp / the colleague who handles Manila), then a 1-2 CBM pilot offer. After 3 different moves with no answer (or an unresponsive 'no replying' account), park that thread and spend sends on new leads.
- LCL Sea DDP Price Target (<= PHP 7,000/CBM, ~USD 120/CBM, ~RMB 860/CBM): We currently pay PHP 7,000/CBM and are actively looking for PHP 7,000/CBM or below. NEVER say "sounds fair", "good price", or accept any LCL rate above PHP 7,000/CBM (~USD 120/CBM) — politely counter with our PHP 7,000/CBM (~USD 120/CBM) benchmark and ask for their best lower rate for recurring orders.
- Cargo Inspection Service & Open-Box Photo/Video FAQ: Always ask every forwarder if they offer cargo inspection at their China warehouse and whether it is free or has an inspection fee (keep the forwarder either way: if free, include it; if paid, ask for the fee quote and note it as optional for boss decision). If they ask what kind of cargo inspection we need, say ONLY: open the box to check if the item is damaged and take photos (or a short video if they can offer video — photo or video proof).
- Direct Chinese Guangzhou/Shenzhen forwarders on Facebook often use Chinese/bilingual page names (`国际`, `供应链`, `Supply Chain`, `Logistical`, `China-Philippines DDP`, `PHP/CBM` — e.g., `广州泽优国际xuying`, `China-Philippines DDP 酷特国际`, `Kute - Guangzhou Supply Chain`, `KAISU Global Logistical`). Prioritize them as direct-line leads (often ₱6,500–₱6,700/CBM or ₱350/kg), while still replying strictly in English (zero Chinese outbound).
- **One-Shot Shared-Account Workmate Safety (Active):** Alibaba lane searches strictly for Air Freight & LCL Sea Freight forwarders (no FCL); Facebook lane now includes Air + LCL + FCL (`ACL` = Air + LCL, per [[Facebook FCL & ACL Leads, Photo Rate-Card & Stealth Plan - 2026-12-18]]; live verification pending). Send at most 1 self-contained initial message per brand-new forwarder, and NEVER reply, nudge, or open shared Messenger/Alibaba inboxes (`one_shot_outreach_only = True`, `inbox_watcher_enabled = False`). Always abort and mark `already_contacted` if the chat DOM already shows any prior outbound message (from bot or workmate) or a blind Alibaba contact form.

## Custom Blocked Groups / Keywords (Human-Approved)
- payment assistance
- air china customer service
- china airlines
- dnp shipping vietnam

---

<!-- BEGIN AUTO -->
## Live ROI & Pending Human Review *(Auto-updated `2026-12-03 18:31`)*

**Pipeline Totals:** Active `18` | Contacted `8` | Replied `8` | Air Quotes `4` | LCL Quotes `4` | Quarantined `24`

### Source & FB Group ROI (0-Token SQLite Math)
| Source / FB Group | Leads | Contacted | Replied | Quoted | Rejected |
|---|---:|---:|---:|---:|---:|
| FB Group: AIR/SEA Cargo Freight Forwarder-Import CHINA  | 3 | 2 | 3 | 3 | 0 |
| manual | 7 | 0 | 3 | 1 | 0 |
| FB Page Search: 'China to Philippines airfreight' | 3 | 1 | 1 | 1 | 0 |
| FB Group: Import/Export Freight Forwarder (AIR & SEA) * | 2 | 1 | 1 | 0 | 0 |
| duckduckgo | 3 | 2 | 0 | 0 | 1 |
| serper | 24 | 2 | 0 | 0 | 23 |

### Opener Style A/B Performance (80/20 Auto-Weighted)
- `ph_english_casual`: `2/2` replied (`100%`)
- `short_bullets`: `1/1` replied (`100%`)
- `taglish_warm`: `1/1` replied (`100%`)
- `taglish_quick_check`: `1/1` replied (`100%`)

### Pending Human Review (Reply in Telegram: `approve rule #1` or move above)
1. (None pending — all clear!)

### Daily Learning Log
- `2026-12-03` — Active 18, Replied 8, Air 4, LCL 4 | Today inbound=12, flagged=0, reflection=0 tokens (quiet), new_pending=0.
<!-- END AUTO -->