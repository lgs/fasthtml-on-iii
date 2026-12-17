# Step 2 — installation and live verification

Historical document: this predates [Railway PROD](https://fasthtml-on-iii-production.up.railway.app/).
Use [the production guide](../deployment/DEPLOYMENT.md) for current deployment and operations.

Everything from step 1 was installed against the live engine and verified end to end. Nothing was trusted until a real call proved it.

## What was installed

- `database` worker from the public registry (v0.5.4, verified author). Zero-config default: `primary` = SQLite at `./data/iii.db`.
- Local workers `tasks`, `auth`, and the UI worker. The UI worker and source directory are now consistently named `ui` / `workers/ui/`.
- A new `audit` worker (TypeScript) consuming the durable lane, plus the `audit` queue declaration in `config/queue.yaml` (fifo, grouped by `tenant_id`, retried, DLQ-backed).

## Schema

`db/migrations/001_init.sql` was applied atomically via `database::executeBatch` (seven statements: three tables, three indexes including the idempotency unique index, the demo tenant seed).

## Smoke verification

- `auth::login` provisioned a real user in `t-demo` (scrypt-hashed) and minted a 7-day session into the state worker.
- `tasks::create` / `toggle` / `delete_` / `list` all executed against the bus with `RETURNING` rows shaped correctly.
- All three delivery channels verified for one create: the bus response, the `iii-stream` item (fetched back via `stream::get`), and the durable `audit_log` row (~3 s after the write, the queue poll cadence).
- Engine restart mid-session: all five workers (`database`, `auth`, `tasks`, `audit`, `ui`) reconnected and re-registered automatically.

## Contract drift found and fixed

- `database::execute`: `RETURNING` must be written in the SQL itself, not passed as a payload flag.
- Node SDK: `trigger()` already returns a promise (no `triggerAsync`), and the timeout field is `timeoutMs`.
- `state::set` has no `ttl_ms`; session expiry is now stored in the record and enforced at verification time.
- FastHTML of this era does not export `rt` or `Event` from `fasthtml.common`.
- `fasthtml serve()`'s uvicorn reloader spawns a child that re-imports `main.py` and registers a second SDK client under the same worker name - replaced by an explicit `uvicorn.Server` with no reloader (iii's `watchfiles` already owns restarts).
- uvicorn running in the main thread can clobber the SDK client's event loop; the worker runs uvicorn in a secondary thread and lets the SDK own the main thread.

## Known platform quirks (with workarounds in place)

- **Stream subscriber routing goes stale** in `iii-stream` after worker restarts: deliveries silently stop on a previously used stream name. The app therefore publishes/binds a versioned stream name; the suffix lives in `TASKS_STREAM` (sse_bridge) and must match `workers/tasks/src/index.ts`. Bump both together when delivery goes quiet.
- **Duplicate trigger bindings** accumulated across crash-restarts (a doubly-fired `POST` would double-create). Registration now waits for the WS, consults `engine::registered-triggers::list`, and binds only what is missing.
- A connection probe that used the Node-style `timeoutMs` field made a healthy WS look dead (`TIMEOUT` after 30 s). Python SDK field is `timeout_ms`.

Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [../deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md).
