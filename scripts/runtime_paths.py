"""
Shared runtime path & worker-command resolver for both source mode and frozen PyInstaller .exe mode.
- Writable state (data/freight_agent.db, *.json, *.log, .env) ALWAYS lives next to FreightAgentPH.exe.
- Read-only bundled assets (frontend/dist, skills, docs fallback) resolve from _MEIPASS when frozen.
- Worker subprocesses automatically dispatch to `FreightAgentPH.exe --worker <name> ...` when frozen.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_ROOT = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parents[1]
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", APP_ROOT)) if IS_FROZEN else APP_ROOT
DATA_DIR = APP_ROOT / "data"


def resolve_asset(*parts: str) -> Path:
    """Returns writable APP_ROOT copy if present, else bundled read-only copy."""
    writable = APP_ROOT.joinpath(*parts)
    if writable.exists():
        return writable
    return BUNDLE_ROOT.joinpath(*parts)


def build_worker_cmd(script_filename: str, *args: str) -> list[str]:
    """Builds a subprocess command for a script that works identically in source and frozen .exe mode."""
    if IS_FROZEN:
        worker_name = Path(script_filename).stem
        return [sys.executable, "--worker", worker_name, *args]
    return [sys.executable, str(APP_ROOT / "scripts" / script_filename), *args]


RESTORE_SESSION_PORTS = (9222, 9223)


def has_previous_chrome_session(profile_dir: Path | str) -> bool:
    """True when Chrome has a previous session on disk that --restore-last-session can reopen."""
    default_dir = Path(profile_dir) / "Default"
    sessions_dir = default_dir / "Sessions"
    if sessions_dir.is_dir() and (
        any(sessions_dir.glob("Session_*")) or any(sessions_dir.glob("Tabs_*"))
    ):
        return True
    return (default_dir / "Last Session").exists() or (default_dir / "Current Session").exists()


def chrome_launch_args(
    chrome_exe: str | Path,
    profile_dir: Path | str,
    port: int,
    start_url: str,
) -> list[str]:
    """Builds Chrome args that preserve session-only auth cookies without duplicating tabs.

    Logged-in profiles (:9222 FB / :9223 Alibaba) use --restore-last-session so session-only
    auth cookies (e.g. Alibaba's Google/OAuth token) survive a clean exit. When a previous
    session exists on disk, start_url is omitted so Chrome reopens the saved tabs instead of
    appending another copy on every launch. Fresh profiles still open start_url directly.
    The guest scraper (:9224) never restores sessions.
    """
    profile_dir = Path(profile_dir)
    args = [
        str(chrome_exe),
        f"--user-data-dir={profile_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
    ]
    if port in RESTORE_SESSION_PORTS:
        args.append("--restore-last-session")
        if not has_previous_chrome_session(profile_dir):
            args.append(start_url)
    else:
        args.append(start_url)
    return args


def find_chrome_exe() -> str | None:
    """Locates Google Chrome (or Brave/Edge fallback) on Windows for dedicated CDP profiles."""
    env_override = (os.environ.get("FREIGHT_CHROME_EXE") or "").strip()
    if env_override and Path(env_override).exists():
        return env_override
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(os.environ.get("LOCALAPPDATA") or "") / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    found = shutil.which("chrome") or shutil.which("chrome.exe")
    return found
