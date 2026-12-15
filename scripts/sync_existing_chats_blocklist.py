"""
Passive Sidebar Blocklist Sync for Shared FB + Alibaba Accounts (ZERO clicks into chats, ZERO Seen!).
Reads ONLY the visible left-sidebar thread labels & numeric IDs / data-cids from:
  - Facebook Messenger (CDP :9222, https://www.facebook.com/messages/t/)
  - Alibaba Message Center (CDP :9223, https://message.alibaba.com/)
Marks matching SQLite forwarders via POST /api/forwarders/{id}/mark-already-contacted AND appends
all sidebar names/thread IDs into local state `known_keys` so harvesters & 1-shot chatters never
re-message anyone your workmate already talked to!
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import httpx
from playwright.sync_api import sync_playwright

from alibaba_lock import alibaba_browser_lock, current_alibaba_lock_owner
from fb_lock import current_lock_owner, fb_browser_lock

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
FB_STATE_FILE = DATA_DIR / "fb_freight_state.json"
ALI_STATE_FILE = DATA_DIR / "alibaba_freight_state.json"


def _load_json(path: Path) -> dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _norm_name(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "").strip()).lower()


def extract_fb_sidebar_passive(page) -> list[dict[str, str]]:
    """Passively reads Messenger left-sidebar thread links WITHOUT clicking any thread."""
    return (
        page.evaluate(
            """() => {
              const out = [];
              const seen = new Set();
              for (const a of document.querySelectorAll('a[href*="/messages/t/"]')) {
                const h = a.href || '';
                const idx = h.indexOf('/messages/t/');
                if (idx === -1) continue;
                const tid = h.slice(idx + 12).split('/')[0].split('?')[0];
                if (!tid || seen.has(tid)) continue;
                seen.add(tid);
                const lines = (a.innerText || '').trim().split('\\n').map(s => s.trim()).filter(Boolean);
                const label = lines[0] || '';
                if (!label || label.length < 2) continue;
                out.push({ thread_id: tid, label });
              }
              return out;
            }"""
        )
        or []
    )


def extract_alibaba_sidebar_passive(page) -> list[dict[str, str]]:
    """Passively reads Alibaba Message Center left-sidebar rows WITHOUT clicking any thread."""
    return (
        page.evaluate(
            """() => {
              const out = [];
              const seen = new Set();
              const nodes = document.querySelectorAll('.contact-item-container, [class*="session-item"], [role="listitem"]');
              for (const n of nodes) {
                const cid = (n.getAttribute('data-cid') || '').trim();
                const dname = (n.getAttribute('data-name') || '').trim();
                const lines = (n.innerText || '').trim().split('\\n').map(s => s.trim()).filter(Boolean);
                const companyCues = ['co., ltd', 'co.,ltd', 'limited', 'logistics', 'freight', 'cargo', 'shipping', 'supply chain', 'forward', 'express'];
                let label = '';
                for (const ln of lines) {
                  const low = ln.toLowerCase();
                  if (ln.length >= 5 && companyCues.some(c => low.includes(c))) {
                    label = ln;
                    break;
                  }
                }
                if (!label) label = dname || lines[0] || '';
                const key = cid || label.toLowerCase();
                if (!label || !key || seen.has(key)) continue;
                seen.add(key);
                out.push({ cid, label });
              }
              return out;
            }"""
        )
        or []
    )


def match_and_sync_sidebar_entries(
    *,
    entries: list[dict[str, str]],
    forwarders: list[dict[str, Any]],
    channel: str,
    api_base: str,
    state_path: Path,
    live: bool,
) -> dict[str, int]:
    """Matches passive sidebar entries against SQLite forwarders & local state known_keys."""
    state = _load_json(state_path)
    known_keys = set(state.get("known_keys") or [])
    id_list_key = "contacted_forwarder_ids" if channel == "facebook" else "contacted_ids"
    contacted_ids = set(state.get(id_list_key) or [])

    fwd_by_name = {_norm_name(f.get("company_name") or ""): f for f in forwarders if f.get("company_name")}
    fwd_by_tid: dict[str, dict[str, Any]] = {}
    for f in forwarders:
        if f.get("fb_thread_id"):
            fwd_by_tid[str(f["fb_thread_id"]).strip()] = f
        if f.get("fb_page_id"):
            fwd_by_tid[str(f["fb_page_id"]).strip()] = f

    matched_db = 0
    added_keys = 0
    client = httpx.Client(base_url=api_base, timeout=30.0, trust_env=False)
    try:
        for ent in entries:
            label = (ent.get("label") or "").strip()
            norm = _norm_name(label)
            tid = (ent.get("thread_id") or "").strip()
            cid = (ent.get("cid") or "").strip()

            if norm and len(norm) >= 4 and norm not in known_keys:
                known_keys.add(norm)
                added_keys += 1
            if tid and f"fb_id:{tid}" not in known_keys:
                known_keys.add(f"fb_id:{tid}")
                added_keys += 1

            matched = None
            if channel == "facebook" and tid:
                matched = fwd_by_tid.get(tid)
            if not matched and norm:
                matched = fwd_by_name.get(norm)
            if matched:
                fid = matched["id"]
                if not matched.get("last_contacted_at"):
                    matched_db += 1
                    print(f"  [{channel.upper()} MATCH] #{fid} {matched['company_name']} -> mark-already-contacted (live={live})")
                    if live:
                        contacted_ids.add(fid)
                        try:
                            client.post(
                                f"/api/forwarders/{fid}/mark-already-contacted",
                                json={
                                    "reason": f"passive_sidebar_sync:{cid or tid or label[:40]}",
                                    "fb_thread_id": tid or None,
                                    "channel": channel,
                                },
                            )
                        except Exception as exc:
                            print(f"    Warning: API sync failed for #{fid}: {exc}")

        if live:
            state["known_keys"] = sorted(known_keys)[-1000:]
            state[id_list_key] = sorted(contacted_ids)
            _save_json(state_path, state)
    finally:
        client.close()

    return {"sidebar_entries": len(entries), "matched_uncontacted_in_db": matched_db, "new_known_keys": added_keys}


def sync_channel(channel: str, cdp_url: str, api_base: str, live: bool) -> dict[str, int]:
    client = httpx.Client(base_url=api_base, timeout=30.0, trust_env=False)
    try:
        forwarders = client.get("/api/forwarders?limit=500").json()
    finally:
        client.close()

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url, timeout=30000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if channel == "facebook":
            page.goto("https://www.facebook.com/messages/t/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4000)
            entries = extract_fb_sidebar_passive(page)
            state_path = FB_STATE_FILE
        else:
            page.goto("https://message.alibaba.com/", wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(4500)
            entries = extract_alibaba_sidebar_passive(page)
            state_path = ALI_STATE_FILE

    res = match_and_sync_sidebar_entries(
        entries=entries,
        forwarders=forwarders,
        channel=channel,
        api_base=api_base,
        state_path=state_path,
        live=live,
    )
    print(f"[SYNC {channel.upper()}] {res}")
    return res


def main() -> None:
    parser = argparse.ArgumentParser(description="Passive Left-Sidebar Blocklist Sync (0 clicks, 0 Seen)")
    parser.add_argument("--channel", choices=["fb", "alibaba", "both"], default="both")
    parser.add_argument("--fb-cdp", default="http://127.0.0.1:9222")
    parser.add_argument("--ali-cdp", default="http://127.0.0.1:9223")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--live", action="store_true", help="Write changes to SQLite + state JSON (default: dry-run)")
    args = parser.parse_args()

    if args.channel in ("fb", "both"):
        with fb_browser_lock("sync_sidebar_fb", wait_seconds=10) as acq:
            if not acq:
                print(f"[FB] Busy with {current_lock_owner()}")
            else:
                sync_channel("facebook", args.fb_cdp, args.api, live=args.live)

    if args.channel in ("alibaba", "both"):
        with alibaba_browser_lock("sync_sidebar_ali", wait_seconds=10) as acq:
            if not acq:
                print(f"[ALIBABA] Busy with {current_alibaba_lock_owner()}")
            else:
                sync_channel("alibaba", args.ali_cdp, args.api, live=args.live)


if __name__ == "__main__":
    main()
