"""Verify restored credentials and private tasks through HTTPS, then remove test tasks."""
import argparse
import json
from playwright.sync_api import sync_playwright, expect
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--base-url', required=True); p.add_argument('--accounts', required=True)
p.add_argument('--allow-local-tls', action='store_true'); a = p.parse_args()
accounts = json.load(open(a.accounts)); base = a.base_url.rstrip('/')
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    for account in accounts:
        context = browser.new_context(ignore_https_errors=a.allow_local_tls)
        page = context.new_page(); page.goto(base+'/login')
        page.get_by_placeholder('you@example.com').fill(account['email'])
        page.get_by_placeholder('Password', exact=True).fill(account['password'])
        page.get_by_role('button', name='Log in to TaskFlow').click()
        expect(page).to_have_url(base+'/dashboard'); page.goto(base+'/tasks')
        for other in accounts:
            row = page.locator('li.task-item', has_text=other['title'])
            expect(row).to_have_count(1 if other == account else 0)
        row = page.locator('li.task-item', has_text=account['title'])
        expect(row.locator('span.done')).to_have_count(1)
        row.get_by_role('button', name='Delete').click(); expect(row).to_have_count(0)
        page.get_by_role('button', name='Sign out').click(); expect(page).to_have_url(base+'/login')
        context.close()
    browser.close()
print('PASS: restored user credentials, completed private tasks, cross-tenant isolation, delete and logout')
