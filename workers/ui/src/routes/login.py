"""Authentication presentation: no cookie claims, credential logging, or forwarded IP trust."""
from __future__ import annotations

import secrets
import logging

import httpx

from fasthtml.common import A, H1, H2, P, Section, Fieldset, Legend, Label, to_xml
from monsterui.all import Button, ButtonT, Form, Input, LabelInput
from iii.errors import InvocationError
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from app import rt
from auth import ensure_csrf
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
        P("Continue with ", A("GitHub", href="/login/github")) if github_enabled() else None,
        P("Have an invitation? ", A("Create an account", href="/signup")),
        action="/login", method="post", cls="card login-card space-y-4",
    )


def signup_card(csrf, error=None, email=""):
    return Form(
        P(error, role="alert", cls="error") if error else None,
        LabelInput("Invitation code", type="password", name="invitation", required=True,
                   maxlength=2048, autocomplete="off", placeholder="Paste your invitation code"),
        LabelInput("Email address", type="email", name="email", value=email, required=True,
                   maxlength=254, autocomplete="username", placeholder="you@example.com"),
        LabelInput("Password", type="password", name="password", required=True, minlength=12,
                   maxlength=1024, autocomplete="new-password", placeholder="At least 12 characters"),
        LabelInput("Confirm password", type="password", name="password_confirm", required=True,
                   minlength=12, maxlength=1024, autocomplete="new-password", placeholder="Repeat your password"),
        P("Registration is invite-only for this pilot. Your invitation must match your email address."),
        Input(type="hidden", name="csrf", value=csrf),
        Button("Create account", type="submit", cls=(ButtonT.primary, "w-full")),
        Button("Continue with GitHub", type="submit", formaction="/signup/github", formmethod="post", formnovalidate=True,
               cls=(ButtonT.primary, "w-full")) if github_enabled() else None,
        P("Need an invitation? ", A("Request an invitation", href="/request-invitation")),
        P("Already registered? ", A("Sign in", href="/login")),
        action="/signup", method="post", cls="card login-card space-y-4",
    )


def auth_error_code(exc):
    # Workers throw a safe AuthError; SDK versions may wrap its wire code as
    # INVOCATION_FAILED while preserving the sanitized message. Never render it.
    known = {"INVALID_CREDENTIALS", "INVALID_SIGNUP", "ACCOUNT_EXISTS", "SIGNUP_DISABLED", "INVITE_INVALID",
             "RATE_LIMITED", "AUTH_UNAVAILABLE", "AUTH_CAPACITY"}
    if exc.code in known:
        return exc.code
    message = getattr(exc, "message", "")
    for code in known:
        if message.startswith((code + ":", "AuthError: " + code + ":")):
            return code
    return exc.code


@rt("/signup", methods=["GET"])
async def signup_page(sess):
    return page("Create account", H1("Create your TaskFlow account"), signup_card(ensure_csrf(sess)))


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
                                   "invitation": str(data.get("invitation", "")).strip(),
                                   "client_ip": req.client.host if req.client else "unknown"}))
            if result.get("ok") is not True:
                raise InvocationError("AUTH_UNAVAILABLE", "Invalid signup response")
        except InvocationError as exc:
            status, error = {
                "INVALID_SIGNUP": (422, "Enter a valid email and a password of at least twelve characters."),
                "ACCOUNT_EXISTS": (409, "An account with this email already exists. Sign in instead."),
                "INVITE_INVALID": (403, "Invitation is invalid, expired, used, or for another email."),
                "RATE_LIMITED": (429, "Too many attempts. Please wait and try again."),
                "SIGNUP_DISABLED": (503, "Account registration is currently closed."),
            }.get(auth_error_code(exc), (503, "Account creation is temporarily unavailable. Please retry."))
        else:
            sess.clear()
            ensure_csrf(sess)
            return RedirectResponse("/login?registered=1", status_code=303)
    return HTMLResponse(to_xml(document(*page("Create account", H1("Create your TaskFlow account"),
                                 signup_card(ensure_csrf(sess), error, email[:254])))), status_code=status)



@rt("/signup/github", methods=["POST"])
async def github_signup_begin(req: Request, sess):
    data = await req.form()
    invitation = str(data.get("invitation", "")).strip()
    if not invitation:
        return RedirectResponse("/signup", status_code=303)
    try:
        state = github_new_state()
        checked(await call("auth::oauth-begin-signup", {"invitation": invitation, "state": state}))
        return RedirectResponse(github_begin(sess, state=state, signup=True), status_code=303)
    except (OAuthConfigurationError, InvocationError):
        return RedirectResponse("/signup", status_code=303)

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
    message = None
    if req.query_params.get("registered") == "1":
        message = "Account created. Sign in with your email and password."
    elif req.query_params.get("oauth_error"):
        message = "GitHub sign-in could not be completed. Your GitHub identity may not be linked yet; sign in with your password and use Account → Link GitHub."
    return page("Sign in", H1("Sign in to TaskFlow"), P(message, role="status") if message else None,
                login_card(ensure_csrf(sess)), active="login")


@rt("/login/github", methods=["GET"])
async def github_login(sess):
    try:
        return RedirectResponse(github_begin(sess), status_code=303)
    except OAuthConfigurationError as exc:
        logger.warning("GitHub OAuth sign-in start rejected: %s", exc)
        return RedirectResponse("/login?oauth_error=denied", status_code=303)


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


def invitation_request_card(csrf, message=None, email="", access=None):
    access = {"sandbox", "repository"} if access is None else set(access)
    return Form(
        P(message, role="status") if message else None,
        P("An admin will review your email address. Approval is not automatic."),
        LabelInput("Email address", type="email", name="email", required=True, maxlength=254,
                   autocomplete="email", placeholder="you@example.com", value=email),
        Fieldset(Legend("What would you like access to?", cls="mb-2 text-sm font-semibold"),
            Label(Input(type="checkbox", name="access", value="sandbox", checked="sandbox" in access,
                        cls="!m-0 h-4 w-4 min-h-0 shrink-0 cursor-pointer p-0 accent-[var(--accent)] focus:outline-[var(--accent)]"),
                  " Live App Sandbox (OVHcloud VPS)", cls="mb-0 flex min-h-11 cursor-pointer items-center gap-3 text-sm font-medium"),
            Label(Input(type="checkbox", name="access", value="repository", checked="repository" in access,
                        cls="!m-0 h-4 w-4 min-h-0 shrink-0 cursor-pointer p-0 accent-[var(--accent)] focus:outline-[var(--accent)]"),
                  " Private GitHub Repository", cls="mb-0 flex min-h-11 cursor-pointer items-center gap-3 text-sm font-medium"),
            cls="m-0 min-w-0 space-y-2 border-0 p-0"),
        P("Select one or both options."),
        P("Your email is stored for reviewing your request and contacting you about access."),
        Input(type="hidden", name="csrf", value=csrf),
        Button("Submit Request", type="submit", cls=ButtonT.primary),
        P("Already have a code? ", A("Create an account", href="/signup")),
        action="/request-invitation", method="post", cls="card login-card space-y-4")


@rt("/request-invitation", methods=["GET"])
async def invitation_request_page(sess):
    return page("Request invitation", H1("Request TaskFlow Access"), invitation_request_card(ensure_csrf(sess)))


@rt("/request-invitation", methods=["POST"])
async def invitation_request_submit(req: Request, sess):
    data = await req.form()
    access = data.getlist("access")
    email = str(data.get("email", "")).strip()
    if not access or any(item not in {"sandbox", "repository"} for item in access):
        return HTMLResponse(to_xml(document(*page("Request access", H1("Request TaskFlow Access"),
            invitation_request_card(ensure_csrf(sess), "Select at least one access option.", email, access)))), status_code=422)
    try:
        checked(await call("auth::request-invitation", {"email": email, "access": access,
                      "client_ip": req.client.host if req.client else "unknown"}))
    except InvocationError as exc:
        code = auth_error_code(exc)
        status = 429 if code == "RATE_LIMITED" else 422 if code == "INVALID_SIGNUP" else 503
        message = "Too many requests. Please try again later." if status == 429 else "Enter a valid email address." if status == 422 else "Requests are temporarily unavailable. Please retry."
        return HTMLResponse(to_xml(document(*page("Request invitation", H1("Request TaskFlow Access"),
                            invitation_request_card(ensure_csrf(sess), message, email, access)))), status_code=status)
    return page("Request received", H1("Request received"),
                P("If your address is eligible, your request is queued for admin review. Repeated requests do not change your place in the queue."),
                P("If approved, the admin will contact you privately with sandbox signup instructions and/or repository access details for your selected options."), A("Back to TaskFlow", href="/"))


@rt("/admin/invitations", methods=["GET"])
async def invitation_admin(req: Request, sess):
    from fasthtml.common import Div, H2
    try:
        result = checked(await call("auth::list-invitations", {"session_id": sess["session_id"]}))
    except InvocationError as exc:
        return error_response(req, "Admin access required." if auth_error_code(exc) == "INVALID_CREDENTIALS" else "Invitation review is temporarily unavailable.",
                              403 if auth_error_code(exc) == "INVALID_CREDENTIALS" else 503)
    cards = []
    for row in result.get("rows", []):
        cards.append(Div(H2(row["email"]), P(row["status"], " · ", row["created_at"]),
            P("Requested access: ", ", ".join(label for key, label in
                (("sandbox_access", "Live App Sandbox (OVHcloud VPS)"), ("repository_access", "Private GitHub Repository"))
                if row.get(key, key == "sandbox_access"))),
            Form(Input(type="hidden", name="csrf", value=ensure_csrf(sess)),
                 Input(type="hidden", name="id", value=row["id"]),
                 Button("Approve and generate code", name="decision", value="approve", type="submit"),
                 Button("Reject", name="decision", value="reject", type="submit"),
                 action="/admin/invitations", method="post") if row["status"] == "pending" else
            Form(Input(type="hidden", name="csrf", value=ensure_csrf(sess)),
                 Input(type="hidden", name="id", value=row["id"]),
                 Button("Generate replacement code", name="decision", value="replace", type="submit"),
                 P("For users who have not created an account. Earlier unexpired codes remain valid."),
                 action="/admin/invitations", method="post") if row["status"] == "approved" else None, cls="card"))
    return page("Invitation review", H1("Invitation requests"),
                P("Sandbox access uses a TaskFlow signup invitation code. Private GitHub repository access must be granted separately on GitHub; approving a request does not grant repository access automatically."),
                P("Latest 200 requests. Approved codes expire after 24 hours. Copy and send the code privately; it is shown only once."),
                *cards, P("No requests yet.") if not cards else None)


@rt("/admin/invitations", methods=["POST"])
async def invitation_admin_review(req: Request, sess):
    from fasthtml.common import Textarea
    data = await req.form()
    try:
        result = checked(await call("auth::review-invitation", {"session_id": sess["session_id"],
                         "id": str(data.get("id", "")), "decision": str(data.get("decision", ""))}))
    except InvocationError as exc:
        code = auth_error_code(exc)
        return error_response(req, "Admin access required." if code == "INVALID_CREDENTIALS" else
                              "Request could not be processed. Refresh the list; its status may have changed or the user may already have an account.",
                              403 if code == "INVALID_CREDENTIALS" else 409 if code == "INVALID_SIGNUP" else 503)
    if not result.get("invitation"):
        return RedirectResponse("/admin/invitations", status_code=303)
    title = "Replacement invitation code" if data.get("decision") == "replace" else "Invitation approved"
    return page(title, H1(title),
                P("Earlier unexpired codes remain valid. This generates a new code; it does not revoke previous codes.")
                if data.get("decision") == "replace" else None,
                P("Send this code privately to ", result["email"], ". It expires in 24 hours and can be used only once at /signup."),
                P("Copy it before leaving this page. It is not stored for later retrieval. If lost, generate a replacement from the requests list."),
                Textarea(result["invitation"], readonly=True, rows=6, aria_label="Approved invitation code"),
                A("Back to requests", href="/admin/invitations"))
