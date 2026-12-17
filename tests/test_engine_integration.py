"""Live engine integration tests for tenant boundaries and streams.

Selected explicitly with ``-m engine``. Every created row is removed in a
finally block so the suite is repeatable against a developer engine.

The domain workers resolve tenant and actor from an auth session: these tests
seed a tenant and user directly, then obtain a 64-hex session via
``auth::login`` and pass it as ``session_id`` to ``tasks::*`` / ``audit::*``.
"""
from __future__ import annotations

import hashlib
import base64
import json
import os
import re
import subprocess
import tempfile
import time
from uuid import uuid4

import pytest

III_URL = os.environ.get("III_URL", "ws://localhost:49134")
SSE_EDGE_URL = os.environ.get("TASKFLOW_BASE_URL", "http://127.0.0.1:3111")
SSE_ROUTE_PATH = os.environ.get("SSE_ROUTE_PATH", "/events-sse")

PASSWORD = "integration-test-passphrase"


def _probe():
    pytest.importorskip("iii")
    from iii import register_worker

    return register_worker(III_URL)


def _call(probe, function_id: str, payload: dict):
    return probe.call({"function_id": function_id, "payload": payload})


def _scrypt_hash(password: str) -> str:
    """Hash in the exact grammar auth::login verifies (see workers/auth)."""
    salt = os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1,
                         dklen=64, maxmem=32 * 1024 * 1024)
    return f"scrypt$16384$8$1${salt.hex()}${key.hex()}"


def _seed_tenant_user(probe, tenant_id: str, email: str) -> None:
    """Insert tenant + user rows directly; compose auth runs without demo provisioning."""
    result = _call(probe, "database::executeBatch", {"db": "primary", "statements": [
        {"sql": "INSERT INTO tenants (id, name) VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
         "params": [tenant_id, f"tenant-{tenant_id}"]},
        {"sql": ("INSERT INTO users (id, email, tenant_id, password_hash, created_at) "
                 "VALUES (?, ?, ?, ?, ?) ON CONFLICT (email) DO NOTHING"),
         "params": [str(uuid4()), email, tenant_id, _scrypt_hash(PASSWORD),
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())]},
    ]})
    if isinstance(result, dict) and result.get("ok") is False:
        raise RuntimeError(f"failed to seed {email}: {result}")


def _login(probe, email: str) -> str:
    result = _call(probe, "auth::login",
                   {"email": email, "password": PASSWORD, "client_ip": "127.0.0.1"})
    session_id = result["session_id"]
    assert re.fullmatch(r"[0-9a-f]{64}", session_id), f"unexpected session id: {session_id}"
    return session_id


def _cleanup_seed(probe, pairs) -> None:
    """Remove seeded tenant/user rows so runs stay repeatable."""
    for tenant_id, email in pairs:
        try:
            _call(probe, "database::executeBatch", {"db": "primary", "statements": [
                {"sql": "DELETE FROM users WHERE email = ?", "params": [email]},
                {"sql": "DELETE FROM tenants WHERE id = ?", "params": [tenant_id]},
            ]})
        except Exception:
            pass


def _logout(probe, session_id: str | None) -> None:
    if not session_id:
        return
    try:
        _call(probe, "auth::logout", {"session_id": session_id})
    except Exception:
        pass


@pytest.mark.engine
def test_tenant_isolation_direct_worker_contract():
    probe = _probe()
    tenant_a = f"tenant-a-{uuid4()}"
    tenant_b = f"tenant-b-{uuid4()}"
    user_a = f"it-a-{uuid4().hex[:8]}@integration.test"
    user_b = f"it-b-{uuid4().hex[:8]}@integration.test"
    session_a = session_b = None
    task_id = None
    task_version = 0
    try:
        _seed_tenant_user(probe, tenant_a, user_a)
        _seed_tenant_user(probe, tenant_b, user_b)
        session_a = _login(probe, user_a)
        session_b = _login(probe, user_b)

        created = _call(
            probe,
            "tasks::create",
            {"session_id": session_a, "title": "tenant A secret", "idempotency_key": str(uuid4())},
        )
        task_id = created["task"]["id"]
        task_version = created["task"]["version"]

        listed_b = _call(probe, "tasks::list", {"session_id": session_b, "q": "", "status": "all"})
        assert task_id not in {row["id"] for row in listed_b["tasks"]}

        for function_id in ("tasks::toggle", "tasks::delete_"):
            # guarded() surfaces DomainError as an error body, not a raise.
            denied_payload = {
                "session_id": session_b, "task_id": task_id,
                "expected_version": task_version, "command_id": str(uuid4()),
            }
            if function_id == "tasks::toggle":
                denied_payload["done"] = True
            denied = _call(probe, function_id, denied_payload)
            assert denied.get("ok") is False, f"{function_id} accepted cross-tenant access"
            assert denied["error"]["code"] == "NOT_FOUND"

        listed_a = _call(probe, "tasks::list", {"session_id": session_a, "q": "", "status": "all"})
        assert task_id in {row["id"] for row in listed_a["tasks"]}
    finally:
        if session_a and task_id:
            try:
                _call(probe, "tasks::delete_", {
                    "session_id": session_a, "task_id": task_id,
                    "expected_version": task_version, "command_id": str(uuid4()),
                })
            except Exception:
                pass
        _logout(probe, session_a)
        _logout(probe, session_b)
        _cleanup_seed(probe, ((tenant_a, user_a), (tenant_b, user_b)))
        probe.shutdown()


@pytest.mark.engine
def test_stream_publish_reaches_ui_bridge():
    # The ui worker in this checkout intentionally disables live streaming
    # (STREAMING_ENABLED = False) and registers no stream callback function,
    # so there is no bridge to exercise. Skip until streaming is re-enabled.
    pytest.skip("ui worker streaming is disabled in this checkout (STREAMING_ENABLED=False)")


@pytest.mark.engine
def test_repeated_toggles_and_delete_have_unique_durable_events():
    probe = _probe()
    tenant = f"tenant-events-{uuid4()}"
    user = f"it-e-{uuid4().hex[:8]}@integration.test"
    session = None
    task_id = None
    version = 0
    try:
        _seed_tenant_user(probe, tenant, user)
        session = _login(probe, user)

        created = _call(
            probe,
            "tasks::create",
            {"session_id": session, "title": "event regression", "idempotency_key": str(uuid4())},
        )
        task_id = created["task"]["id"]
        version = created["task"]["version"]

        # tasks::toggle is an explicit desired-state update: every call needs
        # the expected version and a unique command key.
        for _ in range(3):
            _call(probe, "tasks::toggle", {
                "session_id": session, "task_id": task_id, "done": version % 2 == 0,
                "expected_version": version, "command_id": str(uuid4()),
            })
            version += 1
        _call(probe, "tasks::delete_", {
            "session_id": session, "task_id": task_id,
            "expected_version": version, "command_id": str(uuid4()),
        })
        task_id = None

        events = []
        for _ in range(100):
            events = _call(probe, "audit::list", {"session_id": session, "limit": 20})["events"]
            actions = [row["action"] for row in events]
            if actions.count("updated") >= 3 and "deleted" in actions:
                break
            time.sleep(0.15)

        relevant = [row for row in events if row["action"] in {"updated", "deleted"}]
        assert [row["action"] for row in relevant].count("updated") == 3
        assert any(row["action"] == "deleted" for row in relevant)
        assert len({row["id"] for row in relevant}) == len(relevant)
    finally:
        if session and task_id:
            try:
                _call(probe, "tasks::delete_", {
                    "session_id": session, "task_id": task_id,
                    "expected_version": version, "command_id": str(uuid4()),
                })
            except Exception:
                pass
        _logout(probe, session)
        _cleanup_seed(probe, ((tenant, user),))
        probe.shutdown()


@pytest.mark.engine
def test_sse_edge_streams_task_events():
    """Live SSE edge: authenticated stream + mid-stream create delivery.

    The stream-edge rotates connections by design (25s lifetime, keepalives
    under the 30s http idle bound), so this test only asserts what must be
    true within that window: headers say text/event-stream, the connected
    frame names our tenant, and the mid-stream create arrives as an
    'event: task' frame carrying the created task's id.
    """
    probe = _probe()
    tenant = f"tenant-sse-{uuid4()}"
    user = f"it-sse-{uuid4().hex[:8]}@integration.test"
    session = None
    proc = None
    created = None
    headers_path = frames_path = None
    try:
        _seed_tenant_user(probe, tenant, user)
        session = _login(probe, user)

        headers_path = os.path.join(tempfile.gettempdir(), f"sse-headers-{uuid4()}.txt")
        frames_path = os.path.join(tempfile.gettempdir(), f"sse-frames-{uuid4()}.log")
        from itsdangerous import TimestampSigner
        cookie = TimestampSigner('integration-test-cookie-signing-key').sign(
            base64.b64encode(json.dumps({'session_id': session, 'csrf': 'test'}).encode())
        ).decode()
        with open(headers_path, "wb") as headers_file, open(frames_path, "wb") as frames_file:
            proc = subprocess.Popen(
                ["curl", "-N", "-s", "-D", headers_path, "--max-time", "30",
                 "-H", f"Cookie: taskflow_session={cookie}",
                 f"{SSE_EDGE_URL}{SSE_ROUTE_PATH}"],
                stdout=frames_file, stderr=subprocess.DEVNULL,
            )
            time.sleep(6)  # let the edge verify the session and start polling
            created = _call(probe, "tasks::create", {
                "session_id": session, "title": "sse edge regression",
                "idempotency_key": str(uuid4()),
            })
            assert created.get("ok") is True and created.get("task"), f"create failed: {created}"
            created_id = created["task"]["id"]

            deadline = time.time() + 15
            frames = ""
            while time.time() < deadline:
                with open(frames_path, "rb") as fh:
                    frames = fh.read().decode("utf-8", "replace")
                if "event: task" in frames and created_id in frames:
                    break
                time.sleep(0.25)

        headers = open(headers_path).read()
        assert "text/event-stream" in headers, f"edge did not stream: {headers.splitlines()[:2]}"
        block = next(
            (b for b in frames.split("\n\n")
             if "event: task" in b and created_id in b and '"action":"created"' in b),
            None,
        )
        assert block is not None, f"no task frame for {created_id}; captured: {frames[:400]}"
        payload = json.loads(block.split("data:", 1)[1])
        assert payload["task"]["id"] == created_id
        assert payload["event_id"] == created["event_id"]
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
        if session and created and created.get("task"):
            try:
                _call(probe, "tasks::delete_", {
                    "session_id": session, "task_id": created["task"]["id"],
                    "expected_version": created["task"]["version"],
                    "command_id": str(uuid4()),
                })
            except Exception:
                pass
        _logout(probe, session)
        _cleanup_seed(probe, ((tenant, user),))
        probe.shutdown()
