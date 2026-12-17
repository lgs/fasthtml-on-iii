"""Explicit, process-owned SDK lifecycle; importing this module never connects.

The SDK owns a private loop. Its public synchronous call method performs
its own marshalling, so use it in a bounded
executor instead. Cancellation stops waiting, not an already dispatched domain
command: callers must retain their idempotency/command IDs when retrying.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
from typing import Any


class EngineClient:
    def __init__(self, factory=None, max_calls=16):
        self.factory = factory
        self.client = None
        self.executor = None
        self.max_calls = max_calls
        self.pending = set()
        self.connected = False
        self.closing = False
        self.unsubscribe = None

    async def start(self):
        if self.client is not None:
            return
        if self.factory is None and os.environ.get("WEBUI_OFFLINE") == "1":
            return
        self.executor = ThreadPoolExecutor(max_workers=self.max_calls, thread_name_prefix="ui-invoke")
        loop = asyncio.get_running_loop()
        try:
            self.client = await loop.run_in_executor(self.executor, self.factory or _connect)
            # Listener is notification-only. Reconnect replay belongs to the SDK,
            # not a background poller or a second set of registration handles.
            def changed(state):
                self.connected = state == "connected"
            self.unsubscribe = self.client.add_connection_state_listener(changed)
            if not self.connected:
                raise RuntimeError("engine did not connect during startup")
        except BaseException:
            await self.close()
            raise

    async def call(self, function_id, payload, timeout_ms=10_000):
        if self.closing or self.client is None or not self.connected:
            raise RuntimeError("engine unavailable (or WEBUI_OFFLINE=1)")
        if not isinstance(payload, dict) or not 1 <= timeout_ms <= 30_000:
            raise ValueError("payload must be an object; timeout must be 1..30000ms")
        # No unbounded executor work queue. Slots remain occupied even when a
        # request is cancelled, until the SDK invocation actually finishes.
        if len(self.pending) >= self.max_calls:
            raise RuntimeError("engine invocation capacity exhausted")
        future = asyncio.get_running_loop().run_in_executor(
            self.executor, self.client.call,
            {"function_id": function_id, "payload": payload, "timeout_ms": timeout_ms},
        )
        self.pending.add(future)
        def finished(done):
            self.pending.discard(done)
            if not done.cancelled():
                done.exception()  # retrieve errors after a caller disconnects
        future.add_done_callback(finished)
        return await asyncio.wait_for(asyncio.shield(future), timeout_ms / 1000 + 1)

    async def close(self):
        self.closing = True
        self.connected = False
        if self.unsubscribe is not None:
            self.unsubscribe()
            self.unsubscribe = None
        client, self.client = self.client, None
        try:
            if client is not None:
                # Public shutdown rejects outstanding SDK invocations and joins
                # its own thread; never reach into SDK loop/thread attributes.
                await asyncio.to_thread(client.shutdown)
            if self.pending:
                await asyncio.gather(*tuple(self.pending), return_exceptions=True)
        finally:
            if self.executor is not None:
                self.executor.shutdown(wait=False, cancel_futures=True)
                self.executor = None


def _connect():
    from iii import InitOptions, register_worker
    return register_worker(
        address=os.environ.get("III_URL", "ws://localhost:49134"),
        options=InitOptions(worker_name="ui", worker_description="TaskFlow bounded FastHTML HTTP relay"),
    )


_owner: EngineClient | None = None


def set_owner(owner: EngineClient | None):
    global _owner
    if owner is not None and _owner is not None and _owner is not owner:
        raise RuntimeError("a UI lifecycle already owns the engine client")
    _owner = owner


async def call(function_id: str, payload: dict[str, Any], timeout_ms: int = 10_000) -> Any:
    if _owner is None:
        raise RuntimeError("UI engine lifecycle has not started")
    return await _owner.call(function_id, payload, timeout_ms)


async def call_nowait(function_id: str, payload: dict[str, Any], timeout_ms: int = 10_000) -> None:
    """Compatibility name: delivery is awaited and errors propagate, never dropped."""
    await call(function_id, payload, timeout_ms)
