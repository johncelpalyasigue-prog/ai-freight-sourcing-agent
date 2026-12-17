"""Regression tests for keeping browser login sessions across Chrome restarts."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_fb_and_alibaba_launchers_restore_previous_session():
    """Alibaba/Google auth uses session-only cookies; Chrome must restore the session on launch."""
    ali = (ROOT / "launch_alibaba_browser.bat").read_text(encoding="utf-8", errors="ignore")
    fb = (ROOT / "launch_fb_browser.bat").read_text(encoding="utf-8", errors="ignore")
    scraper = (ROOT / "launch_scraper_browser.bat").read_text(encoding="utf-8", errors="ignore")

    assert "--restore-last-session" in ali
    assert "--remote-debugging-port=9223" in ali
    assert "--restore-last-session" in fb
    assert "--remote-debugging-port=9222" in fb
    # Scraper :9224 is guest-only, so it should not restore prior gate pages/tabs.
    assert "--restore-last-session" not in scraper


def test_launcher_and_watchdog_restore_sessions_for_logged_in_ports():
    launcher_src = (ROOT / "launcher.py").read_text(encoding="utf-8")
    assert "if port in (9222, 9223):" in launcher_src
    assert '"--restore-last-session"' in launcher_src

    watchdog_src = (ROOT / "scripts" / "health_watchdog.py").read_text(encoding="utf-8")
    fb_line = re.search(r"cmd = \[chrome_exe, f\"--user-data-dir=\{FB_PROFILE_DIR\}\".*", watchdog_src)
    ali_line = re.search(r"cmd = \[chrome_exe, f\"--user-data-dir=\{ALIBABA_PROFILE_DIR\}\".*", watchdog_src)
    scraper_line = re.search(r"cmd = \[chrome_exe, f\"--user-data-dir=\{SCRAPER_PROFILE_DIR\}\".*", watchdog_src)
    assert fb_line and "--restore-last-session" in fb_line.group(0)
    assert ali_line and "--restore-last-session" in ali_line.group(0)
    assert scraper_line and "--restore-last-session" not in scraper_line.group(0)
