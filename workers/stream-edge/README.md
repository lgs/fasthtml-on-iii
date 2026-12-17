# SSE edge

Streams tenant-authorized committed TaskFlow events through the iii HTTP response channel using `tasks::events` cursor replay. [Deployment #9's authenticated stream was verified](../../docs/deployment/III_CLOUD_MIGRATION_2026-12-17.md); the dashboard is not wired to live SSE yet.

- Route: `/events-sse` in project Compose (`ROUTE_PATH` overrides code default `/events`). `taskflow_session` may be a raw 64-hex bearer or FastHTML signed cookie envelope. Only the opaque token is extracted; permission and expiry always come from `auth::verify`. Returns 401 for missing/terminal auth, 503 for unavailable auth, 200 `text/event-stream` for verified sessions.
- Replay uses `Last-Event-ID` or `?last_event_id=`; fresh connections start at `0`. Poll 300ms, keepalive 20s, rotate after 25s (below HTTP worker idle/invocation limits); resume deduplicates by cursor. After five consecutive polling failures emits `upstream_unavailable`, or `auth_expired` on revoked session. Writer close ends streaming.
- `/edge-healthz` is liveness; `/edge-readyz` requires connected engine, active observers and the expected owner-specific anonymous 401. Anonymous readiness is not an authenticated-stream test.
- `HTTP_EDGE_URL` is the probe base (`http://127.0.0.1:3111` local default; cloud uses assigned HTTPS domain or verified private address). `III_URL` is runtime-injected. Use one edge replica with current self-probe semantics. See [configuration and verification](../../docs/deployment/DEPLOYMENT.md#iii-cloud).

Do not log bearer tokens; SDK payload capture is disabled. See `src/spike.ts` for historical protocol experiments and the [shared test commands](../../docs/deployment/DEPLOYMENT.md#tests).
