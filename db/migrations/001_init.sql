-- TaskFlow schema. SQLite-compatible DDL (dev runs sqlite via the database
-- worker's zero-config default); for postgres swap the two seed statements
-- for ON CONFLICT DO NOTHING variants. Timestamps are ISO strings set by the
-- workers, so the same DDL runs on both drivers.

CREATE TABLE IF NOT EXISTS tenants (
  id    TEXT PRIMARY KEY,
  name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  id            TEXT PRIMARY KEY,
  email         TEXT NOT NULL UNIQUE,
  tenant_id     TEXT NOT NULL REFERENCES tenants(id),
  password_hash TEXT NOT NULL,
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
  id              TEXT PRIMARY KEY,
  tenant_id       TEXT NOT NULL,
  title           TEXT NOT NULL,
  done            INTEGER NOT NULL DEFAULT 0,
  idempotency_key TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_tenant ON tasks(tenant_id, done);
CREATE INDEX IF NOT EXISTS idx_users_tenant ON users(tenant_id);

-- Retry safety: same tenant + idempotency key cannot produce two tasks.
CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_idem
  ON tasks(tenant_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

-- Demo tenant (auth worker provisions users on first login in demo mode).
INSERT INTO tenants (id, name) VALUES ('t-demo', 'Demo Tenant')
  ON CONFLICT (id) DO NOTHING;
