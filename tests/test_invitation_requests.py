"""Public request form retains CSRF and delegates authorization to auth."""
from starlette.testclient import TestClient
from app import app
import routes.login
from test_signup import csrf


def test_request_submission_and_csrf(monkeypatch):
    calls = []
    async def call(fn, payload):
        calls.append((fn, payload))
        return {'ok': True}
    monkeypatch.setattr(routes.login, 'call', call)
    with TestClient(app, base_url='https://testserver') as c:
        form = c.get('/request-invitation')
        assert form.status_code == 200
        assert form.text.count('type="checkbox"') == 2
        assert 'Private GitHub Repository' in form.text
        assert form.text.count('accent-[var(--accent)]') == 2
        assert form.text.count('flex min-h-11 cursor-pointer items-center gap-3') == 2
        assert c.post('/request-invitation', data={'email': 'new@example.com', 'csrf': csrf(form)}).status_code == 422
        assert c.post('/request-invitation', data={'email': 'new@example.com'}).status_code == 403
        assert not calls
        result = c.post('/request-invitation', data={'email': 'new@example.com', 'csrf': csrf(form), 'access': ['sandbox', 'repository']})
        assert result.status_code == 200
        assert 'Request received' in result.text
        assert calls[0][0] == 'auth::request-invitation'
        assert calls[0][1]['access'] == ['sandbox', 'repository']
        assert c.get('/admin/invitations', follow_redirects=False).status_code == 303


def test_admin_replacement_action_and_csrf(monkeypatch):
    import iii_client
    calls = []
    async def call(fn, payload):
        calls.append((fn, payload))
        if fn == 'auth::verify':
            return {'user_id': 'admin', 'tenant_id': 't', 'email': 'admin@example.com'}
        if fn == 'auth::list-invitations':
            return {'rows': [{'id': status, 'email': status + '@example.com', 'status': status,
                              'created_at': '2026-01-01', 'sandbox_access': 1, 'repository_access': 1} for status in ('pending', 'approved', 'rejected')]}
        if fn == 'auth::review-invitation':
            assert payload['decision'] == 'replace'
            assert payload['id'] == 'approved'
            return {'ok': True, 'email': 'approved@example.com', 'invitation': 'new-private-code'}
        raise AssertionError(fn)
    monkeypatch.setattr(routes.login, 'call', call)
    monkeypatch.setattr(iii_client, 'call', call)
    with TestClient(app, base_url='https://testserver') as c:
        from itsdangerous import TimestampSigner
        from base64 import b64encode
        import json
        from app import session_settings
        cookie = TimestampSigner(session_settings()['secret_key']).sign(
            b64encode(json.dumps({'session_id': 'admin-session', 'csrf': 'test-csrf'}).encode())).decode()
        c.cookies.set('taskflow_session', cookie)
        listing = c.get('/admin/invitations')
        assert listing.status_code == 200
        assert 'Live App Sandbox (OVHcloud VPS), Private GitHub Repository' in listing.text
        assert 'must be granted separately on GitHub' in listing.text
        assert listing.text.count('Generate replacement code') == 1
        data = {'id': 'approved', 'decision': 'replace'}
        assert c.post('/admin/invitations', data=data).status_code == 403
        assert not any(fn == 'auth::review-invitation' for fn, _ in calls)
        result = c.post('/admin/invitations', data={**data, 'csrf': 'test-csrf'})
        assert result.status_code == 200
        assert 'Replacement invitation code' in result.text
        assert 'new-private-code' in result.text
        assert 'Earlier unexpired codes remain valid' in result.text
        assert result.headers['cache-control'] == 'no-store'
