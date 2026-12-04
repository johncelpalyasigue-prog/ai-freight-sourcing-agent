"""
Single-instance PID-verified lock for Dedicated Alibaba Chrome CDP (127.0.0.1:9223).
Completely isolated from data/fb_browser.lock (:9222) so Facebook and Alibaba run concurrently.
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from fb_lock import _pid_alive

ROOT = Path(__file__).resolve().parents[1]
LOCK_FILE = ROOT / "data" / "alibaba_browser.lock"
STALE_SECONDS = 20 * 60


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


def current_alibaba_lock_owner() -> dict | None:
    if not LOCK_FILE.exists() or _clear_if_stale():
        return None
    try:
        return json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


@contextmanager
def alibaba_browser_lock(job_name: str, wait_seconds: int = 0) -> Iterator[bool]:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + max(0, wait_seconds)
    acquired = False
    while True:
        _clear_if_stale()
        try:
            fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(
                fd,
                json.dumps({"job": job_name, "pid": os.getpid(), "started_at": time.time()}).encode("utf-8"),
            )
            os.close(fd)
            acquired = True
            break
        except FileExistsError:
            if time.time() >= deadline:
                break
            time.sleep(2)
    try:
        yield acquired
    finally:
        if acquired:
            try:
                info = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
                if int(info.get("pid", 0)) == os.getpid():
                    LOCK_FILE.unlink(missing_ok=True)
            except Exception:
                LOCK_FILE.unlink(missing_ok=True)
