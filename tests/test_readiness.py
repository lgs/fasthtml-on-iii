"""Readiness must prove ownership through HTTP and fail closed."""
import asyncio
from functools import wraps
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from main import Transport


def run_async(function):
    @wraps(function)
    def run(*args, **kwargs):
        return asyncio.run(function(*args, **kwargs))
    return run


@run_async
@pytest.mark.parametrize("token_matches,connected,local_status,expected", [
    (True, True, 200, True), (False, True, 200, False),
    (True, False, 200, False), (True, True, 503, False),
])
@pytest.mark.parametrize("auth_ready", [None, True, False])
async def test_readiness_verifies_http_owner_and_local_app(token_matches, connected, local_status, expected, auth_ready, monkeypatch):
    monkeypatch.setenv("HTTP_EDGE_URL", "http://platform.test:3111/")
    monkeypatch.setenv("DOMAIN_DB_DIALECT", "sqlite" if auth_ready is None else "postgres")
    engine = SimpleNamespace(connected=connected, call=AsyncMock(return_value={"ready": auth_ready}))
    transport = Transport(engine=engine)
    transport.started = True
    def edge(request):
        assert str(request.url) == "http://platform.test:3111/healthz"
        return httpx.Response(200, headers={"x-taskflow-probe": transport.probe_token if token_matches else "other-owner"})
    local = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(local_status)))
    probe = httpx.AsyncClient(transport=httpx.MockTransport(edge))
    transport.client = local
    async def end_iteration(seconds):
        raise asyncio.CancelledError
    try:
        with patch("main.httpx.AsyncClient", return_value=probe), patch("main.asyncio.sleep", side_effect=end_iteration):
            with pytest.raises(asyncio.CancelledError):
                await transport.verify_bindings()
        assert transport.readiness()["ready"] is (expected and auth_ready is not False)
        if expected and auth_ready is not None:
            engine.call.assert_awaited_once_with("auth::ready", {}, timeout_ms=3000)
        else:
            engine.call.assert_not_awaited()
        transport.engine.connected = False
        assert transport.readiness()["ready"] is False
    finally:
        await local.aclose()


@run_async
async def test_failed_probe_clears_previous_readiness():
    transport = Transport(engine=SimpleNamespace(connected=True))
    transport.started = True
    transport.bindings_verified = True
    def unavailable(request):
        raise httpx.ConnectError("unavailable")
    probe = httpx.AsyncClient(transport=httpx.MockTransport(unavailable))
    async def end_iteration(seconds):
        raise asyncio.CancelledError
    with patch("main.httpx.AsyncClient", return_value=probe), patch("main.asyncio.sleep", side_effect=end_iteration):
        with pytest.raises(asyncio.CancelledError):
            await transport.verify_bindings()
    assert transport.readiness()["ready"] is False


@run_async
async def test_probe_rejects_embedded_credentials_without_logging_them(monkeypatch, caplog):
    monkeypatch.setenv("HTTP_EDGE_URL", "http://user:private-test-value@example.test:3111")
    transport = Transport(engine=SimpleNamespace(connected=True))
    transport.started = True
    with patch("main.httpx.AsyncClient") as client:
        await transport.verify_bindings()
        client.assert_not_called()
    assert transport.readiness()["ready"] is False
    assert "HTTP_EDGE_URL must be an HTTP(S) base URL" in caplog.text
    assert "private-test-value" not in caplog.text


def test_production_requires_secret_and_secure_cookies(monkeypatch):
    from app import session_settings
    monkeypatch.setenv("WEBUI_OFFLINE", "0")
    monkeypatch.setenv("TASKFLOW_ENV", "production")
    monkeypatch.delenv("TASKFLOW_SESSION_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="at least 32"):
        session_settings()
    monkeypatch.setenv("TASKFLOW_SESSION_SECRET", "x" * 32)
    assert session_settings()["sess_https_only"] is True


def test_deployment_readiness_requires_fresh_supervisor_heartbeat(monkeypatch, tmp_path):
    import os
    import time
    transport = Transport(engine=SimpleNamespace(connected=True))
    transport.started = True
    transport.bindings_verified = True
    marker = tmp_path / 'deployment-ready'
    monkeypatch.setenv('TASKFLOW_DEPLOYMENT_READY_FILE', str(marker))
    assert transport.readiness()['ready'] is False
    marker.touch()
    assert transport.readiness()['ready'] is True
    stale = time.time() - 30
    os.utime(marker, (stale, stale))
    assert transport.readiness()['ready'] is False
    monkeypatch.delenv('TASKFLOW_DEPLOYMENT_READY_FILE')
    assert transport.readiness()['ready'] is True
