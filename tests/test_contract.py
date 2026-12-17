"""Contract test: pin the worker functions this project depends on.

Runs only when selected explicitly with `-m engine`; hermetic CI deselects it.
Guards against silent schema drift between the TS producers and the Python consumer.
"""
from __future__ import annotations

import os

import pytest

III_URL = os.environ.get("III_URL", "ws://localhost:49134")


@pytest.mark.engine
def test_expected_functions_are_registered():
    pytest.importorskip("iii")
    from iii import register_worker

    probe = register_worker(III_URL)
    try:
        listed = probe.call({"function_id": "engine::functions::list", "payload": {}})
        ids = {f["function_id"] if isinstance(f, dict) and "function_id" in f else getattr(f, "function_id", None)
               for f in (listed if isinstance(listed, list) else listed.get("functions", []))}
        for expected in ("tasks::create", "tasks::toggle", "tasks::delete_", "tasks::list", "auth::login", "auth::verify", "auth::logout", "audit::record", "audit::list", "ui::http_entry"):
            assert expected in ids, f"missing {expected}; did you 'iii worker add ./workers/...' ?"
        observers = probe.call({"function_id": "engine::observers::list", "payload": {}})["observers"]
        app_workers = {"auth", "tasks", "audit", "ui", "stream-edge"}
        app_observers = [o for o in observers if o["worker"]["worker_name"] in app_workers]
        assert app_observers and all(o["state"] == "active" for o in app_observers)
        bindings = {(o["worker"]["worker_name"], o["function_id"], o["target"]["function_id"]) for o in app_observers}
        assert {
            ("auth", "cron::on-tick", "auth::cleanup"),
            ("auth", "cron::on-tick", "auth::monitor"),
            ("tasks", "cron::on-tick", "tasks::dispatch-outbox"),
            ("tasks", "database::on-row-changed", "tasks::dispatch-outbox"),
            ("audit", "queue::on-message", "audit::record"),
            ("ui", "http::on-request", "ui::http_entry"),
            ("stream-edge", "http::on-request", "stream-edge::events"),
        } <= bindings
    finally:
        probe.shutdown()
