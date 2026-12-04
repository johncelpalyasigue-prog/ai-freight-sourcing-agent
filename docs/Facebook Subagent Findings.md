---
title: Facebook Subagent Findings — Freight Forwarder Automation
tags:
  - freight-agent
  - facebook
  - hermes
  - findings
---

# Facebook Subagent Findings (Knowledge Base)

Maintained by **`freight-facebook-main-agent`**. Temporary `freight-facebook-sub-<run_id>` workers read this file before touching the browser and append **confirmed, reusable findings** (never passwords, cookies, or tokens).

## Active High-Quality China → PH Airfreight / LCL / FCL Groups
*(Populated automatically as sub-agents score groups.)*

| Group Name | URL | Members | Focus (Air / LCL / FCL) | Status |
|---|---|---|---|---|
| **Import/Export Freight Forwarder (AIR & SEA) *PHILIPPINES*** | `https://www.facebook.com/groups/575245383668298/` | 75.6K | Air / LCL / FCL DDP | Active (Rank 1 — verified Dec 3; PHP400/KG air + PHP7,500/CBM sea ads Dec 1-3) |
| **China to Philippines Importer** | `https://www.facebook.com/groups/552215355718485/` | 26.8K | China → PH Importers | Active (Rank 2 by volume — high forwarder ad density, video ads Dec 2-3) |
| **AIR/SEA Cargo Freight Forwarder-Import CHINA to PHILIPPINES [PHIL.WKCARGO]** | `https://www.facebook.com/groups/720646466815995/` | 3.9K | China → PH Air & Sea | Active (Rank 3 — KF21/BH Logistic/ImportKing harvested here) |
| Import Products from China to Philippines (Luzon, Visayas, Mindanao) | `https://www.facebook.com/groups/900954390518303/` | 7.7K | Air + Sea, CDO/Cebu lanes | Active (Leizi Logistics China→CDO + CargoBoss posts Dec 2-3) |
| C&A Sea Cargo China to Philippines Import Services | `https://www.facebook.com/groups/473881449970388/` | 4.9K | LCL/FCL Sea | Admin-run (Caseacargo). HOME feed visible to non-members Dec 3; /discussions/ + in-group search member-gated |
| Logistics from China to the Philippines (manila, cebu, Davao) | `https://www.facebook.com/groups/1058215361507382/` | 692 | Air + Sea | Active — small but on-lane (fresh comments 22h) |
| Import Cargo sea Freight from China to PH Manila Davao Cebu | `https://www.facebook.com/groups/623045280723486/` | 636 | FCL/LCL sea | Active — AirSea Freight Forwarder container-arrival posts Nov 29-Dec 1 |


## Junk / Spam / Blocked Groups (Skip)
*(Groups with loan spam, auto-decline, or off-topic posts.)*
- **"Air China Complaints & Customer Service" cluster** (~7 groups surfaced by search) — scam SEO, fake +447… UK WhatsApp numbers. NEVER contact.
- **FREIGHT FORWARDERS/PAYMENT ASSISTANCE CHINA-PHILIPPINES** (`2791626787824586`) — payment-assistance scam pattern.
- **Philippines to International Courier** (`929215409781692`) — reverse-lane courier only, off-mission.
- **Off-lane:** China To Freetown (`1437558978390585`), Cargo from China to Pakistan (`336503634962733`), China-europe (`425776702251619`), China to USA FBA (`615800522819921`).
- **Freight Forwarding Services/Cargo Logistics Hiring 2025** (`676927098006732`) — job spam.


## Confirmed DOM / Selector / Rate-Limit Notes
- **Model selection (inherited from HR fleet):** Keep `claude-sonnet-5-5` (or OpenAI-family) on Facebook sub-agents; Alibaba/DashScope model endpoints may content-block Facebook-flavoured prompts. *(Update: run `20261203-114952` on qwen3.8-flash/alibaba-token-plan completed a full FB run with ZERO content-block events — DashScope risk lower than feared.)*
- **Messenger nav:** Always access via `facebook.com/messages/t/`, never `messenger.com`.
- **Dry-Run Default:** Keep `dry_run: true` until the first end-to-end discovery & draft cycle is verified. *(VERIFIED 2026-12-03: run `20261203-114952` produced 5 correct rotated Stage-1 drafts, 0 sent — ready to consider first live-send run with max_dms≤5.)*
- **Non-member group view:** `/groups/<id>/discussions/` and in-group `/search/` are DEAD for non-members ("This Page Isn't Available"); only the group HOME renders a feed preview. Post permalinks open but bodies are member-gated (author + timestamp only). → Join priority groups or harvest via search/pages.
- **`div[role=article]` is empty for non-members** on group feeds and page timelines; post bodies only appear as `body.innerText` previews ending in "… See more" — expand via innerText slicing, not article selectors.
- **`/search/posts/` SERP is the richest harvest surface** (readable snippets, m.me buttons, author page anchors). Result links are one-time `__cft__`/`__tn__` tokens that only resolve on in-page CLICK — never direct-navigate them.
- **Invisible-unicode obfuscation:** FB hides sponsored/ad text per-char with U+034F combining grapheme joiner or reversed runs (e.g. `ponSterioros` with CGJ = "Sponsored"). Strip U+034F and read every-2nd-char to recover.
- **Public PAGE profiles are fully readable non-member:** header `innerText` yields email / phone / website / m.me handle / About block with NO About-tab click — best contact-capture source.
- **Playwright CDP quirks:** `ctx.pages` may be stale (TargetClosedError) → always `ctx.new_page()`; `connect_over_cdp` needs `timeout=90000` + ~3 retries (Chrome with many busy tabs exceeds the default 30s handshake).
- **Surrogate-pair hazard:** slicing `page.evaluate` innerText can split emoji surrogate pairs → `json.dump(..., ensure_ascii=True)` for scratch caches or writes crash mid-loop.
- **Localhost + curl in git-bash:** system proxy blocks 127.0.0.1 → always `--noproxy '*'` / `NO_PROXY=127.0.0.1,localhost` (urllib/Playwright unaffected).
- **Terminal 400s wall:** long harvest loops must checkpoint to disk each iteration and be resumable (run `20261203-114952` hit the wall twice, resumed with zero data loss).
- **Rate-limit events:** none observed — ~25 FB page loads in ~2h, no checkpoint/CAPTCHA/login challenge (`checkpoint_hit: false`).
- **Parallel-worker dedupe hazard:** two workers on the same account/groups caused mid-run jumps 27→32→39 (ids 28-32 = parallel worker's saves). Re-read `/api/forwarders` immediately before every save; tighten name matching (min 12-char containment / 10-char prefix — naive substring dedupe false-positives on generic names like "China", ids 7 & 16).
- **Queue policy:** dry-run saves stay `queue_outreach=false` pending operator review; flip via `/api/forwarders` bulk-queue once approved.

## Run history
- `fbsub-20261203-direct-cdp` (parallel worker, ~12:50): first-look pass; saved ids 28-32 (KF21, KingLogistics Visayas, YDL, BH Logistic, ImportKing ChinaPh). Report: `data\fb_subagent_reports\fbsub-20261203-direct-cdp.json`
- `20261203-114952-e67e30db` (discover_and_engage, dry_run=true, 11:56→13:24): 9 groups scanned, 7 NEW forwarders (ids 33-39; 2 with email/mobile), 4 paste-reply rate pushes (ids 32/33/37/39), 5 Stage-1 drafts logged (0 sent), 5 junk clusters flagged, no checkpoint. Report: `data\fb_subagent_reports\20261203-114952-e67e30db.json`
