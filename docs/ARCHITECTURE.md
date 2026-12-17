# TaskFlow architecture

TaskFlow is a FastHTML/HTMX application implemented as an iii worker, not a separate REST frontend. The public HTTP edge invokes the UI; the UI calls domain functions over the engine bus. Dedicated workers own identity, mutations, audit and event replay. Read [deployment and operations](deployment/DEPLOYMENT.md) for environments and [the migration record](deployment/III_CLOUD_MIGRATION_2026-12-17.md) for verified production evidence.

## Production data flow

```mermaid
flowchart TB
    B[Browser] --> TLS[iii Cloud HTTPS ingress]
    TLS --> H[http worker]
    H --> E[iii engine / function bus]
    E --> UI[ui: FastHTML via Unix socket]
    UI --> E
    E --> A[auth]
    E --> T[tasks]
    E --> S[stream-edge /events-sse]
    A --> ST[Managed state / Redis]
    A --> DB[database primary / PostgreSQL]
    T --> DB
    T --> Q[Durable queue / RabbitMQ]
    Q --> AU[audit]
    AU --> DB
    C[cron] --> T
    S --> T
    S --> A
```

Cloud supplies the engine, container groups, HTTPS, and managed PostgreSQL/Redis/RabbitMQ. Local Compose supervises workers on a separately running engine and uses SQLite; the UI uses the local VM adapter but still serves FastHTML through a Unix socket. Neither deployment exposes the raw engine or database as the public application. The full Compose manifest also includes Console and agent tools, beyond TaskFlow's dependency closure.

## Worker contracts

| Worker | Ownership |
|---|---|
| `ui` | Python FastHTML pages, HTMX responses, session/CSRF beforeware, bounded `ui::http_entry` HTTP relay; no domain SQL |
| `auth` | TypeScript credential hashing/verification, identity linking, authoritative state-backed sessions/rate limits, managed PostgreSQL schema initialization |
| `tasks` | Tenant-authorized commands and list/replay queries, optimistic concurrency, idempotency, transactional outbox |
| `audit` | Queue consumer, immutable audit projection and tenant-authorized history |
| `stream-edge` | Authenticated bounded SSE cursor replay of committed task events |
| `database` | Named `primary` pool, SQL and transaction handles; PostgreSQL in cloud, SQLite locally |
| `state`, `queue`, `cron`, `http`, `secrets` | State and credential services, durable delivery, recovery ticks, route/response channels |

Dependencies are in `worker-compose.yaml`: auth follows database/state/cron; tasks follows database/auth/queue/cron; audit follows database/queue; UI and edge follow auth/tasks/http (UI also state). SDK versions are in dependency locks; registry artifact resolutions are independent. See [version pins](deployment/DEPLOYMENT.md#version-pins).

## Command and delivery semantics

1. HTTP worker invokes `ui::http_entry`; the UI relay forwards the bounded request to FastHTML on its private Unix socket.
2. Beforeware checks a signed session cookie against authoritative `auth::verify`, and CSRF on mutating requests. The UI sends only permitted inputs with `session_id` to domain functions.
3. Tasks derives tenant and actor from the verified session and atomically saves the command, versioned task mutation and outbox event. Retries reuse their original command key, even if a commit response was lost. SQL uses explicit dialect-specific parameter binding; task read/replay cursors are tenant-scoped.
4. HTMX receives HTML fragments; the durable queue publishes event IDs, not caller-chosen audit contents. Cron and delivery leases recover unacknowledged events. Audit reads the committed event, inserts idempotently and acknowledges only matching stored content.
5. The separate `/events-sse` edge re-verifies the bearer and polls `tasks::events`. It extracts only the opaque token from FastHTML's signed envelope (or raw bearer), never trusts cookie identity claims, and reconnects using a cursor. Dashboard live-update wiring is not implemented; `/events` UI bridge is disabled. See [SSE contract](../workers/stream-edge/README.md).

SQLite uses offline checksummed migrations and serialized writes. PostgreSQL uses a separate checksummed baseline initialized by auth via managed database transactions and an advisory lock. Changing the database URL alone is insufficient. No automatic transfer or synchronization of SQLite records to cloud exists. See [migration instructions](deployment/DEPLOYMENT.md#postgresql-migrations).

## Security boundaries

- Auth owns scrypt and cryptographically random session tokens; authoritative state records enforce expiry/revocation. UI signed cookies are Secure/HttpOnly in production and hold session reference, CSRF and transient OAuth state. Every protected or domain request re-verifies; no untrusted tenant/actor from forms or cookie claims.
- Mutating UI requests require CSRF; logout is POST-only. Public errors are generic. CSP, frame denial, no-store and other security headers are enforced by the UI. Raw SDK/database/private auth accessors, audit ingestion and dispatch must be restricted by runtime access policies. The auth mesh acknowledgement is not an ACL.
- Demo mode must stay off on publicly reachable deployments; invitation signup requires its own secret and explicit enablement. GitHub OAuth only proves external identity and uses local sessions; [authentication policy](OAUTH-PROCESS.md) covers linking and admin review.
- Keep secrets out of traces, logs, source and browser code. Use bounded payloads/channels and observer handles; retain handles, dispose on shutdown, drain in-flight work. Private database function access is a deployment prerequisite, not protection supplied by user-facing handlers.

## Operational limits and known caveats

- One replica of UI/edge is the verified topology; owner-token HTTP self-probes are not a multi-replica health architecture. No load, failover or production restore was established by the cloud migration. Managed PostgreSQL removes the local SQLite constraint, not all coordination or scaling limits.
- Task commands, committed outbox and audit history are append-only; retention needs a replay-safe archival contract. Queue receipt alone never proves audit durability. Monitor database growth and delivery lag; backups and restore drills are required.
- Literal HTTP routes and explicit FastHTML methods remain compatibility choices. The UI SDK owns its background event loop; marshal calls with `iii_client.call`. Return plain Starlette responses from exception handlers; use the bounded channel relay. Historical upstream issue references and earlier SDK migration evidence are [archived](old/UPSTREAM-ISSUES.md).
- Some registry packages have independent SDK negotiation warnings; cloud does not provide the local Compose daemon. Do not equate optional `compose::status`/provider warnings with a failed application request. [Troubleshooting](deployment/DEPLOYMENT.md#troubleshooting) separates these from blockers.

[Next steps](TODO-NEXT.md) tracks remaining operational and product work. Do not use archived audits as a current defect list.
