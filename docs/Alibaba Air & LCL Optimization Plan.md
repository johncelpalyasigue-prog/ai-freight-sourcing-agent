---
title: Alibaba Air & LCL Optimization Plan
date: 2026-12-17
tags:
  - freight-agent
  - alibaba
  - airfreight
  - lcl
  - flight-recorder
  - quality-audit
  - plan
status: completed
---

# Alibaba Human-Grade Air & LCL Agent + 24/7 Flight Recorder Plan

Back to [[How It Works]] · Related: [[Discovery & Outreach Workflow]] · [[Alibaba RFQ Template]] · [[State Machine & Scoring Rules]] · [[Learned Playbook]]

> [!info] Live Baseline Audit (`2026-12-17 14:15 PHT`)
> - **Active Alibaba Leads:** `42` (`19` messaged · `17` replied)
> - **Quote Gap:** `13` LCL quotes vs only **`1` Air Freight quote**
> - **Contact Gap:** Only `6` WhatsApp, `0` Viber, `1` Email out of `42` active Alibaba leads
> - **Confirmed Live Bugs:** `#89 Shenzhen Wingspeed` infinite retry loop (`chat composer did not open`), duplicate storefronts saved (`DPS`, `Honour Ocean`, `Honza`), image-only rate cards dropped by `if (!text) continue;` in `alibaba_watcher.py:606`, and `0` Air leads from Products-only search.

---

## 1. Agreed Architecture (`/grill-me` Finalized Decisions)

| Pillar | Agreed Behavior |
|---|---|
| **1. Alibaba Website Vetting** | **Full Human Vetting:** Search both **Suppliers tab** + **Products tab**; filter/score `Verified Supplier`, `Trade Assurance`, `>= 2 yrs`, `>= 4.2★`, `<= 4h response`, China hub (`Guangzhou`/`Shenzhen`/`Yiwu`/`Foshan`/`Guangdong`), and PH Air+LCL DDP lane before messaging. |
| **2. Pro-Buyer DDP Checklist** | **Zero Hidden Fees:** Always verify 100% ALL-IN DDP (PH customs, duties/tax, Manila port THC/arrastre, trucking to Baesa QC 1106); **Air Freight** (rate/kg, min kg, volumetric divisor `÷5000` vs `÷6000`, general vs sensitive lighting rate, transit days); **LCL Sea** (rate/CBM vs `<= PHP 7,000/CBM` target, min CBM, pro-rata, weekly sailings, transit days); Cargo Inspection (free/paid), Fragile Tape, COD/Trade Assurance, and China + PH warehouses. |
| **3. Natural Chat & Reply QA** | **Pre-Send AI Critic + Real-Time Telegram Mirror:** 2nd-pass critic verifies factual accuracy, natural human B2B tone, answered supplier's exact question, no hallucinated specs/prices, no `"HC"`, no booking commitment. Pass → auto-send + mirror `"Supplier said X → Bot replied Y"` to Telegram. Fail/Red Flag → Auto-Hold & ping Telegram. |
| **4. Alibaba Website Features** | **Deep Storefront + Rate Card OCR + RFQ Helper:** Scrape `company_profile.html` + `/contactinfo.html` (WA/Viber/Phone/WeChat/Email/Trust Score); fix image-only/PDF/Alibaba Quote Card OCR; support Inbound RFQ replies (human posts 1 RFQ using [[Alibaba RFQ Template]] → bot filters spam & replies to genuine Air+LCL forwarders). |
| **5. 24/7 Chrome Error Tracking** | **Full Flight Recorder + Telegram Critical Alerts + Obsidian Log + `/freight-doctor` Skill:** Auto-save PNG screenshot + JSONL trace (`data/debug_shots/flight_recorder.jsonl`) on any Chrome failure (FB `:9222`, Alibaba `:9223`, WhatsApp Web); instant Telegram alert on `>= 3` consecutive errors or login/CAPTCHA gate; daily summary in `docs/Flight Recorder Log.md`; custom `freight-doctor` skill (6-point audit mirroring `dumptruck-doctor`). |

---

## 2. Detailed Engineering Workstreams

### Workstream A — Human-Grade Alibaba Search, Vetting & Dedupe (`scripts/alibaba_harvester.py`, `backend/app/services/sourcing_strategist.py`)
- [x] **Canonical Storefront Dedupe:** Normalize every Alibaba URL to `https://<shop>.en.alibaba.com/company_profile.html` and deduplicate by `<shop>` subdomain (eliminates `DPS` / `Honour Ocean` / `Honza` duplicates and raw `product-detail` URLs).
- [x] **Suppliers Tab + Products Tab Search:** Add Alibaba Suppliers search (`tab=supplier` / verified logistics search) alongside Products search so real forwarder storefronts surface reliably.
- [x] **50/50 Air Freight + LCL Quota Split:** Guarantee half of each harvest run's slots go to Air Freight queries (`Guangzhou Manila DDP air freight per kg`, `China to Philippines air cargo DDP forwarder`, `Shenzhen Manila air express DDP`); strip `fcl` from `service_modes`.
- [x] **Full Human Vetting Gate:** Extract & persist `Verified Supplier`, `Trade Assurance`, `years_active`, `rating`, `response_time`, and `china_hub` into notes/metadata; prioritize `Verified + Trade Assurance + >= 2 yrs + >= 4.2★ + <= 4h` storefronts and skip obvious non-forwarders/low-trust resellers.
- [x] Raise `/api/forwarders?limit=300` → `limit=1000` across all Alibaba & idle scripts.

### Workstream B — Deep Storefront Contact Capture & Reliable Chat Opening (`scripts/alibaba_human.py`, `scripts/alibaba_chatter.py`)
- [x] **Fix `#89` Infinite Retry Loop:** Persist `skipped_unreachable_ids` in `data/alibaba_freight_state.json` whenever `open_status` is `no_button` or `no_composer`, and exclude it from `targets` and `idle_worker.py` counts.
- [x] **Stronger `Chat now` Selectors + Root/Contact Fallback:** Expand `ALIBABA_CONTACT_BUTTON_SELECTORS` (case-insensitive `Chat now`, floating right dock, icon buttons, `[data-role*="chat"]`), increase OneTalk hydration timeout `12s → 18s`, and if `company_profile.html` has no working button, try storefront root (`https://<shop>.en.alibaba.com/`) and `/contactinfo.html` before marking unreachable.
- [x] **Zero-Waste Contact Extraction on Every Visit:** While `alibaba_chatter.py` or `--enrich-one` visits a supplier, scrape BOTH `company_profile.html` AND `/contactinfo.html` via `scripts/fb_contacts.py` (`parse_contacts_from_text_and_links`) to save **WhatsApp, Viber, Phone (`+63`/`+86`), WeChat, and Email**.

### Workstream C — Pro-Buyer Air+LCL Rate Card OCR, Critic Gate & Telegram Mirror (`scripts/alibaba_watcher.py`, `backend/app/services/llm_client.py`, `backend/app/services/chat_reviewer.py`)
- [x] **Fix Image-Only Rate Card Bug (`scripts/alibaba_watcher.py:606`):** When `isLeft && hasLargeMedia && !text`, emit `"[Rate card image attached]"` so `last_is_ours` flips to `false` and the rate-card image/PDF/Alibaba Quotation Card is downloaded and parsed by Vision OCR (`/paste-reply`).
- [x] **Pro-Buyer DDP Air + LCL Prompting:**
  - Openers explicitly ask for both **Air Freight DDP/kg (divisor `÷5000`/`÷6000`, min kg)** and **LCL Sea DDP/CBM (all-in to Baesa QC 1106, no hidden port/customs/trucking fees)**.
  - When a supplier replies with LCL only, follow-up explicitly pulls their **Air Freight per kg rate** (or marks Air unavailable) + confirms **all-in DDP (zero hidden destination fees)** and **Cargo Inspection**.
  - Extract `viber_number` + E.164 phones from inbound Alibaba replies too.
- [x] **2nd-Pass Pre-Send AI Critic + Telegram Mirror:**
  - Before clicking Send on Alibaba (`alibaba_watcher.py`), run a fast `qwen3.8-flash` critic pass checking: (1) answered supplier's exact question, (2) natural short human B2B English, (3) zero hallucinated specs/weights/prices, (4) zero `"HC"` / booking commitment / contradiction with prior turns.
  - **Pass:** Send message + push crisp Telegram mirror:
    `📨 Alibaba Reply — <Company>`
    `Supplier: "<snippet>"`
    `Bot: "<sent reply>"`
  - **Fail / Red Flag:** Do NOT send; mark `needs_human` + send Telegram alert with the supplier message and critic warning so boss can reply manually.
- [x] **Unread Diagnostic Summary Log:** Log end-of-tick summary on every `alibaba_watcher` run: `Scan summary: N unread -> X matched DB, Y skipped (non-freight/workmate), Z already answered, W replied`.

### Workstream D — 24/7 Chrome Flight Recorder, Obsidian Daily Log & `/freight-doctor` Skill
- [x] **`scripts/flight_recorder.py`:** Shared failure recorder wired into FB (`:9222`), Alibaba (`:9223`), and WhatsApp Web workers:
  - Captures PNG screenshot (`data/debug_shots/<channel>_<event>_<ts>.png`) + JSONL entry (`data/debug_shots/flight_recorder.jsonl`) containing channel, job, forwarder_id, URL, error_code, and DOM text snippet.
  - Tracks consecutive error streaks per channel; fires instant **Telegram Critical Alert** on `>= 3` consecutive failures or any `checkpoint` / `gate_hit` / `qr_required` / `websocket_disconnected`.
  - Auto-prunes screenshots older than 7 days (keeps disk lightweight).
- [x] **Obsidian Daily Health Log (`docs/Flight Recorder Log.md`):** Appended by `daily_learning_digest.py` (and on critical alerts) with daily counts of FB/Alibaba/WA errors, stuck leads, and direct links to saved failure screenshots.
- [x] **Custom `/freight-doctor` Skill (`C:\Users\User\.agents\skills\freight-doctor\SKILL.md`):**
  - 6-point diagnostic audit (modeled after `dumptruck-doctor`): (1) `:8000` / `:9222` / `:9223` / WA QR health, (2) `flight_recorder.jsonl` + visual inspection of latest failure PNGs via `read_file`, (3) live logs (`fb_harvester_live.log`, `alibaba_live.log`, `wa_live.log`), (4) stuck/retry-loop leads & DB hygiene, (5) Air vs LCL quote & contact yield, (6) reply QA audit against `Learned Playbook.md`.
- [x] **Sync Obsidian Docs:** Update [[Discovery & Outreach Workflow]] to reflect **Air + LCL Only**, immediate minute-based schedule, WhatsApp Web, and Flight Recorder.

---

## 3. Verification Criteria

- [x] Unit tests (`backend/tests/test_alibaba_optimization.py`) covering: storefront subdomain dedupe, 50/50 Air+LCL split & FCL stripping, human vetting filter, `skipped_unreachable_ids` loop prevention, image-only rate card extraction, `/contactinfo.html` Viber+WA scraping, pre-send AI critic pass/hold gate, and Flight Recorder JSONL + streak alert trigger.
- [x] All existing pytest suites + `scripts/test_outbound_gates.py` pass (`100%`).
- [x] Live smoke test on Alibaba `:9223`: harvests balanced Air + LCL verified suppliers, extracts contacts from `/contactinfo.html`, skips `#89` cleanly without looping, logs clear unread scan summary, and records Flight Recorder events properly.
- [x] Rebuild portable `dist/FreightAgentPH/FreightAgentPH.exe` (preserving `data/`) and verify `--worker` dispatch.
