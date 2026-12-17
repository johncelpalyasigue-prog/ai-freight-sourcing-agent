"""
Self-Healing Health Watchdog for FreightAgent PH (:8000) & Dedicated Facebook Chrome (:9222).
Zero LLM token cost — stays completely silent when healthy (ideal for Hermes --no-agent cron),
auto-restarts dead local services cleanly on Windows, and alerts on active FB checkpoints.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import httpx
from fb_safety import is_automation_paused
from runtime_paths import APP_ROOT, DATA_DIR, find_chrome_exe

ROOT = APP_ROOT
BACKEND_DIR = ROOT / "backend"
UVICORN_EXE = BACKEND_DIR / ".venv" / "Scripts" / "uvicorn.exe"
CHROME_BAT = ROOT / "launch_fb_browser.bat"
ALIBABA_CHROME_BAT = ROOT / "launch_alibaba_browser.bat"
SCRAPER_CHROME_BAT = ROOT / "launch_scraper_browser.bat"
FB_PROFILE_DIR = Path(r"C:\SBAutomation\FreightFB")
ALIBABA_PROFILE_DIR = Path(r"C:\SBAutomation\FreightAlibaba")
SCRAPER_PROFILE_DIR = Path(r"C:\SBAutomation\FreightScraper")
STATE_FILE = DATA_DIR / "fb_freight_state.json"
ALIBABA_STATE_FILE = DATA_DIR / "alibaba_freight_state.json"
SCRAPER_STATE_FILE = DATA_DIR / "alibaba_scraper_state.json"

DETACHED_FLAGS = (
    (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    if sys.platform == "win32"
    else 0
)


def check_backend(api_base: str = "http://127.0.0.1:8000") -> bool:
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as c:
            r = c.get(f"{api_base}/api/dashboard/stats")
            return r.status_code == 200
    except Exception:
        return False


def check_chrome_cdp(cdp_base: str = "http://127.0.0.1:9222") -> bool:
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as c:
            r = c.get(f"{cdp_base}/json/version")
            return r.status_code == 200
    except Exception:
        return False


def active_checkpoint_pause(state_path: Path = STATE_FILE) -> str | None:
    if not state_path.exists():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        pause_until = data.get("account_pause_until")
        if pause_until and datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
            return pause_until
    except Exception:
        pass
    return None


def restart_backend() -> bool:
    if not UVICORN_EXE.exists():
        return False
    subprocess.Popen(
        [str(UVICORN_EXE), "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(BACKEND_DIR),
        creationflags=DETACHED_FLAGS,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(8):
        time.sleep(1.5)
        if check_backend():
            return True
    return False


def restart_chrome_cdp() -> bool:
    if CHROME_BAT.exists():
        cmd = ["cmd", "/c", str(CHROME_BAT)]
    else:
        chrome_exe = find_chrome_exe()
        if not chrome_exe:
            return False
        FB_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        cmd = [chrome_exe, f"--user-data-dir={FB_PROFILE_DIR}", "--remote-debugging-port=9222", "--no-first-run", "--restore-last-session", "https://www.facebook.com/"]
    subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        creationflags=DETACHED_FLAGS,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(8):
        time.sleep(1.5)
        if check_chrome_cdp():
            return True
    return False


def active_alibaba_pause(state_path: Path = ALIBABA_STATE_FILE) -> str | None:
    if not state_path.exists():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        pause_until = data.get("pause_until")
        if pause_until and datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
            return pause_until
    except Exception:
        pass
    return None


def restart_alibaba_cdp() -> bool:
    if not ALIBABA_PROFILE_DIR.exists():
        return False
    if ALIBABA_CHROME_BAT.exists():
        cmd = ["cmd", "/c", str(ALIBABA_CHROME_BAT)]
    else:
        chrome_exe = find_chrome_exe()
        if not chrome_exe:
            return False
        cmd = [chrome_exe, f"--user-data-dir={ALIBABA_PROFILE_DIR}", "--remote-debugging-port=9223", "--no-first-run", "--restore-last-session", "https://www.alibaba.com/"]
    subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        creationflags=DETACHED_FLAGS,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(8):
        time.sleep(1.5)
        if check_chrome_cdp("http://127.0.0.1:9223"):
            return True
    return False


def active_scraper_pause(state_path: Path = SCRAPER_STATE_FILE) -> str | None:
    if not state_path.exists():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        pause_until = data.get("scraper_pause_until") or data.get("pause_until")
        if pause_until and datetime.now(timezone.utc) < datetime.fromisoformat(pause_until):
            return pause_until
    except Exception:
        pass
    return None


def restart_scraper_cdp() -> bool:
    SCRAPER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    if SCRAPER_CHROME_BAT.exists():
        cmd = ["cmd", "/c", str(SCRAPER_CHROME_BAT)]
    else:
        chrome_exe = find_chrome_exe()
        if not chrome_exe:
            return False
        cmd = [chrome_exe, f"--user-data-dir={SCRAPER_PROFILE_DIR}", "--remote-debugging-port=9224", "--no-first-run", "https://www.alibaba.com/"]
    subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        creationflags=DETACHED_FLAGS,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(8):
        time.sleep(1.5)
        if check_chrome_cdp("http://127.0.0.1:9224"):
            return True
    return False


def run_watchdog(check_only: bool = False, verbose: bool = False) -> dict[str, Any]:
    events: list[str] = []
    api_ok = check_backend()
    api_url = "http://127.0.0.1:8000" if api_ok else None
    global_paused, pause_src = is_automation_paused(api_url)
    fb_paused, fb_pause_src = is_automation_paused(api_url, channel="facebook")
    ali_paused, ali_pause_src = is_automation_paused(api_url, channel="alibaba")

    fb_active = not fb_paused
    alibaba_active = ALIBABA_PROFILE_DIR.exists() and not ali_paused
    cdp_ok = check_chrome_cdp("http://127.0.0.1:9222") if fb_active else True
    alibaba_cdp_ok = check_chrome_cdp("http://127.0.0.1:9223") if alibaba_active else True
    scraper_cdp_ok = check_chrome_cdp("http://127.0.0.1:9224") if alibaba_active else True
    pause_until = active_checkpoint_pause()
    alibaba_pause_until = active_alibaba_pause()
    scraper_pause_until = active_scraper_pause()

    if not api_ok and not check_only:
        recovered = restart_backend()
        api_ok = recovered
        events.append(
            "RECOVERED: FreightAgent PH (:8000) was down and has been restarted."
            if recovered
            else "ALERT: FreightAgent PH (:8000) is DOWN and auto-restart failed."
        )
    elif not api_ok:
        events.append("DOWN: FreightAgent PH (:8000) unreachable.")

    # NEVER relaunch Chrome if user triggered Global Pause Kill-Switch!
    if global_paused:
        if verbose:
            print(f"PAUSED ({pause_src}): Watchdog will NOT relaunch Chrome (:9222 / :9223).")
        return {
            "api_ok": api_ok,
            "cdp_ok": cdp_ok,
            "alibaba_cdp_ok": alibaba_cdp_ok,
            "fb_enabled": fb_active,
            "alibaba_enabled": alibaba_active,
            "paused": True,
            "pause_source": pause_src,
            "events": events,
        }

    if fb_active:
        if not cdp_ok and not check_only:
            recovered = restart_chrome_cdp()
            cdp_ok = recovered
            events.append(
                "RECOVERED: Dedicated FB Chrome (:9222) was closed and has been relaunched."
                if recovered
                else "ALERT: Dedicated FB Chrome (:9222) is DOWN — open launch_fb_browser.bat & confirm FB login."
            )
        elif not cdp_ok:
            events.append("DOWN: Dedicated FB Chrome (:9222) unreachable.")
    elif verbose:
        print(f"SKIPPED FB Chrome (:9222): disabled ({fb_pause_src}).")

    if alibaba_active:
        if not alibaba_cdp_ok and not check_only and not alibaba_pause_until:
            recovered_ali = restart_alibaba_cdp()
            alibaba_cdp_ok = recovered_ali
            events.append(
                "RECOVERED: Dedicated Alibaba Chrome (:9223) was closed and has been relaunched."
                if recovered_ali
                else "ALERT: Dedicated Alibaba Chrome (:9223) is DOWN — open launch_alibaba_browser.bat & confirm Alibaba login."
            )
        elif not alibaba_cdp_ok:
            events.append("DOWN: Dedicated Alibaba Chrome (:9223) unreachable.")
        if not scraper_cdp_ok and not check_only and not scraper_pause_until:
            recovered_scr = restart_scraper_cdp()
            scraper_cdp_ok = recovered_scr
            events.append(
                "RECOVERED: Dedicated Alibaba Scraper Chrome (:9224) was closed and has been relaunched."
                if recovered_scr
                else "ALERT: Dedicated Alibaba Scraper Chrome (:9224) is DOWN — run launch_scraper_browser.bat."
            )
        elif not scraper_cdp_ok:
            events.append("DOWN: Dedicated Alibaba Scraper Chrome (:9224) unreachable.")
    elif verbose and ALIBABA_PROFILE_DIR.exists():
        print(f"SKIPPED Alibaba Chrome (:9223): disabled ({ali_pause_src}).")

    if fb_active and pause_until:
        events.append(f"CHECKPOINT PAUSE ACTIVE until {pause_until} — manual Facebook check required.")
    if alibaba_active and alibaba_pause_until:
        events.append(f"ALIBABA GATE PAUSE ACTIVE until {alibaba_pause_until} — manual Alibaba check required.")

    status = {
        "api_ok": api_ok,
        "cdp_ok": cdp_ok,
        "alibaba_cdp_ok": alibaba_cdp_ok,
        "scraper_cdp_ok": scraper_cdp_ok,
        "fb_enabled": fb_active,
        "alibaba_enabled": alibaba_active,
        "checkpoint_pause": pause_until,
        "alibaba_pause": alibaba_pause_until,
        "scraper_pause": scraper_pause_until,
        "events": events,
    }
    if events:
        print("\n".join(events))
    elif verbose:
        fb_txt = "OFF" if not fb_active else ("OK" if cdp_ok else "DOWN")
        ali_txt = "OFF" if not alibaba_active else ("OK" if alibaba_cdp_ok else "DOWN")
        scr_txt = "OFF" if not alibaba_active else ("OK" if scraper_cdp_ok else "DOWN")
        print(f"HEALTHY: FreightAgent PH (:8000) OK | FB (:9222) {fb_txt} | Alibaba Chat (:9223) {ali_txt} | Scraper (:9224) {scr_txt}.")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description="Self-Healing Watchdog for FreightAgent PH & FB Chrome CDP")
    parser.add_argument("--check-only", action="store_true", help="Check health without restarting services")
    parser.add_argument("--verbose", action="store_true", help="Print status even when healthy")
    args = parser.parse_args()
    run_watchdog(check_only=args.check_only, verbose=args.verbose)


if __name__ == "__main__":
    main()
