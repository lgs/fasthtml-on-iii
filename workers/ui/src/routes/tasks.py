"""Session-authenticated task commands, PRG, and whole-region HTMX responses."""
from __future__ import annotations

from fasthtml.common import H1, P, to_xml
from iii.errors import InvocationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse

from app import rt
from auth import ensure_csrf
from components.layout import document, page
from components.task import new_task_form, tasks_list_section, tasks_page, view_url
from errors import checked, error_response, invocation_error_handler, MESSAGES
from iii_client import call
from routes.index import require_auth


def current_view(data):
    q, status, cursor = str(data.get("q", "")).strip(), str(data.get("status", "all")), str(data.get("cursor", ""))
    try:
        limit = int(data.get("limit", 25))
    except (TypeError, ValueError):
        raise HTTPException(422) from None
    if len(q) > 200 or status not in {"all", "open", "done"} or limit not in {10, 25, 50, 100} or len(cursor) > 2048:
        raise HTTPException(422)
    # tasks::list schema: cursor must be a non-empty string or null.
    return {"q": q, "status": status, "limit": limit, "cursor": cursor or None}


def command_text(data, key, maximum=128):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise HTTPException(422)
    return value.strip()


async def list_tasks(a, view):
    return checked(await call("tasks::list", {"session_id": a["session_id"], **view}))


@rt("/tasks", methods=["GET"])
async def tasks_page_route(req: Request, sess):
    a, view = require_auth(req), current_view(req.query_params)
    csrf = ensure_csrf(sess)
    res = await list_tasks(a, view)
    if req.headers.get("HX-Request") == "true":
        return tasks_list_section(res, csrf, **view)
    return tasks_page(a, csrf, res, **view)


@rt("/tasks/fragment", methods=["GET"])
async def tasks_fragment(req: Request, sess):
    # Legacy URL is also a complete document for ordinary navigation.
    return await tasks_page_route(req, sess)


async def mutation_result(req, sess, a, view, notice):
    url = view_url(**view)
    if req.headers.get("HX-Request") != "true":
        return RedirectResponse(url, status_code=303)
    try:
        result = await list_tasks(a, view)
    except InvocationError as exc:
        if exc.code in {"UNAUTHENTICATED", "UNAUTHORIZED"}:
            return await invocation_error_handler(req, exc)
        return error_response(req, "Your change was saved, but the list could not refresh. Reload the page to see the latest tasks.", 503)
    return HTMLResponse(to_xml(tasks_list_section(result, ensure_csrf(sess), **view, notice=notice)), headers={"HX-Push-Url": url})


def create_error(req, sess, a, data, view, message, status):
    if req.headers.get("HX-Request") == "true":
        # The form stays mounted, preserving title and retry key.
        return error_response(req, message, status)
    return HTMLResponse(to_xml(document(*page(
        "Add task", H1("Task could not be added"), P(message, role="alert"),
        new_task_form(ensure_csrf(sess), title=str(data.get("title", ""))[:200], idempotency_key=str(data.get("idempotency_key", ""))[:128], **view),
        active="tasks", email=a["email"], csrf=sess["csrf"],
    ))), status_code=status)


@rt("/tasks", methods=["POST"])
async def create_task(req: Request, sess):
    a, data = require_auth(req), await req.form()
    view = current_view(data)
    try:
        title = command_text(data, "title", 200)
        key = command_text(data, "idempotency_key")
    except HTTPException:
        return create_error(req, sess, a, data, view, "Enter a title of 1–200 characters. Reload if the request key is missing.", 422)
    try:
        checked(await call("tasks::create", {"session_id": a["session_id"], "title": title, "idempotency_key": key}))
    except InvocationError as exc:
        if exc.code in {"UNAUTHENTICATED", "UNAUTHORIZED"}:
            return await invocation_error_handler(req, exc)
        status, message = MESSAGES.get(exc.code, (503, "The service is unavailable. Retry this same form."))
        return create_error(req, sess, a, data, view, message, status)
    return await mutation_result(req, sess, a, view, "Task added. Only tasks matching this view are shown.")


async def change_task(req, sess, *, delete=False):
    a, data = require_auth(req), await req.form()
    view = current_view(data)
    try:
        version = int(data.get("expected_version", ""))
    except (ValueError, TypeError):
        raise HTTPException(422) from None
    if version < 1 or version >= 9007199254740991:
        raise HTTPException(422)
    payload = {"session_id": a["session_id"], "task_id": command_text(data, "task_id"), "expected_version": version, "command_id": command_text(data, "command_id")}
    if not delete:
        if data.get("done") not in {"true", "false"}:
            raise HTTPException(422)
        payload["done"] = data["done"] == "true"
    checked(await call("tasks::delete_" if delete else "tasks::update", payload))
    return await mutation_result(req, sess, a, view, "Task deleted." if delete else "Task updated.")


@rt("/tasks/update", methods=["POST"])
async def update_task(req: Request, sess):
    return await change_task(req, sess)


@rt("/tasks/toggle", methods=["POST"])
async def toggle_task(req: Request, sess):
    """Compatibility alias: explicit desired state is mandatory; never flip on retry."""
    return await change_task(req, sess)


@rt("/tasks/delete", methods=["POST"])
async def delete_task(req: Request, sess):
    return await change_task(req, sess, delete=True)
