"""Unit tests for scripts/baxia_slider.py stuck-widget / network-error guards (no real browser)."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pytest  # noqa: E402

import baxia_slider  # noqa: E402


@pytest.fixture(autouse=True)
def _fast_loading_timeout(monkeypatch):
    monkeypatch.setattr(baxia_slider, "WIDGET_LOADING_TIMEOUT_SEC", 0.05)
    monkeypatch.setattr(baxia_slider, "APPEAR_TIMEOUT_SEC", 0.2)
    monkeypatch.setattr(baxia_slider, "RETRY_STATE_TIMEOUT_SEC", 0.05)
    monkeypatch.setattr(baxia_slider, "RESULT_TIMEOUT_SEC", 0.1)
    monkeypatch.setattr(baxia_slider, "CLEAR_TIMEOUT_SEC", 0.2)


class _FakeLocator:
    def __init__(self, frame: "_FakeFrame", selector: str):
        self._frame = frame
        self._selector = selector

    @property
    def first(self):
        return self

    def count(self) -> int:
        return 1 if (self._selector in self._frame.boxes or self._selector in self._frame.texts) else 0

    def bounding_box(self, timeout=None):
        return self._frame.boxes.get(self._selector)

    def inner_text(self, timeout=None) -> str:
        return self._frame.texts.get(self._selector, "")

    def click(self, timeout=None) -> None:
        self._frame.clicks.append(self._selector)


class _FakeFrame:
    def __init__(self, boxes: dict | None = None, texts: dict | None = None):
        self.boxes = dict(boxes or {})
        self.texts = dict(texts or {})
        self.clicks: list[str] = []

    def locator(self, selector: str) -> _FakeLocator:
        return _FakeLocator(self, selector)


class _FakeMouse:
    def __init__(self, page: "_FakePage"):
        self.page = page
        self.moves: list[tuple[float, float]] = []
        self.downs = 0
        self.ups = 0
        self._down = False

    def move(self, x: float, y: float) -> None:
        self.moves.append((x, y))

    def down(self) -> None:
        self.downs += 1
        self._down = True

    def up(self) -> None:
        self.ups += 1
        self._down = False
        if self.page.set_cookie_on_up and not self.page.cookies:
            # Simulate clearance cookie landing right after the release.
            self.page.cookies.append({"name": "x5sec", "value": "fresh-token", "domain": ".alibaba.com", "path": "/"})
            self.page.text = "Alibaba.com - global trade"
            self.page.url = "https://www.alibaba.com/trade/search?done=1"


class _FakeContext:
    def __init__(self, page: "_FakePage"):
        self.page = page

    def cookies(self):
        return list(self.page.cookies)


class _FakePage:
    def __init__(
        self,
        *,
        url: str = "https://www.alibaba.com/trade/search",
        text: str = "Please drag the slider to verify",
        boxes: dict | None = None,
        texts: dict | None = None,
        online: bool = True,
        set_cookie_on_up: bool = False,
        reload_result: str = "same",
    ):
        self.url = url
        self.text = text
        self.online = online
        self.set_cookie_on_up = set_cookie_on_up
        self.reload_result = reload_result
        self.frame = _FakeFrame(boxes=boxes, texts=texts)
        self.frames = [self.frame]
        self.mouse = _FakeMouse(self)
        self.context = _FakeContext(self)
        self.cookies: list[dict] = []
        self.reloads = 0
        self.waits: list[float] = []

    def evaluate(self, js: str, *_args):
        if "navigator.onLine" in js:
            return self.online is False
        if "location.href" in js and "document.body" in js:
            return {"url": self.url, "text": self.text}
        return None

    def wait_for_timeout(self, ms: float) -> None:
        self.waits.append(ms)

    def reload(self, wait_until=None, timeout=None) -> None:
        self.reloads += 1
        if self.reload_result == "network_error":
            raise RuntimeError("Page.reload: net::ERR_CONNECTION_TIMED_OUT at https://www.alibaba.com/")
        if self.reload_result == "ready":
            self.text = "Please drag the slider to verify"
            self.frame.texts = {}

    def locator(self, selector: str) -> _FakeLocator:
        return self.frame.locator(selector)


_KNOB_BOX = {"x": 100.0, "y": 60.0, "width": 32.0, "height": 32.0}
_TRACK_BOX = {"x": 100.0, "y": 50.0, "width": 300.0, "height": 24.0}
_BOXES = {"#nc_1_n1z": _KNOB_BOX, "#nc_1_n1t": _TRACK_BOX}


def test_network_error_page_aborts_without_dragging():
    page = _FakePage(
        url="chrome-error://chromewebdata/",
        text="This site can't be reached ERR_CONNECTION_TIMED_OUT",
    )
    logs: list[str] = []
    assert baxia_slider.solve_baxia_slider(page, timeout_sec=5.0, log_fn=logs.append) is False
    assert page.mouse.moves == [] and page.mouse.downs == 0
    assert any("network error" in line for line in logs)


def test_stuck_loading_widget_reloads_once_then_aborts():
    page = _FakePage(
        boxes=_BOXES,
        texts={"#nc_1_wrapper": "Loading..."},
        reload_result="same",
    )
    logs: list[str] = []
    assert baxia_slider.solve_baxia_slider(page, timeout_sec=20.0, log_fn=logs.append) is False
    assert page.reloads == 1
    assert page.mouse.downs == 0
    assert any("stuck at Loading" in line for line in logs)


def test_stuck_loading_aborts_immediately_when_reload_hits_network_error():
    page = _FakePage(
        boxes=_BOXES,
        texts={"#nc_1_wrapper": "Loading"},
        reload_result="network_error",
    )
    logs: list[str] = []
    assert baxia_slider.solve_baxia_slider(page, timeout_sec=20.0, log_fn=logs.append) is False
    assert page.reloads == 1
    assert page.mouse.downs == 0
    assert any("reload failed" in line for line in logs)


def test_ready_widget_still_solves_on_fresh_clearance_cookie():
    page = _FakePage(boxes=_BOXES, texts={}, set_cookie_on_up=True)
    logs: list[str] = []
    # _wait_result uses real time.sleep polling; cookie is set during the first drag's finally (mouse.up).
    assert baxia_slider.solve_baxia_slider(page, timeout_sec=10.0, log_fn=logs.append) is True
    assert page.mouse.downs == 1 and page.mouse.ups == 1
    assert page.mouse.moves  # approach + drag happened, no teleport-only
    assert any("passed on attempt 1" in line for line in logs)


def test_rejected_drag_without_refresh_control_reloads_once_and_retries():
    # No x5sec ever issued; no refresh control; reload returns a ready widget -> second drag still rejected -> exits cleanly.
    page = _FakePage(boxes=_BOXES, texts={}, set_cookie_on_up=False, reload_result="ready")
    logs: list[str] = []
    assert baxia_slider.solve_baxia_slider(page, timeout_sec=30.0, log_fn=logs.append) is False
    assert page.mouse.downs == 2
    assert page.reloads == 1
    assert any("no refresh control available" in line for line in logs)
