#!/usr/bin/env python3
"""Purge stale messages from a durable-queue DLQ.

Test debris (e.g. bogus event_ids published by integration suites) can never
redrive successfully: it re-fails and re-enters the DLQ after 5 retries. A
permanent dead-letter baseline also hides real operational signal, so old
messages should be discarded once their investigation window has passed.

Usage:
  python tools/purge_dlq.py --topic task-audit-v1 --older-than-days 1
  python tools/purge_dlq.py --topic task-audit-v1 --older-than-days 1 --apply

Without --apply the tool only reports what it would discard. Age is taken from
the message's failed_at timestamp (epoch ms); messages without one are never
touched automatically. Discards are issued per explicit message id.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

III_URL = os.environ.get("III_URL", "ws://localhost:49134")
PAGE_LIMIT = 200


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--topic", required=True, help="queue topic whose DLQ to inspect")
    parser.add_argument("--older-than-days", type=float, default=7.0,
                        help="discard messages that failed more than this long ago (default: 7)")
    parser.add_argument("--apply", action="store_true",
                        help="actually discard; without this flag only a dry-run report is printed")
    args = parser.parse_args()

    try:
        from iii import register_worker
    except ImportError:
        print("error: the 'iii' python package is required (run inside a worker venv)", file=sys.stderr)
        return 2
    probe = register_worker(III_URL)
    try:
        return _purge(probe, args)
    finally:
        probe.shutdown()


def _purge(probe, args) -> int:
    def call(fn: str, payload: dict):
        return probe.call({"function_id": fn, "payload": payload})

    cutoff_ms = (time.time() - args.older_than_days * 86400) * 1000
    stale, skipped, scanned = [], 0, 0
    offset = 0
    while True:
        page = call("engine::queue::dlq_messages", {"topic": args.topic, "limit": PAGE_LIMIT, "offset": offset})
        messages = page if isinstance(page, list) else (page or {}).get("messages", [])
        if not messages:
            break
        scanned += len(messages)
        for msg in messages:
            failed_at = msg.get("failed_at")
            if not isinstance(failed_at, (int, float)):
                skipped += 1
                continue
            if failed_at < cutoff_ms:
                stale.append(msg)
            else:
                skipped += 1
        offset += len(messages)
        if len(messages) < PAGE_LIMIT:
            break

    age_days = args.older_than_days
    print(f"topic={args.topic} scanned={scanned} stale(>{age_days:g}d)={len(stale)} kept={skipped}")
    if not stale:
        return 0

    discarded = 0
    for msg in stale:
        failed_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(msg["failed_at"] / 1000))
        payload = msg.get("payload", {})
        summary = payload.get("event_id") or str(payload)[:60]
        if not args.apply:
            print(f"would discard id={msg['id']} failed_at={failed_at} payload={summary}")
            continue
        try:
            call("iii::queue::discard_message", {"queue": args.topic, "message_id": msg["id"]})
            discarded += 1
            print(f"discarded id={msg['id']} failed_at={failed_at} payload={summary}")
        except Exception as exc:
            print(f"FAILED id={msg['id']}: {exc}", file=sys.stderr)
    if args.apply:
        print(f"discarded {discarded}/{len(stale)}")
    else:
        print("dry run only; re-run with --apply to discard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
