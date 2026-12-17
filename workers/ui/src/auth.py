"""Only session_id, csrf, and short-lived OAuth state belong in the signed (not encrypted) cookie."""
from __future__ import annotations

import secrets

from starlette.exceptions import HTTPException
from starlette.responses import Response, RedirectResponse

CSRF_FIELD = "csrf"


def ensure_csrf(sess) -> str:
    return sess.setdefault("csrf", secrets.token_urlsafe(32))


def login_redirect(req):
    if req.headers.get("HX-Request") == "true":
        return Response(status_code=401, headers={"HX-Redirect": "/login"})
    return RedirectResponse("/login", status_code=303)


async def login_required(req, sess):
    # Drop all legacy cookie claims, even if a previous deployment signed them.
    for key in list(sess):
        if key not in {"session_id", "csrf", "oauth_github_state"}:
            sess.pop(key, None)
    public_home = req.url.path in {"/", "/about", "/login", "/signup"} and req.method in {"GET", "HEAD"}
    session_id = sess.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None if public_home else login_redirect(req)

    from iii_client import call
    from iii.errors import InvocationError
    from errors import error_response

    try:
        verified = await call("auth::verify", {"session_id": session_id})
    except InvocationError as exc:
        if exc.code not in {"SESSION_EXPIRED", "UNAUTHENTICATED", "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND"}:
            return error_response(req, "Sign-in verification is temporarily unavailable. Please retry.", 503)
        verified = None
    except Exception:
        return error_response(req, "Sign-in verification is temporarily unavailable. Please retry.", 503)
    if not isinstance(verified, dict) or verified.get("ok") is False or not all(
        verified.get(key) for key in ("user_id", "tenant_id", "email")
    ):
        sess.clear()
        return None if public_home else login_redirect(req)
    req.scope["auth"] = {**verified, "session_id": session_id}
    ensure_csrf(sess)


async def verify_csrf(req, sess):
    if req.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    token = req.headers.get("X-CSRF-Token")
    if not token:
        token = (await req.form()).get(CSRF_FIELD)
    expected = sess.get("csrf")
    if not isinstance(token, str) or not isinstance(expected, str) or not expected or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Security token expired. Reload the page and try again.")
