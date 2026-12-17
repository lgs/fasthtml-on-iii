# Step 3 — public path and browser verification

Historical document: this predates [Railway PROD](https://fasthtml-on-iii-production.up.railway.app/).
Use [the production guide](../deployment/DEPLOYMENT.md) for current deployment and operations.

Step 2 proved the app on the bus. Step 3 made it publicly reachable from a real browser through the engine host and drove every flow in Chromium.

## Cleanup first

Startup/diagnostic probes were removed; the stream-name workaround became the `TASKS_STREAM` constant (suffix `4`).

## Public exposure

- Installed the `http` worker and bound all nine app routes (login GET/POST, logout, dashboard, tasks GET/POST, fragment, toggle, delete) to one relay function `ui::http_entry` via `http` triggers on `:3111`.
- **The microVM's loopback interface is down** (`127.0.0.1` times out even for listeners inside the VM), so uvicorn binds a UNIX socket (`/tmp/ui.sock`) and the relay speaks UDS via httpx.
- **POST bodies arrive on the `request_body` channel**, not the `body` field; the relay drains it with `read_all()` (guarded by method + timeout - GET channels block forever).
- **Multiple `Set-Cookie` headers** must be returned array-form (`"Name: value"` strings); a dict collapses them, and the http worker merges whatever it gets into one comma-joined header, so exactly one cookie survives to clients.
- The relay never raises: every failure renders as a 502 with the traceback, because a bare 500 from the http worker loses the cause.

## App fixes surfaced by real traffic

- **`APIRouter` wraps handlers in a sync shim**: handlers ran in Starlette's threadpool with no event loop, and every bus call exploded. All routes now use the native `@rt` decorator through a shared `app.py`; `iii_client.call()` additionally marshals onto the SDK's own loop via `run_coroutine_threadsafe`.
- **`@rt` registers all methods by default** - the GET login handler was shadowing the POST. Every route now passes explicit `methods=[...]`.
- **One session middleware only.** `fast_app` already installs one (`session_` cookie); adding Starlette's `SessionMiddleware` produced two cookies, and the second never reached browsers.
- **fasthtml exception handlers receive `status_code` as a third positional arg** and mis-render FT responses on the error path; handlers return plain Starlette responses.
- **The http worker (0.21.4) registers but cannot match parameterized `{tid}` routes.** Toggle/delete moved to literal paths (`/tasks/toggle`, `/tasks/delete`) with `task_id` in a hidden form field.

## Verified in Chromium via :3111

| Flow | Result |
|---|---|
| GET /login (CSRF mint, cookies) | 200 |
| POST /login (HTMX) | 303 + auth cookie, card swapped to dashboard |
| Dashboard and tasks pages | 200, stats and list rendered |
| Create via the real form | row prepended by HTMX + row in DB |
| Toggle via the real button | strikethrough swap + `done: true` in DB |
| Delete via the real button | row removed from DOM and DB |
| Durable audit lane | `created` / `toggled` events recorded |

## Known limitations

- **SSE cannot pass through the http worker** (request/response only), so the live feed only works with direct access to the app port (local dev mode). Production needs a TCP/TLS-terminating reverse proxy in front of the worker VM port, or host networking.
- Long-running peers can hold stale state after heavy worker churn (http route table, stream subscribers); restarting the peer rebuilds it. This is a platform-level quirk, not app code.
- Diagnostic endpoints remain on `ui::proxy` (`@last`, `@error`, `@client`) and `tests/probe_relay.py` exists as a host-side relay harness; all are trivial to strip.
- Removing the dead `webui` config entry was deferred (worker-ops project lock busy at each attempt); cosmetic only.

Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [../deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md).
