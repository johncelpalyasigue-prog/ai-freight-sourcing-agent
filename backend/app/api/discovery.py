import asyncio
import base64
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import httpx
import websockets
from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.serializers import serialize_discovery_job
from app.config import DATA_DIR, IS_FROZEN, ROOT_DIR, build_worker_cmd
from app.database import get_db
from app.models import DiscoveryJob, Forwarder, ForwarderState
from app.schemas import DiscoveryJobOut, DiscoveryRunRequest
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings
from app.services.discovery import (
    DEFAULT_DISCOVERY_QUERIES,
    import_forwarders_from_file,
    run_discovery_job,
)
from app.services.sourcing_strategist import propose_search_queries, rank_uncontacted_leads

router = APIRouter(prefix="/api/discovery", tags=["discovery"])
_ACTIVE_STREAM_TOKEN: dict[int, int] = {}
_STREAM_SEQ = 0


@router.get("/default-queries", response_model=list[str])
async def get_default_queries():
    return DEFAULT_DISCOVERY_QUERIES


@router.post("/ai-search-queries")
async def get_ai_search_queries(
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
):
    """AI Search Strategist: asks Qwen 3.8 Flash for fresh China->PH Air+LCL search queries from SQLite history."""
    settings = await get_or_create_settings(db)
    channel = str(payload.get("channel") or "facebook").strip().lower()
    if channel not in ("facebook", "alibaba"):
        channel = "facebook"
    recent = payload.get("recent_queries") if isinstance(payload.get("recent_queries"), list) else []
    count = int(payload.get("count") or 2)
    return await propose_search_queries(db, settings, channel=channel, recent_queries=recent, count=count)


@router.post("/ai-rank-leads")
async def get_ai_ranked_leads(
    payload: dict[str, Any] = Body(default={}),
    db: AsyncSession = Depends(get_db),
):
    """AI Lead Priority Judge: ranks uncontacted candidates via Qwen 3.8 Flash before spending daily DM slots."""
    settings = await get_or_create_settings(db)
    channel = str(payload.get("channel") or "facebook").strip().lower()
    if channel not in ("facebook", "alibaba"):
        channel = "facebook"
    cands = payload.get("candidate_ids") if isinstance(payload.get("candidate_ids"), list) else []
    limit = int(payload.get("limit") or 5)
    return await rank_uncontacted_leads(db, settings, channel=channel, candidate_ids=cands, limit=limit)


@router.get("/jobs", response_model=list[DiscoveryJobOut])
async def list_discovery_jobs(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(DiscoveryJob).order_by(DiscoveryJob.created_at.desc()).limit(30))
    return [serialize_discovery_job(j) for j in res.scalars().all()]


@router.post("/run", response_model=DiscoveryJobOut)
async def start_discovery_run(
    payload: DiscoveryRunRequest,
    db: AsyncSession = Depends(get_db),
):
    settings = await get_or_create_settings(db)
    campaign = await get_or_create_active_campaign(db)
    cid = payload.campaign_id or campaign.id
    job = await run_discovery_job(
        db=db,
        settings=settings,
        campaign_id=cid,
        queries=payload.queries,
        max_results_per_query=payload.max_results_per_query,
        auto_queue_outreach=payload.auto_queue_outreach,
        discovery_mode=payload.discovery_mode,
        include_facebook=payload.include_facebook,
        include_fb_groups=payload.include_fb_groups,
        include_alibaba=payload.include_alibaba,
        enrich_contacts=payload.enrich_contacts,
    )
    return serialize_discovery_job(job)


@router.post("/import")
async def import_leads_file(
    file: UploadFile = File(...),
    auto_queue_outreach: bool = Form(True),
    db: AsyncSession = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    ext = file.filename.lower().split(".")[-1]
    if ext not in ("csv", "xlsx"):
        raise HTTPException(status_code=400, detail="Only .csv and .xlsx files are supported")
    content = await file.read()
    campaign = await get_or_create_active_campaign(db)
    result = await import_forwarders_from_file(
        db=db,
        campaign_id=campaign.id,
        filename=file.filename,
        content=content,
        auto_queue_outreach=auto_queue_outreach,
    )
    return result


FB_REPORTS_DIR = DATA_DIR / "fb_subagent_reports"


@router.post("/fb-subagent-report")
async def save_fb_subagent_report(payload: dict[str, Any] = Body(...)):
    """Receives run completion reports from temporary Hermes freight-facebook-sub-<run_id> agents."""
    FB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = str(payload.get("run_id") or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
    safe_id = "".join(ch for ch in run_id if ch.isalnum() or ch in ("-", "_"))[:80] or "report"
    record = {
        **payload,
        "run_id": safe_id,
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
    out_file = FB_REPORTS_DIR / f"{safe_id}.json"
    out_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "run_id": safe_id, "path": str(out_file)}


@router.get("/fb-subagent-reports")
async def list_fb_subagent_reports():
    """Lists recent Facebook sub-agent run reports so freight-facebook-main-agent can verify & clean up temp profiles."""
    if not FB_REPORTS_DIR.exists():
        return []
    reports = []
    for p in sorted(FB_REPORTS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:50]:
        try:
            reports.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return reports


@router.get("/fb-subagent-live")
async def get_fb_subagent_live_activity():
    """Returns live log tail from fb_harvester_live.log + any active Hermes freight-facebook-sub-* profiles."""
    live_log_path = DATA_DIR / "fb_harvester_live.log"
    lines: list[str] = []
    if live_log_path.exists():
        try:
            lines = live_log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
        except Exception:
            pass

    active_profiles: list[dict[str, Any]] = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        profs_dir = Path(local_app) / "hermes" / "profiles"
        if profs_dir.exists():
            for p in sorted(profs_dir.glob("freight-facebook-sub-*"), key=lambda x: x.stat().st_mtime, reverse=True)[:5]:
                alog = p / "logs" / "agent.log"
                tail = []
                if alog.exists():
                    try:
                        tail = alog.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
                    except Exception:
                        pass
                active_profiles.append({"profile": p.name, "tail": tail})

    return {"live_log": lines, "active_hermes_subagents": active_profiles}


def _local_api_base() -> str:
    return os.environ.get("FREIGHT_API_BASE") or f"http://127.0.0.1:{os.environ.get('PORT', '8000')}"


@router.post("/fb-harvester/run")
async def trigger_fb_group_harvester(
    max_leads: int = Query(10, ge=1, le=50),
    live: bool = Query(False),
    cdp_port: int = Query(9222, ge=1024, le=65535),
):
    """Launches the permanent real-time scripts/fb_group_harvester.py in the background."""
    script_path = ROOT_DIR / "scripts" / "fb_group_harvester.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/fb_group_harvester.py not found")
    cmd = build_worker_cmd(
        "fb_group_harvester.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-leads",
        str(max_leads),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_leads": max_leads, "live": live, "cdp_port": cdp_port}


@router.post("/fb-chatter/run")
async def trigger_fb_auto_chatter(
    max_dms: int = Query(3, ge=1, le=15),
    live: bool = Query(False),
    cdp_port: int = Query(9222, ge=1024, le=65535),
):
    """Launches scripts/fb_auto_chatter.py to message harvested Facebook forwarders."""
    script_path = ROOT_DIR / "scripts" / "fb_auto_chatter.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/fb_auto_chatter.py not found")
    cmd = build_worker_cmd(
        "fb_auto_chatter.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-dms",
        str(max_dms),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_dms": max_dms, "live": live, "cdp_port": cdp_port}


@router.post("/fb-watcher/run")
async def trigger_fb_messenger_watcher(
    max_replies: int = Query(5, ge=1, le=15),
    live: bool = Query(False),
    cdp_port: int = Query(9222, ge=1024, le=65535),
):
    """Launches scripts/fb_messenger_watcher.py to read Messenger replies and send Step 4."""
    script_path = ROOT_DIR / "scripts" / "fb_messenger_watcher.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/fb_messenger_watcher.py not found")
    cmd = build_worker_cmd(
        "fb_messenger_watcher.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-replies",
        str(max_replies),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_replies": max_replies, "live": live, "cdp_port": cdp_port}


@router.post("/sync-workmate-blocklist")
async def trigger_sync_workmate_blocklist(
    channel: str = Query("both"),
    live: bool = Query(True),
):
    """Launches passive left-sidebar sync (0 clicks, 0 Seen) to import existing workmate chats as already_contacted."""
    ch = channel.strip().lower()
    if ch not in ("fb", "alibaba", "both"):
        ch = "both"
    script_path = ROOT_DIR / "scripts" / "sync_existing_chats_blocklist.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/sync_existing_chats_blocklist.py not found")
    cmd = build_worker_cmd(
        "sync_existing_chats_blocklist.py",
        "--channel",
        ch,
        "--api",
        _local_api_base(),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "channel": ch, "live": live}


@router.get("/wa-status")
async def get_whatsapp_status(db: AsyncSession = Depends(get_db)):
    """Returns WhatsApp Web QR session state, daily send quota, and eligible lead count."""
    settings = await get_or_create_settings(db)
    wa_state_path = DATA_DIR / "wa_state.json"
    wa_profile_dir = DATA_DIR / "wa_chrome_profile"
    wa_log_path = DATA_DIR / "wa_live.log"
    state: dict[str, Any] = {}
    if wa_state_path.exists():
        try:
            state = json.loads(wa_state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    today_key = datetime.now().strftime("%Y-%m-%d")
    sent_today = int((state.get("daily_sends") or {}).get(today_key, 0))
    daily_limit = int(getattr(settings, "wa_daily_limit", 12) or 12)

    res = await db.execute(select(Forwarder))
    fwds = list(res.scalars().all())
    excluded = {
        "DISQUALIFIED",
        "DISQUALIFIED_HARD",
        "COMPLETE_QUALIFIED",
        "COMPLETE_FLAGGED",
        "REQUESTING_WAREHOUSE_DETAILS",
        "PARTIAL_QUOTE_FOLLOWUP",
    }
    eligible_count = 0
    sent_total = 0
    not_on_wa_total = 0
    already_chatted_total = 0
    for f in fwds:
        ws = (getattr(f, "wa_status", None) or "").lower()
        if ws == "sent":
            sent_total += 1
        elif ws == "not_on_whatsapp":
            not_on_wa_total += 1
        elif ws == "already_chatted":
            already_chatted_total += 1
        has_num = bool(
            (f.whatsapp_number or "").strip()
            or (getattr(f, "viber_number", None) or "").strip()
            or (f.phone_numbers_json and f.phone_numbers_json not in ("[]", ""))
        )
        if has_num and (f.state or "").upper() not in excluded and not f.last_reply_at and ws not in ("sent", "not_on_whatsapp", "already_chatted"):
            eligible_count += 1

    log_tail: list[str] = []
    if wa_log_path.exists():
        try:
            log_tail = wa_log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        except Exception:
            pass

    return {
        "wa_outreach_enabled": bool(getattr(settings, "wa_outreach_enabled", False)),
        "wa_daily_limit": daily_limit,
        "sent_today": sent_today,
        "remaining_today": max(0, daily_limit - sent_today),
        "eligible_queue": eligible_count,
        "sent_total": sent_total,
        "not_on_whatsapp_total": not_on_wa_total,
        "already_chatted_total": already_chatted_total,
        "profile_exists": wa_profile_dir.exists() and any(wa_profile_dir.iterdir()) if wa_profile_dir.exists() else False,
        "qr_connected_at": state.get("qr_connected_at"),
        "last_error": state.get("last_error"),
        "log_tail": log_tail,
    }


@router.post("/wa-connect-qr")
async def trigger_whatsapp_connect_qr():
    """Launches visible Chrome on dedicated data/wa_chrome_profile for one-time WhatsApp Web QR scan."""
    script_path = ROOT_DIR / "scripts" / "wa_chatter.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/wa_chatter.py not found")
    cmd = build_worker_cmd("wa_chatter.py", "--connect-qr", "--api", _local_api_base())
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "mode": "connect_qr"}


@router.post("/wa-run-batch")
async def trigger_whatsapp_run_batch(
    max_sends: int = Query(5, ge=1, le=30),
    live: bool = Query(True),
    visible: bool = Query(False),
):
    """Triggers a manual WhatsApp Web One-Shot Air+LCL batch."""
    script_path = ROOT_DIR / "scripts" / "wa_chatter.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/wa_chatter.py not found")
    cmd = build_worker_cmd(
        "wa_chatter.py",
        "--api",
        _local_api_base(),
        "--manual",
        "--max-sends",
        str(max_sends),
    )
    if live:
        cmd.append("--live")
    if visible:
        cmd.append("--visible")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_sends": max_sends, "live": live, "visible": visible}


_HERMES_JOB_META: dict[str, dict[str, str]] = {
    "freight-morning-harvest": {
        "label": "FB Harvester (Maghanap ng Bagong Leads)",
        "channel": "facebook",
        "cadence": "Runs immediately on start + every 20 mins (Air + LCL)",
    },
    "freight-fb-autochat": {
        "label": "FB Auto-Chat (Mag-message ng Bagong Leads)",
        "channel": "facebook",
        "cadence": "Every 10 mins (max 3/run, no warmup)",
    },
    "freight-messenger-watcher": {
        "label": "FB Messenger Watcher (Auto-Reply + Idle Chat)",
        "channel": "facebook",
        "cadence": "Every 3 mins (checks & replies immediately)",
    },
    "freight-alibaba-harvest": {
        "label": "Alibaba Harvester (:9224 Parallel Scraper)",
        "channel": "alibaba",
        "cadence": "Runs immediately on start + every 20 mins on :9224 (Air + LCL)",
    },
    "freight-alibaba-prevetter": {
        "label": "Alibaba Pre-Vetter (:9224 Ready-to-Chat Buffer)",
        "channel": "alibaba",
        "cadence": "Every 10 mins on :9224 (keeps 10–30 Ready-to-Chat leads pre-drafted)",
    },
    "freight-alibaba-autochat": {
        "label": "Alibaba Auto-Chat (:9223 Fast-Path DM)",
        "channel": "alibaba",
        "cadence": "Every 10 mins on :9223 (instant open & send from Ready queue)",
    },
    "freight-alibaba-watcher": {
        "label": "Alibaba Inbox Watcher (Auto-Reply + Idle Chat)",
        "channel": "alibaba",
        "cadence": "Every 3 mins (checks & replies immediately)",
    },
    "freight-whatsapp-autochat": {
        "label": "WhatsApp Web 1-Shot Outreach (Air+LCL)",
        "channel": "whatsapp",
        "cadence": "Every 20 mins (when WA enabled)",
    },
    "freight-daily-learning": {
        "label": "Daily 6 PM Excel Report + AI Self-Training",
        "channel": "system",
        "cadence": "6:00 PM daily (Telegram Excel + Harness²)",
    },
    "freight-health-watchdog": {
        "label": "Auto-Heal Watchdog (:8000 / :9222 / :9223)",
        "channel": "system",
        "cadence": "Every 15 mins (24/7)",
    },
}


@router.get("/hermes-schedule")
async def get_hermes_schedule():
    """Reads the freshest active schedule (data/cloud_schedule.json or Hermes cron/jobs.json) in Asia/Manila (PHT)."""
    pht = ZoneInfo("Asia/Manila")
    candidates: list[Path] = [DATA_DIR / "cloud_schedule.json"]
    hermes_home = os.environ.get("HERMES_HOME")
    if hermes_home:
        candidates.append(Path(hermes_home) / "profiles" / "freight-automation" / "cron" / "jobs.json")
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "hermes" / "profiles" / "freight-automation" / "cron" / "jobs.json")
    candidates.append(Path.home() / ".hermes" / "profiles" / "freight-automation" / "cron" / "jobs.json")

    existing_paths = [p for p in candidates if p.exists()]
    # Always prefer the most recently modified schedule file so stale Hermes jobs.json never shadows live cloud_schedule.json
    jobs_path = max(existing_paths, key=lambda p: p.stat().st_mtime) if existing_paths else None
    if not jobs_path:
        return {"jobs": [], "updated_at": datetime.now(pht).isoformat()}

    try:
        raw = json.loads(jobs_path.read_text(encoding="utf-8"))
    except Exception:
        return {"jobs": [], "updated_at": datetime.now(pht).isoformat()}

    now = datetime.now(pht)
    out: list[dict[str, Any]] = []
    for j in raw.get("jobs") or []:
        name = j.get("name") or ""
        meta = _HERMES_JOB_META.get(
            name,
            {"label": name, "channel": "alibaba" if "alibaba" in name else "facebook", "cadence": j.get("schedule_display") or ""},
        )
        next_iso = j.get("next_run_at")
        last_iso = j.get("last_run_at")
        mins_until: int | None = None
        next_display = "—"
        if next_iso:
            try:
                ndt = datetime.fromisoformat(str(next_iso).replace("Z", "+00:00"))
                ndt = ndt.replace(tzinfo=pht) if ndt.tzinfo is None else ndt.astimezone(pht)
                delta_s = int((ndt - now).total_seconds())
                mins_until = max(0, (delta_s + 30) // 60)
                next_display = f"{ndt.strftime('%I:%M %p').lstrip('0')} PHT"
                if ndt.date() != now.date():
                    next_display = f"{ndt.strftime('%b %d')} {next_display}"
            except Exception:
                next_display = str(next_iso)[:16]
        last_display = "—"
        if last_iso:
            try:
                ldt = datetime.fromisoformat(str(last_iso).replace("Z", "+00:00"))
                ldt = ldt.replace(tzinfo=pht) if ldt.tzinfo is None else ldt.astimezone(pht)
                last_display = f"{ldt.strftime('%I:%M %p').lstrip('0')} PHT"
            except Exception:
                last_display = str(last_iso)[:16]

        out.append(
            {
                "name": name,
                "label": meta["label"],
                "channel": meta["channel"],
                "cadence": meta["cadence"],
                "enabled": bool(j.get("enabled", True)),
                "next_run_at": next_iso,
                "next_display": next_display,
                "mins_until": mins_until,
                "last_display": last_display,
                "last_status": j.get("last_status") or "scheduled",
            }
        )

    out.sort(key=lambda x: (0 if x["enabled"] else 1, x["mins_until"] if x["mins_until"] is not None else 999999))
    return {"jobs": out, "updated_at": now.isoformat()}


@router.get("/alibaba-live")
async def get_alibaba_live_activity():
    """Returns live log tail from data/alibaba_live.log + daily Alibaba outreach state."""
    live_log_path = DATA_DIR / "alibaba_live.log"
    lines: list[str] = []
    if live_log_path.exists():
        try:
            lines = live_log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
        except Exception:
            pass
    return {"live_log": lines}


@router.post("/alibaba-harvester/run")
async def trigger_alibaba_harvester(
    max_leads: int = Query(8, ge=1, le=30),
    live: bool = Query(False),
    cdp_port: int = Query(9223, ge=1024, le=65535),
):
    """Launches scripts/alibaba_harvester.py in the background on CDP :9223."""
    script_path = ROOT_DIR / "scripts" / "alibaba_harvester.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/alibaba_harvester.py not found")
    cmd = build_worker_cmd(
        "alibaba_harvester.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-leads",
        str(max_leads),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_leads": max_leads, "live": live, "cdp_port": cdp_port}


@router.post("/alibaba-chatter/run")
async def trigger_alibaba_chatter(
    max_dms: int = Query(3, ge=1, le=5),
    live: bool = Query(False),
    cdp_port: int = Query(9223, ge=1024, le=65535),
):
    """Launches scripts/alibaba_chatter.py in the background on CDP :9223."""
    script_path = ROOT_DIR / "scripts" / "alibaba_chatter.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/alibaba_chatter.py not found")
    cmd = build_worker_cmd(
        "alibaba_chatter.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-dms",
        str(max_dms),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_dms": max_dms, "live": live, "cdp_port": cdp_port}


@router.post("/alibaba-watcher/run")
async def trigger_alibaba_watcher(
    max_replies: int = Query(10, ge=1, le=20),
    live: bool = Query(False),
    cdp_port: int = Query(9223, ge=1024, le=65535),
):
    """Launches scripts/alibaba_watcher.py in the background on CDP :9223."""
    script_path = ROOT_DIR / "scripts" / "alibaba_watcher.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/alibaba_watcher.py not found")
    cmd = build_worker_cmd(
        "alibaba_watcher.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-replies",
        str(max_replies),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_replies": max_replies, "live": live, "cdp_port": cdp_port}


def _read_lock_owner(lock_filename: str) -> dict[str, Any] | None:
    p = DATA_DIR / lock_filename
    if not p.exists():
        return None
    try:
        info = json.loads(p.read_text(encoding="utf-8"))
        return {"job": info.get("job"), "pid": info.get("pid"), "started_at": info.get("started_at")}
    except Exception:
        return None


async def _cdp_port_alive(port: int) -> bool:
    try:
        async with httpx.AsyncClient(timeout=1.5, trust_env=False) as client:
            r = await client.get(f"http://127.0.0.1:{port}/json/version")
            return r.status_code == 200
    except Exception:
        return False


@router.get("/pipeline-status")
async def get_parallel_pipeline_status(db: AsyncSession = Depends(get_db)):
    """Live parallel Alibaba Scraper (:9224) + Ready-to-Chat Queue + Chat (:9223) + FB (:9222) status."""
    res = await db.execute(select(Forwarder))
    all_fwds = list(res.scalars().all())

    excluded_states = {
        ForwarderState.COMPLETE_QUALIFIED,
        ForwarderState.COMPLETE_FLAGGED,
        ForwarderState.DISQUALIFIED_HARD,
        "DISQUALIFIED",
    }
    ali_ready = 0
    ali_ready_air = 0
    ali_ready_lcl = 0
    ali_unvetted = 0
    fb_uncontacted = 0

    for f in all_fwds:
        if f.state in excluded_states or f.last_contacted_at is not None:
            continue
        wurl = (f.website_url or "").lower()
        src = (f.source or "").lower()
        is_ali = "alibaba.com" in wurl or "alibaba" in src
        if is_ali:
            if getattr(f, "chat_button_verified", None) is False:
                continue
            if getattr(f, "ready_to_chat", False):
                ali_ready += 1
                modes = (f.service_modes or "").lower()
                if "air" in modes:
                    ali_ready_air += 1
                if "lcl" in modes or "sea" in modes or not modes:
                    ali_ready_lcl += 1
            else:
                ali_unvetted += 1
        elif "facebook.com" in wurl and f.fb_verified_freight is not False:
            fb_uncontacted += 1

    scraper_ok, ali_ok, fb_ok = await asyncio.gather(
        _cdp_port_alive(9224),
        _cdp_port_alive(9223),
        _cdp_port_alive(9222),
    )

    scraper_pause_until = None
    scr_state_path = DATA_DIR / "alibaba_scraper_state.json"
    if scr_state_path.exists():
        try:
            sdata = json.loads(scr_state_path.read_text(encoding="utf-8"))
            pu = sdata.get("scraper_pause_until")
            if pu and datetime.now(timezone.utc) < datetime.fromisoformat(pu):
                scraper_pause_until = pu
        except Exception:
            pass

    buffer_min = 10
    buffer_max = 30
    return {
        "scraper_cdp_ok": scraper_ok,
        "alibaba_cdp_ok": ali_ok,
        "fb_cdp_ok": fb_ok,
        "alibaba_ready_to_chat_count": ali_ready,
        "alibaba_ready_air_count": ali_ready_air,
        "alibaba_ready_lcl_count": ali_ready_lcl,
        "alibaba_unvetted_count": ali_unvetted,
        "fb_ready_queue_count": fb_uncontacted,
        "buffer_min": buffer_min,
        "buffer_max": buffer_max,
        "needs_refill": ali_ready < buffer_min,
        "needs_air_refill": ali_ready_air < max(1, buffer_min // 2),
        "scraper_owner": _read_lock_owner("scraper_browser.lock"),
        "alibaba_chat_owner": _read_lock_owner("alibaba_browser.lock"),
        "fb_owner": _read_lock_owner("fb_browser.lock"),
        "scraper_pause_until": scraper_pause_until,
    }


@router.post("/trigger-prevetter")
async def trigger_alibaba_prevetter(
    max_prep: int = Query(5, ge=1, le=10),
    cdp_port: int = Query(9224, ge=1024, le=65535),
    live: bool = Query(True),
):
    """Launches scripts/alibaba_prevetter.py on dedicated Scraper Chrome :9224 (concurrent with :9223 Chat)."""
    script_path = ROOT_DIR / "scripts" / "alibaba_prevetter.py"
    if not IS_FROZEN and not script_path.exists():
        raise HTTPException(status_code=404, detail="scripts/alibaba_prevetter.py not found")
    cmd = build_worker_cmd(
        "alibaba_prevetter.py",
        "--cdp",
        f"http://127.0.0.1:{cdp_port}",
        "--api",
        _local_api_base(),
        "--max-prep",
        str(max_prep),
    )
    if live:
        cmd.append("--live")
    env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
    subprocess.Popen(cmd, cwd=str(ROOT_DIR), env=env)
    return {"started": True, "max_prep": max_prep, "cdp_port": cdp_port, "live": live}


async def _get_cdp_pages(cdp_port: int) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=3.0) as client:
        resp = await client.get(f"http://127.0.0.1:{cdp_port}/json/list")
        resp.raise_for_status()
        targets = resp.json()
    pages = [
        {
            "id": t.get("id", ""),
            "title": t.get("title") or "Untitled Tab",
            "url": t.get("url") or "",
            "ws_url": t.get("webSocketDebuggerUrl") or "",
        }
        for t in targets
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl")
    ]
    return pages


@router.get("/live-browser/status")
async def live_browser_status(cdp_port: int = Query(9222, ge=1024, le=65535)):
    """Checks Chrome CDP status and lists open browser tabs without interfering with Hermes."""
    try:
        pages = await _get_cdp_pages(cdp_port)
        # Prefer Facebook tab as default view
        fb_tab = next((p for p in pages if "facebook.com" in p["url"].lower()), None)
        active = fb_tab or (pages[0] if pages else None)
        return {
            "connected": True,
            "cdp_port": cdp_port,
            "tabs": [{"id": p["id"], "title": p["title"], "url": p["url"]} for p in pages],
            "active_tab": {"id": active["id"], "title": active["title"], "url": active["url"]} if active else None,
        }
    except Exception as exc:
        return {
            "connected": False,
            "cdp_port": cdp_port,
            "tabs": [],
            "active_tab": None,
            "error": str(exc),
        }


@router.get("/live-browser/screenshot")
async def live_browser_screenshot(
    cdp_port: int = Query(9222, ge=1024, le=65535),
    tab_id: str | None = Query(None),
):
    """Captures a live JPEG screenshot from the open Chrome CDP tab via Page.captureScreenshot."""
    try:
        pages = await _get_cdp_pages(cdp_port)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Chrome CDP port {cdp_port} is not reachable: {exc}")

    if not pages:
        raise HTTPException(status_code=404, detail="No open browser tabs found on CDP.")

    target = None
    if tab_id:
        target = next((p for p in pages if p["id"] == tab_id), None)
    if target is None:
        target = next((p for p in pages if "facebook.com" in p["url"].lower()), pages[0])

    try:
        async with websockets.connect(target["ws_url"], max_size=15 * 1024 * 1024, open_timeout=3) as ws:
            await ws.send(
                json.dumps(
                    {
                        "id": 1,
                        "method": "Page.captureScreenshot",
                        "params": {"format": "jpeg", "quality": 70},
                    }
                )
            )
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=6.0)
                msg = json.loads(raw)
                if msg.get("id") == 1:
                    if "error" in msg:
                        raise RuntimeError(msg["error"].get("message", "CDP screenshot error"))
                    img_b64 = msg.get("result", {}).get("data")
                    if not img_b64:
                        raise RuntimeError("Empty screenshot payload from Chrome CDP")
                    img_bytes = base64.b64decode(img_b64)
                    return Response(
                        content=img_bytes,
                        media_type="image/jpeg",
                        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
                    )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Screenshot capture failed: {exc}")


@router.get("/live-browser/stream")
async def live_browser_stream(
    request: Request,
    cdp_port: int = Query(9222, ge=1024, le=65535),
    tab_id: str | None = Query(None),
    quality: int = Query(65, ge=25, le=90),
):
    """Real-time smooth MJPEG video stream backed by Chrome CDP Page.startScreencast."""
    global _STREAM_SEQ
    _STREAM_SEQ += 1
    my_token = _STREAM_SEQ
    _ACTIVE_STREAM_TOKEN[cdp_port] = my_token

    try:
        pages = await _get_cdp_pages(cdp_port)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Chrome CDP port {cdp_port} not reachable: {exc}")

    if not pages:
        raise HTTPException(status_code=404, detail="No open Chrome tabs found.")

    target = next((p for p in pages if tab_id and p["id"] == tab_id), None)
    if target is None:
        target = next((p for p in pages if "facebook.com" in p["url"].lower()), pages[0])

    async def frame_generator():
        def _pack(jpg_bytes: bytes) -> bytes:
            header = (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                + f"Content-Length: {len(jpg_bytes)}\r\n\r\n".encode("ascii")
            )
            return header + jpg_bytes + b"\r\n"

        try:
            async with websockets.connect(
                target["ws_url"], max_size=15 * 1024 * 1024, open_timeout=4
            ) as ws:
                cmd_id = 1
                # 1. Send immediate initial frame so static pages render right away
                await ws.send(
                    json.dumps(
                        {
                            "id": cmd_id,
                            "method": "Page.captureScreenshot",
                            "params": {"format": "jpeg", "quality": quality},
                        }
                    )
                )
                init_id = cmd_id
                cmd_id += 1

                # 2. Start continuous native Chrome CDP screencast
                await ws.send(
                    json.dumps(
                        {
                            "id": cmd_id,
                            "method": "Page.startScreencast",
                            "params": {
                                "format": "jpeg",
                                "quality": quality,
                                "maxWidth": 1280,
                                "maxHeight": 800,
                                "everyNthFrame": 1,
                            },
                        }
                    )
                )
                cmd_id += 1

                try:
                    while True:
                        if _ACTIVE_STREAM_TOKEN.get(cdp_port) != my_token or await request.is_disconnected():
                            break
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
                        except asyncio.TimeoutError:
                            # Do NOT hammer Page.captureScreenshot while Page.startScreencast is active
                            # (concurrent screenshot calls can wedge heavy SPA tabs like Alibaba Messenger).
                            continue

                        msg = json.loads(raw)
                        if msg.get("method") == "Page.screencastFrame":
                            params = msg.get("params") or {}
                            session_id = params.get("sessionId")
                            data_b64 = params.get("data")
                            if session_id is not None:
                                await ws.send(
                                    json.dumps(
                                        {
                                            "id": cmd_id,
                                            "method": "Page.screencastFrameAck",
                                            "params": {"sessionId": session_id},
                                        }
                                    )
                                )
                                cmd_id += 1
                            if data_b64:
                                yield _pack(base64.b64decode(data_b64))
                        elif msg.get("id") == init_id:
                            data_b64 = (msg.get("result") or {}).get("data")
                            if data_b64:
                                yield _pack(base64.b64decode(data_b64))
                finally:
                    try:
                        await ws.send(json.dumps({"id": cmd_id, "method": "Page.stopScreencast"}))
                    except Exception:
                        pass
        except (asyncio.CancelledError, Exception):
            return

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Accel-Buffering": "no",
        },
    )
