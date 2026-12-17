"""Live engine integration tests for the durable queue DLQ surface.

Selected explicitly with ``-m engine``. These exercise the real DLQ path of
``task-audit-v1`` (the queue the audit worker consumes): publishing an
``event_id`` that cannot resolve makes ``audit::record`` reject, the queue
retries with exponential backoff, and after ``max_retries`` (5) the message is
dead-lettered. From there we browse it, redrive it back to the main queue
(where it fails again and re-enters the DLQ), and finally discard it.

Every test only touches messages it created itself: each uses a unique bogus
``event_id`` and always filters the DLQ view by that id, so any pre-existing
dead letters in the topic are left untouched.
"""
from __future__ import annotations

import os
import time
from uuid import uuid4

import pytest

III_URL = os.environ.get("III_URL", "ws://localhost:49134")
TOPIC = "task-audit-v1"
# audit::record is registered with max_retries=5 and backoff_ms=1000, so the
# retry sleeps are ~1+2+4+8+16 = 31s before a message reaches the DLQ.
DLQ_TIMEOUT_S = 90
POLL_INTERVAL_S = 2.0


def _probe():
    pytest.importorskip("iii")
    from iii import register_worker

    return register_worker(III_URL)


def _call(probe, function_id: str, payload: dict):
    return probe.call({"function_id": function_id, "payload": payload})


def _dlq_messages(probe, topic: str) -> list:
    result = _call(probe, "engine::queue::dlq_messages", {"topic": topic, "limit": 500})
    if isinstance(result, list):
        return result
    if isinstance(result, dict):
        for key in ("messages", "items", "entries"):
            if isinstance(result.get(key), list):
                return result[key]
    return []


def _find_dlq(probe, topic: str, event_id: str):
    return next(
        (m for m in _dlq_messages(probe, topic)
         if m.get("payload", {}).get("event_id") == event_id),
        None,
    )


def _wait_for_dlq(probe, event_id: str, timeout_s: float):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        msg = _find_dlq(probe, TOPIC, event_id)
        if msg is not None:
            return msg
        time.sleep(POLL_INTERVAL_S)
    return None


def _publish_bogus_event(probe) -> str:
    """Publish an event_id that audit::record cannot resolve, returning it."""
    event_id = str(uuid4())
    _call(probe, "iii::durable::publish", {"topic": TOPIC, "data": {"event_id": event_id}})
    return event_id



@pytest.mark.engine
def test_failed_delivery_reaches_dlq_and_can_be_discarded():
    probe = _probe()
    event_id = _publish_bogus_event(probe)
    try:
        msg = _wait_for_dlq(probe, event_id, DLQ_TIMEOUT_S)
        assert msg is not None, f"{event_id} never reached the DLQ"
        assert msg.get("retries") == 5, f"expected 5 retries, got {msg.get('retries')}"
        assert msg.get("payload", {}).get("event_id") == event_id

        discarded = _call(probe, "iii::queue::discard_message",
                          {"queue": TOPIC, "message_id": msg["id"]})
        assert not (isinstance(discarded, dict) and discarded.get("ok") is False), discarded
        assert _find_dlq(probe, TOPIC, event_id) is None, "message still in DLQ after discard"
    finally:
        probe.shutdown()


@pytest.mark.engine
def test_dlq_message_can_be_redriven_back_to_main_queue():
    probe = _probe()
    event_id = _publish_bogus_event(probe)
    try:
        msg = _wait_for_dlq(probe, event_id, DLQ_TIMEOUT_S)
        assert msg is not None, f"{event_id} never reached the DLQ"

        redriven = _call(probe, "iii::queue::redrive_message",
                         {"queue": TOPIC, "message_id": msg["id"]})
        assert not (isinstance(redriven, dict) and redriven.get("ok") is False), redriven

        # Redrive moves it back to the main queue, so it leaves the DLQ...
        assert _find_dlq(probe, TOPIC, event_id) is None, "redriven message still in DLQ"

        # ...but it still cannot resolve, so it fails again and re-enters the DLQ.
        again = _wait_for_dlq(probe, event_id, DLQ_TIMEOUT_S)
        assert again is not None, "redriven message did not re-enter the DLQ"

        _call(probe, "iii::queue::discard_message",
              {"queue": TOPIC, "message_id": again["id"]})
    finally:
        probe.shutdown()

