"""Regression tests for keeping browser login sessions across Chrome restarts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = str(ROOT / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import runtime_paths  # noqa: E402


def test_fb_and_alibaba_launchers_restore_session_without_duplicate_tabs():
    """Session-only auth cookies need --restore-last-session, but restore must not append tabs."""
    ali = (ROOT / "launch_alibaba_browser.bat").read_text(encoding="utf-8", errors="ignore")
    fb = (ROOT / "launch_fb_browser.bat").read_text(encoding="utf-8", errors="ignore")
    scraper = (ROOT / "launch_scraper_browser.bat").read_text(encoding="utf-8", errors="ignore")

    for src in (ali, fb):
        assert "--restore-last-session" in src
        assert "Default\\Sessions\\Session_*" in src
        assert "Default\\Sessions\\Tabs_*" in src
        assert 'if not errorlevel 1 set "START_URL="' in src
        assert "%START_URL%" in src
    assert "--remote-debugging-port=9223" in ali
    assert "--remote-debugging-port=9222" in fb
    # Real Chrome with CDP already reports navigator.webdriver=false without --enable-automation;
    # --disable-blink-features=AutomationControlled triggers Chrome's unsupported-flag infobar.
    assert "--disable-blink-features" not in fb
    assert "--enable-automation" not in fb
    # Scraper :9224 is guest-only, so it should not restore prior gate pages/tabs.
    assert "--restore-last-session" not in scraper
    assert "--remote-debugging-port=9224" in scraper
    assert '"https://www.alibaba.com/"' in scraper


def test_chrome_launch_args_fresh_profile_opens_start_url(tmp_path):
    profile = tmp_path / "FreightAlibaba"
    args = runtime_paths.chrome_launch_args("chrome.exe", profile, 9223, "https://www.alibaba.com/")
    assert "--restore-last-session" in args
    assert "--remote-debugging-port=9223" in args
    assert args[-1] == "https://www.alibaba.com/"


def test_chrome_launch_args_existing_session_restores_without_duplicate_tab(tmp_path):
    profile = tmp_path / "FreightAlibaba"
    sessions = profile / "Default" / "Sessions"
    sessions.mkdir(parents=True)
    (sessions / "Session_13441973324697096").write_bytes(b"x")
    args = runtime_paths.chrome_launch_args("chrome.exe", profile, 9223, "https://www.alibaba.com/")
    assert "--restore-last-session" in args
    assert "https://www.alibaba.com/" not in args
    assert args[-1] == "--restore-last-session"


def test_chrome_launch_args_legacy_session_file(tmp_path):
    profile = tmp_path / "FreightFB"
    default = profile / "Default"
    default.mkdir(parents=True)
    (default / "Last Session").write_bytes(b"x")
    args = runtime_paths.chrome_launch_args("chrome.exe", profile, 9222, "https://www.facebook.com/")
    assert "--restore-last-session" in args
    assert "https://www.facebook.com/" not in args


def test_chrome_launch_args_scraper_never_restores_session(tmp_path):
    profile = tmp_path / "FreightScraper"
    sessions = profile / "Default" / "Sessions"
    sessions.mkdir(parents=True)
    (sessions / "Session_123").write_bytes(b"x")
    args = runtime_paths.chrome_launch_args("chrome.exe", profile, 9224, "https://www.alibaba.com/")
    assert "--restore-last-session" not in args
    assert args[-1] == "https://www.alibaba.com/"


def test_launcher_and_watchdog_use_shared_restore_helper():
    launcher_src = (ROOT / "launcher.py").read_text(encoding="utf-8")
    assert "chrome_launch_args(chrome_exe, profile_dir, port, start_url)" in launcher_src
    assert '"--restore-last-session"' not in launcher_src

    watchdog_src = (ROOT / "scripts" / "health_watchdog.py").read_text(encoding="utf-8")
    assert 'chrome_launch_args(chrome_exe, FB_PROFILE_DIR, 9222, "https://www.facebook.com/")' in watchdog_src
    assert 'chrome_launch_args(chrome_exe, ALIBABA_PROFILE_DIR, 9223, "https://www.alibaba.com/")' in watchdog_src
    assert 'chrome_launch_args(chrome_exe, SCRAPER_PROFILE_DIR, 9224, "https://www.alibaba.com/")' in watchdog_src
