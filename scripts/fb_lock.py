"""
Single-instance lock for Chrome CDP (127.0.0.1:9222) across Facebook automation tools.
Prevents overlapping Hermes scheduled runs or Live Browser UI button clicks from
fighting over the same Chrome tab. Automatically clears stale locks if the owning
PID has exited or if a lock is older than 20 minutes.
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

try:
    from star_office_sync import report_job_end, report_job_start
except Exception:
    def report_job_start(job_name: str, **kwargs):
        return None

    def report_job_end(job_name: str, **kwargs):
        return None

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
LOCK_FILE = DATA_DIR / "fb_browser.lock"
STALE_SECONDS = 20 * 60


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return False
            try:
                exit_code = ctypes.c_ulong()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return exit_code.value == STILL_ACTIVE
                return False
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _clear_if_stale() -> bool:
    if not LOCK_FILE.exists():
        return True
    try:
        info = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
        owner_pid = int(info.get("pid", 0))
        started = float(info.get("started_at", 0))
        if (time.time() - started) > STALE_SECONDS or not _pid_alive(owner_pid):
            LOCK_FILE.unlink(missing_ok=True)
            return True
        return False
    except Exception:
        LOCK_FILE.unlink(missing_ok=True)
        return True


def current_lock_owner() -> dict | None:
    if not LOCK_FILE.exists():
        return None
    if _clear_if_stale():
        return None
    try:
        return json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


@contextmanager
def fb_browser_lock(job_name: str, wait_seconds: int = 0) -> Iterator[bool]:
    """
    Acquires exclusive ownership of the local Chrome CDP browser for `job_name`.
    Yields True if acquired, False if another live FB job already owns Chrome.
    """
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + max(0, wait_seconds)
    acquired = False

    while True:
        _clear_if_stale()
        try:
            fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            payload = json.dumps(
                {"job": job_name, "pid": os.getpid(), "started_at": time.time()},
                ensure_ascii=False,
            )
            os.write(fd, payload.encode("utf-8"))
            os.close(fd)
            acquired = True
            break
        except FileExistsError:
            if time.time() >= deadline:
                break
            time.sleep(2)

    err_msg: str | None = None
    if acquired:
        report_job_start(job_name)
    try:
        yield acquired
    except Exception as exc:
        err_msg = str(exc) or exc.__class__.__name__
        raise
    finally:
        if acquired:
            try:
                info = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
                if int(info.get("pid", 0)) == os.getpid():
                    LOCK_FILE.unlink(missing_ok=True)
            except Exception:
                LOCK_FILE.unlink(missing_ok=True)
            report_job_end(job_name, error=err_msg)
