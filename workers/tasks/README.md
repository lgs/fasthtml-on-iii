# Task domain worker

Owns authenticated task commands, transactional outbox and tenant-scoped replay on the named `primary` database. Local SQLite and iii Cloud PostgreSQL are supported via explicit `DOMAIN_DB_DIALECT`; see [deployment/migrations](../../docs/deployment/DEPLOYMENT.md#postgresql-migrations) and [architecture](../../docs/ARCHITECTURE.md). Do not apply SQLite migrations to PostgreSQL.

## Public API

Authoritative JSON Schemas: [`src/schemas.ts`](src/schemas.ts). All calls require `session_id`; `auth::verify` supplies tenant and actor. Unknown fields (including caller tenant/actor) are rejected.

| Function | Contract |
|---|---|
| `tasks::create` | `session_id,title,idempotency_key`; title trimmed, 1–200 characters, key 1–128 |
| `tasks::update` / `tasks::toggle` | `session_id,task_id,done,expected_version,command_id`; desired state (never flip), positive integer version |
| `tasks::delete_` | `session_id,task_id,expected_version,command_id` |
| `tasks::list` | `session_id,q?,status?,limit?,cursor?`; literal search, limit 1–200 (default 50); counts before status/pagination, keyset cursor scoped to tenant/query/status |
| `tasks::events` | `session_id,after?,limit?`; decimal string cursor from committed sequence, default `0`, limit default 100/max 200; tenant-filtered, gaps normal |

Mutations return `{ok:true,task,event_id,event_cursor}`. Deletes return a tombstone; successful desired-state no-ops still increment version. Same tenant/actor command key + fingerprint returns original result even after deletion; different request yields `IDEMPOTENCY_CONFLICT`. Retry `UNAVAILABLE` with the same key after ambiguous commits; reconcile `VERSION_CONFLICT` before issuing a new key. Failure envelope: `{ok:false,error:{code,message,retryable}}`. Keyset pages are not cross-request snapshots. SQLite uses `instr(lower(...))`, PostgreSQL `strpos(lower(...))`; collation/case-folding depends on the database.

## Durable audit and lifecycle

- The command, task mutation and event/delivery rows commit in one transaction. Committed event IDs publish to `task-audit-v1`; audit acknowledges only matching persisted content, never a queue receipt. Cron (`*/15 * * * * *`) and delivery-row insert observers retry bounded batches of 50 claims with a 60-second lease. Queue loss/DLQ does not remove outbox history; see [audit](../audit/README.md).
- Restrict raw database, internal dispatch and audit ingestion to trusted workers. Same-tenant access is shared; no per-task role model. Verify observer acceptance and end-to-end delivery. Shutdown disposes observers, stops admission and drains bounded in-flight calls; abrupt exits depend on database rollback/expiry and outbox recovery.
- Append-only commands, events and audit require an archival watermark before pruning. Monitor contention, query/scan costs and oldest unacknowledged delivery. No global dispatch quota, high-availability or load guarantee.

Run the [shared validation gates](../../docs/deployment/DEPLOYMENT.md#tests), including the isolated PostgreSQL gate and live contract tests where authorized. Isolated adapters do not prove managed broker recovery or production capacity.
