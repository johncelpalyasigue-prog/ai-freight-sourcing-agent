"""
Portable Autopilot Scheduler & Telegram Boss Bot (Windows Other-PC & Railway Cloud).
- Runs all 8 Dual-Browser FB (:9222) + Alibaba (:9223) jobs on Asia/Manila time.
- Auto-reads Telegram & Qwen API settings directly from data/freight_agent.db if env vars are unset.
- Writes data/cloud_schedule.json (displayed live in Dashboard Live Browser 'Next Moves').
- Handles Telegram Boss commands ('update', 'excel', 'pause', 'resume', 'add rule', 'approve rule #1')
  PLUS fast (<3s) Qwen 3.8 Flash Taglish Q&A strictly grounded in live SQLite stats & schedule.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fb_safety import get_automation_policy, is_automation_paused, is_within_active_hours
from runtime_paths import APP_ROOT, DATA_DIR, build_worker_cmd
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

try:
    from star_office_sync import report_job_end as _office_job_end, report_job_start as _office_job_start
except Exception:
    def _office_job_start(job_name: str, **kwargs):
        return None

    def _office_job_end(job_name: str, **kwargs):
        return None

ROOT = APP_ROOT
if load_dotenv is not None:
    load_dotenv(ROOT / ".env")
DB_PATH = DATA_DIR / "freight_agent.db"
SCHEDULE_FILE = DATA_DIR / "cloud_schedule.json"
PY = sys.executable
TZ = ZoneInfo(os.environ.get("TZ", "Asia/Manila"))
API_BASE = (os.environ.get("FREIGHT_API_BASE") or f"http://127.0.0.1:{os.environ.get('PORT', '8000')}").rstrip("/")

_JOB_STATE: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()


def _base_env() -> dict[str, str]:
    return {
        **os.environ,
        "NO_PROXY": "127.0.0.1,localhost",
        "FREIGHT_API_BASE": API_BASE,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }


def _load_db_settings() -> dict[str, str]:
    """Reads Qwen + Telegram config from data/freight_agent.db so zero .env setup is needed on a new PC."""
    out: dict[str, str] = {}
    if not DB_PATH.exists():
        return out
    try:
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT llm_base_url, llm_api_key, llm_model, telegram_bot_token, telegram_chat_id, telegram_enabled "
            "FROM app_settings WHERE id=1"
        ).fetchone()
        conn.close()
        if row:
            for k in ("llm_base_url", "llm_api_key", "llm_model", "telegram_bot_token", "telegram_chat_id"):
                val = (str(row[k]) if row[k] is not None else "").strip()
                if val:
                    out[k] = val
            out["telegram_enabled"] = "true" if row["telegram_enabled"] else "false"
    except Exception:
        pass
    return out


def _send_tg(text: str) -> None:
    try:
        with httpx.Client(base_url=API_BASE, timeout=20.0, trust_env=False) as c:
            c.post("/api/export/telegram-alert", json={"title": "FreightAgent PH", "detail": text[:900]})
    except Exception:
        pass


def _write_schedule_snapshot(scheduler: BackgroundScheduler) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    jobs_out = []
    with _LOCK:
        for job in scheduler.get_jobs():
            st = _JOB_STATE.get(job.id, {})
            nrt = job.next_run_time.isoformat() if job.next_run_time else None
            jobs_out.append(
                {
                    "id": job.id,
                    "name": job.id,
                    "enabled": True,
                    "next_run_at": nrt,
                    "last_run_at": st.get("last_run_at"),
                    "last_status": st.get("last_status"),
                    "last_error": st.get("last_error"),
                    "schedule_display": str(job.trigger),
                }
            )
    payload = {"jobs": jobs_out, "updated_at": datetime.now(TZ).isoformat()}
    tmp = SCHEDULE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SCHEDULE_FILE)


def _subproc_run(cmd: list[str], timeout_s: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=_base_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
    )


def _run_cmd(job_name: str, cmd: list[str], scheduler: BackgroundScheduler, timeout_s: int = 600) -> subprocess.CompletedProcess[str]:
    print(f"[{datetime.now(TZ).strftime('%H:%M:%S')}] [AUTOPILOT] Running {job_name} ...", flush=True)
    _office_job_start(job_name)
    try:
        res = _subproc_run(cmd, timeout_s)
        status = "ok" if res.returncode == 0 else "error"
        err = None if res.returncode == 0 else ((res.stderr or res.stdout or "").strip().splitlines()[-1:] or [f"exit {res.returncode}"])[0]
    except Exception as exc:
        res = subprocess.CompletedProcess(cmd, 1, "", str(exc))
        status, err = "error", str(exc)
    _office_job_end(job_name, error=err)
    with _LOCK:
        _JOB_STATE[job_name] = {
            "last_run_at": datetime.now(TZ).isoformat(),
            "last_status": status,
            "last_error": err,
        }
    _write_schedule_snapshot(scheduler)
    return res


def make_jobs(scheduler: BackgroundScheduler) -> None:
    def _skip_if_channel_paused(channel: str, job_name: str) -> bool:
        paused, src = is_automation_paused(API_BASE, channel=channel)
        if paused:
            with _LOCK:
                _JOB_STATE[job_name] = {
                    "last_run_at": datetime.now(TZ).isoformat(),
                    "last_status": f"skipped ({src})",
                    "last_error": None,
                }
            _write_schedule_snapshot(scheduler)
            return True
        policy = get_automation_policy(API_BASE)
        now_h = datetime.now(TZ).hour
        if not is_within_active_hours(policy["active_hours_start"], policy["active_hours_end"], now_h):
            with _LOCK:
                _JOB_STATE[job_name] = {
                    "last_run_at": datetime.now(TZ).isoformat(),
                    "last_status": f"outside_active_hours ({policy['active_hours_start']:02d}-{policy['active_hours_end']:02d} PHT)",
                    "last_error": None,
                }
            _write_schedule_snapshot(scheduler)
            return True
        return False

    def fb_harvest():
        if _skip_if_channel_paused("facebook", "freight-morning-harvest"):
            return
        res = _run_cmd(
            "freight-morning-harvest",
            build_worker_cmd("fb_group_harvester.py", "--cdp", "http://127.0.0.1:9222", "--api", API_BASE, "--max-leads", "10", "--live"),
            scheduler,
        )
        saved = re.findall(r"\[SAVED #\d+\]\s*([^\n|]+)", res.stdout or "")
        if saved:
            _send_tg(f"FB Search: nakahanap ng {len(saved)} bagong forwarders:\n" + "\n".join(f"• {n.strip()}" for n in saved[:8]))

    def fb_autochat():
        if _skip_if_channel_paused("facebook", "freight-fb-autochat"):
            return
        res = _run_cmd(
            "freight-fb-autochat",
            build_worker_cmd("fb_auto_chatter.py", "--cdp", "http://127.0.0.1:9222", "--api", API_BASE, "--max-dms", "3", "--live"),
            scheduler,
        )
        sent_lines = []
        for ln in (res.stdout or "").splitlines():
            m = re.search(r"\[SENT LIVE\]\s*([^(]+)\([^)]+\)(?:\s*\|\s*([^-]+))?", ln)
            if m:
                name_s = m.group(1).strip()
                c_s = (m.group(2) or "").strip()
                sent_lines.append(f"• {name_s}" + (f" ({c_s})" if c_s else ""))
        if sent_lines:
            _send_tg("FB Outreach (Air+LCL) — na-message na sina:\n" + "\n".join(sent_lines[:6]))

    def fb_watcher():
        if _skip_if_channel_paused("facebook", "freight-messenger-watcher"):
            return
        res = _run_cmd(
            "freight-messenger-watcher",
            build_worker_cmd("fb_messenger_watcher.py", "--cdp", "http://127.0.0.1:9222", "--api", API_BASE, "--max-replies", "35", "--live"),
            scheduler,
        )
        out = res.stdout or ""
        if res.returncode == 0 and "[SENT " not in out and "CHECKPOINT" not in out:
            _subproc_run(build_worker_cmd("idle_worker.py", "--channel", "facebook", "--api", API_BASE, "--live"), 300)

    def fb_organic():
        if _skip_if_channel_paused("facebook", "freight-fb-organic"):
            return
        _run_cmd(
            "freight-fb-organic",
            build_worker_cmd("fb_organic_activity.py", "--cdp", "http://127.0.0.1:9222", "--jitter"),
            scheduler,
        )

    def ali_harvest():
        if _skip_if_channel_paused("alibaba", "freight-alibaba-harvest"):
            return
        res = _run_cmd(
            "freight-alibaba-harvest",
            build_worker_cmd("alibaba_harvester.py", "--cdp", "http://127.0.0.1:9224", "--api", API_BASE, "--max-leads", "8", "--live"),
            scheduler,
        )
        saved = re.findall(r"\[SAVED ALIBABA #\d+\]\s*([^|]+)", res.stdout or "")
        if saved:
            _send_tg(f"Alibaba Search (:9224): nakahanap ng {len(saved)} bagong forwarders:\n" + "\n".join(f"• {n.strip()}" for n in saved[:8]))

    def ali_prevetter():
        if _skip_if_channel_paused("alibaba", "freight-alibaba-prevetter"):
            return
        _run_cmd(
            "freight-alibaba-prevetter",
            build_worker_cmd("alibaba_prevetter.py", "--cdp", "http://127.0.0.1:9224", "--api", API_BASE, "--max-prep", "5", "--live"),
            scheduler,
        )

    def ali_autochat():
        if _skip_if_channel_paused("alibaba", "freight-alibaba-autochat"):
            return
        res = _run_cmd(
            "freight-alibaba-autochat",
            build_worker_cmd("alibaba_chatter.py", "--cdp", "http://127.0.0.1:9223", "--api", API_BASE, "--max-dms", "3", "--live"),
            scheduler,
        )
        sent = re.findall(r"\[SENT LIVE ALIBABA\]\s*#\d+\s*([^:]+):", res.stdout or "")
        if sent:
            _send_tg("Alibaba Outreach (Air+LCL) — na-message na sina:\n" + "\n".join(f"• {n.strip()}" for n in sent[:6]))

    def ali_watcher():
        if _skip_if_channel_paused("alibaba", "freight-alibaba-watcher"):
            return
        res = _run_cmd(
            "freight-alibaba-watcher",
            build_worker_cmd("alibaba_watcher.py", "--cdp", "http://127.0.0.1:9223", "--api", API_BASE, "--max-replies", "20", "--live"),
            scheduler,
        )
        out = res.stdout or ""
        if res.returncode == 0 and "[SENT LIVE ALIBABA" not in out and "GATE HIT" not in out:
            idle_res = _subproc_run(build_worker_cmd("idle_worker.py", "--channel", "alibaba", "--api", API_BASE, "--live"), 300)
            if (idle_res.stdout or "").strip():
                _send_tg(idle_res.stdout.strip())

    def wa_autochat():
        if _skip_if_channel_paused("all", "freight-whatsapp-autochat"):
            return
        res = _run_cmd(
            "freight-whatsapp-autochat",
            build_worker_cmd("wa_chatter.py", "--api", API_BASE, "--max-sends", "4", "--live"),
            scheduler,
            timeout_s=900,
        )
        sent = re.findall(r"\[VERIFIED SENT\]\s*#\d+\s*\(([^)]+)\)\s*via WhatsApp\s*([+\d]+)", res.stdout or "")
        if sent:
            _send_tg("WhatsApp 1-Shot Outreach (Air+LCL) — na-message na sina:\n" + "\n".join(f"• {n} ({p})" for n, p in sent[:6]))

    def daily_learning():
        _run_cmd(
            "freight-daily-learning",
            build_worker_cmd("daily_learning_digest.py", "--live", "--run-harness"),
            scheduler,
            timeout_s=900,
        )

    def health_watchdog():
        _run_cmd(
            "freight-health-watchdog",
            build_worker_cmd("health_watchdog.py"),
            scheduler,
            timeout_s=120,
        )

    now_tz = datetime.now(TZ)
    policy = get_automation_policy(API_BASE)
    in_active_hours = is_within_active_hours(
        policy.get("active_hours_start", 9), policy.get("active_hours_end", 20), now_tz.hour
    )

    # Immediate startup + clean minute-based intervals (no warmup delays)
    scheduler.add_job(
        fb_harvest,
        IntervalTrigger(minutes=20, jitter=60, timezone=TZ),
        id="freight-morning-harvest",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=3)} if in_active_hours else {}),
    )
    scheduler.add_job(
        ali_harvest,
        IntervalTrigger(minutes=20, timezone=TZ),
        id="freight-alibaba-harvest",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=5)} if in_active_hours else {}),
    )
    scheduler.add_job(
        ali_prevetter,
        IntervalTrigger(minutes=10, timezone=TZ),
        id="freight-alibaba-prevetter",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=18)} if in_active_hours else {}),
    )
    scheduler.add_job(
        fb_watcher,
        IntervalTrigger(minutes=3, jitter=30, timezone=TZ),
        id="freight-messenger-watcher",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=12)} if in_active_hours else {}),
    )
    scheduler.add_job(
        ali_watcher,
        IntervalTrigger(minutes=3, timezone=TZ),
        id="freight-alibaba-watcher",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=15)} if in_active_hours else {}),
    )
    scheduler.add_job(
        fb_autochat,
        IntervalTrigger(minutes=10, jitter=45, timezone=TZ),
        id="freight-fb-autochat",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=35)} if in_active_hours else {}),
    )
    scheduler.add_job(
        ali_autochat,
        IntervalTrigger(minutes=10, timezone=TZ),
        id="freight-alibaba-autochat",
        max_instances=1,
        **({"next_run_time": now_tz + timedelta(seconds=40)} if in_active_hours else {}),
    )
    scheduler.add_job(
        wa_autochat,
        IntervalTrigger(minutes=20, timezone=TZ),
        id="freight-whatsapp-autochat",
        max_instances=1,
    )
    scheduler.add_job(daily_learning, CronTrigger(hour="18", minute="0", timezone=TZ), id="freight-daily-learning", max_instances=1)
    if sys.platform == "win32":
        scheduler.add_job(health_watchdog, CronTrigger(minute="*/15", timezone=TZ), id="freight-health-watchdog", max_instances=1)


def _get_quick_status_text() -> str:
    r = _subproc_run(build_worker_cmd("quick_status.py"), 20)
    return (r.stdout or "").strip()


def _ask_qwen_boss_reply(user_question: str, status_snapshot: str) -> str:
    """1-shot (<3s) Qwen 3.8 Flash Taglish reply strictly grounded in live FreightAgent PH data."""
    cfg = _load_db_settings()
    api_key = (os.environ.get("LLM_API_KEY") or cfg.get("llm_api_key") or "").strip()
    if not api_key:
        return status_snapshot or "Aktibo ang FreightAgent PH! Mag-chat ng 'update', 'excel', 'pause', o 'resume'."
    base_url = (os.environ.get("LLM_BASE_URL") or cfg.get("llm_base_url") or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1").rstrip("/")
    model = (os.environ.get("LLM_MODEL") or cfg.get("llm_model") or "qwen3.8-flash").strip()

    sched_summary = ""
    if SCHEDULE_FILE.exists():
        try:
            sj = json.loads(SCHEDULE_FILE.read_text(encoding="utf-8"))
            lines = [f"- {j['name']}: next={j.get('next_run_at')} last={j.get('last_status') or 'pending'}" for j in (sj.get("jobs") or [])]
            sched_summary = "\n".join(lines)
        except Exception:
            pass

    now_str = datetime.now(TZ).strftime("%Y-%m-%d %I:%M %p PHT")
    sys_prompt = (
        "Ikaw ang FreightAgent PH procurement assistant para sa China-to-Philippines Airfreight & LCL DDP "
        "(unbranded lighting fixtures papuntang Baesa, Quezon City 1106). "
        "Sumagot sa maikli, malinaw, at plain Taglish (walang dev jargon, walang script filenames, walang internal IDs). "
        "Kung binanggit ni boss ang 'taobao', ang tinutukoy niya ay ang ALIBABA freight agent natin. "
        "Gumamit LAMANG ng totoong datos sa ibaba — huwag mag-imbento ng presyo o oras."
    )
    user_prompt = (
        f"Current PH Time: {now_str}\n\n"
        f"LIVE PIPELINE SNAPSHOT:\n{status_snapshot[:2400]}\n\n"
        f"LIVE SCHEDULE:\n{sched_summary[:1000]}\n\n"
        f"Tanong ni Boss: {user_question}"
    )
    try:
        with httpx.Client(timeout=25.0) as c:
            resp = c.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.3,
                    "max_tokens": 360,
                    "extra_body": {"enable_thinking": False},
                },
            )
            if resp.status_code == 200:
                ans = (resp.json()["choices"][0]["message"]["content"] or "").strip()
                if ans:
                    return ans
    except Exception:
        pass
    return status_snapshot or "Aktibo ang FreightAgent PH! Mag-chat ng 'update', 'excel', 'pause', o 'resume'."


def _post_channel_mode(payload: dict[str, Any]) -> None:
    httpx.post(f"{API_BASE}/api/scheduler/channel-mode", json=payload, timeout=10, trust_env=False)


def _handle_telegram_text(text: str) -> str:
    low = (text or "").strip().lower()
    if not low:
        return ""
    # Independent per-channel controls (check BEFORE generic pause/resume!)
    if any(k in low for k in ("fb only", "facebook only", "fb lang", "facebook lang", "run fb only")):
        _post_channel_mode({"mode": "fb_only"})
        return "🔵 Facebook Agent ONLY ang naka-ON ngayon (naka-pause muna ang Alibaba)."
    if any(k in low for k in ("alibaba only", "alibaba lang", "taobao only", "taobao lang", "run alibaba only")):
        _post_channel_mode({"mode": "alibaba_only"})
        return "🟠 Alibaba Agent ONLY ang naka-ON ngayon (naka-pause muna ang Facebook)."
    if any(k in low for k in ("run both", "both agents", "both channels", "fb and alibaba", "fb + alibaba", "pareho")) or low == "both":
        _post_channel_mode({"mode": "both"})
        return "🟢 Parehong Facebook at Alibaba autopilot ang tumatakbo ngayon!"
    if any(k in low for k in ("pause fb", "pause facebook", "tigil fb", "stop fb")):
        _post_channel_mode({"fb_enabled": False})
        return "⏸️ Naka-PAUSE muna ang Facebook agent (tuloy ang Alibaba kung naka-ON)."
    if any(k in low for k in ("pause alibaba", "pause taobao", "tigil alibaba", "tigil taobao", "stop alibaba")):
        _post_channel_mode({"alibaba_enabled": False})
        return "⏸️ Naka-PAUSE muna ang Alibaba agent (tuloy ang Facebook kung naka-ON)."
    if any(k in low for k in ("resume fb", "resume facebook", "tuloy fb", "start fb")):
        _post_channel_mode({"fb_enabled": True})
        return "▶️ Naka-ON na ulit ang Facebook agent!"
    if any(k in low for k in ("resume alibaba", "resume taobao", "tuloy alibaba", "tuloy taobao", "start alibaba")):
        _post_channel_mode({"alibaba_enabled": True})
        return "▶️ Naka-ON na ulit ang Alibaba agent!"

    if any(k in low for k in ("pause", "tigil", "stop bot")):
        httpx.post(f"{API_BASE}/api/scheduler/pause", timeout=10, trust_env=False)
        return "⏸️ Naka-PAUSE na muna ang FB at Alibaba automation. Sabihan mo lang ako ng 'resume', 'fb only', o 'alibaba only' pag itutuloy na."
    if any(k in low for k in ("resume", "tuloy", "start bot")):
        httpx.post(f"{API_BASE}/api/scheduler/resume", timeout=10, trust_env=False)
        return "▶️ Tuloy na ulit ang autopilot!"
    if any(k in low for k in ("excel", "export", "xlsx", "digest")):
        httpx.post(f"{API_BASE}/api/export/telegram-digest", timeout=30, trust_env=False)
        return "📊 Pinadala ko na ang latest Excel comparison report!"
    m_app = re.search(r"approve\s+rule\s*#?(\d+)", low)
    if m_app:
        idx = m_app.group(1)
        r = _subproc_run([PY, str(ROOT / "scripts" / "daily_learning_digest.py"), "--approve", idx], 60)
        return f"✅ Na-approve na ang rule #{idx} (live na agad)!\n{(r.stdout or '').strip()[:300]}"
    m_add = re.match(r"^(?:add\s+rule|dagdag\s+rule)[:\s]+(.+)$", (text or "").strip(), re.IGNORECASE)
    if m_add:
        rule_txt = m_add.group(1).strip()
        _subproc_run([PY, str(ROOT / "scripts" / "daily_learning_digest.py"), "--add-rule", rule_txt], 60)
        return f"✅ Naidagdag na agad sa live AI rules:\n• {rule_txt}"

    snapshot = _get_quick_status_text()
    if low in ("update", "status", "kamusta", "ilan na", "summary"):
        return snapshot or "Aktibo ang FreightAgent PH! Mag-chat ng 'update', 'excel', 'pause', o 'resume'."
    return _ask_qwen_boss_reply(text, snapshot)


def _resolve_telegram_creds() -> tuple[str, str]:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    allowed_chat = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if token:
        return token, allowed_chat
    cfg = _load_db_settings()
    if cfg.get("telegram_bot_token") and cfg.get("telegram_enabled", "true") == "true":
        return cfg["telegram_bot_token"], cfg.get("telegram_chat_id", "")
    try:
        r = httpx.get(f"{API_BASE}/api/settings", timeout=5.0, trust_env=False)
        if r.status_code == 200:
            data = r.json()
            if data.get("telegram_enabled") and data.get("telegram_bot_token"):
                return str(data["telegram_bot_token"]).strip(), str(data.get("telegram_chat_id") or "").strip()
    except Exception:
        pass
    return "", ""


def _telegram_poll_loop(stop_evt: threading.Event) -> None:
    if os.environ.get("CLOUD_TELEGRAM_POLLER", "1") != "1":
        print("[AUTOPILOT-TG] Telegram poller disabled.", flush=True)
        return
    token, allowed_chat = _resolve_telegram_creds()
    if not token:
        print("[AUTOPILOT-TG] Telegram poller disabled or token missing.", flush=True)
        return
    offset = 0
    tg_base = f"https://api.telegram.org/bot{token}"
    transport = httpx.HTTPTransport(local_address="0.0.0.0")
    print(f"[AUTOPILOT-TG] Telegram boss poller active (chat_id={allowed_chat or 'any'}).", flush=True)
    with httpx.Client(transport=transport, timeout=35.0) as client:
        while not stop_evt.is_set():
            try:
                resp = client.get(f"{tg_base}/getUpdates", params={"timeout": 25, "offset": offset})
                if resp.status_code != 200:
                    time.sleep(5)
                    continue
                for upd in resp.json().get("result") or []:
                    offset = max(offset, int(upd.get("update_id", 0)) + 1)
                    msg = upd.get("message") or {}
                    chat_id = str((msg.get("chat") or {}).get("id") or "")
                    if allowed_chat and chat_id != allowed_chat:
                        continue
                    txt = (msg.get("text") or "").strip()
                    if not txt or txt.startswith("/new") or txt.startswith("/start"):
                        if txt.startswith("/start"):
                            client.post(
                                f"{tg_base}/sendMessage",
                                json={"chat_id": chat_id, "text": "Ready na ang FreightAgent PH! Mag-chat lang ng 'update', 'excel', 'pause', 'resume', o kahit anong tanong tungkol sa quotes."},
                            )
                        continue
                    reply = _handle_telegram_text(txt)
                    if reply:
                        client.post(f"{tg_base}/sendMessage", json={"chat_id": chat_id, "text": reply[:4000]})
            except Exception:
                time.sleep(5)


def main() -> None:
    parser = argparse.ArgumentParser(description="FreightAgent PH Portable Autopilot Scheduler")
    parser.add_argument(
        "--channel",
        choices=["both", "fb", "alibaba"],
        default=None,
        help="Optional startup channel mode override (syncs DB + offline channel flags on launch).",
    )
    args = parser.parse_args()

    for _ in range(40):
        try:
            r = httpx.get(f"{API_BASE}/api/health", timeout=3.0, trust_env=False)
            if r.status_code == 200:
                break
        except Exception:
            pass
        time.sleep(1.5)

    if args.channel:
        mode_map = {"both": "both", "fb": "fb_only", "alibaba": "alibaba_only"}
        try:
            _post_channel_mode({"mode": mode_map[args.channel]})
            print(f"[AUTOPILOT] Applied startup channel mode: {mode_map[args.channel]}", flush=True)
        except Exception as exc:
            print(f"[AUTOPILOT] Warning: could not sync startup channel mode: {exc}", flush=True)

    scheduler = BackgroundScheduler(
        timezone=TZ,
        job_defaults={"misfire_grace_time": 120, "coalesce": True},
    )
    make_jobs(scheduler)
    scheduler.start()
    _write_schedule_snapshot(scheduler)
    print(f"[AUTOPILOT] Started {len(scheduler.get_jobs())} jobs (TZ={TZ}, API={API_BASE})", flush=True)

    stop_evt = threading.Event()
    tg_thread = threading.Thread(target=_telegram_poll_loop, args=(stop_evt,), daemon=True)
    tg_thread.start()

    def _handle_sig(_signum, _frame):
        stop_evt.set()
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    while not stop_evt.is_set():
        _write_schedule_snapshot(scheduler)
        stop_evt.wait(60)


if __name__ == "__main__":
    main()
