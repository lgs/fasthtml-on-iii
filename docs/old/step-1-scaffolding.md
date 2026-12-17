# Step 1 — scaffolding

Historical document: this predates [Railway PROD](https://fasthtml-on-iii-production.up.railway.app/).
Use [the production guide](../deployment/DEPLOYMENT.md) for current deployment and operations.

The repository implements the reference architecture decided in the design phase: the FastHTML application is itself an iii worker, and business logic plus storage are separate workers composed over the engine bus. No REST layer sits between the UI and the domain workers.

## Layout

The pre-existing `fasthtml-worker` scaffold was moved (not duplicated) to `workers/ui` after confirming `iii.lock` did not reference it, then built out:

```
config.yaml                  # engine boot (untouched by step 1)
db/migrations/001_init.sql   # tenants, users, tasks + indexes + demo tenant seed
README.md
dotenv.example               # named *.example because .env* is not writable by the coder jail
workers/
  webui/                     # FastHTML UI worker (Python)
    iii.worker.yaml          # base image, install/start scripts, watchfiles dev reload
    pyproject.toml           # iii-sdk, python-fasthtml
    src/
      main.py                # fast_app wiring, engine function + trigger registration, serve()
      iii_client.py          # register_worker + call() chokepoint (+ WEBUI_OFFLINE test double)
      auth.py                # login_required + double-submit CSRF beforeware
      errors.py              # fragment-aware 404/500/InvocationError handlers
      sse_bridge.py          # iii-stream -> per-client queues -> EventStream fan-out
      components/            # layout.py, task.py - pure FT, zero I/O
      routes/                # index (dashboard+SSE), login, tasks
    static/
  tasks/                     # task domain worker (TypeScript)
  auth/                      # credential + session worker (TypeScript)
tests/
  test_components.py         # pure-FT component tests (hermetic)
  test_sse_bridge.py         # fan-out, backpressure, tenant filtering (hermetic)
  test_contract.py           # live-engine function-id checks (opt-in, -m engine)
  pytest.ini                 # engine tests deselected by default
```

## Design decisions

- **UI layer never names `database::*`.** Route handlers call only `tasks::*` / `auth::*` through one `call()` chokepoint in `iii_client.py`. Business rules live in the domain workers, not in route handlers.
- **Identity comes from the server session only.** `tenant_id` and actor are injected from `req.scope["auth"]`; form bodies can never spoof them.
- **CSRF** is a double-submit token minted per session, verified in beforeware on all mutating verbs, rotated on login and on failed attempts.
- **Idempotent writes.** Task ids are client-generated UUIDs with a unique index on `(tenant_id, idempotency_key)`, so UI-level retries after a bus `TIMEOUT` cannot duplicate rows.
- **Sessions are state-worker records**, not fat cookies: the signed cookie carries ids, the authoritative session lives under scope `auth:sessions`.
- **Reuse over rebuild.** Storage, caching, streams, and queues are the bundled `database`/`state`/`iii-stream`/`queue` workers; only three thin workers are custom.
- **Change events fan out on two channels** post-commit: `iii-stream` for ephemeral live updates (SSE bridge) and the durable `audit` queue for the audit lane.

The `audit` worker itself was added in step 2, when the durable lane was first exercised.

Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [../deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md).
