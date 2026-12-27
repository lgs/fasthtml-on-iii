"""Public home must not weaken authenticated routes or CSRF protection."""
import os
import sys
from pathlib import Path

os.environ.setdefault("WEBUI_OFFLINE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workers/ui/src"))

from starlette.testclient import TestClient
from app import app
import routes.index
import routes.login
import routes.tasks
import iii_client


def client():
    return TestClient(app, base_url="https://testserver")


def test_public_home_and_shared_login():
    with client() as c:
        home = c.get("/")
        assert home.status_code == 200
        assert "FastHTML at the Edge." in home.text
        assert "Decomposed Workers at the Core." in home.text
        assert "Try a live task manager" in home.text
        assert 'href="/signup" class="landing-button"' in home.text
        assert 'href="/login" class="landing-button landing-button-secondary"' in home.text
        assert 'href="https://github.com/lgs/fasthtml-on-iii" class="landing-button landing-button-secondary"' in home.text
        assert "Open registration" in home.text
        assert "/request-invitation" not in home.text
        assert "Use an invitation" not in home.text
        assert "Star or fork on GitHub" not in home.text
        assert 'href="https://github.com/lgs/fasthtml-on-iii/blob/main/worker-compose.lock"' not in home.text
        assert 'hx-post="/auth/login"' not in home.text
        assert "2-second" not in home.text
        assert "Enter any email" not in home.text
        assert '<footer' in home.text
        assert 'href="#architecture"' in home.text
        assert "View System Architecture Blueprint ↓" in home.text
        assert 'id="architecture"' in home.text
        assert home.text.count('class="worker-node"') == 10
        assert 'Tenant-scoped PostgreSQL (SQLite locally)' in home.text
        assert 'href="/signup"' in home.text
        assert 'Single-replica iii Cloud application' in home.text
        assert "Local setup targets iii 0.28.x" in home.text
        assert "all five app workers use iii SDK 0.28.1" in home.text
        assert "FastHTML 0.15.5" in home.text
        assert "Pinned iii 0.26.0 CLI" not in home.text
        login = c.get("/login")
        assert login.status_code == 200
        for field in ('login-email', 'login-password'):
            assert f'id="{field}"' in login.text
        assert c.post("/login", data={"email": "test@example.com", "password": "not-real"}).status_code == 403
        protected = c.get("/tasks", follow_redirects=False)
        assert protected.status_code == 303
        assert protected.headers['location'] == '/login'


def test_authenticated_home_and_expired_session(monkeypatch):
    import re
    expired = False

    async def call(fn, payload):
        if fn == 'auth::login':
            return {'session_id': 'test-session'}
        if fn == 'auth::verify':
            return {'ok': False} if expired else {'user_id': 'u1', 'tenant_id': 't1', 'email': 'test@example.com'}
        if fn == 'tasks::list':
            return {'tasks': [], 'counts': {'total': 0, 'open': 0, 'done': 0}}
        raise AssertionError(fn)

    monkeypatch.setattr(iii_client, 'call', call)
    monkeypatch.setattr(routes.login, 'call', call)
    monkeypatch.setattr(routes.index, 'call', call)
    with client() as c:
        home = c.get('/login')
        csrf = re.search(r'name="csrf" value="([^"]+)"', home.text).group(1)
        logged_in = c.post('/login', data={'csrf': csrf, 'email': 'test@example.com', 'password': 'not-real'})
        assert logged_in.status_code == 200
        assert 'Recent tasks' in logged_in.text
        assert 'Recent tasks' in c.get('/dashboard').text
        assert 'href="/dashboard" class="landing-button"' in c.get('/').text
        for path in ("/login", "/signup"):
            assert c.get(path, follow_redirects=False).headers["location"] == "/dashboard"
        expired = True
        assert 'Build decomposed web apps' in c.get('/').text
        assert c.get('/tasks', follow_redirects=False).status_code == 303


def test_session_errors_distinguish_expiration_from_outage(monkeypatch):
    import asyncio
    from starlette.requests import Request
    from iii.errors import InvocationError
    from auth import login_required

    code = "SESSION_EXPIRED"

    async def call(fn, payload):
        assert fn == "auth::verify"
        raise InvocationError(code, "Session verification failed")

    monkeypatch.setattr(iii_client, "call", call)

    def check(path):
        req = Request({"type": "http", "method": "GET", "path": path,
                       "headers": [], "scheme": "https", "server": ("testserver", 443),
                       "query_string": b""})
        sess = {"session_id": "stale-session", "csrf": "old-token"}
        return asyncio.run(login_required(req, sess)), sess

    for path in ("/", "/about", "/login", "/signup"):
        response, sess = check(path)
        assert response is None
        assert sess == {}
    for path in ("/tasks", "/dashboard"):
        response, sess = check(path)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"
        assert sess == {}

    code = "AUTH_UNAVAILABLE"
    for path in ("/", "/tasks"):
        response, sess = check(path)
        assert response.status_code == 503
        assert sess["session_id"] == "stale-session"
