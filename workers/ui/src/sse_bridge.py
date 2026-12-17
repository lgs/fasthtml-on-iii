"""Streaming capability boundary, not a replica-local event broker.

The inspected iii HTTP provider supports response ChannelWriter control messages
(set_status/set_headers) and binary chunks. That proves byte transport, not a
replayable authenticated tenant subscription, disconnection semantics or replica
broadcast. The former shared function-id callback load-balances; it does not
broadcast. No SSE endpoint should report a successful connection until those
end-to-end guarantees and the frontend extension are implemented and tested.

Domain tasks::events provides durable replay. A future implementation must bind
per-connection delivery to authenticated replay cursors, handle revocation and
bounded backpressure, and use the engine HTTP channel rather than a worker port.
"""
STREAMING_ENABLED = False
STREAMING_REASON = (
    "Live events are disabled: authenticated replay-to-HTTP-channel delivery "
    "and replica-safe subscriptions have not been verified. Refresh the task "
    "list to retrieve current data."
)


class StreamingUnavailable(RuntimeError):
    pass


def on_task_event(data):
    """Fail loudly for stale callback callers; never acknowledge dropped events."""
    raise StreamingUnavailable(STREAMING_REASON)


async def subscribe(session_id):
    """Compatibility guard: never yield a misleading connected/keepalive frame."""
    raise StreamingUnavailable(STREAMING_REASON)
    yield  # async-generator API retained only to make stale callers fail clearly
