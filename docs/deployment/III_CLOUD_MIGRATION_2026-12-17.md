# iii Cloud migration and deployment log — 2026-12-17

**Outcome at verification:** [deployment #9](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/9) **Ready / Current**, commit `03c78db` on `main`; [TaskFlow](https://fasthtml-on-iii.iii.cloud) served the signed-in dashboard and authenticated SSE. This is a dated execution record, not a promise of current uptime. For repeatable instructions use the [deployment runbook](DEPLOYMENT.md).

## Scope and evidence

- Project `luca-soave/fasthtml-on-iii`, environment `production`, GitHub `lgs/fasthtml-on-iii`, manifest `worker-compose.yaml`.
- Investigated [failed deployment #4](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/4) and the operator-exported `logs-fasthtml-on-iii-production-2026-12-17T073923.log` (1,128 lines). The original log is not checked in; do not copy credentials or raw session/tenant tokens into docs.
- The earlier source commits `420e822` and `2cf5555` introduced configurable HTTP probes and PostgreSQL dialect support, a checksummed PostgreSQL baseline and a direct migration command. The source alone did not configure the cloud release environment.
- This was a **schema/runtime migration to a new managed PostgreSQL database**, not an import of previous SQLite data. Existing legacy/local stores were not modified. No database or resource was deleted, recreated or rotated to recover the deployment.

## Diagnosis

| Evidence | Finding |
|---|---|
| `auth` repeatedly failed `database::query` with PostgreSQL SQLSTATE `42P01`, `relation "users" does not exist` | Managed `primary` existed, but its TaskFlow schema did not; the cloud rollout was still using the default SQLite dialect and had no release command. |
| UI `HTTP worker probe failed (ConnectTimeout)` and stream-edge self-probe timed out while HTTP listened on `0.0.0.0:3111` | Local VM gateway/loopback defaults did not reach the separate managed HTTP worker. |
| Several workers logged connection resets at about 21:13:02 UTC on December 16, followed by WebSocket opening-handshake timeouts | These followed failed-rollout shutdown; not evidence that the platform-injected `III_URL` was wrong. |
| Console `Settings → Web` selected Default | Root traffic would go to team ADE; the application needs all HTTP paths through the HTTP worker. |
| Managed PostgreSQL `primary` (public schema), Redis `default`, RabbitMQ `default` were Ready | Existing resources could be reused; resource readiness alone did not establish app schema or route readiness. |

## Execution ledger

Times are recorded by the cloud console; the exported logs use UTC. All links point to the production environment.

| Deployment | Revision and result | What changed / observed |
|---|---|---|
| [#4](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/4) | `2cf5555`, Failed at Workers (2 restarts) | Prior PostgreSQL code existed, but missing schema and unreachable probes prevented boot. |
| [#5](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/5) | `2cf5555`, Failed at release | Set dialect `postgres`, retained supplied admin/session secrets, set HTTP probe to assigned HTTPS domain, Web API only and health path `/healthz`. Tried one-off auth release mapping `$DATABASE_PRIMARY_DIRECT_URL` to `TASKFLOW_POSTGRES_URL`. Release received no URL. |
| [#6](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/6) | `546d815`, Failed at release | Added optional managed direct-URL manifest binding. Plan resolved it empty and release still lacked URL. |
| [#7](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/7) | `c1b9875`, Needs action; replaced by #8 | Exact `${DATABASE_PRIMARY_DIRECT_URL}` reference blocked validation as a required missing secret. Resource Copy control was verified to copy the variable reference, not a database URL. Neither direct form was usable in this preview. |
| [#8](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/8) | `a32b224`, Ready / Current at that time (2m28s) | Removed copied URL dependency and one-off release command. Auth now bootstraps through the existing managed `database` worker. Logs showed schema ready and cleanup/monitor observers active. All three public health routes returned 200; administrator login worked. Public SSE with the browser cookie returned 401, revealing a separate existing auth envelope mismatch. |
| [#9](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments/9) | `03c78db`, Ready / Current (2m39s) | Fixed SSE token extraction for the browser's signed FastHTML session envelope, kept raw bearer support and authoritative `auth::verify`. Schema bootstrap repeated safely; workers and Routes & TLS stages completed. Existing login survived rollout; authenticated SSE returned 200 and connection frames. |

Intermediate commits are historical experiments, superseded by `a32b224`. Do not reapply their URL bindings or set the obsolete release command.

## Final implementation and configuration

- `DOMAIN_DB_DIALECT=postgres` on the domain/auth/UI workers selects PostgreSQL parameter binding, integer conversion and transactional behavior. Local SQLite remains the default.
- `workers/auth/src/postgres-bootstrap.ts` uses `primary` via the database worker; it serializes migrations with a transaction advisory lock, records SHA-256 checksums in `taskflow_schema_migrations` and atomically initializes `workers/auth/migrations/postgres/001_initial.sql` plus the first admin. Invalid credentials roll back, repeated startup preserves existing credentials, and unknown schema versions/checksum changes fail closed. No direct database connection secret reaches auth. The standalone direct `migrate-postgres.mjs` remains available for explicitly configured non-cloud use.
- Cloud **Build & deploy → Release command** is empty. The platform injects `III_URL`. The platform-managed database resources remain in place.
- Persistent `TASKFLOW_SESSION_SECRET` and user-supplied initial administrator credentials were saved as secrets, never printed in chat/logs. Signup was disabled during the fix. Invitation/OAuth enablement is separate.
- Web mode **API only**; `HTTP_EDGE_URL=https://fasthtml-on-iii.iii.cloud`; health path `/healthz`. During #8 probes returned 404 before Routes & TLS, then the correct owned routes returned 200. This avoids blocking public routing on self-probes that need routing to be live first.
- `workers/stream-edge/src/session-cookie.ts` extracts only a bounded 64-hex bearer from a raw token or base64 JSON cookie envelope. It does not trust identity claims or treat the envelope as proof; `auth::verify` checks the authoritative token. Worker SDK trace payload capture is disabled. Browser and edge no longer disagree about cookie transport.

## Verification

| Check | Evidence at final rollout |
|---|---|
| Validation, Build, Resources, Config & secrets, Workers, Routes & TLS | All Done; #9 Ready / Current |
| PostgreSQL startup | `[auth] PostgreSQL schema ready` and `[auth] initialized; cleanup and monitor observers active` |
| Public `/healthz` | 200 `alive` |
| Public `/readyz` | 200; ready, engine_connected and bindings_verified true |
| Public `/edge-readyz` | 200; ready and binding_verified true; probe saw expected unauthenticated 401 |
| `/login` and `/dashboard` | User entered credentials in browser; authenticated dashboard displayed; same session survived #9 |
| Authenticated `/events-sse` | 200 `text/event-stream; charset=utf-8`; retry and connected frames observed without exposing tenant/session IDs |
| Default Python tests | 54 passed, 9 deselected |
| Node auth/domain/lifecycle/SSE-cookie tests | 41 passed |
| Auth and stream-edge typechecks | Passed |
| `tests/domain/postgres-gate.sh` | Passed on disposable PostgreSQL: failed bootstrap rollback, successful managed initialization, repeated startup, direct migration compatibility, login, concurrent commands, leases, audit projection |

No production task records were created/deleted during the browser smoke checks. Isolated PostgreSQL tests covered the write path. The Python UI streaming bridge remains disabled, and the dashboard intentionally displays a manual refresh message; the separate authenticated SSE endpoint works. A production event-delivery CRUD journey, production backup/restore, load, failover, GitHub OAuth and invitation onboarding were not verified in this rollout.

## Lessons and follow-up

1. Inspect cloud plan, saved environment and resource bindings, not only local source or the last log line. The first failure (`users` missing) was primary; reconnect noise was secondary.
2. Prefer the managed database worker over copying database credentials; keep schema checksums, rollback and bootstrap idempotent. Validate both fresh DB and repeat startup.
3. Distinguish transport liveness, app readiness, signed-in operation and actual SSE response. The expected anonymous 401 alone cannot prove authenticated replay.
4. Allow the public ingress to become reachable before requiring its self-probes. Never substitute engine WebSocket addresses for HTTP probes.
5. Keep the local engine/VM namespace and cloud deployment groups separate. Nonblocking optional warnings (e.g. missing local Compose status or tmux, unconfigured model providers) need no speculative fixes for TaskFlow's public app.
6. Establish PostgreSQL backup/restore, state/queue durability, ingress ACLs and monitoring before relying on real workloads; see [next steps](../TODO-NEXT.md). A separate migration is required if historical SQLite data is wanted in cloud.
