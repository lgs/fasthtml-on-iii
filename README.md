# TaskFlow on iii

TaskFlow is a FastHTML (0.15.5)/HTMX reference application built as an iii worker. The UI renders pages and composes authentication, task commands, persistence, audit delivery and event replay through engine functions.

Open registration with email/password or configured GitHub OAuth; no invitation required.

**Production:** [https://fasthtml-on-iii.iii.cloud](https://fasthtml-on-iii.iii.cloud) · [iii Cloud deployments](https://cloud.iii.dev/luca-soave/fasthtml-on-iii/production/deployments)

## Run locally

Install iii 0.28.x (current local CLI: 0.28.1), Node 24 and `uv`. All five app workers use the Python or TypeScript iii SDK pinned to 0.28.1. Legacy 0.26.x/0.27.x launcher paths are retained, but this SDK revision targets iii 0.28.x. Follow the [local setup](docs/deployment/DEPLOYMENT.md#local-linux-host) for prerequisites and migration from a previous Compose file. From the repo root, start the engine and the local Compose launcher in separate terminals:

```bash
iii --config config.yaml
./deploy/start-compose.sh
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
- [Authentication and GitHub OAuth](docs/OAUTH-PROCESS.md).
- [Documentation index](docs/README.md) · [Next steps](docs/TODO-NEXT.md).

For iii Harness and Codex, follow the shared [agent rules](AGENTS.md). Keep generated registry skills and temporary local Compose files out of Git; never commit credentials, runtime data, or `.env.taskflow`.
