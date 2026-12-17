"""
Single-instance PID-verified lock for Dedicated Alibaba Scraper Chrome CDP (127.0.0.1:9224).
100% isolated from data/alibaba_browser.lock (:9223) and data/fb_browser.lock (:9222) so
scraping/pre-vetting runs concurrently while Alibaba Chat (:9223) chats & replies non-stop!
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from typing import Iterator

from fb_lock import _pid_alive

try:
    from star_office_sync import report_job_end, report_job_start
except Exception:
    def report_job_start(job_name: str, **kwargs):
        return None

    def report_job_end(job_name: str, **kwargs):
        return None

from runtime_paths import APP_ROOT, DATA_DIR

ROOT = APP_ROOT
LOCK_FILE = DATA_DIR / "scraper_browser.lock"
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


def current_scraper_lock_owner() -> dict | None:
    if not LOCK_FILE.exists() or _clear_if_stale():
        return None
    try:
        return json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


@contextmanager
def scraper_browser_lock(job_name: str, wait_seconds: int = 0) -> Iterator[bool]:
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
