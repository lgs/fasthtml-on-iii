# Railway pilot: command reference — October 5, 2026

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../../deployment/DEPLOYMENT.md).


Commands used during the invite-only pilot hardening, deployment, tests, and
recovery. Repeated polls are consolidated; repeated IDs are replaced by the
Bash variables below. Commands inside Python helpers and the release-gate script
are included. This is an execution reference, not a script to run end to end.
Secrets, invitation codes, passwords, and private-key contents are omitted.

## Scope and observed releases

The original session used `/path/to/fasthtml-on-iii`; run repository
commands from your own clone's root unless stated otherwise. Host-specific
paths below record the original session. For reusable administrator setup, see
[Invite a user from any clone](LEGACY_DEPLOYMENT.md#invite-a-user-from-any-clone).
The following setup abbreviates the arguments actually used:

```bash
PROJECT_ID=d7322eb7-825a-4d21-97b0-105c161a2d64
ENVIRONMENT_ID=a880690a-0980-4256-b807-01afcfc96e64
SERVICE_ID=33335cbb-e2ab-4133-b029-eede0e0456f0
VOLUME_ID=1bd29f79-a84d-4892-b23e-bc7b6d077548
VOLUME_INSTANCE_ID=bf1f8ea1-7fdf-47aa-abd6-51010f6b9d05
DEPLOYMENT_ID=0cf06306-5557-429b-a9f5-edc15a5ffe61
BASE=https://fasthtml-on-iii-production.up.railway.app
REPO=lgs/fasthtml-on-iii
scope=(--project "$PROJECT_ID" --environment "$ENVIRONMENT_ID" --service "$SERVICE_ID")
export RAILWAY_CALLER=skill:use-railway@1.6.1
export RAILWAY_AGENT_SESSION=taskflow-pilot-20261005
```

| Revision / deployment | Result / reason |
|---|---|
| `d82d1b1` / `037fdaa6-68d9-464d-ac7d-357cdb0f9659` | Recovery redeploy failed; replayed the old manifest without the new override. |
| `d82d1b1` / `3d7be396-3e7d-4481-a8db-4bee79ee97cf` | Recovery upload succeeded; reclaimed archived diagnostic storage. |
| `08abde6` / `ee52473c-0e0f-453e-b196-c10d2590d3ac` | Pilot implementation succeeded; production invitation journey passed. |
| `7712058` / `0cf06306-5557-429b-a9f5-edc15a5ffe61` | Final release succeeded; normal entrypoint and cleared provisioning password verified. |
| CI `37319792740`, `37329279428` | Both required HTTPS release/restore gates passed. |

## Railway inspection and schema discovery

| Command | What / why |
|---|---|
| `railway --version` | Identify CLI compatibility. |
| `railway status --json` | Check the linked project/service context. |
| `railway whoami --json` | Check the authenticated account. |
| `railway --help` | Inspect available commands and agent-tooling guidance. |
| `railway environment config -e production --json` | Inspect environment configuration; captured privately because it can contain variables. |
| `railway config plan --detailed-exit-code` | Compare repository infrastructure with Railway. |
| `railway api search ssh --compact` | Discover SSH/key API operations. |
| `railway api search sshKeyCreate` | Investigate key-registration naming. |
| `railway api search volumeInstanceBackup` | Discover managed-backup operations. |
| `railway api describe volumeInstanceBackupScheduleUpdate` | Inspect backup-schedule arguments. |
| `railway api describe ServiceInstanceUpdateInput` | Inspect startup-override settings. |
| `railway api describe Mutation.serviceInstanceDeploy` | Inspect deployment alternatives. |
| `railway api describe Query.serviceInstance` | Inspect live service-query arguments. |
| `railway api describe ProjectTokenCreateInput` | Inspect an environment-scoped backup token. |
| `railway api describe Mutation.projectTokenCreate` | Confirm token creation's result shape. |
| `railway redeploy --help` | Inspect recovery redeploy flags. |
| `railway variable set --help` / `railway variable delete --help` | Find private input and deployment-trigger behavior. |
| `railway volume --help` / `railway volume files --help` | Inspect volume-file access. |
| `railway logs --help` | Find exact deployment, build, and bounded-log flags. |

Live start-command query used to verify override removal:

```bash
railway api 'query{serviceInstance(serviceId:"33335cbb-e2ab-4133-b029-eede0e0456f0",environmentId:"a880690a-0980-4256-b807-01afcfc96e64"){startCommand}}'
```

Purpose: a successful mutation alone did not prove the override was cleared.

## Railway deployment, variables, and logs

| Command | What / why |
|---|---|
| `railway up "${scope[@]}" --detach -m '<release description>'` | Upload a clean Git archive; submit the reviewed revision. |
| `railway redeploy "${scope[@]}" --yes --json` | Retry the existing production image during recovery; old settings were replayed. |
| `railway deployment list --service "$SERVICE_ID" --environment "$ENVIRONMENT_ID" --json` | Poll the submitted deployment ID until `SUCCESS`; upload exit status was insufficient. |
| `railway logs --service "$SERVICE_ID" --environment "$ENVIRONMENT_ID" --lines 20` | Inspect recent serving-deployment logs. |
| Same command with `--lines 25` or `--lines 1000` | Diagnose crash details; larger capture saved privately to `/tmp/taskflow-recovery.log`. |
| `railway logs "$DEPLOYMENT_ID" "${scope[@]}" --build --lines 12` | Inspect this exact release's builder queue/progress. |
| `railway variable set "${scope[@]}" --skip-deploys --stdin TASKFLOW_INVITE_SECRET` | Set a random signing secret through private stdin; avoid command-line exposure. |
| `railway variable set "${scope[@]}" --skip-deploys TASKFLOW_SIGNUP_ENABLED=1 III_DISABLE_TRACE_PAYLOADS=1` | Enable invitation redemption and suppress SDK payload capture without premature deployment. |
| `railway variable set "${scope[@]}" --skip-deploys TASKFLOW_ADMIN_PASSWORD=` | Clear the provisioning password after confirming the stored owner account. |

The signing-secret command was called from Python with `subprocess.run(...,
input=secret, capture_output=True)`, not pasted with a literal secret.

Service settings were changed through this API command, with scoped JSON in a
private file or a structured Python argument:

```bash
railway api 'mutation($serviceId:String!,$environmentId:String!,$input:ServiceInstanceUpdateInput!){serviceInstanceUpdate(serviceId:$serviceId,environmentId:$environmentId,input:$input)}' --variables @/tmp/taskflow-recovery-variables.json
```

Purpose: apply a one-time offline trace-recovery startup command. Later calls
set `input.startCommand` to `null` (ignored), then `""` (effective removal).
Do not reuse the original recovery variables as a normal deployment setting.

## SSH, volume access, and failed API attempts

| Command / operation | What / why / result |
|---|---|
| `railway ssh "${scope[@]}" --identity-file /tmp/taskflow-pilot-railway-ssh -- python -c '<probe>'` | Run scoped inspection/backup code inside production; output was captured privately when sensitive. |
| `railway ssh keys add --key /tmp/taskflow-pilot-railway-ssh.pub` | Attempt key registration; CLI discovery required the `~/.ssh` location. |
| API `sshPublicKeyCreate` with `--variables @/tmp/taskflow-pilot-ssh-variables.json` | Register the temporary public key; succeeded. Private key was never submitted. |
| `install -m 600 /tmp/taskflow-pilot-railway-ssh ~/.ssh/taskflow-pilot-railway-ssh` | Make the temporary identity discoverable to the volume helper. |
| `install -m 644 /tmp/taskflow-pilot-railway-ssh.pub ~/.ssh/taskflow-pilot-railway-ssh.pub` | Supply its matching public-key file. |
| `railway volume "${scope[@]}" files --volume "$VOLUME_ID" list / --json` | Attempt offline volume inspection; eventually failed initializing SFTP. |
| `railway volume files list / --volume "$VOLUME_ID" --json` | Failed syntax probe; `--volume` belongs before `list`. |
| API `volumeInstanceBackupScheduleUpdate` for `DAILY` / `WEEKLY` | Attempt managed schedules; rejected with `Not Authorized`. |
| API `volumeInstanceBackupCreate` | Attempt a managed snapshot; corrected a missing result selection, then received `Not Authorized`. |
| `python3 /tmp/taskflow-create-backup-token.py` | Attempt project/environment-scoped token creation; rejected with `Not Authorized`; no token retained. |

The token helper called:

```bash
railway api 'mutation($input:ProjectTokenCreateInput!){projectTokenCreate(input:$input)}' --variables '<scoped JSON>'
```

Purpose: investigate automation without a personal OAuth token in GitHub.
The successful alternative is the host backup timer below.

## GitHub and Git

| Command | What / why |
|---|---|
| `gh secret list --repo "$REPO"` | Check existing automation-secret names; values are not returned. |
| `gh run list --repo "$REPO" --limit 4 --json databaseId,status,conclusion,headSha,url` | Find CI for the exact pushed SHA. Also used `--limit 2`. |
| `gh run list --repo "$REPO" --commit 08abde6 --limit 3 --json databaseId,status,conclusion,headSha,url` | Short-SHA filter returned no runs; used the full SHA from the general listing. |
| `gh run view 37319792740 --repo "$REPO" --json conclusion,jobs,headSha,url` | Confirm required jobs passed, including the HTTPS restore gate. |
| `gh run watch 37329279428 --repo "$REPO" --exit-status --interval 30` | Wait for final CI; fail if the run fails. |
| `gh run view 37329279428 --repo "$REPO" --json conclusion,status --jq '{status,conclusion}'` | Read concise progress. |
| Job-phase query below | Identify the remaining release-gate phase. |
| `gh run view 37329279428 --repo "$REPO" --json conclusion,headSha,url --jq '{conclusion,headSha,url}'` | Record success for final revision `7712058`. |
| `git status --short` / `git log -2 --oneline` | Check worktree and committed revisions. |
| `git diff --stat HEAD` / `git diff --check` / `git diff --cached --check` | Review scope and whitespace before committing. |
| `git add <reviewed files>` | Stage implementation, tests, deployment units, and documentation together. |
| `git commit -m 'Harden Railway pilot with invited accounts, release gates and verified backups'` | Create `08abde6`. |
| `git commit -m 'Record pilot production and restore evidence; disambiguate browser errors'` | Create `7712058`. |
| `git push origin main` | Publish both reviewed commits and trigger CI. |

Job-phase query:

```bash
gh run view 37329279428 --repo "$REPO" --json jobs \
  --jq '.jobs[]|select(.name=="Isolated HTTPS pilot and restore gate")|{status,conclusion,steps:[.steps[]|select(.status!="completed")|.name]}'
```

Clean upload directories were made with:

```bash
mkdir -p /tmp/taskflow-pilot-release-7712058
git archive 7712058 | tar -x -C /tmp/taskflow-pilot-release-7712058
cd /tmp/taskflow-pilot-release-7712058
railway up "${scope[@]}" --detach -m 'Pilot 7712058: green CI, verified production restore, normal entrypoint, invitation-only admission'
```

Purpose: upload tracked files only. The same pattern used `d82d1b1` in
`/tmp/taskflow-emergency-production` and `08abde6` in
`/tmp/taskflow-pilot-release-08abde6`.

## Local unit tests and source checks

| Command | What / why |
|---|---|
| `node --version` | Verify Node 24 for the SQLite harness. |
| `node --import ./workers/tasks/node_modules/tsx/dist/loader.mjs --test tests/auth/auth.test.ts tests/domain/domain.test.ts tests/domain/lifecycle.test.ts` | Run 32 auth/domain/lifecycle tests. |
| Same runner with only `tests/domain/domain.test.ts`, including without `--test` | Diagnose the sandbox's `spawnSync python3 EPERM`; rerun outside the sandbox passed. |
| `python3 -m unittest discover -s tests/domain -p 'test_*.py' -v` | Run seven migration and backup/restore tests. |
| `npm run typecheck` in `workers/auth`, `workers/tasks`, `workers/audit`, `workers/stream-edge` | Verify all four TypeScript workers. |
| `python3 -m py_compile deploy/railway/backup_remote.py deploy/railway/invite.py deploy/railway/start.py db/backup.py` | Check changed Python helper syntax. |
| `bash -n deploy/railway/release-gate.sh` | Check release-gate shell syntax. |
| `rg`, `rg --files`, `sed -n`, `head`, `tail`, `cat` | Inspect docs, manifests, sources, retained helper scripts, and bounded logs; locate stale cache/auth claims. |

Run the UI suite from `workers/ui`:

```bash
PYTHONPATH=src WEBUI_OFFLINE=1 uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q
```

Purpose: hermetic UI/signup/CSRF tests; 26 passed, eight live/browser tests
intentionally deselected. Earlier focused runs selected `test_readiness.py` and
`domain/test_migrations.py`; `uv lock --check --offline` checked lock consistency.

## Isolated Docker HTTPS release gate

```bash
docker build -f Dockerfile.railway -t taskflow-railway:pilot .
deploy/railway/release-gate.sh taskflow-railway:pilot
```

Purpose: validate the production image without touching the host engine or
production volume. Full maintained commands are in
[`release-gate.sh`](../../../deploy/railway/release-gate.sh).

| Command inside the gate | What / why |
|---|---|
| `mktemp -d /tmp/taskflow-gate.XXXXXX` / `chmod 700 "$artifacts"` | Isolate private test secrets, browser accounts, and restore evidence. |
| `docker run ... --memory 1g --memory-swap 1g --env-file "$artifacts/runtime.env" --mount source="$prefix-data",target=/var/lib/taskflow -p 127.0.0.1::3111 -p 127.0.0.1::8443 "$image"` | Start the app with fresh storage and ephemeral loopback ports. |
| `docker run ... --network container:"$prefix" ... caddy:2.8.1-alpine` | Put internal-CA HTTPS in front of the isolated HTTP edge. |
| `docker port "$prefix" 8443/tcp` | Discover the chosen TLS port. |
| `curl -kfSs "$base/readyz"` | Wait for readiness; `-k` is only for the local test CA. |
| `docker exec "$prefix" python -c '<listener assertions>'` | Inspect `/proc/net/tcp`: 49134/3112 loopback, 3111 ingress. |
| `curl -ksS -o /dev/null -w '%{http_code}' "$base$path"` | Assert public control-plane GET routes return 404. |
| Same probe with `-X POST -H 'Content-Type: application/json' -d '{}'` | Assert control-plane POST routes are absent too. |
| `uv run --locked --group dev python ../../tools/pilot_browser.py --base-url "$base" --env-file "$artifacts/runtime.env" --allow-local-tls --retain-tasks --accounts-output "$artifacts/accounts.json"` | Test invitations, credentials, tenant isolation, cookies, HSTS, and retained tasks. Run from `workers/ui`. |
| `docker exec "$prefix" sh -c 'apt-get update -qq && apt-get install -y --no-install-recommends curl >/dev/null'` | Install curl only in the disposable test container for live SSE coverage. |
| `docker exec ... uv run --locked --group dev python -m pytest -c /app/tests/pytest.ini /app/tests/test_engine_integration.py /app/tests/test_queue_dlq.py -q -m engine -p no:cacheprovider` | Run private-network live tenant/SSE/DLQ tests; five passed, one intentionally skipped UI bridge. |
| `docker exec "$prefix" python /app/db/backup.py create --store /var/lib/taskflow --output-dir /var/lib/taskflow/backups` | Create a consistent SQL/config backup. |
| `docker cp "$prefix:$archive" "$artifacts/restore.tar.gz"` | Copy the archive outside its source volume. |
| `docker run --rm --entrypoint python ... --mount type=volume,source="$prefix-restore",target=/var/lib/taskflow,volume-nocopy "$image" /app/db/backup.py restore --archive /backup.tar.gz --destination /var/lib/taskflow` | Restore into a genuinely empty volume; `volume-nocopy` fixed image-directory initialization. |
| `uv run --locked --group dev python ../../tools/pilot_restore_browser.py --base-url "$base" --accounts "$artifacts/accounts.json" --allow-local-tls` | Verify restored credentials, tasks, tenant boundaries, delete, and logout. |
| `docker logs --tail 60 "$prefix"` | Diagnose readiness failures. |
| `docker stop --time 30 ...`, `docker rm ...`, `docker volume rm ...` | Clean only gate-owned containers and volumes via the exit trap. |
| `docker stop --time 30 taskflow-pilot-stage-tls taskflow-pilot-stage` | Stop this task's earlier staging containers after the gate passed. |

Gate failures encountered and fixed: missing test-only curl; restore destination
prepopulated by Docker; ambiguous browser error-region selector. Evidence was
retained under `/tmp/taskflow-gate.*`; the successful local run used
`/tmp/taskflow-gate.xCorci`.

## Public and in-container production probes

| Command / probe | What / why |
|---|---|
| `curl -fsS --max-time 20 "$BASE/readyz"` | Check public HTTPS readiness. |
| Python `urllib.request.urlopen(BASE + '/edge-readyz')` | Check authenticated stream-edge readiness endpoint, without disabling TLS verification. |
| Python `urllib.request.Request(..., method='GET'/'POST')` for `/ws`, `/invoke`, `/engine/functions/invoke`, `/database/query`, `/auth/state/get`, `/tasks/dispatch`, `/audit/record` | Confirm public control routes return 404. |
| `curl -fsS --max-time 15 -I "$BASE/static/taskflow.v1.css"` | Diagnostic HEAD probe returned 405; the explicit asset route accepts GET. |
| `uv run --locked --group dev python ../../tools/pilot_browser.py --base-url "$BASE" --env-file /tmp/taskflow-pilot-production.env` | Production invitation/tenant/task journey; created two test accounts and removed their tasks. Run from `workers/ui`. |
| `uv run --locked --group dev python /tmp/taskflow-pilot-owner-browser.py` | Verify original owner credentials, three original tasks, and logout after cutover. Run from `workers/ui`. |
| `iii trigger compose::status --engine ws://127.0.0.1:49134 file=/app/worker-compose.yaml --timeout-ms 3000` | Inside Railway: assert all ten required workers are ready. |
| Python `hashlib.sha256(Path(...).read_bytes())` | Compare installed runtime files and installed backup units with repository content. |
| Python parsing `/proc/net/tcp` plus `socket.connect_ex((peer, port))` | Verify 3111 is the only non-loopback listener; deny peer access to 49134/3112. |
| Python `os.statvfs('/var/lib/taskflow')` | Measure real free disk space. |
| SQLite `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, table counts and hashes | Verify business data and restore correctness without printing records. |
| Python reads of saved observability YAML and environment assertions | Verify 5% sampling, 64 MiB trace budget, signing secret present, payload capture disabled, provisioning password empty. |

## Backup timer installation and verification

| Command | What / why |
|---|---|
| `install -m 600 /tmp/taskflow-pilot-railway-ssh ~/.ssh/taskflow-railway-backup` | Persist the registered identity for scheduled backup SSH. |
| `install -m 644 deploy/systemd/taskflow-railway-backup.service deploy/systemd/taskflow-railway-backup.timer ~/.config/systemd/user/` | Install maintained backup units. |
| `systemctl --user daemon-reload` | Load the units. |
| `systemctl --user enable --now taskflow-railway-backup.timer` | Enable daily persistent off-volume backups. |
| `systemctl --user start --no-block taskflow-railway-backup.service` | Test the actual scheduled job immediately, including after final deployment. |
| `systemctl --user show taskflow-railway-backup.service -p Result -p ExecMainStatus -p ActiveState` | Verify completion, not merely job submission. |
| `systemctl --user list-timers taskflow-railway-backup.timer --no-pager` | Check the next scheduled run. |
| `systemctl --user is-enabled taskflow-railway-backup.timer` | Check reboot persistence. |
| `loginctl show-user "$USER" -p Linger` | Confirm user services can run without a terminal session. |
| `journalctl --user -u taskflow-railway-backup.service -n 6 --no-pager` | Read verified archive/table-count receipts; also used `-n 8`. |

The installed unit executes this maintained command:

```bash
python3 deploy/railway/backup_remote.py \
  --destination "$HOME/.local/state/taskflow-railway-backups" \
  --identity "$HOME/.ssh/taskflow-railway-backup" \
  --railway "$HOME/.railway/bin/railway"
```

Purpose: create a fresh remote SQL/config snapshot, privately download it,
verify checksums and an isolated restore, then retain seven private copies.

## Temporary recovery and restore helpers — historical, not routine commands

These `/tmp` helpers may disappear. Some change production state or consume
one-time files; do not rerun them blindly. Maintained alternatives are linked
from [RAILWAY.md](LEGACY_DEPLOYMENT.md#railway).

| Command actually used | What / why / result |
|---|---|
| `python3 /tmp/taskflow-pilot-backup-current.py` | Snapshot production SQL/config off-volume before disk recovery; succeeded. |
| `python3 /tmp/taskflow-pilot-archive-traces.py` | Consistently snapshot/compress traces, download privately, and verify SHA-256 before cleanup. |
| `python3 /tmp/taskflow-pilot-reclaim-traces.py` | Attempt online checkpoint/delete/vacuum of archived diagnostics; failed because the volume was already full. |
| `python3 /tmp/taskflow-pilot-recover-disk.py` | Attempt paused-writer recovery over SSH; service was already exited, so it did not run cleanup. |
| `python3 /tmp/taskflow-pilot-emergency-recovery.py` | Configure one-time offline diagnostic cleanup and bounded tracing; recovered via clean archive upload after redeploy replayed old settings. |
| `python3 /tmp/taskflow-pilot-clear-recovery.py` | Clear recovery override; null was ignored, explicit empty command succeeded. |
| `python3 /tmp/taskflow-pilot-provision-invite-secret.py` | Generate/inject private signing secret; privately capture operator test credentials. |
| `python3 /tmp/taskflow-save-operator-invite-env.py` | Save only signing-secret export in private `~/.config/taskflow-pilot/invitations.env`. |
| `python3 /tmp/taskflow-save-owner-login.py` | Preserve verified owner login in private `~/.config/taskflow-pilot/owner-login.txt`. |
| `python3 /tmp/taskflow-pilot-check-production.py` | Verify free bytes, SQL integrity, original users/tasks/audit counts. |
| `python3 /tmp/taskflow-pilot-runtime-check.py` | Verify runtime hashes, workers, listeners/peer denial, effective tracing/secret settings, and HTTPS readiness. |
| `python3 /tmp/taskflow-pilot-status.py` / `python3 -u /tmp/taskflow-pilot-status.py` | Follow the exact submitted ID; later version polls until terminal state. `-u` streams progress. |
| `/tmp/taskflow-real-production-restore.sh` | Restore the actual production archive into a separate container and verify owner/browser behavior over local HTTPS. |

Direct offline restore used before the container drill:

```bash
python3 db/backup.py restore \
  --archive /tmp/taskflow-production-prepilot-20261005.tar.gz \
  --destination /tmp/taskflow-production-prepilot-restore
```

Purpose: prove snapshot integrity before production recovery. Destination must
be empty and offline. The subsequent actual-production browser drill retained
its isolated files at `/tmp/taskflow-production-restore.38GoyO`; it never mounted
the live Railway volume into a local container.

Additional Python probes decompressed the private diagnostic archive into a
temporary file and queried `sqlite_master` to identify trace tables. The failed
online attempt used `PRAGMA wal_checkpoint(TRUNCATE)`, `PRAGMA secure_delete=OFF`,
batched diagnostic-table deletes, and `VACUUM`. Successful recovery removed only
the already-archived diagnostic SQLite/WAL/SHM files while workers were offline;
application tables were preserved.

## Official-source probes

| Command / source | What / why |
|---|---|
| `curl -fsSL 'https://api.github.com/repos/iii-hq/iii/git/trees/main?recursive=1' -o /tmp/iii-pilot-tree.json` | Locate official engine config and listener implementations. |
| `curl -fsSL https://raw.githubusercontent.com/iii-hq/iii/main/engine/src/workers/observability/config.rs -o /tmp/iii-observability-config.rs` | Verify trace-storage bounds and supported options. |
| Official source reads for worker-manager, stream, worker config, and RBAC | Verify supported listener host settings and distinguish network isolation from per-worker RBAC. |
| `curl -fsSL https://pypi.org/pypi/cryptography/json -o /tmp/taskflow-cryptography-pypi.json` | Investigate encrypted GitHub backup artifacts; that approach was not adopted. |
| [Railway status](https://status.railway.com/) via browser tool | Investigate builder delays; the published incident named GitHub-triggered builds, not conclusively our CLI build. |
| Local `use-railway/SKILL.md`, `references/request.md`, `references/operate.md` | Check CLI/API discovery and safe scoped deployment/SSH practices. |

Related guides: [Railway operations](LEGACY_DEPLOYMENT.md#railway),
[workload assessment](../WORKLOAD_ASSESSMENT_10.05.2026.md),
[CI workflow](../../../.github/workflows/ci.yml).
