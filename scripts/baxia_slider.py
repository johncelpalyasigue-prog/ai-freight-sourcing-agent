"""
Local human-style solver for Alibaba's Baxia / NC "slide to verify" punish gate.

The gate is the `_____tmd_____/punish` page (or a widget embedded in it) that shows
"Please drag the slider to verify" with `#nc_1_n1z` knob on an `#nc_1_n1t` track.
Passing does not require 2Captcha: the server accepts a human-like slide and issues
a fresh non-empty `x5sec` clearance cookie. A rejected slide issues no new cookie,
so success is verified ONLY by a new `x5sec` value plus the gate actually leaving
the page.

Motion rules that matter (measured against live Alibaba pages):
- the pointer must approach the knob from lower-left (15-30 px left, 8-22 px below)
  over 6-12 steps, never teleport onto it;
- press, hold briefly, drag fast with an ease-out power curve (18-35 steps, 4-15 ms
  each) to an overshoot of 2-15% past the track end;
- pull back slowly (6-12 steps, 50-150 ms each) to the exact release point, pause,
  then release;
- on rejection use the widget's own refresh control (do not reload, which opens a
  new server-side challenge session) and wait for the knob to reset to origin;
- success is judged ONLY by a new, non-empty `x5sec` cookie issued after the drag;
  page text/URL alone proves nothing (a failed page can still navigate away).

Coordinates come from Playwright bounding boxes (main-frame viewport space), so the
widget is handled whether it renders in the main frame or a child iframe.
"""
from __future__ import annotations

import math
import random
import time
from typing import Any, Callable

from alibaba_ip_safety import classify_alibaba_gate_signal

KNOB_SELECTOR = "#nc_1_n1z"
TRACK_SELECTOR = "#nc_1_n1t"
RETRY_SELECTORS = ("#nc_1_refresh1", "#nc_1_refresh2", ".nc_iconfont.btn_refresh", ".errloading")
CLEARANCE_COOKIE = "x5sec"

MAX_ATTEMPTS = 3
APPEAR_TIMEOUT_SEC = 12.0
RESULT_TIMEOUT_SEC = 8.0
RETRY_STATE_TIMEOUT_SEC = 5.0
CLEAR_TIMEOUT_SEC = 12.0
POLL_STEP_SEC = 0.25
MAX_FRAMES = 12
WIDGET_LOADING_TIMEOUT_SEC = 8.0
WIDGET_LOADING_MARKERS = ("loading", "加载中", "載入中")
WIDGET_CONTAINER_SELECTORS = ("#nc_1_wrapper", ".nc-container", ".nc_wrapper", "#nc_1_n1t")
MAX_RELOADS_WHEN_STUCK = 1
NETWORK_ERROR_MARKERS = (
    "chrome-error://",
    "err_connection",
    "err_name_not_resolved",
    "err_failed",
    "err_timed_out",
    "err_internet_disconnected",
    "err_proxy_connection_failed",
    "this site can't be reached",
    "this site can\u2019t be reached",
    "no internet",
)


def _log(log_fn: Callable[[str], None] | None, msg: str) -> None:
    if not log_fn:
        return
    try:
        log_fn(msg)
    except Exception:
        pass


def plan_drag_geometry(knob: dict[str, float], track: dict[str, float], rng: random.Random | None = None) -> dict[str, Any]:
    """Builds the press/overshoot/release points and per-phase timing for one slide."""
    r = rng or random
    kx, ky, kw, kh = float(knob["x"]), float(knob["y"]), float(knob["width"]), float(knob["height"])
    tx, tw = float(track["x"]), float(track["width"])
    press_x = kx + kw / 2.0
    press_y = ky + kh / 2.0
    # Travel needed to put the knob's right edge on the track's right edge (S = track.w - knob.w).
    travel = max(40.0, (tx + tw) - (kx + kw))
    ratio = r.uniform(1.02, 1.15)
    return {
        "start": {"x": press_x - r.uniform(15.0, 30.0), "y": press_y + r.uniform(8.0, 22.0)},
        "press": {"x": press_x, "y": press_y},
        "travel": travel,
        "ratio": ratio,
        "overshoot": {"x": press_x + travel * ratio, "y": press_y + r.uniform(-1.5, 2.5)},
        "release": {"x": press_x + travel, "y": press_y + r.uniform(-0.6, 0.6)},
        "approach_steps": r.randint(6, 12),
        "approach_first_ms": r.uniform(50, 300),
        "approach_step_ms": (30.0, 180.0),
        "hover_skip": r.random() < 0.25,
        "hover_ms": r.uniform(50, 150),
        "pre_press_ms": r.uniform(80, 200),
        "hold_ms": r.uniform(80, 200),
        "drag_steps": r.randint(18, 35),
        "drag_step_ms": (4.0, 15.0),
        "drag_accel": r.uniform(1.3, 2.2),
        "drag_y_jitter": r.uniform(1.0, 3.5),
        "pullback_steps": r.randint(6, 12),
        "pullback_step_ms": (50.0, 150.0),
        "pre_release_ms": r.uniform(20, 80),
    }


def _box_of(frame: Any, selector: str) -> dict[str, float] | None:
    try:
        box = frame.locator(selector).first.bounding_box(timeout=150)
    except Exception:
        return None
    if not isinstance(box, dict):
        return None
    if float(box.get("width") or 0) < 5 or float(box.get("height") or 0) < 5:
        return None
    return box


def find_slider(page: Any) -> tuple[Any, dict[str, float], dict[str, float]] | None:
    """Returns (frame, knob_box, track_box) for the NC widget in any frame."""
    try:
        frames = list(page.frames)[:MAX_FRAMES]
    except Exception:
        return None
    for frame in frames:
        knob = _box_of(frame, KNOB_SELECTOR)
        if not knob:
            continue
        track = _box_of(frame, TRACK_SELECTOR)
        if not track or float(track.get("width") or 0) <= float(knob.get("width") or 0) + 10:
            continue
        return frame, knob, track
    return None


def _wait_for_slider(page: Any, timeout_sec: float) -> tuple[Any, dict[str, float], dict[str, float]] | None:
    deadline = time.monotonic() + max(0.2, timeout_sec)
    while time.monotonic() < deadline:
        found = find_slider(page)
        if found:
            return found
        time.sleep(POLL_STEP_SEC)
    return None


def _clearance(page: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        cookies = page.context.cookies()
    except Exception:
        return out
    for cookie in cookies or []:
        if cookie.get("name") == CLEARANCE_COOKIE:
            value = str(cookie.get("value") or "")
            if value:
                out[f"{cookie.get('domain') or ''}|{cookie.get('path') or ''}"] = value
    return out


def issued_new_clearance(before: dict[str, str], after: dict[str, str]) -> bool:
    """True when a new/changed non-empty x5sec cookie appeared."""
    for key, value in after.items():
        if value and before.get(key) != value:
            return True
    return False


def _gate_still_up(page: Any) -> bool:
    try:
        snap = page.evaluate(
            "() => ({ url: location.href || '', text: (document.body ? document.body.innerText : '').slice(0, 2000) })"
        ) or {}
    except Exception:
        return True
    url = str(snap.get("url") or "")
    text = str(snap.get("text") or "")
    return bool(classify_alibaba_gate_signal(url, text))


def _page_network_error(page: Any) -> tuple[bool, str]:
    """Detects a Chrome network error page (blocked IPv4/proxy/CDN) instead of a live gate."""
    try:
        snap = page.evaluate(
            "() => ({ url: location.href || '', text: ((document.body ? document.body.innerText : '') || '').slice(0, 3000) })"
        ) or {}
    except Exception:
        return False, ""
    url = str(snap.get("url") or "")
    text = str(snap.get("text") or "")
    low_u, low_t = url.lower(), text.lower()
    if low_u.startswith("chrome-error://"):
        return True, url[:80]
    for marker in NETWORK_ERROR_MARKERS:
        if marker in low_u or marker in low_t:
            return True, marker
    try:
        if page.evaluate("() => (typeof navigator !== 'undefined' && navigator.onLine === false)"):
            return True, "navigator.onLine=false"
    except Exception:
        pass
    return False, ""


def _widget_loading(frame: Any) -> bool:
    """True while the NC widget shows its Loading placeholder (JS/assets not initialised)."""
    for sel in WIDGET_CONTAINER_SELECTORS:
        try:
            loc = frame.locator(sel).first
            if loc.count() <= 0:
                continue
            text = str(loc.inner_text(timeout=300) or "").strip().lower()
            if text and any(marker in text for marker in WIDGET_LOADING_MARKERS):
                return True
        except Exception:
            continue
    return False


def _wait_widget_ready(page: Any, frame: Any, timeout_sec: float | None = None) -> bool:
    limit = WIDGET_LOADING_TIMEOUT_SEC if timeout_sec is None else float(timeout_sec)
    deadline = time.monotonic() + max(0.05, limit)
    while True:
        if not _widget_loading(frame):
            return True
        if time.monotonic() >= deadline:
            return False
        _sleep_ms(page, 250)


def _reload_page(page: Any, log_fn: Callable[[str], None] | None, reason: str) -> bool:
    try:
        page.reload(wait_until="domcontentloaded", timeout=20000)
        return True
    except Exception as exc:
        first_line = str(exc).splitlines()[0][:140] if str(exc) else type(exc).__name__
        _log(log_fn, f"Slider: reload failed ({reason}: {first_line}) - network is not healthy.")
        return False


def _sleep_ms(page: Any, ms: float) -> None:
    try:
        page.wait_for_timeout(max(1.0, ms))
    except Exception:
        time.sleep(max(0.001, ms / 1000.0))


def _approach_and_drag(page: Any, plan: dict[str, Any], rng: random.Random) -> None:
    mouse = page.mouse
    start, press = plan["start"], plan["press"]
    overshoot, release = plan["overshoot"], plan["release"]

    # 1. Pointer comes in from lower-left and walks to the knob centre (never teleports).
    mouse.move(start["x"], start["y"])
    _sleep_ms(page, plan["approach_first_ms"])
    a_steps = int(plan["approach_steps"])
    a_lo, a_hi = plan["approach_step_ms"]
    for i in range(1, a_steps + 1):
        t = i / a_steps
        x = start["x"] + (press["x"] - start["x"]) * t
        y = start["y"] + (press["y"] - start["y"]) * t
        mouse.move(x, y)
        _sleep_ms(page, rng.uniform(a_lo, a_hi))

    if not plan["hover_skip"]:
        _sleep_ms(page, plan["hover_ms"])
    _sleep_ms(page, plan["pre_press_ms"])
    mouse.down()
    try:
        _sleep_ms(page, plan["hold_ms"])

        # 2. Ease-out power drag to an overshoot past the track end.
        d_steps = int(plan["drag_steps"])
        d_lo, d_hi = plan["drag_step_ms"]
        accel = float(plan["drag_accel"])
        y_jit = float(plan["drag_y_jitter"])
        cx, cy = press["x"], press["y"]
        span = overshoot["x"] - cx
        for i in range(1, d_steps + 1):
            p = i / d_steps
            ease = 1.0 - math.pow(1.0 - p, accel)
            x = cx + span * ease
            y = cy + math.sin(p * math.pi * 2.0) * y_jit * (1.0 - p * 0.6)
            mouse.move(x, y)
            _sleep_ms(page, rng.uniform(d_lo, d_hi))

        # 3. Slow corrective pull-back from the overshoot to the exact release point.
        b_steps = int(plan["pullback_steps"])
        b_lo, b_hi = plan["pullback_step_ms"]
        over_x, exact_x = overshoot["x"], release["x"]
        for i in range(1, b_steps + 1):
            t = i / b_steps
            x = over_x + (exact_x - over_x) * t
            y = cy + rng.uniform(-1.0, 1.0)
            mouse.move(x, y)
            _sleep_ms(page, rng.uniform(b_lo, b_hi))

        _sleep_ms(page, plan["pre_release_ms"])
    finally:
        mouse.up()


def _wait_result(page: Any, before: dict[str, str], timeout_sec: float) -> bool:
    deadline = time.monotonic() + max(0.5, timeout_sec)
    while time.monotonic() < deadline:
        if issued_new_clearance(before, _clearance(page)):
            return True
        time.sleep(POLL_STEP_SEC)
    return issued_new_clearance(before, _clearance(page))


def _click_retry(page: Any, home_x: float) -> bool:
    """Uses the widget's own refresh control; waits for the knob to reset home."""
    try:
        frames = list(page.frames)[:MAX_FRAMES]
    except Exception:
        return False
    for sel in RETRY_SELECTORS:
        clicked = False
        for frame in frames:
            try:
                loc = frame.locator(sel).first
                if loc.count() <= 0:
                    continue
                box = loc.bounding_box(timeout=300)
                if not box:
                    loc.click(timeout=800)
                else:
                    mouse = page.mouse
                    cx = float(box["x"]) + float(box["width"]) / 2.0
                    cy = float(box["y"]) + float(box["height"]) / 2.0
                    mouse.move(cx - 8.0, cy + 5.0)
                    _sleep_ms(page, random.uniform(60, 120))
                    mouse.move(cx, cy)
                    _sleep_ms(page, random.uniform(40, 80))
                    mouse.down()
                    _sleep_ms(page, random.uniform(40, 80))
                    mouse.up()
                clicked = True
                break
            except Exception:
                continue
        if not clicked:
            continue
        deadline = time.monotonic() + RETRY_STATE_TIMEOUT_SEC
        while time.monotonic() < deadline:
            found = find_slider(page)
            if found and abs(float(found[1]["x"]) - home_x) <= 3.0:
                return True
            time.sleep(POLL_STEP_SEC)
        return False
    return False


def solve_baxia_slider(
    page: Any,
    *,
    timeout_sec: float = 30.0,
    log_fn: Callable[[str], None] | None = None,
) -> bool:
    """Drags the Baxia NC slider like a human. True only on fresh x5sec + cleared gate."""
    started = time.monotonic()
    deadline = started + max(5.0, float(timeout_sec))
    net_err, net_detail = _page_network_error(page)
    if net_err:
        _log(
            log_fn,
            f"Slider: page is on a network error ({net_detail}) - widget JS/assets cannot load; "
            f"fix proxy/VPN/route before retrying. Not dragging.",
        )
        return False
    first = _wait_for_slider(page, min(APPEAR_TIMEOUT_SEC, max(1.0, deadline - time.monotonic())))
    if not first:
        _log(log_fn, "Slider: NC slider widget never appeared (page blocked or gate not rendered).")
        return False
    reloads_left = MAX_RELOADS_WHEN_STUCK
    if not _wait_widget_ready(page, first[0]):
        if reloads_left > 0:
            reloads_left -= 1
            _log(log_fn, "Slider: NC widget stuck at Loading (JS/assets not loaded) - reloading once ...")
            if not _reload_page(page, log_fn, "stuck loading"):
                return False
            first = _wait_for_slider(page, APPEAR_TIMEOUT_SEC)
            if not first:
                _log(log_fn, "Slider: NC widget did not return after reload - aborting.")
                return False
        if not _wait_widget_ready(page, first[0], timeout_sec=min(4.0, WIDGET_LOADING_TIMEOUT_SEC)):
            _log(
                log_fn,
                "Slider: NC widget still stuck at Loading after reload (CDN/JS blocked by network) - aborting.",
            )
            return False
    frame, knob, _track = first
    home_x = float(knob["x"])
    before = _clearance(page)
    rng = random.Random()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        if time.monotonic() >= deadline:
            break
        found = find_slider(page)
        if not found:
            _log(log_fn, "Slider: NC widget disappeared before drag — leaving gate path.")
            return False
        frame, knob, track = found
        plan = plan_drag_geometry(knob, track, rng)
        _log(
            log_fn,
            f"Slider: attempt {attempt}/{MAX_ATTEMPTS} — dragging {plan['travel']:.0f}px "
            f"(overshoot {plan['overshoot']['x'] - plan['release']['x']:.1f}px) ...",
        )
        try:
            _approach_and_drag(page, plan, rng)
        except Exception as exc:
            _log(log_fn, f"Slider: drag failed ({exc}) — trying refresh.")
            if attempt < MAX_ATTEMPTS and _click_retry(page, home_x):
                continue
            break

        result_window = min(RESULT_TIMEOUT_SEC, max(0.8, deadline - time.monotonic()))
        if _wait_result(page, before, result_window):
            # A fresh non-empty x5sec IS the clearance. Wait for the punish page to leave;
            # if the document has not navigated yet, one reload applies the cookie.
            clear_deadline = min(deadline, time.monotonic() + CLEAR_TIMEOUT_SEC)
            while time.monotonic() < clear_deadline:
                if not _gate_still_up(page):
                    _log(
                        log_fn,
                        f"Slider: passed on attempt {attempt} in {time.monotonic() - started:.1f}s "
                        f"(fresh {CLEARANCE_COOKIE}, gate cleared).",
                    )
                    return True
                time.sleep(POLL_STEP_SEC)
            _log(
                log_fn,
                f"Slider: fresh {CLEARANCE_COOKIE} issued on attempt {attempt} in {time.monotonic() - started:.1f}s "
                f"— punish page still up, reloading once to apply clearance.",
            )
            try:
                page.reload(wait_until="domcontentloaded", timeout=20000)
            except Exception:
                time.sleep(POLL_STEP_SEC)
            end = time.monotonic() + 8.0
            while time.monotonic() < end:
                if not _gate_still_up(page):
                    _log(log_fn, f"Slider: gate cleared after reload ({time.monotonic() - started:.1f}s total).")
                    break
                time.sleep(POLL_STEP_SEC)
            return True

        _log(log_fn, f"Slider: attempt {attempt} rejected (no new {CLEARANCE_COOKIE}).")
        if attempt >= MAX_ATTEMPTS:
            break
        if _click_retry(page, home_x):
            continue
        net_err, net_detail = _page_network_error(page)
        if net_err:
            _log(log_fn, f"Slider: page dropped into network error ({net_detail}) after rejection - aborting.")
            break
        if reloads_left > 0 and not _widget_loading(frame):
            reloads_left -= 1
            _log(log_fn, "Slider: no refresh control available - reloading page once and waiting for a ready widget ...")
            if not _reload_page(page, log_fn, "missing refresh control"):
                break
            again = _wait_for_slider(page, APPEAR_TIMEOUT_SEC)
            if not again:
                _log(log_fn, "Slider: NC widget did not return after reload - aborting.")
                break
            if not _wait_widget_ready(page, again[0]):
                _log(log_fn, "Slider: widget still stuck at Loading after reload (CDN/JS blocked) - aborting.")
                break
            before = _clearance(page)
            continue
        _log(log_fn, "Slider: no refresh control available.")
        break
    return False
