# Worker startup and validation

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../deployment/DEPLOYMENT.md).


Production container deployment is covered by the [deployment guide](../deployment/DEPLOYMENT.md).

## Startup model

Run iii 0.26.0 for both the engine and the Compose daemon, from the repository root.
Local app SDKs are pinned to 0.26.0; registry worker versions and artifact digests
are pinned independently in `worker-compose.yaml` and `worker-compose.lock`.
The local UI is a VM worker, so frozen startup also needs the declared
`sandbox-libkrun` adapter, `/dev/kvm` access on Linux, and `libcap-ng0`.

```bash
iii --config config.yaml
iii compose --namespace default --engine ws://127.0.0.1:49134 --up --frozen --file worker-compose.yaml
```

If systemd already owns these processes, do not start a second engine or daemon.
Use the existing daemon:

```bash
iii call compose::up --engine ws://127.0.0.1:49134 file=worker-compose.yaml
iii call compose::status --engine ws://127.0.0.1:49134 file=worker-compose.yaml
iii call engine::workers::list --engine ws://127.0.0.1:49134
iii call engine::observers::list --engine ws://127.0.0.1:49134
```

`DAEMON_ALREADY_SERVING` means a daemon already owns that engine and namespace.
For reboot-safe operation see [local Linux host](../deployment/DEPLOYMENT.md#local-linux-host).

## Changing a worker

1. Update source and dependencies. Bind functions with `observe`, call them with
   `call`, and retain observer handles for `dispose` during shutdown.
2. Declare actual runtime prerequisites with `start_after`.
3. Resolve reviewed exact registry versions and run `iii compose build`. Inspect
   both manifest and lock changes; use `--frozen` for repeatable startup.
4. Restart through the owning daemon; inspect status, logs, registration,
   observer state, and actual behavior. `observer.ready()` proves acceptance;
   it does not replace HTTP or end-to-end delivery checks.

During major engine upgrades, migrate engine, registry providers, and local
consumers together. An installed CLI version does not prove that the running
engine or daemon was restarted. A lock marked `latest` can retain an older
resolution; inspect the resolved versions rather than trusting that label.

## Validation checklist

- The lock matches the declared worker versions and dependencies.
- Required workers register their functions and all app observers are `active`.
- `/readyz`, `/edge-readyz`, and `auth::ready` report readiness.
- Live tenant isolation, SSE, audit delivery and DLQ checks pass.
- After a clean restart, no removed registration frames are dropped.
- Check compatibility warnings too: some upstream packages currently retain
  release-candidate capture semantics; see [migration notes](upgrades/UPGRADE_0_26_0.md).
- Keep credentials, runtime data, VM images, and backups out of source changes.

Investigate `CHILD_EXITED_BEFORE_REGISTRATION` using the first worker-specific
error, not just the final Compose failure. Historical guides describing removed
trigger APIs are not instructions for 0.26.
