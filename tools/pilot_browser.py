"""HTTPS pilot release gate: invitation controls, tenant isolation and task lifecycle."""
import argparse
import json
import os
import importlib.util
from pathlib import Path
import secrets
import time
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('invite', ROOT/'deploy/railway/invite.py')
invite = importlib.util.module_from_spec(spec); spec.loader.exec_module(invite)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--base-url', required=True)
parser.add_argument('--env-file', type=Path, required=True)
parser.add_argument('--allow-local-tls', action='store_true')
parser.add_argument('--retain-tasks', action='store_true')
parser.add_argument('--accounts-output', type=Path)
args = parser.parse_args()
values = dict(line.split('=',1) for line in args.env_file.read_text().splitlines() if '=' in line)
base = args.base_url.rstrip('/')
accounts = []
run = secrets.token_hex(6)
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    for i in range(2):
        email = f'pilot-{run}-{i}@example.test'
        password = secrets.token_urlsafe(24)
        token = invite.issue(email, values['TASKFLOW_INVITE_SECRET'])
        context = browser.new_context(ignore_https_errors=args.allow_local_tls)
        page = context.new_page()
        page.goto(base+'/signup')
        expect(page.get_by_text('Registration is invite-only', exact=False)).to_be_visible()
        def fill_invite(code):
            page.get_by_placeholder('Paste your invitation code').fill(code)
            page.get_by_placeholder('you@example.com').fill(email)
            page.get_by_placeholder('At least 12 characters').fill(password)
            page.get_by_placeholder('Repeat your password').fill(password)
        fill_invite('invalid-invitation')
        page.get_by_role('button', name='Create account', exact=True).click()
        expect(page.locator('p.error[role=alert]')).to_contain_text('Invitation is invalid')
        fill_invite(token)
        page.get_by_role('button', name='Create account', exact=True).click()
        expect(page).to_have_url(base+'/login?registered=1')
        page.get_by_placeholder('you@example.com').fill(email)
        page.get_by_placeholder('Password', exact=True).fill(password)
        page.get_by_role('button', name='Log in to TaskFlow').click()
        expect(page).to_have_url(base+'/dashboard')
        assert any(c['name']=='taskflow_session' and c['secure'] and c['httpOnly'] for c in context.cookies())
        response = page.goto(base+'/tasks')
        assert response.headers.get('strict-transport-security')
        title = f'Private pilot task {run}-{i}'
        if i:
            expect(page.locator('li.task-item', has_text=accounts[0]['title'])).to_have_count(0)
        page.get_by_placeholder('What needs doing?').fill(title)
        page.get_by_role('button', name='Add task').click()
        row = page.locator('li.task-item', has_text=title)
        expect(row).to_have_count(1)
        row.get_by_role('button', name='Complete').click()
        expect(row.locator('span.done')).to_have_count(1)
        if i and not args.retain_tasks:
            row.get_by_role('button', name='Delete').click()
            expect(row).to_have_count(0)
        page.get_by_role('button', name='Sign out').click()
        expect(page).to_have_url(base+'/login')
        # The redeemed invitation must not create another user/tenant.
        page.goto(base+'/signup'); fill_invite(token)
        page.get_by_role('button', name='Create account', exact=True).click()
        expect(page.locator('p.error[role=alert]')).to_contain_text('Invitation is invalid')
        # Sign in again: registration and credentials are durable, not demo provisioning.
        page.goto(base+'/login')
        page.get_by_placeholder('you@example.com').fill(email)
        page.get_by_placeholder('Password', exact=True).fill('incorrect-password')
        page.get_by_role('button', name='Log in to TaskFlow').click()
        expect(page.locator('p.error[role=alert]')).to_contain_text('Invalid email or password')
        page.get_by_placeholder('Password', exact=True).fill(password)
        page.get_by_role('button', name='Log in to TaskFlow').click()
        expect(page).to_have_url(base+'/dashboard')
        page.get_by_role('button', name='Sign out').click()
        accounts.append({'email':email,'password':password,'title':title})
        context.close()
    context = browser.new_context(ignore_https_errors=args.allow_local_tls)
    page = context.new_page(); page.goto(base+'/login')
    page.get_by_placeholder('you@example.com').fill(accounts[0]['email'])
    page.get_by_placeholder('Password', exact=True).fill(accounts[0]['password'])
    page.get_by_role('button', name='Log in to TaskFlow').click()
    page.goto(base+'/tasks')
    row = page.locator('li.task-item', has_text=accounts[0]['title'])
    expect(row).to_have_count(1)
    if not args.retain_tasks:
        row.get_by_role('button', name='Delete').click(); expect(row).to_have_count(0)
    page.get_by_role('button', name='Sign out').click()
    browser.close()
if args.accounts_output:
    fd = os.open(args.accounts_output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(accounts, f)
print('PASS: two invited accounts, invalid/reused invitation denial, private tenants, HTTPS sign-in, Secure cookies, HSTS, task create/complete/delete, logout and later sign-in')
