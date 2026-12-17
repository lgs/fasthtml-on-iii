"""Retired invitation surfaces must not be registered or advertised."""
from app import app
import routes.login
from starlette.testclient import TestClient
from main import _HTTP_BINDINGS


def test_invitation_surfaces_retired():
    for path in ('/request-invitation', '/admin/invitations'):
        assert all(getattr(r, 'path', None) != path for r in app.routes)
        assert all(binding[0] != path for binding in _HTTP_BINDINGS)
    with TestClient(app, base_url='https://testserver') as client:
        for path in ('/', '/about', '/login', '/signup'):
            assert '/request-invitation' not in client.get(path).text
            assert 'Invitation code' not in client.get(path).text
