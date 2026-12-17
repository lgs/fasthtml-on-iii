# Troubleshooting the UI root 404

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


## Symptom

Opening <http://localhost:3111/> returns an HTTP 404 response such as:

```json
{"error":{"code":"NOT_FOUND","message":"Not Found"}}
```

The FastHTML app serves `/` from `workers/ui/src/routes/index.py`, and the UI
worker registers `/` with the HTTP worker. If the UI worker fails before it
registers, the HTTP worker has no route to dispatch and returns `NOT_FOUND`.

## Check the worker startup log

Inspect the UI log under `.iii/compose/default/logs/ui.log`, or check the
Compose service journal. This failure has appeared with a message like:

```text
Failed to read metadata from: /opt/taskflow-ui-venv/lib/python3.12/site-packages/webui-0.1.0.dist-info
EOF while parsing a value at line 1 column 0
```

The UI dependencies are installed into `/opt/taskflow-ui-venv` by the worker's
install/bootstrap step. Its start command should execute that environment's
Python directly. Running `uv run` on each start makes uv inspect and reconcile
the local project package metadata; an empty or damaged `.dist-info` record can
then stop the process before it connects to the engine.

The worker definition uses:

```yaml
start: sh -c 'exec "$UV_PROJECT_ENVIRONMENT/bin/python" src/main.py'
```

Keep dependency installation in the `install` script (`uv sync --locked
--no-dev`). Do not add a separate HTTP route to mask a UI worker startup
failure.

## Recover the running project

First confirm the engine and existing Compose daemon are running. Do not start a
second Compose daemon for namespace `default`. Restart only the UI through the
daemon:

```bash
iii call compose::restart \
  --engine ws://127.0.0.1:49134 \
  --namespace default \
  container=ui file=worker-compose.yaml
```

The restart should report `status: ok` and `worker: ui`. Check the newest lines
of `.iii/compose/default/logs/ui.log` for Uvicorn's “Application startup
complete” and the UI worker registration. Then check the engine worker list for
`ui` with status `connected`, and request the root page:

```bash
iii call engine::workers::list --engine ws://127.0.0.1:49134
curl -i http://127.0.0.1:3111/
```

The root request should return `HTTP/1.1 200 OK` and the TaskFlow landing page.
If the worker exits again, use the newest startup error in the UI log as the
primary clue; a successful local Uvicorn `/healthz` probe alone does not prove
that the HTTP worker has registered its public routes.

## Related files

- `workers/ui/iii.worker.yaml` — dependency install and process start commands.
- `workers/ui/src/routes/index.py` — the public `/` route.
- `workers/ui/src/main.py` — UI HTTP trigger registration, including `/`.
- `docs/deployment/DEPLOYMENT.md` — local engine and Compose operations.
