from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import twocaptcha  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402


def _mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=5.0)


@pytest.mark.asyncio
async def test_get_balance_success_and_invalid_key():
    seen = []

    async def ok_handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"errorId": 0, "balance": 1.23456})

    async with _mock_client(ok_handler) as client:
        bal = await twocaptcha.get_balance("test-key", http_client=client)
    assert bal == pytest.approx(1.23456)
    assert seen[0][0] == "https://api.2captcha.com/getBalance"
    assert seen[0][1] == {"clientKey": "test-key"}

    async def bad_key_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "errorId": 1,
                "errorCode": "ERROR_WRONG_USER_KEY",
                "errorDescription": "You've provided incorrect value for parameter clientKey",
            },
        )

    async with _mock_client(bad_key_handler) as client:
        with pytest.raises(twocaptcha.TwoCaptchaError) as excinfo:
            await twocaptcha.get_balance("bad-key", http_client=client)
    err = excinfo.value
    assert err.code == 1
    assert err.error_code == "ERROR_WRONG_USER_KEY"
    assert "invalid API key" in str(err)


@pytest.mark.asyncio
async def test_solve_task_polls_processing_then_returns_solution():
    calls: list[tuple[str, dict]] = []
    result_calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal result_calls
        payload = json.loads(request.content)
        method = request.url.path.strip("/")
        calls.append((method, payload))
        if method == "createTask":
            assert payload["clientKey"] == "k"
            assert payload["task"]["type"] == "AlibabaTaskProxyless"
            return httpx.Response(200, json={"errorId": 0, "taskId": 777})
        if method == "getTaskResult":
            result_calls += 1
            if result_calls == 1:
                return httpx.Response(200, json={"errorId": 0, "status": "processing"})
            return httpx.Response(
                200,
                json={
                    "errorId": 0,
                    "status": "ready",
                    "solution": {"data": {"tokens": '{"sceneId":"s","certifyId":"c"}'}},
                },
            )
        raise AssertionError(f"unexpected method {method}")

    task = {"type": "AlibabaTaskProxyless", "websiteURL": "https://www.alibaba.com/", "sceneId": "s", "prefix": "p"}
    async with _mock_client(handler) as client:
        solution = await twocaptcha.solve_task("k", task, max_wait_sec=10, poll_interval_sec=1.0, http_client=client)

    assert solution == {"data": {"tokens": '{"sceneId":"s","certifyId":"c"}'}}
    assert [m for m, _ in calls] == ["createTask", "getTaskResult", "getTaskResult"]
    assert calls[1][1] == {"clientKey": "k", "taskId": 777}


@pytest.mark.asyncio
async def test_solve_task_times_out_bounded(monkeypatch):
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("createTask"):
            return httpx.Response(200, json={"errorId": 0, "taskId": 5})
        return httpx.Response(200, json={"errorId": 0, "status": "processing"})

    monkeypatch.setattr(twocaptcha, "MIN_SOLVE_WAIT_SEC", 0.05)
    async with _mock_client(handler) as client:
        with pytest.raises(twocaptcha.TwoCaptchaError) as excinfo:
            await twocaptcha.solve_task("k", {"type": "X"}, max_wait_sec=0.05, poll_interval_sec=1.0, http_client=client)
    assert excinfo.value.error_code == "TIMEOUT"


@pytest.mark.asyncio
async def test_create_task_rejects_missing_type_and_empty_key():
    with pytest.raises(twocaptcha.TwoCaptchaError):
        await twocaptcha.create_task("k", {"websiteURL": "https://x"})
    with pytest.raises(twocaptcha.TwoCaptchaError) as excinfo:
        await twocaptcha.create_task("   ", {"type": "AlibabaTaskProxyless"})
    assert excinfo.value.error_code == "EMPTY_KEY"


@pytest.mark.asyncio
async def test_test_twocaptcha_connection_states():
    empty = SimpleNamespace(twocaptcha_api_key="", twocaptcha_enabled=True)
    res_empty = await twocaptcha.test_twocaptcha_connection(empty)
    assert res_empty["ok"] is False and "empty" in res_empty["error"].lower()

    ok_settings = SimpleNamespace(twocaptcha_api_key="key", twocaptcha_enabled=True)
    with patch.object(twocaptcha, "get_balance", new=AsyncMock(return_value=2.5)):
        res_ok = await twocaptcha.test_twocaptcha_connection(ok_settings)
    assert res_ok == {"ok": True, "balance": 2.5, "error": None}

    with patch.object(
        twocaptcha,
        "get_balance",
        new=AsyncMock(side_effect=twocaptcha.TwoCaptchaError("2Captcha error 1: invalid API key", code=1)),
    ):
        res_err = await twocaptcha.test_twocaptcha_connection(ok_settings)
    assert res_err["ok"] is False and "invalid API key" in res_err["error"]


@pytest_asyncio.fixture
async def api_client(tmp_path):
    db_file = tmp_path / "test_twocaptcha.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        await get_or_create_settings(db)
        await get_or_create_active_campaign(db)

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_settings_expose_and_persist_twocaptcha_fields(api_client: AsyncClient):
    r = await api_client.get("/api/settings")
    assert r.status_code == 200
    body = r.json()
    assert "twocaptcha_api_key" in body
    assert body["twocaptcha_enabled"] is True

    patch_resp = await api_client.patch(
        "/api/settings",
        json={"twocaptcha_api_key": "abc123", "twocaptcha_enabled": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["twocaptcha_api_key"] == "abc123"
    assert patch_resp.json()["twocaptcha_enabled"] is False

    again = (await api_client.get("/api/settings")).json()
    assert again["twocaptcha_api_key"] == "abc123"
    assert again["twocaptcha_enabled"] is False


@pytest.mark.asyncio
async def test_solve_endpoint_disabled_when_no_key(api_client: AsyncClient):
    r = await api_client.post(
        "/api/twocaptcha/solve",
        json={"task": {"type": "AlibabaTaskProxyless", "websiteURL": "https://www.alibaba.com/", "sceneId": "s", "prefix": "p"}},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert body["disabled"] is True


@pytest.mark.asyncio
async def test_solve_endpoint_returns_solution_and_error(api_client: AsyncClient):
    await api_client.patch(
        "/api/settings",
        json={"twocaptcha_api_key": "live-key", "twocaptcha_enabled": True},
    )
    task = {"type": "AlibabaTaskProxyless", "websiteURL": "https://www.alibaba.com/", "sceneId": "s", "prefix": "p"}

    with patch("app.api.settings.solve_task", new=AsyncMock(return_value={"data": {"tokens": "{}"}})) as mock_solve:
        r = await api_client.post("/api/twocaptcha/solve", json={"task": task, "timeout_sec": 30})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "disabled": False, "solution": {"data": {"tokens": "{}"}}, "error": None}
    call_args = mock_solve.call_args
    assert call_args.args[0] == "live-key"
    assert call_args.args[1] == task
    assert call_args.kwargs["max_wait_sec"] == 30.0

    with patch(
        "app.api.settings.solve_task",
        new=AsyncMock(side_effect=twocaptcha.TwoCaptchaError("2Captcha error 10: zero balance", code=10, error_code="ERROR_ZERO_BALANCE")),
    ):
        r2 = await api_client.post("/api/twocaptcha/solve", json={"task": task})
    body2 = r2.json()
    assert body2["ok"] is False and body2["disabled"] is False
    assert body2["code"] == 10
    assert "zero balance" in body2["error"]


@pytest.mark.asyncio
async def test_test_twocaptcha_endpoint_uses_saved_key(api_client: AsyncClient):
    await api_client.patch("/api/settings", json={"twocaptcha_api_key": "saved-key"})
    with patch(
        "app.api.settings.test_twocaptcha_connection",
        new=AsyncMock(return_value={"ok": True, "balance": 3.1, "error": None}),
    ) as mock_test:
        r = await api_client.post("/api/settings/test-twocaptcha")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "balance": 3.1, "error": None}
    saved_settings = mock_test.call_args.args[0]
    assert saved_settings.twocaptcha_api_key == "saved-key"
