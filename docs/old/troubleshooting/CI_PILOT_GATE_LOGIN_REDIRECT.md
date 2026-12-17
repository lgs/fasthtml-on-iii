# CI pilot gate login redirect assertion

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


## Symptom

The `Isolated HTTPS pilot and restore gate` failed in
`tools/pilot_browser.py` with an assertion that expected
`https://localhost:<port>/` but received
`https://localhost:<port>/dashboard`. The same stale expectation was present
in `tools/pilot_restore_browser.py`.

## Cause and fix

Successful password login redirects to `/dashboard` in
`workers/ui/src/routes/login.py`. The pilot and restore browser scripts still
expected `/`, so they failed even though authentication had succeeded. Update
the post-login URL assertions in both scripts to expect `/dashboard`.

## Verification

Run the isolated gate from the repository root after building its application
image:

```sh
docker build -f Dockerfile.railway -t taskflow-railway:gate .
deploy/railway/release-gate.sh taskflow-railway:gate
```

The gate starts temporary local Docker containers and volumes. It exercises
HTTPS signup and login, task lifecycle, tenant isolation, and restoring a
backup. Despite its `deploy/railway` path and image name, it does not deploy to
Railway or any remote environment.
