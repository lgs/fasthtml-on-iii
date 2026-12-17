"""Authentication presentation: no cookie claims, credential logging, or forwarded IP trust."""
from __future__ import annotations

import secrets
import logging

import httpx

from fasthtml.common import A, H1, H2, P, Section, to_xml
from monsterui.all import Button, ButtonT, Form, Input, LabelInput
from iii.errors import InvocationError
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from app import rt
from auth import ensure_csrf, login_required
from routes.index import require_auth
from components.layout import document, page
from errors import checked, error_response
from iii_client import call
from oauth import OAuthConfigurationError, begin as github_begin, consume_state as consume_github_state, enabled as github_enabled, new_state as github_new_state, profile as github_profile
logger = logging.getLogger(__name__)


def login_card(csrf, error=None, email=""):
    return Form(
        P(error, id="login-error", role="alert", cls="error") if error else None,
        LabelInput("Email address", type="email", id="login-email", name="email", value=email, required=True, maxlength=254, autocomplete="username", placeholder="you@example.com"),
        LabelInput("Password", type="password", id="login-password", name="password", required=True, maxlength=1024, autocomplete="current-password", placeholder="Password", aria_describedby="login-error" if error else None),
        Input(type="hidden", name="csrf", value=csrf),
        Button("Log in to TaskFlow", type="submit", cls=(ButtonT.primary, "w-full")),
        P(A("Continue with GitHub", href="/login/github", cls="auth-provider-button")) if github_enabled() else None,
        P("New to TaskFlow? ", A("Create an account", href="/signup")),
        action="/login", method="post", cls="card login-card space-y-4",
    )


def signup_card(csrf, error=None, email=""):
    return Form(
        P(error, role="alert", cls="error") if error else None,
        LabelInput("Email address", type="email", name="email", value=email, required=True,
                   maxlength=254, autocomplete="username", placeholder="you@example.com"),
        LabelInput("Password", type="password", name="password", required=True, minlength=12,
                   maxlength=1024, autocomplete="new-password", placeholder="At least 12 characters"),
        LabelInput("Confirm password", type="password", name="password_confirm", required=True,
                   minlength=12, maxlength=1024, autocomplete="new-password", placeholder="Repeat your password"),
        Input(type="hidden", name="csrf", value=csrf),
        Button("Create account", type="submit", cls=(ButtonT.primary, "w-full")),
        P(A("Continue with GitHub", href="/signup/github", cls="auth-provider-button")) if github_enabled() else None,
        P("Already registered? ", A("Sign in", href="/login")),
        action="/signup", method="post", cls="card login-card space-y-4",
    )


def auth_error_code(exc):
    # Workers throw a safe AuthError; SDK versions may wrap its wire code as
    # INVOCATION_FAILED while preserving the sanitized message. Never render it.
    known = {"INVALID_CREDENTIALS", "INVALID_SIGNUP", "ACCOUNT_EXISTS",
             "RATE_LIMITED", "AUTH_UNAVAILABLE", "AUTH_CAPACITY"}
    if exc.code in known:
        return exc.code
    message = getattr(exc, "message", "")
    for code in known:
        if message.startswith((code + ":", "AuthError: " + code + ":")):
            return code
    return exc.code


@rt("/signup", methods=["GET"])
async def signup_page(req: Request, sess):
    response = await login_required(req, sess)
    if response is not None:
        return response
    if req.scope.get("auth"):
        return RedirectResponse("/dashboard", status_code=303)
    return page("Create account", H1("Create your TaskFlow account"), signup_card(ensure_csrf(sess)), active="signup")


@rt("/signup", methods=["POST"])
async def signup_submit(req: Request, sess):
    data = await req.form()
    email, password = str(data.get("email", "")).strip(), str(data.get("password", ""))
    error, status = None, 422
    if not email or len(email) > 254 or not 12 <= len(password) <= 1024:
        error = "Enter a valid email and a password of at least twelve characters."
    elif password != str(data.get("password_confirm", "")):
        error = "Passwords do not match."
    else:
        try:
            result = checked(await call("auth::signup", {"email": email, "password": password,
                                   "client_ip": req.client.host if req.client else "unknown"}))
            if result.get("ok") is not True:
                raise InvocationError("AUTH_UNAVAILABLE", "Invalid signup response")
        except InvocationError as exc:
            status, error = {
                "INVALID_SIGNUP": (422, "Enter a valid email and a password of at least twelve characters."),
                "ACCOUNT_EXISTS": (409, "An account with this email already exists. Sign in instead."),
                "RATE_LIMITED": (429, "Too many attempts. Please wait and try again."),
            }.get(auth_error_code(exc), (503, "Account creation is temporarily unavailable. Please retry."))
        else:
            sess.clear()
            ensure_csrf(sess)
            return RedirectResponse("/login?registered=1", status_code=303)
    return HTMLResponse(to_xml(document(*page("Create account", H1("Create your TaskFlow account"),
                                 signup_card(ensure_csrf(sess), error, email[:254]), active="signup"))), status_code=status)



@rt("/account", methods=["GET"])
async def account_page(req: Request, sess):
    auth = require_auth(req)
    try:
        status = checked(await call("auth::oauth-link-status", {"session_id": auth["session_id"]}))
        github_linked = status.get("linked") is True
    except InvocationError:
        return error_response(req, "Account settings are temporarily unavailable. Please retry.", 503)
    linked = req.query_params.get("linked") == "github"
    failed = req.query_params.get("oauth_error")
    message = "GitHub is linked to this account." if linked else (
        "GitHub linking could not start or complete. Check the local OAuth configuration and try again." if failed else None)
    detail = "GitHub is linked. You may sign in with GitHub after signing out." if github_linked else "GitHub is not linked to this account yet."
    return page("Account", H1("Account"), P(message, role="status") if message else None,
                Section(H2("GitHub"), P(detail),
                        Form(Input(type="hidden", name="csrf", value=ensure_csrf(sess)),
                             Button("Link GitHub", type="submit", cls=ButtonT.primary),
                             action="/account/github/link", method="post") if github_enabled() and not github_linked
                        else None, cls="card"),
                active="account", email=auth["email"], csrf=ensure_csrf(sess))


@rt("/account/github/link", methods=["POST"])
async def github_link_begin(req: Request, sess):
    auth = require_auth(req)
    try:
        return RedirectResponse(github_begin(sess, link_session_id=auth["session_id"]), status_code=303)
    except OAuthConfigurationError as exc:
        logger.warning("GitHub OAuth link start rejected: %s", exc)
        return RedirectResponse("/account?oauth_error=config", status_code=303)


@rt("/login", methods=["GET"])
async def login_page(req: Request, sess):
    response = await login_required(req, sess)
    if response is not None:
        return response
    if req.scope.get("auth"):
        return RedirectResponse("/dashboard", status_code=303)
    message = None
    if req.query_params.get("registered") == "1":
        message = "Account created. Sign in with your email and password."
    elif req.query_params.get("oauth_error") == "unavailable":
        message = "GitHub is temporarily unavailable. Try again or sign in with email."
    elif req.query_params.get("oauth_error"):
        message = "GitHub could not complete sign-in. If you already have an email account, sign in with your password and use Account → Link GitHub."
    return page("Sign in", H1("Sign in to TaskFlow"), P(message, role="status") if message else None,
                login_card(ensure_csrf(sess)), active="login")


async def github_entry(sess):
    if not github_enabled():
        return RedirectResponse("/login?oauth_error=unavailable", status_code=303)
    try:
        state = github_new_state()
        checked(await call("auth::oauth-begin-signup", {"state": state}))
        return RedirectResponse(github_begin(sess, state=state, signup=True), status_code=303)
    except (OAuthConfigurationError, InvocationError):
        return RedirectResponse("/login?oauth_error=unavailable", status_code=303)


@rt("/signup/github", methods=["GET"])
async def github_signup(sess):
    return await github_entry(sess)


@rt("/login/github", methods=["GET"])
async def github_login(sess):
    return await github_entry(sess)


@rt("/redirect/github", methods=["GET"])
async def github_redirect(req: Request, sess):
    code, state, error, iss = (req.query_params.get(key) for key in ("code", "state", "error", "iss"))
    # GitHub may include the OAuth authorization-server issuer (RFC 9207).
    # Accept and ignore this known callback parameter; state remains the CSRF
    # binding and the authorization code is still exchanged server-side.
    if iss is not None and iss != "https://github.com/login/oauth":
        return RedirectResponse("/login?oauth_error=provider", status_code=303)
    pending = consume_github_state(sess, state)
    if not pending:
        return RedirectResponse("/login?oauth_error=state", status_code=303)
    if error or not code:
        return RedirectResponse("/account?oauth_error=provider" if pending.get("link_session_id") else "/login?oauth_error=provider", status_code=303)
    try:
        identity = await github_profile(code)
        if pending.get("link_session_id"):
            if pending["link_session_id"] != sess.get("session_id"):
                return RedirectResponse("/account?oauth_error=state", status_code=303)
            checked(await call("auth::oauth-link", {"session_id": pending["link_session_id"], **identity}))
            return RedirectResponse("/account?linked=github", status_code=303)
        result = checked(await call("auth::oauth-signup" if pending.get("signup") else "auth::oauth-login",
                                    {**identity, "state": state} if pending.get("signup") else identity))
    except (OAuthConfigurationError, ValueError, InvocationError, httpx.HTTPError):
        return RedirectResponse("/account?oauth_error=denied" if pending.get("link_session_id") else "/login?oauth_error=denied", status_code=303)
    if not isinstance(result.get("session_id"), str) or not result["session_id"]:
        return RedirectResponse("/login?oauth_error=denied", status_code=303)
    sess.clear()
    sess.update(session_id=result["session_id"], csrf=secrets.token_urlsafe(32))
    return RedirectResponse("/dashboard", status_code=303)


@rt("/login", methods=["POST"])
async def login_submit(req: Request, sess):
    data = await req.form()
    email, password = str(data.get("email", "")).strip(), str(data.get("password", ""))
    if not email or not password or len(email) > 254 or len(password) > 1024:
        return HTMLResponse(to_xml(document(*page("Sign in", H1("Sign in to TaskFlow"), login_card(ensure_csrf(sess), "Enter your email and password.", email[:254])))), status_code=422)
    # UDS relay normally has no peer IP. A shared 'unknown' bucket is safer
    # than trusting browser-supplied Forwarded/X-Forwarded-For headers.
    client_ip = req.client.host if req.client else "unknown"
    try:
        result = checked(await call("auth::login", {"email": email, "password": password, "client_ip": client_ip}))
    except InvocationError as exc:
        code = auth_error_code(exc)
        status = 429 if code in {"RATE_LIMITED", "TOO_MANY_REQUESTS"} else 401 if code in {"UNAUTHENTICATED", "UNAUTHORIZED", "FORBIDDEN", "INVALID_CREDENTIALS"} else 503
        message = "Too many attempts. Please wait and try again." if status == 429 else "Invalid email or password." if status == 401 else "Sign-in is temporarily unavailable. Please retry."
        if req.headers.get("HX-Request") == "true":
            return error_response(req, message, status)
        return HTMLResponse(to_xml(document(*page("Sign in", H1("Sign in to TaskFlow"), login_card(ensure_csrf(sess), message, email)))), status_code=status)
    if not isinstance(result.get("session_id"), str) or not result["session_id"]:
        return error_response(req, "Sign-in is temporarily unavailable.", 503)
    sess.clear()
    sess.update(session_id=result["session_id"], csrf=secrets.token_urlsafe(32))
    if req.headers.get("HX-Request") == "true":
        return Response(status_code=200, headers={"HX-Redirect": "/dashboard"})
    return RedirectResponse("/dashboard", status_code=303)


@rt("/logout", methods=["POST"])
async def logout(req: Request, sess):
    # A failed revocation is not success: retain the cookie to permit retry.
    if sess.get("session_id"):
        checked(await call("auth::logout", {"session_id": sess["session_id"]}))
    sess.clear()
    if req.headers.get("HX-Request") == "true":
        return Response(status_code=200, headers={"HX-Redirect": "/login"})
    return RedirectResponse("/login", status_code=303)
