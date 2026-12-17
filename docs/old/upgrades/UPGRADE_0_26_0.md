# iii 0.26.0 migration

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


Source and local runtime migrated from the previous 0.24.5 app SDKs and a
running 0.25.1 engine to iii 0.26.0. Reference:
<https://iii.dev/docs/upgrading/from-0-25-x> and
<https://iii.dev/docs/upgrading/sandbox-worker>.

## Changes

- Pin all local Python/TypeScript SDKs and Python helpers to 0.26.0; regenerate
  dependency locks. Both Dockerfiles now pin the engine to 0.26.0.
- Replace app trigger registrations with observers of `http::on-request`,
  `cron::on-tick`, `database::on-row-changed`, and `queue::on-message`.
  HTTP args are `method`/`path`; queue args use `topic`.
- Preserve direct HTTP requests and queue message data. Cron/database targets
  receive the observed envelope but deliberately ignore its contents. Serialize
  cron observers with `max_in_flight: 1`; ticks queue rather than being skipped.
- Dispose observers before unregistering functions and draining invocations.
  Check observer acceptance and active state instead of treating submitted
  registrations as readiness. Auth monitoring uses `engine::observers::list`
  and its structured `target` field.
- Use `call` rather than the deprecated invocation aliases in app code, test
  probes, and deployment scripts.
- Pin registry packages to reviewed current releases instead of keeping old
  `latest` resolutions. Refresh their installed skills, including the engine's
  iii skill. Registry package versions are independent of SDK versions.
- Declare and lock `sandbox-libkrun` 0.3.1 for the local UI VM. Configure the
  separately supervised engine's sandbox router explicitly. No old VM state or
  globally installed binaries were deleted; the new adapter owns its own state.
- Keep the production UI native, remove host sandbox routing from the generated
  production config, and include `secrets` in the production dependency closure
  because the database worker depends on it. Production now has eleven workers.

## Why updating the binary was insufficient

`iii update` replaces the installed executable, not the running engine and
Compose daemon. Initially the live processes still reported 0.25.1, and the
updated lock retained pre-migration providers. Starting 0.26 against those
providers caused dropped registrations and worker startup failure. Resolve
compatible providers and migrate their consumers together before cutting over.

`iii compose build` can retain an existing `latest` resolution. Inspect exact
versions in both manifest and lock, not just the selector or Compose's process
readiness. The engine's registered-worker version strings can differ from the
registry artifact version; verify the provided functions and observer behavior.

## Local validation

A private SQLite/configuration backup was created under ignored
`data/migration-backups/` before the controlled restart. The engine and the
existing systemd Compose service were restarted, without starting a second
namespace owner or modifying hosted services.

- All 29 local Compose containers ready, including the VM adapter.
- Engine and daemon report 0.26.0; all five app workers report SDK 0.26.0.
- Every app observer active; `/readyz`, `/edge-readyz`, and `auth::ready` pass.
- Auth lifecycle monitor verifies its active cleanup observer after restart.
- Four TypeScript worker typechecks pass.
- Node auth, invitation, monitoring, domain and lifecycle tests: 38 passed.
- Default Python suite: 37 passed, 8 deselected.
- Separate domain/deployment unittest discovery: 7 and 6 passed respectively
  (also included in the default Python suite).
- Live engine suite: 6 passed, 1 skipped. Covers tenant isolation, audit
  projection, authenticated SSE, and DLQ discard/redrive. The skipped case is
  the intentionally disabled Python UI streaming bridge, not the SSE edge.
- Frozen registry build and production Docker image build pass.
- Isolated Docker HTTPS release gate passes: invitation redemption/rejection,
  two private tenants, login/task/logout, listener/ingress boundaries, five live
  engine tests (one disabled-bridge skip), consistent backup/restore into a new
  container, and post-restore browser login and task checks. Test containers and
  volumes were removed by the gate; production storage was not used.

Run the default suite from its actual Python project:

```bash
cd workers/ui
WEBUI_OFFLINE=1 PYTHONPATH=src uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q
```

## Remaining upstream compatibility caveat

Current registry packages use the new observable functions, but many still
negotiate release-candidate semantics without `observe.capture`. The engine
therefore warns that their own observers retain deprecated 0.25 capture
semantics. This includes the database and sandbox adapter, whose SDK metadata
reports 0.26.0-rc.5, and other registry workers. The local app workers negotiate
0.26 correctly. No removed app registrations remain.

An already-open browser client (`browser:c22cc866`, SDK version unknown) sent
one legacy registration during the restart. Reload existing iii Console tabs
so they fetch the upgraded client/assets; do not mistake a stale browser
connection for a remaining server-side app registration.

This is functional 0.26 migration, **not warning-free alignment of every
third-party SDK**. Do not silence those warnings or rewrite capture fields in
runtime state. Upgrade the affected registry artifacts when final-SDK builds
are published and repeat the observer/error-delivery checks. No source-level
change in this repository can change a prebuilt provider's negotiated features.

## Hosted rollout

Railway and OVHcloud were not redeployed. Their next reviewed release must build
this image, pass the isolated HTTPS/restore release gate, retain existing
secrets and storage, and follow [deployment/rollback procedures](../../deployment/DEPLOYMENT.md).
Do not infer production health from local readiness or image-build success.

## Legacy streams retirement

The task worker already stores committed events in SQLite and exposes tenant-authorized cursor replay via `tasks::events`; the SSE edge polls that source and uses HTTP response channels. The audit lane uses the durable queue. These are not iii-stream or pubsub dependencies. The disabled UI bridge remains disabled. Railway no longer starts iii-stream, and startup and deployment gates require port 3112 to be absent. No legacy stream data is deleted by this change; operators should inventory and export any independently retained iii-stream data before removing its store, and restore the prior image/configuration for rollback if needed. See the [migration guide](https://iii.dev/docs/upgrading/migrate-from-streams).
