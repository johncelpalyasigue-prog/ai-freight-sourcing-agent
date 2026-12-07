---
name: fb-human-behavior
description: "Human Facebook rhythm, Bézier mouse nav, read-only Reels/Feed, hard recipient/DOM safety gates."
version: 1.2.0
---

# fb-human-behavior

Shared via `scripts/fb_human.py` + `scripts/fb_safety.py` (`0` LLM tokens) across Harvester, Auto-Chatter, Watcher, and `fb_organic_activity.py`.

## Human Rhythm & Mouse Physics
1. **UI-First Mouse Nav:** Curved cubic Bézier cursor (`human_move_to` / `human_click_locator`) to Messenger icon → exact *"See all in Messenger"* → sidebar row (MUST verify URL is `/messages/t/`).
2. **Inertial Scroll & Idle:** Ease-out wheel scroll, ~16% brief re-read, subtle cursor drift, variable `human_type` keystrokes.
3. **Organic Browsing (0 Tokens):** `fb_organic_activity.py` 3x/day (`--no-agent`) — 3–5 Home posts + 1–2 muted Reels (12–22s) → return Home. **Read-only** (no auto-like/comment/add).
4. **Caps & Rest:** Return Home after Watcher/Chatter; `45–115s` DM breaks; warm-up cap `5→8→12/day`.

## Hard Safety Gates (`fb_safety.py`)
- **Strict ID Allowlist:** Watcher ONLY opens threads with saved `fb_thread_id`/`fb_page_id` (or exact full contacted company name) — NEVER fuzzy-match personal friends.
- **Pre-Send Verification:** Close floating mini-chats (`close_floating_chat_popups`), verify URL `/messages/t/` + `div[role="main"]` chat header matches target company (`verify_messenger_recipient`), block Home Feed DOM (`Create story`), and run `validate_outbound_reply`.
- **Direct CN-Line FB Page Recognition:** High-value direct Guangzhou/Shenzhen forwarders on FB often use Chinese/bilingual names (`国际`, `供应链`, `Supply Chain`, `Logistical`, `China-Philippines DDP`, `PHP/CBM` ads — e.g. `广州泽优国际xuying`, `酷特国际`, `KAISU Global Logistical`). Treat as prime leads (NOT junk!), while keeping outbound messages strictly English.
- **Hands-Off Chrome & Dry-Run:** Keep Chrome `:9222` dedicated to the bot; run 1 supervised `--dry-run` after any DOM edit; `data/fb_browser.lock` prevents collisions; checkpoint → **24h pause** (never bypass).
