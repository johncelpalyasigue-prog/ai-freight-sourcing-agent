"""
FreightAgent PH — Unified Portable Executable Entrypoint (Source & PyInstaller --onedir).
- Double-click FreightAgentPH.exe:
    1. Shows 5-second auto-start menu: [1] Both (default), [2] FB Only, [3] Alibaba Only, [4] Sync Workmate Blocklist
    2. Launches isolated Google Chrome CDP profiles (:9222 FB / :9223 Alibaba) if not already running
    3. Starts embedded FastAPI backend + React Dashboard (:8000) & opens browser
    4. Runs built-in Autopilot Scheduler + Telegram Boss Bot (Air + LCL 1-Shot Workmate-Safe mode)
- Worker self-dispatch mode (used internally by scheduler/idle_worker/dashboard buttons):
    FreightAgentPH.exe --worker <worker_name> [worker args...]
"""
from __future__ import annotations

import multiprocessing
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_ROOT = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent

# Ensure both backend/ and scripts/ are importable in source mode
if not IS_FROZEN:
    for _p in (APP_ROOT / "backend", APP_ROOT / "scripts"):
        if str(_p) not in sys.path:
            sys.path.insert(0, str(_p))

os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost")
os.environ.setdefault("TZ", "Asia/Manila")
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import httpx  # noqa: E402
from runtime_paths import DATA_DIR, find_chrome_exe  # noqa: E402

FB_PROFILE_DIR = Path(r"C:\SBAutomation\FreightFB")
ALI_PROFILE_DIR = Path(r"C:\SBAutomation\FreightAlibaba")
SCRAPER_PROFILE_DIR = Path(r"C:\SBAutomation\FreightScraper")


def _dispatch_worker(worker_name: str, worker_args: list[str]) -> int:
    """Runs an automation worker module in-process when invoked via `--worker <name>`."""
    import alibaba_chatter
    import alibaba_harvester
    import alibaba_prevetter
    import alibaba_watcher
    import backfill_contacts_and_urls
    import cloud_scheduler
    import daily_learning_digest
    import fb_auto_chatter
    import fb_group_harvester
    import fb_messenger_watcher
    import fb_organic_activity
    import health_watchdog
    import idle_worker
    import quick_status
    import sync_existing_chats_blocklist
    import wa_chatter

    registry: dict[str, Callable[[], object]] = {
        "fb_group_harvester": fb_group_harvester.main,
        "fb_auto_chatter": fb_auto_chatter.main,
        "fb_messenger_watcher": fb_messenger_watcher.main,
        "fb_organic_activity": fb_organic_activity.main,
        "alibaba_harvester": alibaba_harvester.main,
        "alibaba_prevetter": alibaba_prevetter.main,
        "alibaba_chatter": alibaba_chatter.main,
        "alibaba_watcher": alibaba_watcher.main,
        "wa_chatter": wa_chatter.main,
        "backfill_contacts_and_urls": backfill_contacts_and_urls.main,
        "idle_worker": idle_worker.main,
        "health_watchdog": health_watchdog.main,
        "quick_status": quick_status.main,
        "daily_learning_digest": daily_learning_digest.main,
        "sync_existing_chats_blocklist": sync_existing_chats_blocklist.main,
        "cloud_scheduler": cloud_scheduler.main,
    }
    fn = registry.get(worker_name)
    if fn is None:
        print(f"[ERROR] Unknown worker: {worker_name}", file=sys.stderr)
        return 2
    sys.argv = [worker_name, *worker_args]
    res = fn()
    return int(res) if isinstance(res, int) else 0


def _http_ok(url: str, timeout: float = 2.5) -> bool:
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as c:
            r = c.get(url)
            return r.status_code == 200
    except Exception:
        return False


def _launch_chrome_cdp(profile_dir: Path, port: int, start_url: str, label: str) -> None:
    if _http_ok(f"http://127.0.0.1:{port}/json/version", timeout=2.0):
        print(f"  [OK] {label} Chrome (CDP :{port}) is already running.")
        return
    chrome_exe = find_chrome_exe()
    if not chrome_exe:
        print(f"  [WARN] Google Chrome not found! Please install Chrome or set FREIGHT_CHROME_EXE.")
        return
    profile_dir.mkdir(parents=True, exist_ok=True)
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
    args = [
        chrome_exe,
        f"--user-data-dir={profile_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
    ]
    if port in (9222, 9223):
        # Chrome drops session-only auth cookies (e.g. Alibaba "Continue with Google")
        # on every clean exit unless the previous session is restored.
        args.append("--restore-last-session")
    args.append(start_url)
    subprocess.Popen(
        args,
        cwd=str(APP_ROOT),
        creationflags=flags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"  [LAUNCHED] {label} Chrome (CDP :{port}, profile={profile_dir})")


def _start_embedded_backend(host: str = "127.0.0.1", port: int = 8000) -> threading.Thread | None:
    if _http_ok(f"http://{host}:{port}/api/dashboard/stats", timeout=2.0):
        print(f"  [OK] FreightAgent PH backend already running on http://{host}:{port}")
        return None

    import uvicorn
    from app.main import app as fastapi_app

    config = uvicorn.Config(
        fastapi_app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # main thread owns Ctrl+C

    t = threading.Thread(target=server.run, name="freight-uvicorn", daemon=True)
    t.start()

    for _ in range(30):
        time.sleep(0.5)
        if _http_ok(f"http://{host}:{port}/api/dashboard/stats", timeout=1.5):
            print(f"  [OK] FreightAgent PH Dashboard ready at http://{host}:{port}")
            return t
    print(f"  [WARN] Backend taking longer than expected on http://{host}:{port}")
    return t


def _sync_channel_flags(mode: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    pause_all = DATA_DIR / "automation_paused.flag"
    fb_flag = DATA_DIR / "fb_paused.flag"
    ali_flag = DATA_DIR / "alibaba_paused.flag"

    pause_all.unlink(missing_ok=True)
    if mode == "fb":
        fb_flag.unlink(missing_ok=True)
        ali_flag.write_text("alibaba_paused\n", encoding="utf-8")
    elif mode == "alibaba":
        ali_flag.unlink(missing_ok=True)
        fb_flag.write_text("fb_paused\n", encoding="utf-8")
    else:
        fb_flag.unlink(missing_ok=True)
        ali_flag.unlink(missing_ok=True)


def _interactive_menu(auto_seconds: int = 5) -> str:
    print("=" * 64)
    print("   FreightAgent PH — Air + LCL 1-Shot Autopilot (Workmate Safe)")
    print("=" * 64)
    print(f"   Data folder : {DATA_DIR}")
    print("   Mode policy : 1-Shot Air + LCL Only | Inbox Watchers OFF")
    print("-" * 64)
    print("   [1] Both (Facebook + Alibaba)   <-- Default")
    print("   [2] Facebook Only")
    print("   [3] Alibaba Only")
    print("   [4] Sync Existing Workmate Chats Blocklist (0 clicks, 0 Seen)")
    print("-" * 64)
    print(f"   Press 1-4 now, or wait {auto_seconds}s to auto-start [1] Both ...", flush=True)

    choice = "1"
    if sys.platform == "win32" and sys.stdin.isatty():
        import msvcrt

        deadline = time.time() + auto_seconds
        while time.time() < deadline:
            if msvcrt.kbhit():
                ch = msvcrt.getwch().strip()
                if ch in ("1", "2", "3", "4"):
                    choice = ch
                    print(f"   Selected: [{choice}]", flush=True)
                    break
                if ch in ("\r", "\n"):
                    break
            time.sleep(0.1)

    return {"1": "both", "2": "fb", "3": "alibaba", "4": "sync"}.get(choice, "both")


def _parse_cli_args(argv: list[str]) -> tuple[str | None, bool, bool, int]:
    channel: str | None = None
    no_menu = False
    no_browser = False
    port = int(os.environ.get("PORT", "8000"))
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--channel" and i + 1 < len(argv):
            channel = argv[i + 1].strip().lower()
            no_menu = True
            i += 2
        elif tok == "--no-menu":
            no_menu = True
            i += 1
        elif tok == "--no-browser":
            no_browser = True
            i += 1
        elif tok == "--port" and i + 1 < len(argv):
            port = int(argv[i + 1])
            i += 2
        else:
            i += 1
    return channel, no_menu, no_browser, port


def main() -> int:
    multiprocessing.freeze_support()

    # Fast worker dispatch path: FreightAgentPH.exe --worker <name> [args...]
    if len(sys.argv) >= 3 and sys.argv[1] == "--worker":
        return _dispatch_worker(sys.argv[2], sys.argv[3:])

    channel_arg, no_menu, no_browser, port = _parse_cli_args(sys.argv[1:])
    os.environ["PORT"] = str(port)
    os.environ["FREIGHT_API_BASE"] = f"http://127.0.0.1:{port}"
    os.environ.setdefault("CLOUD_TELEGRAM_POLLER", "1")

    mode = channel_arg if (channel_arg or no_menu) else _interactive_menu(auto_seconds=5)
    if not mode:
        mode = "both"

    print(f"\n[1/4] Preparing Chrome CDP profile(s) for mode='{mode}' ...")
    if mode in ("both", "fb", "sync"):
        _launch_chrome_cdp(FB_PROFILE_DIR, 9222, "https://www.facebook.com/", "Facebook")
    if mode in ("both", "alibaba", "sync"):
        _launch_chrome_cdp(ALI_PROFILE_DIR, 9223, "https://www.alibaba.com/", "Alibaba Chat")
        _launch_chrome_cdp(SCRAPER_PROFILE_DIR, 9224, "https://www.alibaba.com/", "Alibaba Scraper")
    time.sleep(2.0)

    print(f"\n[2/4] Starting FreightAgent PH Backend & Dashboard (:{port}) ...")
    try:
        from app.database import backup_sqlite_daily
        bk = backup_sqlite_daily(DATA_DIR / "freight_agent.db")
        if bk:
            print(f"  [BACKUP] Daily SQLite backup ready: {bk.name}")
    except Exception:
        pass
    _start_embedded_backend("127.0.0.1", port)

    if mode == "sync":
        print("\n[3/4] Running Passive Left-Sidebar Blocklist Sync (0 clicks, 0 Seen) ...")
        rc = _dispatch_worker("sync_existing_chats_blocklist", ["--channel", "both", "--api", f"http://127.0.0.1:{port}", "--live"])
        print(f"\n[DONE] Blocklist sync finished (exit={rc}). Press Enter to close.")
        if sys.stdin.isatty():
            try:
                input()
            except EOFError:
                pass
        return rc

    _sync_channel_flags(mode)

    if not no_browser:
        print(f"\n[3/4] Opening Dashboard at http://127.0.0.1:{port} ...")
        try:
            webbrowser.open(f"http://127.0.0.1:{port}")
        except Exception:
            pass

    print(f"\n[4/4] Starting Autopilot Scheduler ({mode}) + Telegram Boss Bot ...")
    print("Keep this window open (or minimized). Press Ctrl+C to stop cleanly.\n", flush=True)
    return _dispatch_worker("cloud_scheduler", ["--channel", mode])


if __name__ == "__main__":
    raise SystemExit(main())
