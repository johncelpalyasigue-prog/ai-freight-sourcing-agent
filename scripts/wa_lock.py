"""
Single-instance lock for dedicated WhatsApp Web Chrome profile (data/wa_chrome_profile).
Prevents QR login and scheduled/manual WhatsApp batches from colliding on the same user-data-dir.
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from typing import Iterator

from runtime_paths import DATA_DIR

LOCK_FILE = DATA_DIR / "wa_browser.lock"
STALE_SECONDS = 25 * 60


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


def current_wa_lock_owner() -> dict | None:
    if not LOCK_FILE.exists():
        return None
    if _clear_if_stale():
        return None
    try:
        return json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


@contextmanager
def wa_browser_lock(job_name: str, wait_seconds: int = 0) -> Iterator[bool]:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + max(0, wait_seconds)
    acquired = False

    while True:
        _clear_if_stale()
        try:
            fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                payload = json.dumps(
                    {
                        "job": job_name,
                        "pid": os.getpid(),
                        "started_at": time.time(),
                    }
                )
                os.write(fd, payload.encode("utf-8"))
            finally:
                os.close(fd)
            acquired = True
            break
        except FileExistsError:
            if time.time() >= deadline:
                break
            time.sleep(1.0)

    try:
        yield acquired
    finally:
        if acquired:
            try:
                if LOCK_FILE.exists():
                    info = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
                    if int(info.get("pid", -1)) == os.getpid():
                        LOCK_FILE.unlink(missing_ok=True)
            except Exception:
                pass
