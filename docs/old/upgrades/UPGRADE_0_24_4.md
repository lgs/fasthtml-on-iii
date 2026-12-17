# iii 0.24.4 compatibility upgrade

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


This is the historical **local host** upgrade and isolated-validation report.
Production subsequently moved to [Railway PROD](https://fasthtml-on-iii-production.up.railway.app/); see
[deployment guide](../../deployment/DEPLOYMENT.md) for the current 10-worker deployment and rollback.
References to production below describe the host at the time of this upgrade.

Upgrade and isolated validation completed on 2026-10-04. The installed engine is **0.24.4**. All four local TypeScript workers use `iii-sdk==0.24.4`; the Python UI uses `iii-sdk==0.24.4` and `iii-helpers==0.24.4`. Application version numbers and the UI runtime image were retained. There is no local browser SDK dependency or frontend bundler to upgrade: the browser receives FastHTML pages and static assets through the HTTP relay.

## Backup and preserved production settings

The ignored `backup-pre-0.24.4/` snapshot contains engine/Compose configuration, the previous Compose lock, worker manifests and dependency files, `.iii/`, `data/`, Docker metadata, available external home-directory iii data/skills, and a private export of all 18 raw active configuration entries. `MANIFEST.txt` lists filesystem sources. Live Unix socket endpoints are excluded; browser profile symlinks are preserved. The snapshot was completed before dependency edits. The application remained online, so this is a filesystem snapshot, not a transactionally coordinated database backup.

Normal listeners and all public function IDs remain unchanged. The existing default namespace is now explicit in Compose and documented instead of the stale `dev` examples. Existing explicit and generated configuration names remain the same, including `default-llm-router`. Environment templates, authentication gates, provider credentials, storage adapters, queue policies, and production storage paths were preserved. The host-supervised engine and running production Compose workers were not restarted. Production `config.yaml` and storage were not modified by the diagnostic run. No live cutover or automatic commit was performed.

## Registry resolution and dependency changes

The previous lock already held these stable releases. All `latest` selectors were replaced with their exact locked versions. `iii compose build` regenerated `worker-compose.lock`; a frozen build passed with all 20 artifacts available and unchanged hashes. There is no Editor package in this project, so the Editor metadata workaround from the paper-discovery upgrade is unnecessary. Scrapling is also absent from this project's declaration.

| Registry worker | Exact version |
| --- | --- |
| context-manager | 1.1.18 |
| cron | 0.21.25 |
| iii-directory | 1.2.34 |
| queue | 0.21.17 |
| session-manager | 1.0.29 |
| harness | 1.8.43 |
| browser | 0.2.24 |
| canvas | 0.1.16 |
| state | 0.22.18 |
| http | 0.22.2 |
| database | 0.5.20 |
| ade | 1.9.51 |
| ide | 0.12.23 |
| llm-router | 1.4.27 |
| provider-openrouter | 0.1.10 |
| provider-openai-codex | 0.4.19 |
| judge-typesafe | 0.2.1 |
| judge | 0.2.3 |
| provider-anthropic | 1.2.23 |
| provider-openai | 1.2.21 |

The Python lock changed only the SDK/helper versions. The Node helper upgrade requires a newer OpenTelemetry dependency graph and drops its transitive Node types. Each TypeScript worker now explicitly declares the Node type version already present in its previous lock. Compatible `ws`, TypeScript, tsx, and unrelated package versions were preserved. npm reports no vulnerabilities in these worker dependency graphs.

Local startup prerequisites are explicit: Auth waits for database/state/cron; Audit waits for database/queue; Tasks waits for database/Auth/queue/cron; UI waits for state/Auth/Tasks/HTTP; stream-edge waits for Auth/Tasks/HTTP. Harness retains its resolved ADE/IDE/Judge/provider dependencies. Configuration and observability reuse engine-owned workers.

Validation also corrected two stale test fixtures: the database transaction fixture now returns the real `{transaction: {id, expires_at}}` envelope, and the browser test uses the existing “Log in to TaskFlow” button label. The SSE integration test accepts `TASKFLOW_BASE_URL`, permitting isolated listeners while retaining 3111 as its default.

## Verification

- Python hermetic suite: **21 passed, 8 deselected** with `WEBUI_OFFLINE=1 uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q` from `workers/ui`.
- TypeScript type checking passes for Auth, Tasks, Audit, and stream-edge. No project-wide Python Ruff/mypy or frontend lint/build configuration is declared; no new tooling policy was introduced.
- Auth, SQLite domain, and lifecycle suites: **28 passed** with `node --import ./workers/tasks/node_modules/tsx/dist/loader.mjs --test tests/auth/auth.test.ts tests/domain/domain.test.ts tests/domain/lifecycle.test.ts` from the project root.
- Live contract/tenant/domain/stream-edge suite: **4 passed, 1 skipped** against the isolated engine. The skip is the deliberately disabled UI SSE bridge, not a failed stream-edge check.
- Durable queue dead-letter, discard, and redrive integration tests: **2 passed** against the isolated engine.
- Playwright browser journey: **1 passed** (login, create, complete, delete, logout) against the isolated FastHTML app.
- Full frozen Compose graph: **25 of 25 containers ready**, including the UI's declared VM runtime. A clean diagnostic project restart also reproduced readiness. Worker/trigger inventories and validation/status results were captured under `/tmp/fasthtml-0244-validation/`.
- The real diagnostic SQLite database retained 12 task commands, 12 outbox events, 12 audit records, and 12 acknowledged outbox deliveries after the integration/browser journeys. Thus durable queue consumption and audit persistence were exercised rather than inferred from registration alone.

The diagnostic used namespace `default`, engine 49344, HTTP 32641, stream configuration 32642, ADE 32643, and temporary configuration/data paths. Local worker sources were copied into `/tmp`; production worker lifecycle commands and VM-local `/opt/taskflow-ui-venv` remained unchanged. Provider authentication and paid model execution were not tested.

Production follow-up removes the permanent UI readiness failure: a periodic HTTP
self-probe verifies this process's random health-response token through the HTTP
worker and checks the local application. Failures clear readiness. The UI manifest
now defaults to production mode, requiring a private session secret and HTTPS for
Secure cookies. The UI SSE bridge remains disabled; the separate SSE edge is tested.
The isolated VM returned 200 from `/readyz` using its verified host gateway
`100.96.0.1`; `/edge-readyz` also passed. Six readiness/security regressions
cover mismatched owners, disconnects, application failure, probe failure, and
production secret/Secure-cookie enforcement. The browser journey passed again.
Live diagnostics used explicit development mode for HTTP browser tests; a public
HTTPS production cutover was completed subsequently on Railway; see
[deployment guide](../../deployment/DEPLOYMENT.md) for its separate validation evidence.

All diagnostic daemons, workers, and the isolated engine were stopped after validation. The pre-existing engine and production application stayed online.

## Operation and rollback

Use the matching installed engine/Compose CLI and locked dependencies:

```bash
# With the host-supervised engine and Compose daemon already running:
iii compose build --frozen
iii trigger compose::up --engine ws://127.0.0.1:49134 file=worker-compose.yaml
```

For first-time daemon startup, use the frozen `iii compose --up` command in
[Deployment](../../deployment/DEPLOYMENT.md). It starts a new daemon and fails with
`DAEMON_ALREADY_SERVING` when one already serves the engine and namespace.

For future local host upgrades, plan the host cutover separately; synchronizing files does not upgrade already running SDK processes or the existing UI VM environment. During a scheduled cutover, reinstall/recreate the UI runtime with its new locked SDK and restart the project workers. Verify the same public paths and durable audit flow before serving traffic.

To roll back, stop this project's writers, restore manifests/locks/configuration from `backup-pre-0.24.4/`, and reinstall the restored dependencies. Restore storage only when required, using a consistent database backup and stopping its writers first. Never restore live socket endpoints or overwrite another application's storage. Keep the earlier `_config_old/` material unchanged.

Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [deployment guide](../../deployment/DEPLOYMENT.md).
