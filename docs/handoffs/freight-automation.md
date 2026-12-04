# freight-automation — Session Handoff

Read: 2026-12-03 (Malay Peninsula STD). Last updated after 14:36 scheduled Messenger watcher run (live).

## Current goal
Boss sourcing China->PH forwarders (lighting fixtures, DDP, COD) for HC Warehouse. Airfreight + LCL + FCL.

## In flight
- Watcher live run 14:36 (--max-replies 10): 12 threads, 0 NEW inbound replies, 0 sent (KingLogistics skipped: last msg is ours). DB diff before/after = zero changes. Backend uvicorn was DOWN again at cycle start (3rd consecutive cycle) — restarted background (port 8000 OK, Chrome CDP 9222 OK). Auto-start guard still the top infra ask.
- Nothing running now. Watcher live run 14:28 (scratch/watcher_run.log): 12 threads, 0 NEW inbound replies, 0 sent (KingLogistics skipped: last msg is ours). No new quotes; DB diff before/after = zero changes. Pipeline unchanged: DISCOVERED 14 / CONTACT_EXTRACTED 12 / INITIAL_SENT 4 / ASSISTED_READY 4 / PARTIAL_QUOTE_FOLLOWUP 3 / REQUESTING_WAREHOUSE_DETAILS 2 / complete 0 (39 total, dry_run_mode=true).
- RECURRING: backend uvicorn was DOWN again at 14:27 cycle start (port 8000 refused, 2nd consecutive cycle) — restarted via venv `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` (background proc, up since 14:26). Strongly consider an auto-start guard (Windows Task Scheduler or wrapper) so cron cycles don't depend on a manual start.bat.
- NOTE: 14:09:40 stray watcher instance earlier sent 1 live follow-up to KingLogistics (29) -> PARTIAL_QUOTE_FOLLOWUP. PARTIAL={29,33,37}, ASSISTED={13,28,31,35}.
- Pitfall learned: watcher treats own-outbound echo as inbound reply if run seconds after chatter sends; space watcher runs >15 min after chatter, or ignore self-echo parses.
- Watcher live runs 14:11:00 + 14:11:45 (fbwatch-20261203-141100/-141145): 12 threads each, 0 NEW inbound replies, 0 sent.
- NOTE: an extra watcher instance ran 14:09:40 (fbwatch-20261203-140940, not launched by this session) and DID send 1 live Messenger follow-up to KingLogistics (29) off the 14:01 self-echo parse -> id 29 now PARTIAL_QUOTE_FOLLOWUP (was ASSISTED_READY). Verified PARTIAL={29,33,37}, ASSISTED={13,28,31,35}.
- Earlier: watcher live 14:01 parsed echo of KingLogistics (29), score 0, no Step-4.
- Pipeline now: DISCOVERED 14 / CONTACT_EXTRACTED 12 / INITIAL_SENT 4 / ASSISTED_READY 4 / PARTIAL_QUOTE_FOLLOWUP 3 / REQUESTING_WAREHOUSE_DETAILS 2 / complete 0.
- Pitfall learned: watcher treats own-outbound echo as inbound reply if run seconds after chatter sends; space watcher runs >15 min after chatter, or ignore self-echo parses.

## Decisions
- `message_agent` absent in profile -> dispatched via `hermes -p freight-facebook-main-agent chat -Q -q '...'` (background terminal). Worked end-to-end (~85 min); recorded in freight-ops skill.
- DB 27 -> 39: ids 28-32 direct run (KF21 ₱90/kg promo 0918-678-1548, KingLogistics Visayas 0999-302-8907, YDL Intl, BH Logistic 0975-509-0653, ImportKing ChinaPh 0934-754-7527 air PHP400/kg 3-4d) + ids 33-39 sub-agent (D&Y-Cargo email dycargo@163.com + mobile, offers DDP/LCL/FCL/COD; Import Cargo Visayas; Leizi Cebu 0995-381-3102; Dreams Pro; MK Cargo Forwarding; AirSea Freight Forwarder; Issay Chen sea ₱7,500/CBM all-in). queue_outreach=false on all.
- 5 Stage-1 drafts (variants A-D, incl bilingual) for ids 30/32/37/38/39 — NOT SENT (dry_run); full text in report `drafts`. Earlier batch: data\fb_runs\inquiry_drafts_20261203.txt.
- Pipeline states after paste-reply: ids 32/39 REQUESTING_WAREHOUSE_DETAILS; 33/37 PARTIAL_QUOTE_FOLLOWUP; 28/29/31/35 ASSISTED_READY.

## Blockers / caveats
- FB non-member view: post permalinks mostly member-only; some contacts need page-visit to resolve.
- Dreams Pro (36) + Import Cargo Visayas (34): no contacts captured — queued for next run (draft cap 5 hit).
- Backend has NO forwarder name-update route; earlier bad names fixed via direct SQLite UPDATE (data\freight_agent.db).
- Chrome CDP (9222) handshake intermittently hangs: connect_over_cdp needs timeout>=60s + retry. API transient empty responses = SQLite write-lock, retry.
- vision_analyze broken (Alibaba key 401) — work text/screenshot-path-free.

## Next actions
- Boss reviews the 5 drafts + Excel (GET /api/export/excel), then approve live run.
- Email handoff ready now: id 33 D&Y-Cargo (POST /api/forwarders/33/trigger-outreach); id 35 Leizi via WhatsApp/Viber.
- On replies: POST /api/forwarders/{id}/paste-reply -> Step 4 warehouse request.
- More leads staged in report `extra_leads_not_saved` + sub-agent notes: XL10, CBM Logistics, CargoBoss PH (id 2 known), Uncle Ant, Cargo Chief, CARGO2PH, Goods2Go, KingCargo, JMexpress.
- Junk groups stay skipped: Air China Complaints cluster (~7, fake +447 numbers), PAYMENT ASSISTANCE 2791626787824586, off-lane USA/Pakistan/Freetown, Hiring-2025 spam.

## State pointers
- Backend: http://127.0.0.1:8000 (dry_run_mode=true, emails_sent_today=0, 39 forwarders)
- Reports: GET /api/discovery/fb-subagent-reports (run 20261203-114952-e67e30db = authoritative) | Task: data\fb_subagent_tasks\20261203-114952-e67e30db.json
- Findings KB: docs\Facebook Subagent Findings.md | Dedupe: data\fb_freight_state.json
- Run artifacts: data\fb_runs\ (groups_stageA, posts_stageC/C3/D, stageE_result, drafts txt) + data\fb_subagent_reports\20261203-114952-e67e30db_run.log
- Scripts: C:\Users\User\AppData\Local\hermes\profiles\freight-automation\cache\scratch\fb_run\stage_{a,b3,c,c2,c3,d,e,f,g}*.py
