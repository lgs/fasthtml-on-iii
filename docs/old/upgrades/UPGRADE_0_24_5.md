# iii 0.24.5 upgrade

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


TaskFlow now pins the host CLI, Python and Node worker SDKs, and the shared
Railway/OVHcloud production image to iii 0.24.5. The prior [0.24.4 upgrade
record](UPGRADE_0_24_4.md) remains available as historical evidence.

## Changes

- Set `Dockerfile.railway` to `iiidev/iii:0.24.5` (used by both hosted targets).
- Updated `iii-sdk` to 0.24.5 in all four TypeScript workers and the Python UI.
- Updated Python `iii-helpers` to 0.24.5 and regenerated `workers/ui/uv.lock`.
- Regenerated each TypeScript worker's npm lockfile.
- Updated SDK-version notes in the architecture, worker startup, and worker
  reference docs. The 0.24.4 upgrade report and dated assessments remain
  explicitly historical.

The official [iii 0.24.5 release notes](https://github.com/iii-hq/iii/releases)
list the stable engine release and its fixes, including safer oversized JSON
rejection, improved KV allocation/heap maintenance, and stricter worker
namespace validation. This repository update does not deploy the new image to
Railway or OVHcloud; production release remains a separate operator action.

## Validation

- All four TypeScript workers pass `npm run typecheck`.
- Auth, domain, and lifecycle tests pass: 32 passed, 0 failed.
- The Python UI suite reports 29 passed and 2 failed (8 deselected). Both
  failures stop during import because the existing `workers/ui/src/components/
  landing.py:69` contains invalid Python syntax (`A(Thanks goest to "iii"...`).
  That file is outside this version-pin change; the remaining UI tests pass.
- `git diff --check` passes. No production deployment was performed.
