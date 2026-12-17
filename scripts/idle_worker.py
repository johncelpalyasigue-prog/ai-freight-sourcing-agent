"""
Smart Opportunistic Idle-Fill Decision Engine & Runner for Dual-Browser Autopilot
(Alibaba :9223 & Facebook :9222).

When the inbox watcher finishes a tick with 0 active supplier replies, instead of
sitting completely idle for 3-4 hours, this worker safely chooses AT MOST ONE
human-paced background action (strictly bounded by cooldowns & daily caps):

  Priority 1: Active replies (handled first by alibaba_watcher / fb_messenger_watcher).
  Priority 2: If uncontacted leads exist AND under daily cap AND cooldown elapsed
              (Alibaba >= 25m / FB >= 35m) -> send 1 human-paced opener DM!
  Priority 3: Else if uncontacted queue is low (Alibaba < 3 / FB < 4) AND under
              daily harvest cap (max 3/day) AND cooldown elapsed (Alibaba >= 90m /
              FB >= 120m) -> human-search for fresh Airfreight + LCL forwarders!
  Priority 4: Otherwise stay quietly parked (0 spam, 0 CAPTCHA risk).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from alibaba_chatter import is_alibaba_followup_eligible
from alibaba_human import get_alibaba_warmup_daily_cap
from alibaba_ip_safety import get_shared_cooldown
from fb_human import get_warmup_daily_cap
from fb_safety import get_automation_policy, is_automation_paused, is_junk_company_name, is_within_active_hours
from runtime_paths import APP_ROOT, DATA_DIR, build_worker_cmd

ROOT = APP_ROOT
PY = Path(sys.executable)


def _log_channel(channel: str, msg: str) -> None:
    log_file = DATA_DIR / ("alibaba_live.log" if channel == "alibaba" else "fb_harvester_live.log")
    stamp = datetime.now().strftime("%H:%M:%S")
    tag = "ALIBABA-IDLE" if channel == "alibaba" else "FB-IDLE"
    line = f"[{stamp}] [{tag}] {msg}"
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _is_future_iso(iso_val: str | None) -> bool:
    if not iso_val:
        return False
    try:
        return datetime.now(timezone.utc) < datetime.fromisoformat(iso_val)
    except Exception:
        return False


def decide_idle_action(
    *,
    channel: str,
    uncontacted_count: int,
    sent_today: int,
    daily_dm_cap: int,
    harvests_today: int,
    max_harvests_per_day: int,
    last_dm_epoch: float,
    last_harvest_epoch: float,
    now_epoch: float,
    dm_cooldown_mins: int,
    harvest_cooldown_mins: int,
    min_queue_before_harvest: int,
    followup_eligible_count: int = 0,
    followups_today: int = 0,
    max_followups_per_day: int = 3,
    last_followup_epoch: float = 0.0,
    followup_cooldown_mins: int = 45,
    enrich_eligible_count: int = 0,
    enriches_today: int = 0,
    max_enriches_per_day: int = 4,
    last_enrich_epoch: float = 0.0,
    enrich_cooldown_mins: int = 45,
    one_shot_outreach_only: bool = True,
) -> str:
    """
    Pure decision function (0 side effects, unit-tested).
    Returns: 'chat_one' | 'harvest' | 'followup_one' | 'enrich_one' | 'idle'
    In one_shot_outreach_only mode, 'followup_one' is strictly disabled.
    """
    dm_ready = (now_epoch - last_dm_epoch) >= dm_cooldown_mins * 60
    harv_ready = (now_epoch - last_harvest_epoch) >= harvest_cooldown_mins * 60
    fup_ready = (now_epoch - last_followup_epoch) >= followup_cooldown_mins * 60
    enr_ready = (now_epoch - last_enrich_epoch) >= enrich_cooldown_mins * 60

    if uncontacted_count >= 1 and sent_today < daily_dm_cap and dm_ready:
        return "chat_one"
    if uncontacted_count < min_queue_before_harvest and harvests_today < max_harvests_per_day and harv_ready:
        return "harvest"
    if (
        not one_shot_outreach_only
        and channel == "alibaba"
        and followup_eligible_count >= 1
        and followups_today < max_followups_per_day
        and fup_ready
    ):
        return "followup_one"
    if channel == "alibaba" and enrich_eligible_count >= 1 and enriches_today < max_enriches_per_day and enr_ready:
        return "enrich_one"
    return "idle"


def _count_alibaba_aux(api_base: str, state: dict[str, Any]) -> tuple[int, int]:
    """Returns (followup_eligible_count, enrich_eligible_count) for Alibaba."""
    try:
        with httpx.Client(base_url=api_base, timeout=20.0, trust_env=False) as c:
            fwds = c.get("/api/forwarders?limit=1000").json()
    except Exception:
        return 0, 0
    nudged = set(state.get("nudged_ids") or [])
    needs_human = set(state.get("needs_human") or [])
    enriched = set(state.get("enriched_ids") or [])
    now_utc = datetime.now(timezone.utc)
    fup_cnt = sum(
        1 for f in fwds if f["id"] not in needs_human and is_alibaba_followup_eligible(f, nudged, now_utc=now_utc, min_hours=4.0)
    )
    enr_cnt = sum(
        1
        for f in fwds
        if f["id"] not in enriched
        and "alibaba.com" in (f.get("website_url") or "").lower()
        and not (f.get("primary_email") or f.get("whatsapp_number") or f.get("wechat_id"))
        and f.get("state") not in ("DISQUALIFIED", "DISQUALIFIED_HARD")
    )
    return fup_cnt, enr_cnt


def _count_uncontacted(api_base: str, channel: str, state: dict[str, Any]) -> int:
    try:
        with httpx.Client(base_url=api_base, timeout=20.0, trust_env=False) as c:
            fwds = c.get("/api/forwarders?limit=1000").json()
    except Exception:
        return 0

    skip_states = {"COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "DISQUALIFIED", "DISQUALIFIED_HARD", "UNRESPONSIVE"}
    if channel == "alibaba":
        contacted_ids = (
            set(state.get("contacted_ids") or [])
            | set(state.get("skipped_blind_form_ids") or [])
            | set(state.get("skipped_unreachable_ids") or [])
        )
        return sum(
            1
            for f in fwds
            if f["id"] not in contacted_ids
            and not f.get("last_contacted_at")
            and f.get("state") not in skip_states
            and "alibaba.com" in (f.get("website_url") or "").lower()
            and not is_junk_company_name(f.get("company_name") or "")
        )

    contacted_fb = (
        set(state.get("contacted_forwarder_ids") or [])
        | set(state.get("skipped_no_message_ids") or [])
        | set(state.get("skipped_unreachable_ids") or [])
    )
    return sum(
        1
        for f in fwds
        if f["id"] not in contacted_fb
        and not f.get("last_contacted_at")
        and f.get("state") not in skip_states
        and f.get("fb_verified_freight") is not False
        and "facebook.com" in (f.get("website_url") or "").lower()
        and not is_junk_company_name(f.get("company_name") or "")
    )


def run_idle_fill(channel: str, api_base: str = "http://127.0.0.1:8000", live: bool = True) -> str:
    paused, _ = is_automation_paused(api_base, channel=channel)
    if paused and live:
        return "paused"

    policy = get_automation_policy(api_base)
    one_shot_only = bool(policy.get("one_shot_outreach_only", True))
    now_hour = datetime.now().hour
    if not is_within_active_hours(policy.get("active_hours_start", 9), policy.get("active_hours_end", 20), now_hour):
        _log_channel(
            channel,
            f"Outside configured Active Hours ({policy.get('active_hours_start', 9):02d}:00-{policy.get('active_hours_end', 20):02d}:00) — staying quiet.",
        )
        return "outside_active_hours"

    today = datetime.now().strftime("%Y-%m-%d")
    now = time.time()
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}

    if channel == "alibaba":
        state_path = DATA_DIR / "alibaba_freight_state.json"
        state = _load_json(state_path)
        if _is_future_iso(state.get("pause_until")):
            return "paused_gate"
        cd_active, cd_until = get_shared_cooldown()
        if cd_active:
            _log_channel("alibaba", f"Shared-IP cooldown active until {cd_until} — staying quiet (no navigation).")
            return "shared_ip_cooldown"
        sent_today = int((state.get("daily_sent") or {}).get(today, 0))
        daily_cap = get_alibaba_warmup_daily_cap(state)
        harvests_today = int((state.get("daily_harvests") or {}).get(today, 0))
        followups_today = int((state.get("daily_followups") or {}).get(today, 0))
        enriches_today = int((state.get("daily_enriches") or {}).get(today, 0))
        last_dm = float(state.get("last_idle_dm_at") or 0)
        last_harv = float(state.get("last_idle_harvest_at") or 0)
        last_fup = float(state.get("last_followup_at") or 0)
        last_enr = float(state.get("last_enrich_at") or 0)
        uncontacted = _count_uncontacted(api_base, "alibaba", state)
        fup_eligible, enr_eligible = _count_alibaba_aux(api_base, state)
        action = decide_idle_action(
            channel="alibaba",
            uncontacted_count=uncontacted,
            sent_today=sent_today,
            daily_dm_cap=daily_cap,
            harvests_today=harvests_today,
            max_harvests_per_day=20,
            last_dm_epoch=last_dm,
            last_harvest_epoch=last_harv,
            now_epoch=now,
            dm_cooldown_mins=5,
            harvest_cooldown_mins=15,
            min_queue_before_harvest=3,
            followup_eligible_count=fup_eligible,
            followups_today=followups_today,
            max_followups_per_day=10,
            last_followup_epoch=last_fup,
            followup_cooldown_mins=15,
            enrich_eligible_count=enr_eligible,
            enriches_today=enriches_today,
            max_enriches_per_day=10,
            last_enrich_epoch=last_enr,
            enrich_cooldown_mins=15,
            one_shot_outreach_only=one_shot_only,
        )
        if action == "chat_one":
            _log_channel(
                "alibaba",
                f"Inbox quiet -> auto-messaging 1 uncontacted Alibaba forwarder ({uncontacted} in queue, {sent_today}/{daily_cap} sent today).",
            )
            cmd = build_worker_cmd("alibaba_chatter.py", "--cdp", "http://127.0.0.1:9223", "--api", api_base, "--max-dms", "1")
            if live:
                cmd.append("--live")
            res = subprocess.run(cmd, env=env, capture_output=True, text=True)
            st2 = _load_json(state_path)
            st2["last_idle_dm_at"] = time.time()
            _save_json(state_path, st2)
            for ln in (res.stdout or "").splitlines():
                m = re.search(r"\[SENT LIVE ALIBABA\]\s*#\d+\s*([^:]+):", ln)
                if m:
                    print(f"✉️ Alibaba Auto-Outreach — Na-message na si {m.group(1).strip()}")
            return "chat_one"

        if action == "harvest":
            _log_channel(
                "alibaba",
                f"Inbox quiet & queue low ({uncontacted} uncontacted) -> triggering parallel Scraper :9224 pre-vetter ({harvests_today}/3 today).",
            )
            cmd = build_worker_cmd("alibaba_prevetter.py", "--cdp", "http://127.0.0.1:9224", "--api", api_base, "--max-prep", "4")
            if live:
                cmd.append("--live")
            res = subprocess.run(cmd, env=env, capture_output=True, text=True)
            st2 = _load_json(state_path)
            st2["last_idle_harvest_at"] = time.time()
            dh = st2.setdefault("daily_harvests", {})
            dh[today] = int(dh.get(today, 0)) + 1
            _save_json(state_path, st2)
            names = [
                m.group(1).strip()
                for ln in (res.stdout or "").splitlines()
                for m in [re.search(r"\[SAVED ALIBABA #\d+\]\s*([^|]+)", ln)]
                if m
            ]
            if names:
                print(f"🔎 Alibaba Auto-Search — Nakahanap ng {len(names)} bagong forwarders:\n" + "\n".join(f"• {n}" for n in names))
            return "harvest"

        if action == "followup_one":
            _log_channel(
                "alibaba",
                f"Inbox quiet -> sending 1 polite 4h follow-up to silent Alibaba supplier ({followups_today}/3 today).",
            )
            cmd = build_worker_cmd("alibaba_chatter.py", "--cdp", "http://127.0.0.1:9223", "--api", api_base, "--followup-one")
            if live:
                cmd.append("--live")
            res = subprocess.run(cmd, env=env, capture_output=True, text=True)
            for ln in (res.stdout or "").splitlines():
                m = re.search(r"\[SENT LIVE FOLLOWUP\]\s*#\d+\s*([^:]+):", ln)
                if m:
                    print(f"🔔 Alibaba 4h Follow-Up — Nag-follow up kay {m.group(1).strip()}")
            return "followup_one"

        if action == "enrich_one":
            _log_channel(
                "alibaba",
                f"Daily DM cap ({sent_today}/{daily_cap}) / cooldown -> browsing 1 supplier profile to enrich Email/WhatsApp ({enriches_today}/4 today).",
            )
            cmd = build_worker_cmd("alibaba_chatter.py", "--cdp", "http://127.0.0.1:9223", "--api", api_base, "--enrich-one")
            if live:
                cmd.append("--live")
            subprocess.run(cmd, env=env, capture_output=True, text=True)
            return "enrich_one"

        # Log clear human-readable standby reason so Live Browser never looks "stuck"
        if sent_today >= daily_cap:
            reason = f"daily DM cap reached ({sent_today}/{daily_cap}), {uncontacted} leads ready in queue"
        elif uncontacted >= 1:
            rem_m = max(1, int((25 * 60 - (now - last_dm)) // 60) + 1)
            reason = f"DM cooldown (~{rem_m}m left), {sent_today}/{daily_cap} sent, {uncontacted} in queue"
        else:
            reason = f"{sent_today}/{daily_cap} sent, {uncontacted} in queue, {harvests_today}/3 harvests today"
        _log_channel("alibaba", f"Standby — {reason}.")
        return "idle"

    # Facebook (:9222)
    state_path = DATA_DIR / "fb_freight_state.json"
    state = _load_json(state_path)
    if _is_future_iso(state.get("account_pause_until")):
        return "paused_checkpoint"
    sent_today = int((state.get("daily_dms") or {}).get(today, 0))
    daily_cap = get_warmup_daily_cap(state)
    harvests_today = int((state.get("daily_harvests") or {}).get(today, 0))
    last_dm = float(state.get("last_idle_dm_at") or 0)
    last_harv = float(state.get("last_idle_harvest_at") or 0)
    uncontacted = _count_uncontacted(api_base, "facebook", state)
    action = decide_idle_action(
        channel="facebook",
        uncontacted_count=uncontacted,
        sent_today=sent_today,
        daily_dm_cap=daily_cap,
        harvests_today=harvests_today,
        max_harvests_per_day=20,
        last_dm_epoch=last_dm,
        last_harvest_epoch=last_harv,
        now_epoch=now,
        dm_cooldown_mins=5,
        harvest_cooldown_mins=15,
        min_queue_before_harvest=4,
    )
    if action == "chat_one":
        _log_channel(
            "facebook",
            f"Inbox quiet -> auto-messaging 1 uncontacted FB forwarder ({uncontacted} in queue, {sent_today}/{daily_cap} sent today).",
        )
        cmd = build_worker_cmd("fb_auto_chatter.py", "--cdp", "http://127.0.0.1:9222", "--api", api_base, "--max-dms", "1")
        if live:
            cmd.append("--live")
        subprocess.run(cmd, env=env, capture_output=True, text=True)
        st2 = _load_json(state_path)
        st2["last_idle_dm_at"] = time.time()
        _save_json(state_path, st2)
        return "chat_one"

    if action == "harvest":
        _log_channel(
            "facebook",
            f"Inbox quiet & queue low ({uncontacted} uncontacted) -> searching fresh Airfreight + LCL FB leads ({harvests_today}/3 today).",
        )
        cmd = build_worker_cmd("fb_group_harvester.py", "--cdp", "http://127.0.0.1:9222", "--api", api_base, "--max-leads", "6")
        if live:
            cmd.append("--live")
        subprocess.run(cmd, env=env, capture_output=True, text=True)
        st2 = _load_json(state_path)
        st2["last_idle_harvest_at"] = time.time()
        dh = st2.setdefault("daily_harvests", {})
        dh[today] = int(dh.get(today, 0)) + 1
        _save_json(state_path, st2)
        return "harvest"

    if sent_today >= daily_cap:
        fb_reason = f"daily warm-up DM cap reached ({sent_today}/{daily_cap}), {uncontacted} leads in queue"
    elif uncontacted >= 1:
        rem_m = max(1, int((35 * 60 - (now - last_dm)) // 60) + 1)
        fb_reason = f"DM cooldown (~{rem_m}m left), {sent_today}/{daily_cap} sent, {uncontacted} in queue"
    else:
        fb_reason = f"{sent_today}/{daily_cap} sent, {uncontacted} in queue, {harvests_today}/3 harvests today"
    _log_channel("facebook", f"Standby — {fb_reason}.")
    return "idle"


def main() -> int:
    parser = argparse.ArgumentParser(description="Opportunistic Idle-Fill Worker (Alibaba / Facebook)")
    parser.add_argument("--channel", choices=["alibaba", "facebook"], required=True)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run_idle_fill(args.channel, api_base=args.api, live=args.live)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
