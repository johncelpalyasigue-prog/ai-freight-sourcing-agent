"""Shared runner for Hermes --no-agent cron job shims."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

def _resolve_root() -> Path:
    """Locate the Freight project folder across PCs without failing if C:\\FreightAgent is absent."""
    cands: list[Path] = []
    env = os.environ.get("FREIGHT_ROOT")
    if env:
        cands.append(Path(env))
    cands += [
        Path.cwd(),
        Path.home() / "Desktop" / "Freight Forwarder Automation Agent",
        Path(r"C:\FreightAgent"),
    ]
    for p in cands:
        try:
            if (p / "scripts" / "alibaba_watcher.py").exists():
                return p
        except OSError:
            continue
    return Path.cwd()


ROOT = _resolve_root()
_VENV_PY = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
PY = str(_VENV_PY) if _VENV_PY.exists() else sys.executable
API_BASE = os.environ.get("FREIGHT_API_BASE", "http://127.0.0.1:8000").rstrip("/")


def _env() -> dict[str, str]:
    return {
        **os.environ,
        "NO_PROXY": "127.0.0.1,localhost",
        "FREIGHT_API_BASE": API_BASE,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }


def _run(script_name: str, args: list[str], timeout_s: int = 600) -> subprocess.CompletedProcess[str]:
    py_exe = PY if Path(PY).exists() else sys.executable
    return subprocess.run(
        [py_exe, str(ROOT / "scripts" / script_name), *args],
        cwd=str(ROOT),
        env=_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
    )


def _append_log(log_name: str, line: str) -> None:
    try:
        log_path = ROOT / "data" / log_name
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line.rstrip() + "\n")
    except Exception:
        pass


def run_fb_harvest() -> int:
    res = _run("fb_group_harvester.py", ["--cdp", "http://127.0.0.1:9222", "--api", API_BASE, "--max-leads", "10", "--live"])
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        print("FB Search error:\n" + "\n".join(err))
        return res.returncode
    saved = re.findall(r"\[SAVED(?: FB PAGE)?(?: #\d+)?\]\s*([^\n|]+)", res.stdout or "")
    if saved:
        print(f"FB Search: nakahanap ng {len(saved)} bagong forwarders:\n" + "\n".join(f"• {n.strip()}" for n in saved[:8]))
    return 0


def run_fb_autochat() -> int:
    res = _run("fb_auto_chatter.py", ["--cdp", "http://127.0.0.1:9222", "--api", API_BASE, "--max-dms", "3", "--live", "--jitter"])
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        print("FB Outreach error:\n" + "\n".join(err))
        return res.returncode
    sent_lines = []
    for ln in (res.stdout or "").splitlines():
        m = re.search(r"\[SENT LIVE\]\s*([^(]+)\([^)]+\)(?:\s*\|\s*([^-]+))?", ln)
        if m:
            name_s = m.group(1).strip()
            c_s = (m.group(2) or "").strip()
            sent_lines.append(f"• {name_s}" + (f" ({c_s})" if c_s else ""))
    if sent_lines:
        print("FB 1-Shot Outreach (Air+LCL) — na-message na sina (human handoff):\n" + "\n".join(sent_lines[:6]))
    return 0


def run_fb_watcher() -> int:
    res = _run("fb_messenger_watcher.py", ["--cdp", "http://127.0.0.1:9222", "--api", API_BASE, "--max-replies", "35", "--live"])
    out = res.stdout or ""
    if res.returncode != 0:
        err = (res.stderr or out).strip().splitlines()[-3:]
        _append_log("fb_harvester_live.log", f"[{datetime.now().strftime('%H:%M:%S')}] [WATCHER] Error (code {res.returncode}): {' | '.join(err)}")
        print("FB Watcher error:\n" + "\n".join(err))
        return res.returncode
    if "[SENT " not in out and "CHECKPOINT" not in out:
        _run("idle_worker.py", ["--channel", "facebook", "--api", API_BASE, "--live"], timeout_s=300)
    return 0


def run_fb_organic() -> int:
    res = _run("fb_organic_activity.py", ["--cdp", "http://127.0.0.1:9222", "--jitter"], timeout_s=480)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        print("FB Organic error:\n" + "\n".join(err))
        return res.returncode
    return 0


def run_alibaba_harvest() -> int:
    res = _run("alibaba_harvester.py", ["--cdp", "http://127.0.0.1:9223", "--api", API_BASE, "--max-leads", "8", "--live"])
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        _append_log("alibaba_live.log", f"[{datetime.now().strftime('%H:%M:%S')}] [ALIBABA-HARV] Error (code {res.returncode}): {' | '.join(err)}")
        print("Alibaba Search error:\n" + "\n".join(err))
        return res.returncode
    saved = re.findall(r"\[SAVED ALIBABA #\d+\]\s*([^|]+)", res.stdout or "")
    if saved:
        print(f"Alibaba Search: nakahanap ng {len(saved)} bagong forwarders:\n" + "\n".join(f"• {n.strip()}" for n in saved[:8]))
    return 0


def run_alibaba_autochat() -> int:
    res = _run("alibaba_chatter.py", ["--cdp", "http://127.0.0.1:9223", "--api", API_BASE, "--max-dms", "2", "--live"])
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        _append_log("alibaba_live.log", f"[{datetime.now().strftime('%H:%M:%S')}] [ALIBABA-CHAT] Error (code {res.returncode}): {' | '.join(err)}")
        print("Alibaba Outreach error:\n" + "\n".join(err))
        return res.returncode
    sent = re.findall(r"\[SENT LIVE ALIBABA\]\s*#\d+\s*([^:]+):", res.stdout or "")
    if sent:
        print("Alibaba 1-Shot Outreach (Air+LCL) — na-message na sina (human handoff):\n" + "\n".join(f"• {n.strip()}" for n in sent[:6]))
    return 0


def run_alibaba_watcher() -> int:
    res = _run("alibaba_watcher.py", ["--cdp", "http://127.0.0.1:9223", "--api", API_BASE, "--max-replies", "20", "--live", "--jitter"])
    out = res.stdout or ""
    if res.returncode != 0:
        err = (res.stderr or out).strip().splitlines()[-3:]
        _append_log("alibaba_live.log", f"[{datetime.now().strftime('%H:%M:%S')}] [ALIBABA-WATCH] Error (code {res.returncode}): {' | '.join(err)}")
        print("Alibaba Watcher error:\n" + "\n".join(err))
        return res.returncode
    if "[SENT LIVE ALIBABA" not in out and "GATE HIT" not in out:
        idle_res = _run("idle_worker.py", ["--channel", "alibaba", "--api", API_BASE, "--live"], timeout_s=300)
        if (idle_res.stdout or "").strip():
            print(idle_res.stdout.strip())
    return 0


def run_daily_learning() -> int:
    res = _run("daily_learning_digest.py", ["--live", "--run-harness"], timeout_s=900)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        print("Daily Learning error:\n" + "\n".join(err))
        return res.returncode
    return 0


def run_health_watchdog() -> int:
    res = _run("health_watchdog.py", [], timeout_s=120)
    out = (res.stdout or "").strip()
    if out:
        print(out)
    if res.returncode != 0 and (res.stderr or "").strip():
        print((res.stderr or "").strip())
    return res.returncode
