# Immutable audit projection

`audit::record({event_id})` is **internal**: reads the committed `task_outbox` event; the queue payload cannot choose actor, tenant or content. A transaction inserts `audit_log` idempotently and acknowledges the delivery only when stored content matches; a follow-up read verifies acknowledgement. Failed/lost acknowledgement permits safe retry. Unknown events reject; errors reject to the queue rather than returning success.

`audit::list({session_id,limit?,cursor?})` derives tenant and user from `auth::verify`; default limit 100 (1–200). Returns `{ok:true,events,next_cursor}` sorted by `created_at DESC,id DESC`, or structured failure. Same-tenant members can read tenant audit entries. Cursor is tenant-bound keyset, not an authorization token. See [`src/schemas.ts`](src/schemas.ts).

Observes `queue::on-message` on `task-audit-v1` with five retries and 1000ms backoff; `ready()` acknowledges registration. SQLite and PostgreSQL use explicit dialect binding. No audit retention is enabled; update/delete triggers preserve immutable history. See [task domain](../tasks/README.md) for outbox recovery/capacity semantics and the [deployment guide](../../docs/deployment/DEPLOYMENT.md#tests) for common validation gates.
