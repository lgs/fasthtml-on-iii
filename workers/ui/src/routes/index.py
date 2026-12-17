"""Dashboard uses authoritative aggregate counts; live transport is not advertised."""
from __future__ import annotations

from fasthtml.common import A, H1, H2, Li, P, Section, Span, Ul
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app import rt
from auth import ensure_csrf
from components.layout import page
from components.task import stats_cards
from errors import checked
from iii_client import call


def require_auth(req: Request) -> dict:
    auth = req.scope.get("auth")
    if not auth:
        raise HTTPException(401)
    return auth


@rt("/")
async def home(req: Request, sess):
    from components.landing import landing_page
    auth = req.scope.get("auth")
    return landing_page(ensure_csrf(sess), auth.get("email") if auth else None)


@rt("/about", methods=["GET"])
async def about(req: Request, sess):
    from components.about import about_page
    auth = req.scope.get("auth")
    return about_page(ensure_csrf(sess), auth.get("email") if auth else None)


@rt("/dashboard")
async def dashboard(req: Request, sess):
    a = require_auth(req)
    csrf = ensure_csrf(sess)
    res = checked(await call("tasks::list", {"session_id": a["session_id"], "q": "", "status": "all", "limit": 10, "cursor": None}))
    recent = [Li(Span(t["title"]), Span("Done" if t["done"] else "Open", cls="badge"), cls="task-item") for t in res["tasks"][:5]]
    return page(
        "Dashboard", H1("Dashboard"), stats_cards(res["counts"]),
        Section(H2("Recent tasks"), Ul(*recent, cls="task-list") if recent else P("No tasks yet."), A("View and manage tasks", href="/tasks"), cls="card"),
        Section(H2("Activity"), P("Live activity is unavailable. Refresh this page to see current task counts."), A("Refresh dashboard", href="/dashboard"), cls="card"),
        active="dashboard", email=a["email"], csrf=csrf,
    )
