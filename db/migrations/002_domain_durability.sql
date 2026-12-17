-- SQLite >= 3.35 ONLY. Run once through db/migrate.py, with writers stopped.
ALTER TABLE tasks ADD COLUMN version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1);
CREATE INDEX idx_tasks_page ON tasks(tenant_id, created_at DESC, id DESC);
CREATE TABLE domain_write_lock (id INTEGER PRIMARY KEY CHECK(id = 1), token INTEGER NOT NULL);
INSERT INTO domain_write_lock VALUES (1, 0);
CREATE TABLE task_commands (
 tenant_id TEXT NOT NULL, actor_user_id TEXT NOT NULL, command_id TEXT NOT NULL,
 fingerprint TEXT NOT NULL, response_json TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY (tenant_id, actor_user_id, command_id)
);
CREATE TABLE task_outbox (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE,
 tenant_id TEXT NOT NULL, actor_user_id TEXT NOT NULL, action TEXT NOT NULL
 CHECK(action IN ('created','updated','deleted')), task_id TEXT NOT NULL,
 task_version INTEGER NOT NULL CHECK(task_version >= 1), payload_json TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX idx_outbox_tenant_seq ON task_outbox(tenant_id, seq);
CREATE TABLE task_outbox_delivery (
 event_id TEXT PRIMARY KEY REFERENCES task_outbox(event_id),
 next_attempt_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 acknowledged_at TEXT
);
CREATE INDEX idx_delivery_due ON task_outbox_delivery(acknowledged_at, next_attempt_at);
-- Existing deployments may already have this legacy table. Preserve all rows.
CREATE TABLE IF NOT EXISTS audit_log (
 id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, action TEXT NOT NULL,
 task_id TEXT, payload_json TEXT NOT NULL, created_at TEXT NOT NULL
);
ALTER TABLE audit_log ADD COLUMN actor_user_id TEXT NOT NULL DEFAULT 'legacy:unknown';
ALTER TABLE audit_log ADD COLUMN event_seq INTEGER;
CREATE UNIQUE INDEX uq_audit_event_seq ON audit_log(event_seq) WHERE event_seq IS NOT NULL;
CREATE INDEX idx_audit_tenant_page ON audit_log(tenant_id, created_at DESC, id DESC);
CREATE TRIGGER task_outbox_no_update BEFORE UPDATE ON task_outbox BEGIN SELECT RAISE(ABORT, 'immutable outbox'); END;
CREATE TRIGGER task_outbox_no_delete BEFORE DELETE ON task_outbox BEGIN SELECT RAISE(ABORT, 'immutable outbox'); END;
CREATE TRIGGER task_commands_no_update BEFORE UPDATE ON task_commands BEGIN SELECT RAISE(ABORT, 'immutable command'); END;
CREATE TRIGGER task_commands_no_delete BEFORE DELETE ON task_commands BEGIN SELECT RAISE(ABORT, 'immutable command'); END;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'immutable audit'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT, 'immutable audit'); END;
