# Next steps

Only open work; verified implementation and dated rollout evidence are in [architecture](ARCHITECTURE.md) and [cloud migration log](deployment/III_CLOUD_MIGRATION_2026-12-17.md).

## Operations and data

- Establish managed PostgreSQL backup retention and encrypted offsite policy as appropriate; test a restore to an isolated database. Verify state/queue persistence and recovery. No production restore was tested in the migration session.
- Validate public ingress and internal engine ACLs; `TASKFLOW_AUTH_MESH_ACL_CONFIRMED=1` is not enforcement. Exercise a controlled production CRUD/audit/replay and tenant-isolation smoke test with approved test data.
- Add uptime and resource alerts: readiness, PostgreSQL growth/connections, unacknowledged outbox age, queue/DLQ, backup age. Measure load, interruption/restart and failover limits before any multi-replica rollout.
- Design replay-safe archival/watermarks for append-only commands, outbox and audit; no deletion policy is implemented. Import legacy SQLite data only if requested, with a separate migration and reconciliation plan.

## Product

- Connect dashboard activity to the authenticated `/events-sse` endpoint. The edge works for signed-in browsers; dashboard live activity is not wired yet.
- If needed, enable and separately verify invitation onboarding and GitHub OAuth on iii Cloud; no automatic GitHub repo grant or email delivery. Existing password login and local identity linking are implemented.
- Extend OAuth providers/token storage only with actual product requirements. State-backed auth and owner-specific probes require explicit design before horizontal scaling.
