-- PostgreSQL baseline corresponding to SQLite migrations 001–006.
-- Keep wire-facing IDs, ISO timestamps, and JSON payloads as text.
CREATE TABLE tenants (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL
);
CREATE TABLE users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  tenant_id TEXT NOT NULL REFERENCES tenants(id),
  password_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_users_tenant ON users(tenant_id);
CREATE TABLE tasks (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  title TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0,1)),
  idempotency_key TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1)
);
CREATE INDEX idx_tasks_tenant ON tasks(tenant_id, done);
CREATE UNIQUE INDEX uq_tasks_idem ON tasks(tenant_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX idx_tasks_page ON tasks(tenant_id, created_at DESC, id DESC);
CREATE TABLE domain_write_lock (id INTEGER PRIMARY KEY CHECK (id = 1), token INTEGER NOT NULL);
INSERT INTO domain_write_lock VALUES (1, 0);
CREATE TABLE task_commands (
  tenant_id TEXT NOT NULL, actor_user_id TEXT NOT NULL, command_id TEXT NOT NULL,
  fingerprint TEXT NOT NULL, response_json TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, actor_user_id, command_id)
);
CREATE TABLE task_outbox (
  seq BIGINT GENERATED ALWAYS AS IDENTITY (MAXVALUE 9007199254740991) PRIMARY KEY,
  event_id TEXT NOT NULL UNIQUE, tenant_id TEXT NOT NULL, actor_user_id TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('created','updated','deleted')), task_id TEXT NOT NULL,
  task_version INTEGER NOT NULL CHECK (task_version >= 1), payload_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX idx_outbox_tenant_seq ON task_outbox(tenant_id, seq);
CREATE TABLE task_outbox_delivery (
  event_id TEXT PRIMARY KEY REFERENCES task_outbox(event_id),
  next_attempt_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, acknowledged_at TEXT
);
CREATE INDEX idx_delivery_due ON task_outbox_delivery(acknowledged_at, next_attempt_at);
CREATE TABLE audit_log (
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, action TEXT NOT NULL, task_id TEXT,
  payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
  actor_user_id TEXT NOT NULL DEFAULT 'legacy:unknown', event_seq BIGINT
    CHECK (event_seq BETWEEN 1 AND 9007199254740991)
);
CREATE UNIQUE INDEX uq_audit_event_seq ON audit_log(event_seq) WHERE event_seq IS NOT NULL;
CREATE INDEX idx_audit_tenant_page ON audit_log(tenant_id, created_at DESC, id DESC);
CREATE FUNCTION taskflow_deny_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'immutable TaskFlow history';
END;
$$;
CREATE TRIGGER task_outbox_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON task_outbox
  FOR EACH STATEMENT EXECUTE FUNCTION taskflow_deny_mutation();
CREATE TRIGGER task_commands_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON task_commands
  FOR EACH STATEMENT EXECUTE FUNCTION taskflow_deny_mutation();
CREATE TRIGGER audit_log_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION taskflow_deny_mutation();
CREATE TABLE used_invitations (
  nonce TEXT PRIMARY KEY, email TEXT NOT NULL, used_at TEXT NOT NULL
);
CREATE TABLE invitation_requests (
  id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  created_at TEXT NOT NULL, reviewed_at TEXT,
  sandbox_access INTEGER NOT NULL DEFAULT 1 CHECK (sandbox_access IN (0,1)),
  repository_access INTEGER NOT NULL DEFAULT 0 CHECK (repository_access IN (0,1))
);
CREATE TABLE oauth_identities (
  provider TEXT NOT NULL CHECK (provider IN ('github')), subject TEXT NOT NULL,
  user_id TEXT NOT NULL REFERENCES users(id), email TEXT NOT NULL,
  created_at TEXT NOT NULL, last_login_at TEXT NOT NULL,
  PRIMARY KEY (provider, subject), UNIQUE (user_id, provider)
);
CREATE INDEX idx_oauth_identities_user ON oauth_identities(user_id);
