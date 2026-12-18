"""Tests for scripts/fb_stealth_guard.py: simulated checkpoint detection, pause flag, Telegram alert, escalating cooldown."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
for p in (str(BACKEND_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import fb_safety  # noqa: E402
import fb_stealth_guard  # noqa: E402


class _FakePage:
    def __init__(self, url="https://www.facebook.com/examplepage", body="Welcome to our freight page"):
        self.url = url
        self._body = body

    def inner_text(self, selector, timeout=None):
        assert selector == "body"
        return self._body


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    state_file = tmp_path / "fb_stealth_guard_state.json"
    flag_file = tmp_path / "fb_paused.flag"
    monkeypatch.setattr(fb_stealth_guard, "STEALTH_STATE_FILE", state_file)
    monkeypatch.setattr(fb_stealth_guard, "FB_PAUSE_FLAG_FILE", flag_file)
    monkeypatch.setattr(fb_stealth_guard, "DATA_DIR", tmp_path)
    monkeypatch.setenv("FREIGHT_FB_STEALTH_GUARD", "1")
    return SimpleNamespace(state_file=state_file, flag_file=flag_file)


def test_check_page_health_clean_page():
    assert fb_stealth_guard.check_page_health(_FakePage()) is None


def test_check_page_health_url_markers():
    assert (
        fb_stealth_guard.check_page_health(_FakePage(url="https://www.facebook.com/checkpoint/?next=1"))
        == "url:/checkpoint"
    )
    assert (
        fb_stealth_guard.check_page_health(_FakePage(url="https://www.facebook.com/login/?next=1"))
        == "url:/login"
    )
    assert (
        fb_stealth_guard.check_page_health(_FakePage(url="https://www.facebook.com/login/device-based/regular/login"))
        == "url:/login"
    )


def test_check_page_health_text_markers_case_insensitive():
    page = _FakePage(body="You're Temporarily Blocked — We limit how often you can post. Try again later.")
    assert fb_stealth_guard.check_page_health(page) == "text:temporarily blocked"
    login_wall = _FakePage(body="Confirm your identity to continue. Security check required.")
    assert fb_stealth_guard.check_page_health(login_wall) == "text:confirm your identity"


def test_guard_page_trigger_writes_flag_alert_and_escalates(monkeypatch, _isolate):
    alerts = []
    monkeypatch.setattr(
        fb_stealth_guard,
        "send_telegram_alert",
        lambda api_base, title, body: alerts.append((api_base, title, body)),
    )
    logs = []
    page = _FakePage(url="https://www.facebook.com/checkpoint/?next=1")

    for expected_strike, expected_hours in ((1, 1), (2, 4), (3, 12), (4, 12)):
        reason = fb_stealth_guard.guard_page(
            page, api_base="http://127.0.0.1:8000", job="fb_auto_chatter", log_fn=logs.append
        )
        assert reason == "url:/checkpoint"
        flag = json.loads(_isolate.flag_file.read_text(encoding="utf-8"))
        assert flag["reason"] == "url:/checkpoint"
        assert flag["job"] == "fb_auto_chatter"
        assert flag["url"] == "https://www.facebook.com/checkpoint/?next=1"
        assert flag["cooldown_hours"] == expected_hours
        state = json.loads(_isolate.state_file.read_text(encoding="utf-8"))
        assert state["strikes"] == expected_strike
        assert state["cooldown_hours"] == expected_hours
        assert state["last_reason"] == "url:/checkpoint"

    assert len(alerts) == 4
    assert all(a[0] == "http://127.0.0.1:8000" for a in alerts)
    assert "PAUSED (1h)" in alerts[0][1]
    assert "PAUSED (12h)" in alerts[3][1]
    assert any("[STEALTH_GUARD]" in line for line in logs)


def test_guard_page_text_limit_returns_reason_and_logs(monkeypatch, _isolate):
    alerts = []
    monkeypatch.setattr(
        fb_stealth_guard,
        "send_telegram_alert",
        lambda api_base, title, body: alerts.append((api_base, title, body)),
    )
    page = _FakePage(body="Action Blocked. Your account has been locked due to unusual activity.")
    logs = []
    reason = fb_stealth_guard.guard_page(page, api_base="", job="fb_group_harvester", log_fn=logs.append)
    assert reason is not None and reason.startswith("text:")
    assert _isolate.flag_file.exists()
    assert alerts == []
    assert any("[STEALTH_GUARD]" in line for line in logs)


def test_guard_page_kill_switch_disables_guard(monkeypatch, _isolate):
    monkeypatch.setenv("FREIGHT_FB_STEALTH_GUARD", "0")
    monkeypatch.setattr(
        fb_stealth_guard,
        "send_telegram_alert",
        lambda *a, **k: pytest.fail("Telegram must not be called when guard is disabled"),
    )
    page = _FakePage(url="https://www.facebook.com/checkpoint/?next=1")
    assert fb_stealth_guard.guard_page(page, api_base="http://127.0.0.1:8000", job="fb_auto_chatter") is None
    assert not _isolate.flag_file.exists()
    assert not _isolate.state_file.exists()


def test_pause_flag_causes_facebook_channel_skip(monkeypatch, _isolate):
    monkeypatch.setattr(
        fb_stealth_guard,
        "send_telegram_alert",
        lambda *a, **k: None,
    )
    fb_stealth_guard.guard_page(
        _FakePage(url="https://www.facebook.com/checkpoint/?next=1"),
        api_base="",
        job="fb_group_harvester",
    )
    assert _isolate.flag_file.exists()
    paused, src = fb_safety.is_automation_paused(
        api_base=None,
        flag_path=_isolate.flag_file.parent / "automation_paused.flag",
        channel="facebook",
    )
    assert paused is True and src == "local_fb_pause_flag"
    # Non-Facebook channels are unaffected by the FB pause flag.
    paused_ali, _ = fb_safety.is_automation_paused(
        api_base=None,
        flag_path=_isolate.flag_file.parent / "automation_paused.flag",
        channel="alibaba",
    )
    assert paused_ali is False


def test_cooldown_schedule_clamps():
    assert fb_stealth_guard.cooldown_hours_for_strike(1) == 1
    assert fb_stealth_guard.cooldown_hours_for_strike(2) == 4
    assert fb_stealth_guard.cooldown_hours_for_strike(3) == 12
    assert fb_stealth_guard.cooldown_hours_for_strike(99) == 12
