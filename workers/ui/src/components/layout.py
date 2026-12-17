"""Pure FastHTML layout; the only remote asset is version- and SRI-pinned."""
from __future__ import annotations

import os

from fasthtml.common import A, Body, Button, Div, Form, Head, Header, Html, Input, Link, Main, Meta, Nav, P, Script, Span, Title

HTMX_URL = "https://cdn.jsdelivr.net/npm/htmx.org@2.0.11/dist/htmx.min.js"
HTMX_INTEGRITY = "sha384-2OatzQy1H+Zd/IIrjr1TcuDGqLXeHhbooAyJY1KdQMKnr4LZ22k31GBLdYKHmVjg"


def head_elements():
    return [
        Meta(charset="utf-8"), Meta(name="viewport", content="width=device-width, initial-scale=1"),
        Meta(name="htmx-config", content='{"allowEval":false,"allowScriptTags":false,"includeIndicatorStyles":false,"selfRequestsOnly":true,"historyCacheSize":0}'),
        Link(rel="stylesheet", href="/static/taskflow.v1.css"),
        Link(rel="stylesheet", href="/static/landing.css"),
        Script(src=HTMX_URL, integrity=HTMX_INTEGRITY, crossorigin="anonymous", defer=True),
        Script(src="/static/taskflow.v1.js", defer=True),
        Script(src="/static/mermaid-init.js", type="module"),
    ]


def nav_bar(active: str, signed_in_email: str | None, csrf: str | None = None):
    def link(href, text, key):
        return A(text, href=href, aria_current="page" if key == active else None)
    return Header(Nav(
        A("TaskFlow", href="/", cls="brand"),
        Div(link("/about", "About", "about"),
            *([link("/dashboard", "Dashboard", "dashboard"), link("/tasks", "Tasks", "tasks"), link("/account", "Account", "account")] if signed_in_email else []), cls="nav-links"),
        Div(Span(signed_in_email, cls="nav-user"), Form(
            Input(type="hidden", name="csrf", value=csrf or ""),
            Button("Sign out", type="submit", cls="secondary"), action="/logout", method="post",
        ), cls="nav-links account") if signed_in_email else Div(link("/login", "Sign in", "login"), link("/signup", "Create account", "signup"), cls="nav-links account"),
        aria_label="Main navigation", cls="topbar-inner",
    ), cls="topbar")


def page(title_text: str, *content, active="", email=None, csrf=None):
    return (
        Title(f"{title_text} · TaskFlow"),
        A("Skip to content", href="#main-content", cls="skip-link"),
        nav_bar(active, email, csrf),
        Main(
            P("Demo mode — do not use real credentials or sensitive task data.", cls="demo-banner") if os.environ.get("TASKFLOW_DEMO_MODE") == "1" else None,
            Div(id="error-region", role="alert", tabindex="-1", aria_atomic="true"),
            *content, id="main-content", cls="container", tabindex="-1",
        ),
    )


def document(*content):
    """Explicit document for HTMLResponse paths; never stringify an FT tree."""
    titles = [node for node in content if getattr(node, "tag", "") == "title"]
    body = [node for node in content if getattr(node, "tag", "") != "title"]
    return Html(Head(*head_elements(), *titles), Body(*body), lang="en")
