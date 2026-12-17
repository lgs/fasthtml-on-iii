# Step 4 — verification and CI

Historical document: this predates [Railway PROD](https://fasthtml-on-iii-production.up.railway.app/).
Use [the production guide](../deployment/DEPLOYMENT.md) for current deployment and operations.

The project has three verification layers.

## 1. Hermetic FastHTML unit tests

These tests require no engine and cover component markup plus the SSE bridge's fan-out, tenant filtering, and bounded-queue behavior.

```bash
cd workers/ui
WEBUI_OFFLINE=1 uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q
```

Expected and measured on 2026-08-28 from the checked-in UI worker `.venv`: `8 passed, 1 deselected`.

## 2. TypeScript worker checks

```bash
for worker in auth tasks audit; do
  (cd "workers/$worker" && npm ci && npm run typecheck)
done
```

The lockfiles pin the exact npm dependency graph used by CI.

## 3. Live iii contract test

Run this only when the engine and application workers are online:

```bash
cd workers/ui
III_URL=ws://localhost:49134 WEBUI_OFFLINE=1 \
  uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests/test_contract.py -q -m engine
```

This verifies that the function ids consumed by the frontend are registered on the live engine.

## GitHub Actions

`.github/workflows/ci.yml` runs:

- FastHTML/SSE unit tests on every push and pull request;
- TypeScript typechecking for `auth`, `tasks`, and `audit` in parallel;
- the live contract suite only through `workflow_dispatch` on a self-hosted runner with access to the iii engine.

Configure the repository variable `III_URL` for that self-hosted job. The workflow does not store credentials or session secrets.

Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [../deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md).
