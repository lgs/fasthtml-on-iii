"""Pure-FT component tests. No engine, no server — millisecond feedback."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("WEBUI_OFFLINE", "1")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "workers", "ui", "src"))

from fasthtml.common import to_xml  # noqa: E402
from components.task import new_task_form, task_row, tasks_list_section  # noqa: E402

TASK = {
    "id": "t1",
    "tenant_id": "t-demo",
    "title": "Ship release",
    "done": False,
    "version": 3,
    "created_at": "now",
    "updated_at": "now",
}


def test_task_row_targets_and_csrf():
    rendered = to_xml(task_row(TASK, csrf="tok123"))
    assert 'hx-target="#tasks-section"' in rendered and 'hx-swap="outerHTML"' in rendered
    assert 'hx-post="/tasks/update"' in rendered
    assert 'hx-post="/tasks/delete"' in rendered
    assert 'name="expected_version"' in rendered and 'value="3"' in rendered
    assert 'name="done"' in rendered and 'value="true"' in rendered
    assert 'name="task_id"' in rendered and 'value="t1"' in rendered
    assert 'name="csrf"' in rendered and 'value="tok123"' in rendered
    assert 'name="command_id"' in rendered
    assert 'hx-swap-oob' not in rendered


def test_task_row_no_partial_oob_and_update_route():
    # Mutations intentionally replace #tasks-section wholesale; rows never go OOB.
    rendered = to_xml(task_row(TASK, "x"))
    assert 'hx-swap-oob' not in rendered
    assert 'hx-target="#tasks-section"' in rendered
    assert 'hx-post="/tasks/update"' in rendered


def test_new_task_form_posts_with_token():
    rendered = to_xml(new_task_form("tok"))
    assert 'hx-post="/tasks"' in rendered
    assert 'name="csrf"' in rendered
    assert 'value="tok"' in rendered
    assert 'name="idempotency_key"' in rendered


def test_list_section_renders_rows_and_filter():
    res = {"tasks": [TASK, {**TASK, "id": "t2", "done": True}],
           "counts": {"total": 2, "open": 1, "done": 1}}
    rendered = to_xml(tasks_list_section(res, csrf="tok", q="ship", status="all"))
    assert 'id="tasks-section"' in rendered
    assert 'hx-post="/tasks/update"' in rendered and 'hx-post="/tasks/delete"' in rendered
    assert 'value="ship"' in rendered
    assert 'hx-get="/tasks"' in rendered


def test_new_task_form_has_stable_idempotency_key():
    rendered = to_xml(new_task_form("tok", idempotency_key="idem-123"))
    assert 'name="idempotency_key"' in rendered
    assert 'value="idem-123"' in rendered
