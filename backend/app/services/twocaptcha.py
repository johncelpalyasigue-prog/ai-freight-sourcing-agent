"""Async 2Captcha API v2 client (https://2captcha.com/api-docs).

All requests go to the JSON API host (api.2captcha.com) with the client key in the
request body. The key lives only in AppSettings/env; automation scripts never see it
and talk to the backend through /api/twocaptcha/solve instead.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.models import AppSettings

TWOCAPTCHA_API_BASE = "https://api.2captcha.com"
REQUEST_TIMEOUT_SEC = 30.0
POLL_INTERVAL_SEC = 5.0
MAX_SOLVE_WAIT_SEC = 180.0
MIN_SOLVE_WAIT_SEC = 10.0
MAX_SOLVE_WAIT_CAP_SEC = 240.0

# 2Captcha error codes -> short labels (full table: https://2captcha.com/api-docs/error-codes)
_ERROR_HINTS: dict[int, str] = {
    1: "invalid API key",
    2: "no slot available / bid too low",
    10: "zero balance",
    11: "IP not allowed on this key",
    12: "captcha unsolvable",
    13: "bad duplicates",
    14: "no such method",
    15: "image type not supported",
    16: "no such captcha id",
    21: "IP blocked",
    22: "task missing",
    23: "task type not supported",
    31: "invalid reCAPTCHA sitekey",
    55: "account suspended",
    110: "bad task parameters",
    115: "bad image instructions",
    130: "bad proxy",
}


class TwoCaptchaError(RuntimeError):
    """Raised when the 2Captcha API rejects a request or returns errorId != 0."""

    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        error_code: str = "",
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.error_code = error_code
        self.http_status = http_status


def _format_api_error(data: dict[str, Any], http_status: int | None = None) -> TwoCaptchaError:
    code = data.get("errorId")
    try:
        code_int = int(code) if code is not None else None
    except (TypeError, ValueError):
        code_int = None
    error_code = str(data.get("errorCode") or "").strip()
    description = str(data.get("errorDescription") or "").strip()
    hint = _ERROR_HINTS.get(code_int or -1, "")
    parts = [p for p in (f"2Captcha error {code_int}" if code_int is not None else "2Captcha error", error_code, description, hint) if p]
    return TwoCaptchaError(": ".join(parts), code=code_int, error_code=error_code, http_status=http_status)


def _api_key_from_settings(settings: AppSettings) -> str:
    return (getattr(settings, "twocaptcha_api_key", "") or "").strip()


def is_twocaptcha_configured(settings: AppSettings) -> bool:
    return bool(_api_key_from_settings(settings)) and bool(getattr(settings, "twocaptcha_enabled", True))


async def _call(
    method: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    key = (api_key or "").strip()
    if not key:
        raise TwoCaptchaError("2Captcha API key is empty", code=None, error_code="EMPTY_KEY")
    body = {"clientKey": key, **(payload or {})}
    url = f"{TWOCAPTCHA_API_BASE}/{method}"
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SEC, trust_env=False)
    try:
        try:
            resp = await client.post(url, json=body)
        except httpx.HTTPError as exc:
            raise TwoCaptchaError(f"2Captcha request failed ({method}): {exc}", error_code="HTTP_ERROR") from exc
        if resp.status_code != 200:
            raise TwoCaptchaError(
                f"2Captcha HTTP {resp.status_code} on {method}",
                http_status=resp.status_code,
                error_code="HTTP_STATUS",
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise TwoCaptchaError(f"2Captcha returned non-JSON on {method}", http_status=resp.status_code) from exc
        if not isinstance(data, dict):
            raise TwoCaptchaError(f"2Captcha returned unexpected payload on {method}")
        error_id = data.get("errorId")
        if error_id not in (0, "0", None):
            raise _format_api_error(data, http_status=resp.status_code)
        return data
    finally:
        if owns_client:
            await client.aclose()


async def get_balance(api_key: str, *, http_client: httpx.AsyncClient | None = None) -> float:
    """Returns the account balance in USD."""
    data = await _call("getBalance", api_key, {}, http_client=http_client)
    try:
        return float(data.get("balance", 0.0))
    except (TypeError, ValueError) as exc:
        raise TwoCaptchaError("2Captcha getBalance returned a non-numeric balance") from exc


async def create_task(
    api_key: str,
    task: dict[str, Any],
    *,
    http_client: httpx.AsyncClient | None = None,
) -> int | str:
    """Creates a 2Captcha task and returns its taskId."""
    if not isinstance(task, dict):
        raise TwoCaptchaError("task must be an object", code=110, error_code="ERROR_BAD_PARAMETERS")
    task_type = str(task.get("type") or "").strip()
    if not task_type:
        raise TwoCaptchaError("task.type is required", code=110, error_code="ERROR_BAD_PARAMETERS")
    data = await _call("createTask", api_key, {"task": task}, http_client=http_client)
    task_id = data.get("taskId")
    if task_id is None:
        raise TwoCaptchaError("2Captcha createTask returned no taskId")
    return task_id


async def get_task_result(
    api_key: str,
    task_id: int | str,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Returns a task result: status is 'processing' or 'ready' with solution."""
    return await _call("getTaskResult", api_key, {"taskId": task_id}, http_client=http_client)


async def solve_task(
    api_key: str,
    task: dict[str, Any],
    *,
    max_wait_sec: float = MAX_SOLVE_WAIT_SEC,
    poll_interval_sec: float = POLL_INTERVAL_SEC,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Creates a task and polls until ready, returning the solution object.

    The wait is bounded by max_wait_sec (clamped to MIN..MAX); polling never busy-spins.
    """
    wait = max(MIN_SOLVE_WAIT_SEC, min(float(max_wait_sec or MAX_SOLVE_WAIT_SEC), MAX_SOLVE_WAIT_CAP_SEC))
    poll = max(1.0, float(poll_interval_sec or POLL_INTERVAL_SEC))
    task_id = await create_task(api_key, task, http_client=http_client)
    deadline = time.monotonic() + wait
    while True:
        result = await get_task_result(api_key, task_id, http_client=http_client)
        status = str(result.get("status") or "").lower()
        if status == "ready":
            solution = result.get("solution")
            if not isinstance(solution, dict):
                raise TwoCaptchaError("2Captcha returned ready with no solution object")
            return solution
        if status != "processing":
            raise TwoCaptchaError(f"2Captcha returned unexpected task status: {status or '<empty>'}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TwoCaptchaError(
                f"2Captcha task {task_id} not solved within {wait:.0f}s",
                error_code="TIMEOUT",
            )
        await asyncio.sleep(min(poll, remaining))


async def test_twocaptcha_connection(settings: AppSettings) -> dict[str, Any]:
    """Settings-page probe: validates the key with getBalance and returns the USD balance."""
    key = _api_key_from_settings(settings)
    if not key:
        return {"ok": False, "balance": None, "error": "2Captcha API key is empty"}
    try:
        balance = await get_balance(key)
    except TwoCaptchaError as exc:
        return {"ok": False, "balance": None, "error": str(exc)}
    return {"ok": True, "balance": round(balance, 4), "error": None}
