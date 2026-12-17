"""Pure components. Every mutation replaces #tasks-section, never partial OOB rows."""
from __future__ import annotations

from urllib.parse import urlencode
from uuid import uuid4

from fasthtml.common import A, B, Button, Div, Form, H1, H2, Input, Label, Li, Nav, Option, P, Section, Select, Span, Ul


def view_url(q="", status="all", limit=25, cursor=""):
    values = {"q": q, "status": status, "limit": limit}
    if cursor:
        values["cursor"] = cursor
    return "/tasks?" + urlencode(values)


def hidden(name, value):
    return Input(type="hidden", name=name, value=value)


def view_fields(q="", status="all", limit=25, cursor=""):
    return [hidden("q", q), hidden("status", status), hidden("limit", limit), hidden("cursor", cursor)]


def mutation_attrs(path):
    return dict(action=path, method="post", hx_post=path, hx_target="#tasks-section", hx_swap="outerHTML", hx_disabled_elt="find button")


def task_row(t: dict, csrf: str, q="", status="all", limit=25, cursor=""):
    tid, title, done = str(t["id"]), str(t.get("title", "")), bool(t.get("done"))
    def fields():
        return [hidden("csrf", csrf), hidden("task_id", tid), hidden("expected_version", t["version"]), hidden("command_id", str(uuid4())), *view_fields(q, status, limit, cursor)]
    return Li(
        Div(Span(title, cls="task-title done" if done else "task-title"), Span("Done" if done else "Open", cls="badge"), cls="task-copy"),
        Div(
            Form(*fields(), hidden("done", "false" if done else "true"), Button("Reopen" if done else "Complete", type="submit", aria_label=f"{'Reopen' if done else 'Complete'} task: {title}"), **mutation_attrs("/tasks/update")),
            Form(*fields(), Button("Delete", cls="secondary danger", type="submit", aria_label=f"Delete task: {title}"), **mutation_attrs("/tasks/delete")),
            cls="task-actions",
        ), cls="task-item",
    )


def new_task_form(csrf: str, idempotency_key=None, error=None, title="", q="", status="all", limit=25, cursor=""):
    return Form(
        Label("New task", fr="new-task-title"),
        Div(Input(type="text", name="title", id="new-task-title", value=title, required=True, maxlength=500, placeholder="What needs doing?", aria_describedby="new-task-help"), Button("Add task", type="submit"), cls="row"),
        P("Up to 500 characters. New tasks may not match the current filter.", id="new-task-help", cls="muted"),
        P(error, cls="error") if error else None,
        hidden("csrf", csrf), hidden("idempotency_key", idempotency_key or str(uuid4())),
        *view_fields(q, status, limit, cursor), id="new-task-form", cls="card", **mutation_attrs("/tasks"),
    )


def stats_cards(counts: dict):
    return Div(*[Div(B(str(counts.get(key, 0))), Span(label), cls="stat") for key, label in (("total", "Total"), ("open", "Open"), ("done", "Done"))], cls="stats card", aria_label="Task counts matching the search, across all pages")


def tasks_list_section(res: dict, csrf: str, q="", status="all", limit=25, cursor="", notice=""):
    rows = [task_row(t, csrf, q, status, limit, cursor) for t in res["tasks"]]
    next_cursor = res.get("next_cursor")
    return Section(
        H1("Tasks"),
        P(notice, role="status", tabindex="-1", id="task-notice") if notice else None,
        Form(
            Div(Label("Search titles", fr="task-query"), Input(type="search", name="q", id="task-query", value=q, maxlength=200)),
            Div(Label("Status", fr="task-status"), Select(*[Option(label, value=value, selected=status == value) for value, label in (("all", "All tasks"), ("open", "Open"), ("done", "Done"))], name="status", id="task-status")),
            Div(Label("Per page", fr="task-limit"), Select(*[Option(str(n), value=n, selected=limit == n) for n in (10, 25, 50, 100)], name="limit", id="task-limit")),
            Button("Apply filters", type="submit"), A("Clear filters", href="/tasks"),
            action="/tasks", method="get", hx_get="/tasks", hx_target="#tasks-section", hx_swap="outerHTML", hx_push_url="true", cls="card filters",
        ),
        stats_cards(res["counts"]),
        P("Counts cover all tasks matching the search, before the status filter.", cls="muted"),
        new_task_form(csrf, q=q, status=status, limit=limit, cursor=cursor),
        H2("Task list"),
        Ul(*rows, cls="task-list", id="task-list") if rows else P("No tasks on this page. Try clearing filters or returning to the first page.", cls="card"),
        Nav(
            A("First page", href=view_url(q, status, limit), hx_get=view_url(q, status, limit), hx_target="#tasks-section", hx_swap="outerHTML", hx_push_url="true") if cursor else None,
            A("Next page", href=view_url(q, status, limit, next_cursor), hx_get=view_url(q, status, limit, next_cursor), hx_target="#tasks-section", hx_swap="outerHTML", hx_push_url="true", rel="next") if next_cursor else None,
            aria_label="Task pagination", cls="pagination",
        ), id="tasks-section", aria_label="Tasks",
    )


def tasks_page(auth: dict, csrf: str, res: dict, **view):
    from components.layout import page
    return page("Tasks", tasks_list_section(res, csrf, **view), active="tasks", email=auth.get("email"), csrf=csrf)


def live_feed_item(evt: dict):
    # Kept as a pure transport compatibility seam; no page advertises live SSE.
    task = evt.get("task") or {}
    return Div(f"{evt.get('action', 'changed')}: {task.get('title', '?')}", cls="live-item")
