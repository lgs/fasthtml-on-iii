"""Real error statuses, escaped FT markup, and one stable HTMX error target."""
from __future__ import annotations

import logging

from fasthtml.common import A, Div, H1, P, to_xml
from starlette.responses import HTMLResponse

logger = logging.getLogger(__name__)

MESSAGES = {
    "INVALID_ARGUMENT": (422, "Check the submitted values and try again."),
    "VALIDATION_ERROR": (422, "Check the submitted values and try again."),
    "NOT_FOUND": (404, "This task no longer exists. Refresh the task list."),
    "VERSION_CONFLICT": (409, "This task changed in another session. Refresh before trying again."),
    "IDEMPOTENCY_CONFLICT": (409, "This request key was already used. Refresh before submitting a new change."),
    "FORBIDDEN": (403, "You do not have permission for that action."),
    "RATE_LIMITED": (429, "Too many attempts. Please wait before trying again."),
    "TIMEOUT": (504, "The request timed out. Its outcome is unknown; retry the same form, not a new request."),
    "UNAVAILABLE": (503, "The service is temporarily unavailable. Retry the same form in a moment."),
}


def error_partial(message):
    return Div(P(message), A("Refresh tasks", href="/tasks"), cls="error")


def error_response(req, message: str, status: int):
    if req.headers.get("HX-Request") == "true":
        return HTMLResponse(to_xml(error_partial(message)), status_code=status, headers={
            "HX-Retarget": "#error-region", "HX-Reswap": "innerHTML",
        })
    from components.layout import document, page
    return HTMLResponse(to_xml(document(*page("Request failed", H1("Request could not be completed"), error_partial(message)))), status_code=status)


def checked(result):
    """Domain operations report structured failures rather than successful HTML."""
    from iii.errors import InvocationError
    if not isinstance(result, dict):
        raise InvocationError("UNAVAILABLE", "Invalid service response")
    if result.get("ok") is False or result.get("error"):
        error = result.get("error") or {}
        code = error.get("code", "UNAVAILABLE") if isinstance(error, dict) else "UNAVAILABLE"
        raise InvocationError(code, "Domain operation rejected")
    return result


async def invocation_error_handler(req, exc):
    from auth import login_redirect
    code = getattr(exc, "code", "UNAVAILABLE")
    if code in {"UNAUTHENTICATED", "UNAUTHORIZED"}:
        req.session.clear()
        return login_redirect(req)
    status, message = MESSAGES.get(code, (503, "The service could not complete this request. Please retry."))
    logger.warning("UI invocation failed code=%s", code)
    return error_response(req, message, status)


async def http_error_handler(req, exc):
    from auth import login_redirect
    if exc.status_code == 401:
        return login_redirect(req)
    messages = {400: "Invalid request.", 403: "Security check failed. Reload the page and try again.", 404: "Page not found.", 405: "This request method is not supported.", 422: "Check the submitted values and try again."}
    return error_response(req, messages.get(exc.status_code, "Request could not be completed."), exc.status_code)


async def not_found(req, exc):
    return error_response(req, "Page not found.", 404)


async def server_error(req, exc):
    # Do not log form values, session identifiers, or SDK exception messages.
    logger.error("Unexpected UI failure type=%s", type(exc).__name__)
    return error_response(req, "Unexpected server error. Please try again later.", 500)
