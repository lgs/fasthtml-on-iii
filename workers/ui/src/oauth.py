"""GitHub OAuth protocol support; TaskFlow sessions remain auth-worker owned."""
from __future__ import annotations

import os
import secrets
import time
from urllib.parse import urlsplit

import httpx
from fasthtml.oauth import GitHubAppClient

OAUTH_STATE_KEY = "oauth_github_state"
OAUTH_STATE_TTL_SECONDS = 600


class OAuthConfigurationError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(os.environ.get("GITHUB_CLIENT_ID") and os.environ.get("GITHUB_CLIENT_SECRET")
                and os.environ.get("TASKFLOW_PUBLIC_BASE_URL"))


def public_base_url() -> str:
    raw = os.environ.get("TASKFLOW_PUBLIC_BASE_URL", "").rstrip("/")
    # A local libkrun UI reaches the host HTTP edge through this gateway. It is
    # never a browser-visible OAuth origin; map it to the documented local
    # callback only when it is the exact development gateway address.
    if raw == "http://100.96.0.1:3111":
        return "http://localhost:3111"
    parsed = urlsplit(raw)
    # remain rejected; deployed public callbacks always require HTTPS.
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    if (not parsed.netloc or parsed.path or parsed.query or parsed.fragment
            or (parsed.scheme != "https" and not local_http)):
        shape = f"scheme={parsed.scheme!r} host={parsed.hostname!r} port={parsed.port!r} path={parsed.path!r}"
        raise OAuthConfigurationError("GitHub OAuth requires HTTPS, except a localhost HTTP callback, and no URL path (" + shape + ")." )
    return raw


def redirect_uri() -> str:
    return public_base_url() + "/redirect/github"


def client() -> GitHubAppClient:
    client_id, client_secret = os.environ.get("GITHUB_CLIENT_ID"), os.environ.get("GITHUB_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise OAuthConfigurationError("GitHub OAuth is not configured.")
    # A client keeps the token exchange result on itself, so never share it
    # across concurrent browser requests.
    return GitHubAppClient(client_id, client_secret, scope="read:user user:email")


def new_state() -> str:
    return secrets.token_urlsafe(32)


def begin(sess, state: str | None = None, signup: bool = False, link_session_id: str | None = None) -> str:
    state = state or new_state()
    pending = {"value": state, "expires_at": int(time.time()) + OAUTH_STATE_TTL_SECONDS, "signup": signup}
    if link_session_id is not None:
        pending["link_session_id"] = link_session_id
    sess[OAUTH_STATE_KEY] = pending
    return client().login_link(redirect_uri(), state=state)


def consume_state(sess, state: str | None) -> dict | None:
    pending = sess.pop(OAUTH_STATE_KEY, None)
    if not (isinstance(pending, dict) and isinstance(pending.get("value"), str)
            and isinstance(pending.get("expires_at"), int) and isinstance(state, str)
            and time.time() <= pending["expires_at"]
            and secrets.compare_digest(pending["value"], state)):
        return None
    return pending


async def profile(code: str) -> dict[str, str]:
    if not isinstance(code, str) or not code or len(code) > 2048:
        raise ValueError("Invalid authorization response")
    cli = client()
    # FastHTML's AppClient supplies provider metadata and authorization URLs.
    # Exchange here without debug logging OAuth response bodies or tokens.
    async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as http:
        token_response = await http.post(cli.token_url, data={
            "client_id": cli.client_id, "client_secret": cli.client_secret,
            "code": code, "redirect_uri": redirect_uri(), "grant_type": "authorization_code"},
            headers={"Accept": "application/json"})
        token_response.raise_for_status()
        token_body = token_response.json()
        token = token_body.get("access_token") if isinstance(token_body, dict) else None
        if not isinstance(token, str) or not token:
            raise ValueError("GitHub token response was incomplete")
        info_response = await http.get(cli.info_url, headers={
            "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28"})
        info_response.raise_for_status()
        info = info_response.json()
        if not isinstance(info, dict):
            raise ValueError("GitHub profile response was invalid")
        subject = info.get(cli.id_key)
        if not isinstance(subject, (str, int)) or not str(subject):
            raise ValueError("GitHub profile did not include a stable identity")
        response = await http.get("https://api.github.com/user/emails", headers={
            "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28"})
        response.raise_for_status()
    emails = response.json()
    if not isinstance(emails, list):
        raise ValueError("GitHub email response was invalid")
    primary = next((item for item in emails if isinstance(item, dict) and item.get("primary") is True
                    and item.get("verified") is True and isinstance(item.get("email"), str)), None)
    if primary is None:
        raise ValueError("GitHub must provide a verified primary email address")
    return {"provider": "github", "subject": str(subject), "email": primary["email"], "email_verified": True}
