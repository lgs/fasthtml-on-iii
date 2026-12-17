# TaskFlow on iii

TaskFlow is a FastHTML/HTMX reference application built as an iii worker. The UI renders pages and composes authentication, task commands, persistence, audit delivery and event replay through engine functions.

**Production:** [https://fasthtml-on-iii.iii.cloud](https://fasthtml-on-iii.iii.cloud) · [iii Cloud deployments](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments)

## Run locally

Install compatible iii tooling (app SDKs pinned to 0.26.0), Node 24 and `uv`. Follow the [local setup](docs/deployment/DEPLOYMENT.md#local-linux-host) to prepare the private `.env.taskflow`, SQLite schema and VM adapter. From root, start the engine and Compose in separate terminals:

```bash
iii --config config.yaml
iii compose --namespace default --engine ws://127.0.0.1:49134 --up --frozen --file worker-compose.yaml
```

Open <http://localhost:3111/login>. Reuse the owning Compose daemon if one is already running. Local SQLite and managed cloud PostgreSQL are separate databases.

Run the default Python suite from `workers/ui`:

```bash
WEBUI_OFFLINE=1 PYTHONPATH=src uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q
```

## Documentation

- [Deployment and operations](docs/deployment/DEPLOYMENT.md) — iii Cloud configuration, migrations, releases, troubleshooting, local setup and tests.
- [Cloud migration and deployment log](docs/deployment/III_CLOUD_MIGRATION_2026-12-17.md) — verified recovery from deployment #4 to #9.
- [Architecture](docs/ARCHITECTURE.md) — worker boundaries, data flow and security.
- [Authentication and GitHub OAuth](docs/OAUTH-PROCESS.md) · [Invitations](docs/INVITATION_REQUESTS.md).
- [Documentation index](docs/README.md) · [Next steps](docs/TODO-NEXT.md).

For iii Harness and Codex, follow the shared [agent rules](AGENTS.md). Keep generated registry skills and temporary local Compose files out of Git; never commit credentials, runtime data, or `.env.taskflow`.
