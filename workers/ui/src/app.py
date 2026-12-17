"""FastHTML application and explicit, CSP-compatible browser assets."""
from __future__ import annotations

import os
from pathlib import Path

from fasthtml.common import Beforeware, FastHTML
from iii.errors import InvocationError
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

from auth import login_required, verify_csrf
from components.layout import HTMX_URL, head_elements
from errors import http_error_handler, invocation_error_handler, server_error


def session_settings() -> dict:
    environment = os.environ.get("TASKFLOW_ENV", "production")
    if environment not in {"production", "development"}:
        raise RuntimeError("TASKFLOW_ENV must be production or development")
    secret = os.environ.get("TASKFLOW_SESSION_SECRET", "")
    if not secret and os.environ.get("WEBUI_OFFLINE") == "1":
        secret = "offline-tests-only-not-a-deployment-secret"
    if not secret and environment == "development":
        secret = "insecure-explicit-development-only"
    if len(secret) < 32:
        raise RuntimeError("TASKFLOW_SESSION_SECRET must contain at least 32 characters")
    return {"secret_key": secret, "sess_https_only": environment == "production"}


app = FastHTML(
    default_hdrs=False, surreal=False, htmx=False, canonical=False,
    hdrs=head_elements(), htmlkw={"lang": "en"},
    session_cookie="taskflow_session", max_age=86400, same_site="lax",
    **session_settings(),
    before=[
        Beforeware(login_required, skip=[r"/static/.*", r"/login", r"/login/github", r"/redirect/github", r"/signup", r"/signup/github", r"/request-invitation"]),
        Beforeware(verify_csrf, skip=[r"/static/.*"]),
    ],
    exception_handlers={
        HTTPException: http_error_handler,
        InvocationError: invocation_error_handler,
        Exception: server_error,
    },
)
rt = app.route
app.routes.append(Mount("/static", app=StaticFiles(directory=Path(__file__).resolve().parents[1] / "static"), name="static"))


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; "
            f"script-src 'self' {HTMX_URL} https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline'; img-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self' https://github.com; object-src 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Vary"] = "HX-Request, Cookie"
        if os.environ.get("TASKFLOW_ENV", "production") == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response


app.add_middleware(SecurityHeadersMiddleware)
