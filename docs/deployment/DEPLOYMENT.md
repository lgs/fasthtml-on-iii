# Deployment and operations

**Production:** [TaskFlow on iii Cloud](https://fasthtml-on-iii.iii.cloud) · [production console](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments). The connected repository is `lgs/fasthtml-on-iii`, branch `main`, manifest `worker-compose.yaml`. The cloud owns the engine, container groups, HTTPS ingress and managed resources. Local development uses SQLite and a separately supervised engine. These databases do not synchronize.

This is the current runbook; the [December 17 migration and deployment log](III_CLOUD_MIGRATION_2026-12-17.md) records actual rollout evidence. [Legacy hosted runbooks](../old/deployment/LEGACY_DEPLOYMENT.md) are archived, not current production instructions.

## Version pins

All five app workers use iii SDK **0.28.1** (Python/Node dependency manifests and lockfiles, including Python `iii-helpers` and Node `@iii-dev/helpers`); Python UI uses Python 3.12 and [FastHTML 0.15.5](https://github.com/AnswerDotAI/fasthtml/releases). Node 24 is required for the local TypeScript test tooling. The current local CLI is iii **0.28.1**; the launcher accepts 0.28.x and retains the legacy 0.26.x/0.27.x paths. This SDK revision targets 0.28.x; older runtime paths are not a compatibility guarantee. Use matching engine and Compose versions. Registry workers have independent versions, resolved by `worker-compose.lock` (many manifest selectors say `latest`, not an exact pin). iii Cloud manages its engine version independently. Do not infer cloud engine/registry versions from a local CLI or the historical Dockerfile pins.

The 0.28 SDK uses public `InputStream`/`OutputStream` objects instead of the former channel reader/writer APIs. The Python HTTP relay uses async input iteration and `cancel()`, and both the Python binary relay and TypeScript SSE edge await `send()`, `write()` and `close()`. Control messages are JSON objects sent as text frames; PNG and SSE bodies remain binary frames. The SSE edge handles a closed stream at the next write or keepalive.

## iii Cloud

### Configuration

In the production console, verify the existing managed `database` alias `primary` is PostgreSQL (schema `public`, schema-owner permissions), Redis `default`, and RabbitMQ `default` are Ready. Confirm the settings below; do not recreate or rotate resources to fix application startup.

| Setting | Value / scope |
|---|---|
| `DOMAIN_DB_DIALECT` | `postgres` — auth, tasks, audit, UI |
| `TASKFLOW_SESSION_SECRET` | Persistent secret, at least 32 random characters — UI via `.env.taskflow.example` declaration |
| `TASKFLOW_ADMIN_EMAIL` | Existing or initial admin account — auth |
| `TASKFLOW_ADMIN_PASSWORD` | Private initial password (at least 16 characters, max 1024 bytes) — auth; needed only if no users exist |
| `HTTP_EDGE_URL` | `https://fasthtml-on-iii.iii.cloud` — UI and stream-edge (or verified private HTTP-worker base URL) |
| `III_URL` | Platform-injected; **never override** with local addresses |
| Release command | **Empty** — auth initializes the managed database on startup |
| Settings → Web | **API only** — HTTP worker serves FastHTML application routes at their original paths |
| Settings → Build & deploy → Health check | `/healthz`; use `/readyz` and `/edge-readyz` externally after routing is live |
| Replicas | One UI and one stream-edge; owner-specific self-probes do not support arbitrary replica routing |

`TYPESAFE_API_KEY` belongs only to `judge-typesafe`. Store it in iii Cloud Config & secrets, or supply it in the local Compose launching environment/private `.env`, not in the shared `.env.taskflow` file read by UI and auth. Verify that only `judge-typesafe` appears in the cloud **Read by** column after deploying the updated manifest.

The shared manifest intentionally retains the local namespace, engine and libkrun adapter. iii Cloud ignores these local settings (`NAMESPACE_IGNORED`, `ENGINE_SECTION_IGNORED`, `SANDBOX_ADAPTER_IGNORED`), replaces the SQLite default with managed PostgreSQL (`SQLITE_DEFAULT_REPLACED`), and installs dependencies from runtime lockfiles rather than local worker install scripts (`SCRIPT_IGNORED`). These findings are informational or non-blocking; removing the local settings or scripts merely to silence them can break local Compose. No cloud changes are required for these findings.

Store values in **Config & secrets**. The manifest declares names, not values; `.env.taskflow.example` contains a value-free session-secret declaration. Never commit or upload the ignored `.env.taskflow`. Check the console's **Read by** column: a stored secret not assigned to a worker is not injected. Open email/password registration is enabled by code, not a feature flag. The old signup flag and invitation secret are no longer used; remove their stored cloud values after the new revision is verified. Historical invitation tables remain intact (no data deletion). GitHub OAuth needs all three values passed to UI; see [authentication setup](../OAUTH-PROCESS.md#github-oauth-setup). OAuth was not exercised during the cloud migration.

**Do not set `TASKFLOW_POSTGRES_URL` or `DATABASE_PRIMARY_DIRECT_URL` for this deployment.** The direct-URL binding was not usable in the observed cloud preview; auth now accesses the same `primary` database worker as tasks and audit. Cloud ignores the local engine section and sandbox adapter and installs dependencies from lockfiles rather than worker `scripts.install`; these plan notes are expected.

### PostgreSQL migrations

`workers/auth/src/postgres-bootstrap.ts` applies the checksummed SQL in `workers/auth/migrations/postgres/` through `database::beginTransaction`, `transactionQuery`/`transactionExecute`, and commit/rollback. A transaction-scoped advisory lock serializes bootstrap. The baseline corresponds to SQLite migrations 001–006; `taskflow_schema_migrations` records file names and SHA-256 checksums. Auth does not become ready until schema and state checks succeed. The first admin and schema commit together; invalid bootstrap credentials or broken migrations roll back. Restarts do not reset existing users' passwords. Once first login is confirmed and the database is backed up, the bootstrap password can be removed from cloud configuration; keep the bootstrap email in private configuration if needed for recovery.

Never edit applied migrations, drop tables to fix drift or target a different database. Back up before schema changes. `workers/auth/migrate-postgres.mjs` remains an optional standalone direct-connection migration for non-cloud environments using a private `TASKFLOW_POSTGRES_URL`; it is not the cloud release command. SQLite data was **not imported** into managed PostgreSQL. Transferring existing data requires a separate reviewed export/import, reconciliation, backup and rollback plan.

### Release

1. Review the diff, manifest and dependency locks; run [tests](#tests). Ensure backup/restore coverage and operator access before a schema change.
2. Push the reviewed commit to `main` (the production environment is configured to deploy on push). Alternatively choose **Deployments → New deployment** in the console and select the already published commit. Do not retry an old commit for a source-code defect. With a properly scoped deployment/read API key, the documented CLI alternative is `iii cloud deploy --commit "$SHA" --wait` (see [iii CLI reference](https://iii.dev/docs/using-iii/cli#managing-iii-cloud-deployments)).
3. Watch Validation → Build → Resources → Config & secrets → Workers → Routes & TLS. Investigate the first error in the affected worker's logs. Do not change injected engine credentials or public ingress to mask an app failure.
4. Confirm the exact revision is **Ready / Current**, then verify public endpoints and an authenticated browser session. Keep the prior known-good revision available for rollback.

### Verification

| Check | Expected |
|---|---|
| Auth startup log | `[auth] PostgreSQL schema ready`, then `initialized; cleanup and monitor observers active` |
| `/healthz` | 200 `alive` (liveness only) |
| `/readyz` | 200, `ready`, `engine_connected`, `bindings_verified` true |
| `/edge-readyz` | 200, `ready` and `binding_verified` true |
| `/login` | Actual TaskFlow sign-in page; admin reaches `/dashboard` |
| `/events-sse` | 401 without auth; signed-in browser receives 200 `text/event-stream`, `retry` and `connected` frames |
| Application journey | On approved test data: create/update/delete, replay and audit history, tenant isolation, logout |

The platform health check alone does not establish application readiness. The public probes may get 404 until Routes & TLS finishes; once that stage is done their owner-specific replies must succeed. UI `/readyz` reports `streaming: disabled` because the Python `/events` bridge is intentionally disabled; the separate edge is live. Dashboard activity is not yet wired to SSE. The [migration log](III_CLOUD_MIGRATION_2026-12-17.md) distinguishes live checks from isolated tests; production CRUD was not mutated in that session.

### Troubleshooting

| Symptom | Action |
|---|---|
| Auth `42P01 relation "users" does not exist` | Verify dialect `postgres`, `primary` database/schema permissions and auth bootstrap log. Use code with the managed initializer; never manually drop/create tables. |
| Missing direct DB secret or release task exits | Clear obsolete release command; use managed bootstrap revision. Do not enter literal `${DATABASE_PRIMARY_DIRECT_URL}` as a secret value. |
| UI/edge `ConnectTimeout` | Local `100.96.0.1` and `127.0.0.1` are not cloud HTTP worker destinations. Check `HTTP_EDGE_URL`, scheme, route mode and exact route ownership. |
| 404 at root or probe | While deploying, public ingress may not exist yet; after Ready, confirm API only, registrations and health/logs rather than adding a second web server. |
| Session secret missing | Confirm its value-free declaration, secret saved and read by UI, new deployment uses saved config. |
| Authenticated SSE 401 | Ensure signed-cookie-aware edge revision; verify `auth::verify` and current login. No cookie/token should be pasted into logs. |
| WebSocket opening handshake timeout | Inspect engine and worker logs from same deploy/time; at shutdown this is often secondary. If platform endpoint fails across workers while engine should be Ready, escalate with deployment ID and redacted lines. Do not override `III_URL`. |
| `compose::status` absent / tmux unavailable / provider not configured | Cloud runs containers, not the local daemon or desktop tools. These observed optional worker warnings did not prevent Ready. Configure only needed provider features; distinguish optional warnings from blockers. |

### Backups, rollback and security

- Before real data or a schema change, establish managed PostgreSQL recovery: encrypted backups, retention, offsite policy as appropriate, and a tested restore to an isolated database. Verify state/queue persistence and recovery separately. A Ready resource and a successful rollout are not backup/restore evidence.
- Roll back to a known-compatible revision through the console; inspect data/schema compatibility first. The advisory/checksum mechanism prevents unsupported downgrades; restoring an older snapshot requires an explicit data-loss boundary and stopped writers. Do not delete the database, schema, cache or credentials casually.
- Preserve the session secret and database resource; use a stable app hostname. Keep demo signup disabled; configure ingress abuse/rate controls and monitor account/session capacity for public registration. Email/password signup does not verify mailboxes. Confirm public ingress permits only authorized app routes; raw SDK WebSocket, database and private auth functions are not public APIs. `TASKFLOW_AUTH_MESH_ACL_CONFIRMED=1` is an acknowledgement, **not** ACL enforcement. Verify cloud access policies before accepting sensitive workloads.
- Monitor readiness, database size and connections, oldest unacknowledged outbox event, queue/DLQ, backup age, and resource pressure. No high-availability, production restore or capacity claim is made by the migration log.

## Local Linux host

Install iii 0.28.x, Node 24 and `uv`, plus GNU `patch` when generating the local compatibility files. Previous 0.26.x/0.27.x launcher paths remain available for legacy setups; use 0.28.x for the current SDK revision. Local UI runs under the declared `sandbox-libkrun` adapter (Linux `/dev/kvm` and `libcap-ng0`); the app serves over a Unix socket to the HTTP worker. Maintain one engine and Compose daemon per namespace. In the ignored, mode-0600 `.env.taskflow`, set a persistent `TASKFLOW_SESSION_SECRET` and `TASKFLOW_ENV=development` for localhost HTTP; retain other local application settings. Set compose-interpolated auth values in the launching environment / `.env` as needed, and keep `.env` private. `DOMAIN_DB_DIALECT` defaults to `sqlite`. Avoid demo mode unless on isolated development with no production data.

For a **new** local database, create the empty schema offline (`mkdir -p data; python3 db/migrate.py --sqlite ./data/iii.db` only if no database exists). The local schema runner does not create an administrator; use an existing local account/database or explicit isolated local demo (`TASKFLOW_DEMO_MODE=1` in `.env.taskflow`, never public). Verify the `database` worker uses the intended file. For an existing DB, follow the upgrade procedure below.

From the repository root, separate terminals:

```bash
iii --config config.yaml
./deploy/start-compose.sh
```

The launcher waits for the existing engine and starts Compose with `--frozen`. On iii 0.26.x it uses the tracked manifest and lock as-is. On 0.27.x it regenerates the ignored `.taskflow-local.iii-0.27.yaml` and `.lock` alongside them. On 0.28.x it preserves an existing local manifest/lock pair so a restart does not undo package updates; the legacy filename is intentional because the owning daemon records that path. If neither local file exists, it seeds the pair from the same [local overlay](../../deploy/iii-0.27-local.patch), which declares explicit UI VM scripts and pins `sandbox-libkrun` to 0.5.2. If only one local file exists, restore the matching pair from backup or archive both before starting. The overlay does not change Cloud inputs or re-resolve other workers. Review local manifest changes explicitly; if the overlay no longer applies, refresh it before starting.

To refresh the local runtime and registry workers, run from an independent host terminal with the owning Compose daemon running:

```bash
iii update && iii trigger compose::update
```

This updates the runtime and registry workers, not the SDK dependencies of the five local application workers. For an SDK change, update the exact Python/Node manifests and locks, run the tests below, install the locked Node dependencies, rebuild the UI VM environment (target `ui` in `compose::build`), and restart the affected local app workers. An accepted Compose operation is not a completed update. Check its operation status, then `compose::status` and the HTTP probes below. Explicit local package pins and artifact versions are recorded in the local manifest and lock; Cloud uses the tracked files, not these local files. The `iii-worker` and `iii-init` binaries are obsolete on 0.28; sandboxes and VM workers use `sandbox-libkrun`.

For HTTP 0.23.10, the refreshed local lock may contain an outdated `port_up_to: 3999` under `containers.http.resolved.default_config`, rejected by the current HTTP schema. If `compose::status` reports `SCHEMA_INVALID` for this field, back up the local lock, remove only that HTTP default (not ADE's `http_port_up_to`), restart the HTTP container with `compose::restart` targeting `http`, and recheck `/healthz`, `/readyz` and `/edge-readyz`. Do not edit the Cloud lock to work around a local registry metadata issue.

Open <http://localhost:3111/login> and check that `/readyz` returns HTTP 200. If an owning daemon already exists, use its `compose::status` or `compose::restart` functions rather than starting another. Upgrading a binary does not restart a running engine/daemon; restart them with matching versions. On a host using the sample user units, run `systemctl --user restart fasthtml-on-iii.service fasthtml-on-iii-compose.service` from an independent terminal (this interrupts the Console and any active agent sessions), then recheck Compose and the app probes.

When switching from an older Compose filename, stop the owning daemon first (for systemd, `systemctl --user stop fasthtml-on-iii-compose.service`). If you previously added a systemd `ExecStart` override to select a local manifest, remove that drop-in and run `systemctl --user daemon-reload` so the unit uses the launcher again. If startup reports `INVALID_STATE_FILE` because `.iii/compose/default/state.json` records the old path, stop the service again and, after verifying the old daemon and its workers are stopped, archive just the stale state file from the repo root:

```bash
backup=$(mktemp -d .iii/compose/default-state-backup.XXXXXX) &&
  mv .iii/compose/default/state.json "$backup/"
```

Then start the owning service (or run the launcher in its place for a manual setup). Keep the backup private; do not remove the Compose logs, VM directories, or application data.

### Reboot-safe host startup

The sample user units are in [`deploy/systemd/`](../../deploy/systemd/). The Compose unit already calls `deploy/start-compose.sh`; no per-host Compose override is needed. Install only after reviewing the working directory, private `EnvironmentFile`, executable and PATH for iii and Node. Enable both `fasthtml-on-iii.service` and `fasthtml-on-iii-compose.service` with `systemctl --user enable` to start them with the user manager. A host that needs to serve before login also needs user lingering. From an independent terminal use `systemctl --user status fasthtml-on-iii-compose.service` and `journalctl --user -u fasthtml-on-iii-compose.service`. Stop the owning service before starting a manual daemon; stopping shared workers interrupts Console/chat. A UI 404 can arise from corrupt Python `.dist-info`: inspect UI startup logs, rebuild the VM environment via its install script and restart through the owning daemon, not a second `uv run` process. See the [archived incident](../old/troubleshooting/TROUBLESHOOTING_UI_ROOT_404.md).

### Local existing database

Stop all writers (e.g. `systemctl --user stop fasthtml-on-iii-compose.service`); verify they stopped, keep an independent terminal. From root, with the actual SQLite path:

```bash
python3 db/upgrade.py --sqlite ./data/iii.db \
  --backup-dir ./data/migration-backups --writers-stopped
```

The flag is an operator assertion. The script makes a private pre-migration SQLite backup, applies pending checksummed migrations and verifies integrity, foreign keys and invitation-access columns. On error keep writers stopped and inspect the backup; never restore over a running database. On success restart normally, verify sign-in, signup and health. SQLite backups include personal data but not full runtime config/secrets; retain a separate protected full-store backup. Never run this script against iii Cloud PostgreSQL.

## Tests

From `workers/ui` run `WEBUI_OFFLINE=1 PYTHONPATH=src uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q`. From root install the locked Node dependencies (`npm ci --prefix workers/<worker>` for auth, tasks, audit, stream-edge), run each `npm run typecheck`, then:

```bash
node --import ./workers/tasks/node_modules/tsx/dist/loader.mjs --test \
  tests/auth/auth.test.ts tests/auth/monitor.test.ts \
  tests/domain/domain.test.ts tests/domain/lifecycle.test.ts tests/domain/stream-cookie.test.ts
bash tests/domain/postgres-gate.sh
```

The PostgreSQL gate uses disposable Docker PostgreSQL and synthetic credentials; it proves schema/bootstrap rollback, idempotency, domain/audit behavior, not cloud routing. Default Python excludes engine/browser tests. Run `-m engine` / `-m browser` only with a suitable isolated engine/app and permission to exercise test data. CI runs Python, Node unit and typecheck, PostgreSQL and legacy image gates; cloud deploy-on-push is separate from CI readiness. See [CI workflow](../../.github/workflows/ci.yml).
