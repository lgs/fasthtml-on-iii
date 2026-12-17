"""Browser-level authentication regression tests with isolated provider/worker doubles."""
import os
import socket
import threading
import time
from urllib.parse import parse_qs, urlsplit

import pytest
import uvicorn

pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect


@pytest.mark.browser
def test_email_link_and_github_login(monkeypatch):
    monkeypatch.setenv('WEBUI_OFFLINE', '1')
    monkeypatch.setenv('TASKFLOW_ENV', 'development')
    monkeypatch.setenv('TASKFLOW_PUBLIC_BASE_URL', 'http://localhost:3111')
    monkeypatch.setenv('GITHUB_CLIENT_ID', 'test-client')
    monkeypatch.setenv('GITHUB_CLIENT_SECRET', 'test-secret')
    import iii_client
    import routes.login as login
    import routes.index as index
    from app import app

    state = {'linked': False, 'sessions': set(), 'signup': False, 'email_created': False}
    async def call(name, payload):
        if name == 'auth::signup':
            assert set(payload) == {'email', 'password', 'client_ip'}
            assert payload['email'] == 'test@example.com' and payload['password'] == 'password1234'
            state['email_created'] = True; return {'ok': True}
        if name == 'auth::login':
            assert payload['email'] == 'test@example.com' and payload['password'] == 'password1234'
            state['sessions'].add('session'); return {'session_id': 'session'}
        if name == 'auth::verify':
            return {'user_id': 'user', 'tenant_id': 'tenant', 'email': 'test@example.com'} if payload['session_id'] in state['sessions'] else {}
        if name == 'auth::logout':
            state['sessions'].discard(payload['session_id']); return {'ok': True}
        if name == 'auth::oauth-link-status': return {'linked': state['linked']}
        if name == 'auth::oauth-link': state['linked'] = True; return {'ok': True}
        if name == 'auth::oauth-signup':
            assert state['signup']; state['sessions'].add('session'); return {'session_id': 'session'}
        if name == 'auth::oauth-begin-signup': state['signup'] = True; return {'ok': True}
        if name == 'tasks::list': return {'tasks': [], 'counts': {'total': 0, 'open': 0, 'done': 0}}
        raise AssertionError(name)
    async def profile(code):
        assert code == 'test-code'
        return {'provider': 'github', 'subject': '123', 'email': 'test@example.com', 'email_verified': True}
    monkeypatch.setattr(iii_client, 'call', call)
    monkeypatch.setattr(login, 'call', call)
    monkeypatch.setattr(index, 'call', call)
    monkeypatch.setattr(login, 'github_profile', profile)
    sock = socket.socket(); sock.bind(('127.0.0.1', 0)); sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level='error', lifespan='off'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True); thread.start()
    try:
        for _ in range(100):
            if server.started: break
            time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            base = f'http://127.0.0.1:{port}'
            def authorize(route):
                response = route.fetch(max_redirects=0)
                location = response.headers.get('location', '')
                if location.startswith('https://github.com/login/oauth/authorize'):
                    query = parse_qs(urlsplit(location).query)
                    headers = dict(response.headers)
                    headers['location'] = base + '/redirect/github?code=test-code&state=' + query['state'][0] + '&iss=https%3A%2F%2Fgithub.com%2Flogin%2Foauth'
                    route.fulfill(response=response, headers=headers)
                else:
                    route.fulfill(response=response)
            for path in ('/account/github/link', '/login/github', '/signup/github'):
                page.route('**' + path, authorize)
            for width in (320, 390, 1280):
                page.set_viewport_size({'width': width, 'height': 850})
                page.goto(base + '/')
                expect(page.locator('main').get_by_role('link', name='Create account', exact=True).first).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.locator('main').get_by_role('link', name='Create account', exact=True).first.click()
                expect(page).to_have_url(base + '/signup')
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                expect(page.get_by_role('link', name='Continue with GitHub')).to_be_visible()
                assert page.get_by_label('Invitation code').count() == 0
            page.get_by_label('Email address').fill('test@example.com')
            page.get_by_label('Password', exact=True).fill('password1234')
            page.get_by_label('Confirm password').fill('password1234')
            page.get_by_role('button', name='Create account', exact=True).click()
            expect(page).to_have_url(base + '/login?registered=1')
            assert state['email_created']
            page.get_by_label('Email address').fill('test@example.com')
            page.get_by_label('Password').fill('password1234')
            page.get_by_role('button', name='Log in to TaskFlow').click()
            expect(page).to_have_url(base + '/dashboard')
            page.goto(base + '/account')
            page.get_by_role('button', name='Link GitHub').click()
            expect(page.get_by_text('GitHub is linked to this account.')).to_be_visible()
            page.get_by_role('button', name='Sign out').click()
            page.get_by_role('link', name='Continue with GitHub').click()
            expect(page).to_have_url(base + '/dashboard')
            page.get_by_role('button', name='Sign out').click()
            page.goto(base + '/signup')
            page.get_by_role('link', name='Continue with GitHub').click()
            expect(page).to_have_url(base + '/dashboard')
            assert state['signup']
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        sock.close()
