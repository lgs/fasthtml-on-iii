"""Public registration retains CSRF, bounded validation and real auth ownership."""
import re
from starlette.testclient import TestClient
from app import app
import routes.login
from iii.errors import InvocationError


def csrf(page):
    return re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)


def test_signup_validates_before_call_and_never_reflects_password(monkeypatch):
    calls = []
    async def call(fn, payload):
        calls.append((fn, payload))
        return {'ok': True}
    monkeypatch.setattr(routes.login, 'call', call)
    with TestClient(app, base_url='https://testserver') as c:
        page = c.get('/signup')
        assert page.status_code == 200
        assert 'autocomplete="new-password"' in page.text
        assert 'name="invitation"' not in page.text
        assert 'href="/login"' in page.text
        data = {'email': 'new@example.com', 'password': 'unique-private-password',
                'password_confirm': 'unique-private-password'}
        assert c.post('/signup', data=data).status_code == 403
        mismatch = c.post('/signup', data={**data, 'csrf': csrf(page), 'password_confirm': 'mismatch'})
        assert mismatch.status_code == 422
        assert data['password'] not in mismatch.text
        assert calls == []
        result = c.post('/signup', data={**data, 'csrf': csrf(page)}, follow_redirects=False)
        assert result.status_code == 303
        assert result.headers['location'] == '/login?registered=1'
        assert calls[0][0] == 'auth::signup'
        assert set(calls[0][1]) == {'email', 'password', 'client_ip'}
        assert 'Account created' in c.get(result.headers['location']).text
        assert c.get('/tasks', follow_redirects=False).status_code == 303


def test_signup_safe_duplicate_error_and_invalid_login(monkeypatch):
    async def call(fn, payload):
        code = 'ACCOUNT_EXISTS' if fn == 'auth::signup' else 'INVALID_CREDENTIALS'
        raise InvocationError('INVOCATION_FAILED', code + ': internal detail never rendered')
    monkeypatch.setattr(routes.login, 'call', call)
    with TestClient(app, base_url='https://testserver') as c:
        token = csrf(c.get('/signup'))
        result = c.post('/signup', data={'csrf': token, 'email': 'same@example.com',
                         'password': 'long-private-password', 'password_confirm': 'long-private-password'})
        assert result.status_code == 409
        assert 'Sign in instead' in result.text
        assert 'internal detail' not in result.text
        result = c.post('/login', data={'csrf': token, 'email': 'same@example.com', 'password': 'wrong'})
        assert result.status_code == 401
