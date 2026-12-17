from __future__ import annotations

import hashlib
import os
import time
from uuid import uuid4

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import Page, expect

BASE_URL = os.environ.get("TASKFLOW_BASE_URL", "http://localhost:3111")
III_URL = os.environ.get("III_URL", "ws://localhost:49134")
PASSWORD = "playwright-password"


def _scrypt_hash(password: str) -> str:
    """Hash in the exact grammar auth::login verifies (see workers/auth)."""
    salt = os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1,
                         dklen=64, maxmem=32 * 1024 * 1024)
    return f"scrypt$16384$8$1${salt.hex()}${key.hex()}"


@pytest.mark.browser
def test_login_create_toggle_delete(page: Page):
    # Seed a dedicated user row: the app provisions nothing by default.
    from iii import register_worker
    probe = register_worker(III_URL)
    tenant_id = f"tenant-pw-{uuid4()}"
    email = f"pw-{uuid4().hex[:8]}@playwright.test"
    probe.call({"function_id": "database::executeBatch", "payload": {"db": "primary", "statements": [
        {"sql": "INSERT INTO tenants (id, name) VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
         "params": [tenant_id, f"tenant-{tenant_id}"]},
        {"sql": ("INSERT INTO users (id, email, tenant_id, password_hash, created_at) "
                 "VALUES (?, ?, ?, ?, ?) ON CONFLICT (email) DO NOTHING"),
         "params": [str(uuid4()), email, tenant_id, _scrypt_hash(PASSWORD),
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())]},
    ]}})
    try:
        page.goto(f"{BASE_URL}/login")
        page.get_by_placeholder("you@example.com").fill(email)
        page.get_by_placeholder("Password").fill(PASSWORD)
        page.get_by_role("button", name="Log in to TaskFlow").click()
        expect(page).to_have_url(f"{BASE_URL}/")

        page.goto(f"{BASE_URL}/tasks")
        title = "Playwright task"
        page.get_by_placeholder("What needs doing?").fill(title)
        page.get_by_role("button", name="Add task").click()
        row = page.locator("li.task-item", has_text=title)
        expect(row).to_have_count(1)
        row.get_by_role("button", name="Complete").click()
        expect(row.locator("span.done")).to_have_count(1)
        row.get_by_role("button", name="Delete").click()
        expect(page.locator("li.task-item", has_text=title)).to_have_count(0)

        page.get_by_role("button", name="Sign out").click()
        expect(page).to_have_url(f"{BASE_URL}/login")
    finally:
        try:
            probe.call({"function_id": "database::executeBatch", "payload": {"db": "primary", "statements": [
                {"sql": "DELETE FROM users WHERE email = ?", "params": [email]},
                {"sql": "DELETE FROM tenants WHERE id = ?", "params": [tenant_id]},
            ]}})
        except Exception:
            pass
        probe.shutdown()
