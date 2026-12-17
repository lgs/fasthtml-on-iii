"""Offline evidence for the explicit streaming boundary (no fake broadcast)."""
import asyncio
import os
from pathlib import Path
import sys

import pytest

os.environ["WEBUI_OFFLINE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workers/ui/src"))
import sse_bridge
import main


def test_live_events_are_explicitly_disabled():
    assert sse_bridge.STREAMING_ENABLED is False
    assert "disabled" in sse_bridge.STREAMING_REASON
    with pytest.raises(sse_bridge.StreamingUnavailable):
        sse_bridge.on_task_event({"tenant_id": "tenant-1"})
    assert not hasattr(sse_bridge, "_subscribers")


def test_subscription_never_claims_connection():
    async def run():
        with pytest.raises(sse_bridge.StreamingUnavailable):
            await anext(sse_bridge.subscribe("session-1"))
    asyncio.run(run())


def test_public_events_boundary_never_opens_upstream():
    async def run():
        result = await main._relay({"method": "GET", "path": "/events"}, None)
        assert result["status_code"] == 501
        assert "disabled" in result["body"]
        assert not any("text/event-stream" in header for header in result["headers"])
    asyncio.run(run())
