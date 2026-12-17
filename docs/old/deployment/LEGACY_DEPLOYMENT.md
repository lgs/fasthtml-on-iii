# Legacy hosted deployments

> **Archived 2026-12-17.** These provider commands describe historical independent SQLite deployments, not the current iii Cloud production service. Do not execute against production without revalidating the target, secrets, storage and operations. Current operations: [deployment guide](../../deployment/DEPLOYMENT.md). Shared local and OAuth instructions now live in the active guides.

## Configuration matrix

| Setting | Railway | OVHcloud VPS |
|---|---|---|
| Guide section | [Railway](#railway) | [OVHcloud VPS](#ovhcloud-vps) |
| Deployment config | `.railway/railway.ts` | `deploy/ovhcloud/compose.yaml` |
| HTTPS ingress | Railway domain → 3111 | Caddy 80/443 → private app:3111 |
| Secret delivery | Private Railway Variables, IaC `preserve()` | Private local `.env.ovhcloud` → `/etc/taskflow/runtime.env` |
| Required secrets | Persistent `TASKFLOW_SESSION_SECRET`, `TASKFLOW_INVITE_SECRET` (32+ chars) | Same |
| First account | `TASKFLOW_ADMIN_EMAIL`, `TASKFLOW_ADMIN_PASSWORD` (16+ chars) | Generated privately by `init_env.py` |
| GitHub OAuth (optional) | `TASKFLOW_PUBLIC_BASE_URL`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | Same; private runtime environment only |
| Provider settings | `PORT=3111`, service/domain/region | `TASKFLOW_DOMAIN`, `ACME_EMAIL`, verified SSH access |
| Storage | One Railway volume at `/var/lib/taskflow` | One Docker volume at `/var/lib/taskflow` |
| Workers | Same eleven production workers, native processes | Same |
| App security | Production Secure cookies, demo off, invite-only signup | Same |
| Readiness | `/readyz`, `/edge-readyz`, HTTPS browser gate | Same + Compose healthcheck |
| Management listeners | Loopback-only, no public control-plane routes | Same; app publishes no host ports |
| Restart | Container supervisor + provider | Container supervisor + Docker restart + enabled Docker service |
| Updates | Explicit reviewed CLI upload, one replica/no overlap | Serialized SSH release, one app/no overlap |
| Offsite backups | Operator-host Railway timer; validate schedule | Manual verified copy; automate encrypted offsite schedule separately |

Initial account passwords are only used when the account does not already exist;
restarts do not reset passwords. Keep secret rotation explicit and private.
Neither deployment requires provider API tokens in the application image.
Both use SQLite: multiple replicas and zero-downtime updates are unsupported.
They are independent databases unless an explicit offline migration is performed.


## Render Free disposable preview

Preview URL: <https://taskflow-preview.onrender.com/>. This is a separate deployment from Railway and OVHcloud; availability and readiness have not been independently verified.

**Preview only: all SQLite records, accounts, tasks, audit events, and runtime configuration disappear on every spin-down, restart, or redeploy.** Do not use real data, rely on backups stored in the container, or use this for production. The first admin is recreated from environment variables after each reset. Existing sessions and invitations may refer to deleted data. Render Free does not support persistent disks. The shared image uses SQLite and does not run the separate PostgreSQL release command, so connecting Render Postgres is not a drop-in fix. See [Render Free limits](https://render.com/docs/free).

The root `render.yaml` defines one Free Docker web service using `Dockerfile.railway`, port 3111 and `/readyz`. It explicitly opts in to `TASKFLOW_ALLOW_EPHEMERAL_STORAGE=1`; the shared entrypoint otherwise continues to require a mounted volume. Do not set that flag on Railway or OVHcloud. This configuration has not been validated against Render's memory and startup limits; the 11-worker runtime may exceed them.

1. Push this repository to a Git provider connected to Render. In the Render dashboard, create a **Blueprint** from the repository and select the branch containing `render.yaml`. Review the plan as Free before applying; this does not affect the existing Railway or OVHcloud services.
2. When prompted, privately provide `TASKFLOW_ADMIN_EMAIL` and a unique `TASKFLOW_ADMIN_PASSWORD` of at least 16 characters. Render generates `TASKFLOW_SESSION_SECRET` and `TASKFLOW_INVITE_SECRET`; keep them private. Do not reuse production credentials or signing secrets. Keep the admin variables configured: they are needed to recreate the admin on each fresh filesystem.
3. Deploy and inspect the build and service logs. Open the assigned HTTPS URL; confirm `/readyz`, `/edge-readyz`, login, and a test task. A successful Blueprint creation is not evidence the service is healthy. Cold starts and memory exhaustion can prevent readiness.
   If startup reports `Initial TASKFLOW_ADMIN_PASSWORD must contain at least 16 characters`, set or correct `TASKFLOW_ADMIN_PASSWORD` in the service’s **Environment** settings and save and redeploy. Confirm `TASKFLOW_ADMIN_EMAIL` is also set; never share credentials in logs or chat.
4. For GitHub OAuth, register a separate GitHub **OAuth App** with homepage `https://taskflow-preview.onrender.com/` and callback `https://taskflow-preview.onrender.com/redirect/github`. The blueprint sets `TASKFLOW_PUBLIC_BASE_URL=https://taskflow-preview.onrender.com`; privately set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in the Render service environment and redeploy. For an existing service, verify these variables in its dashboard; editing a blueprint alone does not establish that they were applied. Never put the secret in Git or chat.
5. New GitHub signups require an invitation matching the verified primary GitHub email. To link an existing email/password account, sign in with its password and use **Account → Link GitHub**; the verified GitHub email must match. Matching email alone never automatically links accounts. Verify `/readyz`, then test signup, linking and subsequent GitHub sign-in with dedicated test accounts. Account links and all accounts disappear on reset; this service is not suitable for production data.

Render documents idle spin-down after 15 minutes and approximately one minute to spin up. Free instance hours are shared per workspace; build and bandwidth overages can incur charges when a payment method is present, or cause restrictions otherwise. Check current [free-tier terms](https://render.com/docs/free), usage and spend limits before deployment. Free services have no SSH/one-off jobs or persistent disks. Same-filesystem backups are disposable, and no durable backup or restore workflow is provided for this preview. Delete the preview in Render when finished.

For durable data, choose a paid service with a persistent disk and adapt the deployment to mount `/var/lib/taskflow`, or use the existing Railway/OVHcloud guides with verified backups. Do not assume the Render Free blueprint becomes production-ready merely by changing its plan.

## Railway

| Setting | Production value |
|---|---|
| Project | `giving-mercy` |
| Environment | `production` |
| Service | `fasthtml-on-iii` |
| Region | `europe-west4-drams3a` |
| Replica count | 1; deployment overlap 0 seconds |
| Public ingress | Railway HTTPS → container port 3111 |
| Storage | 500 MB volume mounted at `/var/lib/taskflow`; SQLite |
| Authentication | Provisioned accounts; demo signup disabled |

The deployment has passed public readiness and an HTTPS browser journey in
recorded release checks. See the [deployment archive](../README.md#documentation-archive) for dated
verification evidence; it does not establish load capacity, high availability,
or multi-replica failover.


Use `Dockerfile.railway` and `.railway/railway.ts` for the Railway service.
The named infrastructure partial manages only TaskFlow in `giving-mercy`; it
preserves the existing engine and Caddy services. The same image is also used by [OVHcloud VPS](#ovhcloud-vps), with different
ingress and secret delivery. See [the configuration matrix](#configuration-matrix).
The host systemd deployment and the older engine-only Dockerfile remain separate.

The Railway image builds with iii 0.26.0, Compose, and TaskFlow's 11 required workers:
cron, queue, state, http, database, secrets, auth, tasks, audit, ui, and stream-edge.
`secrets` is a database-worker dependency, even when the selected database is SQLite.
The image build filters both the manifest and its lock to this dependency
closure before downloading workers. Harness and the agent-tool stack are
excluded to reduce image size and memory use. The host retains its full
manifest, including the sandbox adapter. The UI runs as a native process; this image does not
require a microVM or `/dev/kvm`.

Attach one persistent volume at `/var/lib/taskflow`. Both `/app/data` and
`/app/config` point into it. The entrypoint refuses to start without the mounted
volume or a `TASKFLOW_SESSION_SECRET` of at least 32 characters. Provide a new,
random secret through Railway Variables and retain it across deployments. Set
`PORT=3111`; route the public HTTPS domain to port 3111. Do not publish the
engine's management WebSocket port.

Run one replica, disable deployment overlap, and retain 30 seconds of draining.
The database is SQLite. Before redeploying an existing database, take a volume
backup and stop its writers. The entrypoint applies checksummed migrations
before starting the engine or project workers. A volume deployment can have
downtime; this configuration does not promise zero-downtime cutover.

The `/readyz` health check verifies the UI, its HTTP binding, and a fresh
supervisor heartbeat produced only while all 11 deployed workers are ready. Acceptance also
requires `/edge-readyz`, an HTTPS login/task journey, and verification that audit
records survive restart. Railway health checks apply at deployment time;
configure external uptime monitoring for continuous checks. The UI `/events`
bridge is disabled; the authenticated SSE edge is `/events-sse`. Dashboard live
updates remain follow-up work.

The Docker build context excludes local secrets, runtime data, configuration,
VM images, and caches. Do not upload host `.env` files or the host database into
this fresh deployment. Demo signup is disabled. Set `TASKFLOW_ADMIN_EMAIL` and a random
`TASKFLOW_ADMIN_PASSWORD` (at least 16 characters) for initial provisioning.
Existing accounts are not reset on restart. Remove the initial password variable
after provisioning; passwords are stored as scrypt hashes.

## Rollback

Redeploy the previous successful Railway deployment. Keep the same volume and
session secret. If the database schema must also be rolled back, stop all writers
and restore the matching volume backup before deploying the matching code.
Never restore a database while workers are writing.

## Deploy the validated checkout

Install the pinned infrastructure SDK with `npm ci`. Link to `giving-mercy`,
`production`, service `fasthtml-on-iii`. Preview `npm run railway:plan`; apply
`npm run railway:apply` after reviewing the exact service and volume changes.
Secrets use `preserve()` and must be set privately in Railway before applying.

Production releases currently use `railway up` with an explicit project, environment,
and service. Upload a Git archive of the reviewed commit so ignored host data
and secrets cannot enter the upload. The service uses `Dockerfile.railway` and
its entrypoint; clear any old start-command override. The domain targets 3111. GitHub pushes alone are not the production release
mechanism: this service currently uses explicit CLI uploads.

## Invite-only pilot registration and release gate

Registration at `/signup` requires a one-use invitation bound to the exact email
address. Users choose a password of at least 12 characters and then sign in.
`TASKFLOW_SIGNUP_ENABLED=1` enables invitation redemption; it never enables open
registration. The auth worker also requires `TASKFLOW_INVITE_SECRET` (at least
32 random characters). Demo provisioning remains disabled. Deliver invitations
privately; no mail delivery, email verification, or password-reset flow is claimed.

### Invite a user from any clone

An administrator needs Python 3, a clone of this repository, and the same
`TASKFLOW_INVITE_SECRET` configured in the Railway service. Obtain that secret
privately from the deployment owner; cloning the repository does not grant
permission to issue invitations. No saved environment file is required.

If you do not have a clone yet, run
`git clone https://github.com/lgs/fasthtml-on-iii.git`. From the directory
containing your clone, run these commands in Bash (adjust the directory name if
you renamed the clone):

```bash
cd fasthtml-on-iii
read -r -s -p 'TaskFlow invitation signing secret: ' TASKFLOW_INVITE_SECRET
printf '\n'
export TASKFLOW_INVITE_SECRET
python3 deploy/railway/invite.py --email person@example.com --hours 24 --output /tmp/person-invitation.txt
unset TASKFLOW_INVITE_SECRET
```

The prompt hides the secret and keeps its value out of shell history. If your
terminal is already at the repository root, skip `cd`. Replace
`person@example.com` with the invited user's email and choose a new output file
for each invitation. Do not generate a different signing secret for an existing
deployment: its invitations would be rejected.

The output file is mode 0600 and must be new. Codes are not put in URLs or logs.
Invitations expire after at most seven days. Redemption, tenant creation, and
password insertion share one database transaction; used codes survive restart
and backups. Rotate the invitation secret to invalidate outstanding codes.

Share the generated file's contents privately with the invited person, never
the signing secret. The file includes the production signup address and their
invitation code. They open `/signup`, enter the matching email and code, choose
a password of at least 12 characters, then sign in at `/login`. The command
does not send email automatically.

### Release gate

Pushes to `main` and pull requests run UI tests, auth/domain/lifecycle tests, migration/restore tests,
all four worker typechecks, and an isolated Docker HTTPS release gate. Require a
fresh green run for the reviewed revision before its production upload. The gate
uses separate storage and secrets, rejects invalid/reused invitations, creates
two private tenants, exercises login/task/logout, runs live tenant/SSE/DLQ tests,
and restores a consistent backup into a new container before signing in again.
The one skipped integration case covers the intentionally disabled UI `/events`
bridge; the authenticated `/events-sse` integration runs separately and passes.
Manual self-hosted legacy jobs are supplementary, not this release gate.

### Effective access boundary

The production image binds management WebSocket 49134 only to `127.0.0.1` and does not start the legacy stream listener on 3112; startup checks both conditions. Only the HTTP edge on
3111 accepts ingress, through explicitly registered page/SSE routes. The release
gate probes public control-plane paths and checks listener addresses. Raw DB,
auth-state, internal dispatch, and audit-consumer functions are unreachable from
public ingress or other Railway services. Native workers within this container
remain trusted peers; this is not per-worker RBAC or process sandboxing. The
`TASKFLOW_AUTH_MESH_ACL_CONFIRMED` acknowledgement alone is not enforcement.
Tenant authorization and session verification remain required for application
operations, including event replay.

Login and registration share a 10-attempt/15-minute normalized-email counter.
Real IPs additionally receive a 50-attempt counter. Unknown and loopback proxy
peers have no shared all-browser bucket. Forwarded headers are not trusted as
client identity. Four concurrent hashes and bounded state limit work; targeted
account lockout and aggregate abuse still require ingress controls before open
signup. HSTS now survives the HTTP relay. UI verification and task listing have
no success/list caches.

### Consistent backups and recovery

`db/backup.py` snapshots SQLite using its online backup API, includes persistent
YAML configuration, and verifies integrity, foreign keys, table contents, and
SHA-256 file checksums. The supervisor snapshots before schema upgrades and
once per day while healthy, retaining seven archives under the volume's
`backups/` directory. Sessions and queue caches are not included; restore starts
those fresh while retaining the transactional outbox for recovery.

Same-volume copies do not protect against volume loss. The installed user timer
`taskflow-railway-backup.timer` runs daily at 02:15 UTC (up to five minutes jitter),
downloads a fresh snapshot over authenticated Railway SSH to
`~/.local/state/taskflow-railway-backups/`, verifies a complete isolated restore,
and retains seven private copies. Its service and timer live in
`deploy/systemd/`; `backup_remote.py` is the maintained implementation. No
personal Railway OAuth token is stored in GitHub. This schedule relies on the
operator host, its Railway login, and registered SSH identity being available;
check the timer result and archive age daily. Missed runs execute when the host
returns. Alert/escalate if the newest off-volume copy is older than 26 hours.
Railway managed-backup scheduling and project-token creation were rejected with
`Not Authorized` for this account; managed snapshots are not claimed enabled.

```bash
systemctl --user status taskflow-railway-backup.timer taskflow-railway-backup.service
journalctl --user -u taskflow-railway-backup.service -n 20
python3 db/backup.py restore --archive /path/to/private-backup.tar.gz --destination /tmp/taskflow-offline-restore
```

Restore requires an empty offline destination. Verify the restored users, tasks,
audit, commands, outbox, invitation redemptions, and configuration before
attaching replacement storage; stop every writer before replacing production.
Retain the session and invitation secrets privately. A prior code deployment
cannot undo schema/data changes: pair rollback code with its compatible backup.

Pilot operating targets are RPO at most 26 hours while the backup host is
available, planned downtime at most five minutes, and operator-attended recovery
within 30 minutes. These are pilot targets, not measured SLAs. Halt admission if
backups are stale, volume utilization exceeds 80%, readiness fails for five
minutes, or replacement exceeds the downtime budget. A restore gate validates
functionality; disaster recovery time and load capacity still need drills.

A prior full-volume incident led to bounded trace sampling, retention, and
memory settings. These are retention budgets, not filesystem quotas; monitor
actual volume use, including SQLite WAL and temporary overhead. Business
audit/command/outbox retention remains append-only pending archival.


For dated Railway pilot evidence and historical command details, see the
[deployment archive](../README.md#documentation-archive). These records are not deployment instructions.

## Invitation access schema upgrade

The unified `/request-invitation` form stores sandbox and/or private repository
selections. `/admin/invitations` displays both. Migration 005 adds the flags;
existing requests become sandbox-only. Sandbox codes do not grant GitHub access;
grant repository access separately. See [invitation review](../../INVITATION_REQUESTS.md).

### Local existing database

Stop **all** database writers before maintenance. For the systemd setup, run
`systemctl --user stop fasthtml-on-iii-compose.service` and confirm it stopped
successfully. This also interrupts Console/chat if they share that runtime, so run
maintenance from an independent terminal, not from an agent hosted by that runtime.
For manually launched workers, stop their owning Compose process instead.
From the repository root (the actual local database is `data/iii.db`):

```sh
python3 db/upgrade.py --sqlite ./data/iii.db \
  --backup-dir ./data/migration-backups --writers-stopped
```

The script refuses missing database files, prints a private pre-migration SQLite
backup path, applies all pending checksummed migrations, and prints `PASS` after
integrity, foreign-key, and invitation-column checks. The flag is an operator
assertion, not automatic writer detection. On failure, keep writers stopped and
inspect the error/backup; do not blindly restart or restore over a running database.
On success, restart with `systemctl --user start fasthtml-on-iii-compose.service`
(or your normal manual startup), and verify `/request-invitation` and admin review.
Backups include personal data: keep them private, offsite as appropriate, and out of Git.

### OVHcloud production: use the normal release

Do **not** run the host's local `data/iii.db` command against production and do not
run migrations using `dc exec` while app workers are active. The deployed database
is `/var/lib/taskflow/data/iii.db` inside the app, on Docker volume
`taskflow-ovhcloud-data`. The shared production entrypoint already creates a
full-store backup before applying all pending migrations, before starting workers.

From the operator machine, with reviewed source including migration 005 and the
existing private environment file (mode 600), deploy:

```sh
deploy/ovhcloud/deploy.sh ubuntu@YOUR_VPS .env.ovhcloud
```

Replace the SSH target with the verified target used for the existing deployment;
reuse existing secrets. The release builds first, stops the old app, starts the new
image, backs up and migrates at boot, waits for readiness, and checks public HTTPS.
This is a maintenance-window operation. Keep a verified offsite pre-upgrade backup
using the [backup procedure](#backup-and-restore) before deployment.
Do not remove volumes or change Railway's independent database.

After a successful deploy, open `/request-invitation`, verify both checked options
are inline, submit a test request, and sign in as the configured admin to verify
the requested access in `/admin/invitations`. Test one-option requests as well.
Repository permission still requires a separate GitHub action. If readiness or
migration fails, inspect logs and follow the rollback procedure below; use a matching
pre-upgrade backup and image for incompatible rollback, not SQL column deletion.

## OVHcloud VPS

## Plan and architecture

1. Prepare a dedicated Debian/Ubuntu x86-64 OVHcloud VPS (2 vCPU, 4 GB RAM,
   20+ GB free disk recommended; allow extra build space).
2. Install Docker Engine, the Docker Compose v2 plugin, Python 3 and `flock`.
3. Point a DNS hostname to the VPS; allow inbound TCP 80/443 for Caddy HTTPS.
4. Generate persistent private credentials and deploy over verified SSH.
5. Check public readiness and the authenticated browser journey; set up off-VPS
   backups before switching traffic.

This is an **existing-VPS deployment**, not a VPS ordering/billing API integration.
It does not purchase resources, modify Railway, migrate Railway data, or change DNS.
The VPS must be dedicated to this stack (ports 80/443 free). Use a supported
Docker/Compose release with `up --wait` (Compose 2.20+).

The existing `Dockerfile.railway` is intentionally shared: it pins iii 0.26.0,
Node, Python/SDK dependencies, builds the same eleven production workers, removes
the host agent stack, and runs the existing supervised production entrypoint.
No virtualization support is required. Caddy terminates HTTPS and proxies
HTTP/SSE to `app:3111`. The app publishes **no host ports**. Engine 49134 remains loopback-only inside the container; the legacy stream listener on 3112 is absent. Metrics are not published.
Docker volumes retain SQLite/configuration and Caddy certificates across releases.
Only one app container writes SQLite; upgrades deliberately cause downtime.

## VPS preparation

Choose Debian 13 or a current Ubuntu LTS, x86-64. The verified VPS used Ubuntu
26.04.1 with distribution packages `docker.io` and `docker-compose-v2`; package
names vary by distribution. Alternatively, install Docker from its official
Debian/Ubuntu instructions (including `docker-compose-plugin`), and run:

```sh
sudo systemctl enable --now docker
sudo apt-get install python3 util-linux
sudo docker compose version
```

Use root SSH or a dedicated operator with passwordless sudo. Both effectively
have root access; protect the SSH key. The deployment does not install packages,
change the SSH daemon, or alter firewall rules silently.

In OVHcloud's network firewall and the host firewall, allow TCP 80/443 publicly
and SSH only from your administration addresses. Do not expose 3111, 3112,
49134, 49135, or 9464. Docker-published ports can bypass UFW rules; apply the
Docker DOCKER-USER boundary or the OVHcloud network firewall as appropriate.
If you publish an AAAA record, IPv6 must reach the same server too; otherwise
remove it. Verify the server's SSH host-key fingerprint through the OVHcloud
console and add it to known_hosts before automated deployment. The script uses
`StrictHostKeyChecking=yes`, never trust-on-first-use or disabled checking.

## First deployment

From the repository root:

```sh
python3 deploy/ovhcloud/init_env.py --domain tasks.example.com \
  --email owner@example.com --output .env.ovhcloud
# Read .env.ovhcloud privately for the generated first-user password.
deploy/ovhcloud/deploy.sh ubuntu@YOUR_VPS .env.ovhcloud
```

Credentials are generated once with mode 600 and exclusive creation. `.env.*`
files are ignored by Git and excluded from build/source archives. Keep an encrypted
copy of session/invitation secrets; they are not included in database backups.
The remote env file is `/etc/taskflow/runtime.env` (mode 600). A redeploy rejects
changed credentials instead of silently rotating them. To intentionally edit
configuration, update both private copies securely before deploying again.
Do not paste these files into chat or logs. Generated values are safe unquoted
single-line tokens; arbitrary shell expressions and quoted values are rejected.

The script transfers repository files (including nonignored uncommitted changes),
not local databases/config/provider credentials. Prefer a clean reviewed commit.
It serializes deployments, builds a unique image **before** stopping the old app,
then waits for both readiness endpoints and verifies public HTTPS plus absent
control-plane routes. DNS/ACME must work for the deployment to pass.
Releases live under `/opt/taskflow/releases`; successful releases update
`/opt/taskflow/current` and retain `/opt/taskflow/previous`. Failed releases are
retained for diagnosis and never become `current`. Docker restart policies and
an enabled Docker service make startup reboot-safe.

Sign in at `https://tasks.example.com/login` with the generated account; check
create/edit/complete/delete task and audit behavior. Invite-only registration
is enabled; demo signup stays disabled. For a full authenticated browser gate
using the existing locked Playwright tooling:

```sh
cd workers/ui
uv run --locked --group dev python ../../tools/pilot_browser.py \
  --base-url https://tasks.example.com --env-file ../../.env.ovhcloud
```

This creates test accounts/tasks; run deliberately, not against unrelated data.

## Invite a user on the correct deployment

The shared invitation utility retains its Railway default for compatibility.
For OVHcloud **always** pass `--base-url` and use the VPS invitation secret,
not Railway's secret. Prompt privately, keeping the value out of shell history:

```bash
read -r -s -p 'VPS invitation signing secret: ' TASKFLOW_INVITE_SECRET
printf '\n'
export TASKFLOW_INVITE_SECRET
python3 deploy/railway/invite.py --email person@example.com --hours 24 \
  --base-url https://tasks.example.com --output /tmp/person-vps-invitation.txt
unset TASKFLOW_INVITE_SECRET
```

Deliver only the invitation file privately, never the signing secret. The file is
new and mode 600. It does not send email. See the [shared invitation behavior](#invite-a-user-from-any-clone).

## Operations on the VPS (root shell)

Load the validated private env and select the successful release:

```sh
cd /opt/taskflow/current
set -a; . /etc/taskflow/runtime.env; set +a
# Shorthand for commands below:
dc() { docker compose --project-name taskflow-ovhcloud \
  --env-file deploy/ovhcloud/.release.env -f deploy/ovhcloud/compose.yaml "$@"; }
dc ps
dc logs --tail 100 app caddy
python3 deploy/ovhcloud/smoke.py "https://$TASKFLOW_DOMAIN"
```

The env file is operator-controlled; never source an untrusted downloaded file.
Docker marks unhealthy containers but restart policies do not restart solely on
health status. The internal supervisor exits on worker failure; add independent
external HTTPS uptime alerts and monitor disk/backup growth.

### Backup and restore

The supervisor takes consistent SQLite/config backups at boot before migrations
and daily while healthy, keeping seven. These are **on the same VPS** and do not
protect against VPS loss. Create/download an off-VPS copy regularly:

```sh
dc exec -T app python /app/db/backup.py create \
  --store /var/lib/taskflow --output-dir /var/lib/taskflow/backups
# Copy the returned archive securely off the VPS, for example:
dc cp app:/var/lib/taskflow/backups/RETURNED_ARCHIVE.tar.gz /secure/offsite-staging/
```

Backups include user data and stored configuration secrets: encrypt them, restrict
access, and test restores. For restore, stop writers, use a **new empty volume**,
run the same image's `/app/db/backup.py restore` against the archive mounted
read-only and the new volume mounted at `/var/lib/taskflow`, then change the app
volume mapping in a reviewed release. Never restore over a running/nonempty volume.
Retain the original volume until restored inventory, readiness, and browser checks
pass. The helper verifies SQLite integrity, table inventories and checksums.

### Redeploy and rollback

Repeat `deploy.sh` with the same private env file. Keep exactly one replica;
never run two Compose projects against `taskflow-ovhcloud-data`. Do not use
`docker compose down -v`, which destroys durable volumes. No automatic image or
release pruning is performed; prune only reviewed unused images/releases.

A failed migration or readiness gate can leave the service unavailable. Inspect
that release's logs/config from `/opt/taskflow/releases` (not the older `current`).
If schema is backward-compatible, stop the failed app and start the previous
release using its `.release.env` and Compose file. For incompatible migrations,
restore the pre-upgrade backup into a new volume with writers stopped and run the
previous image there; this loses post-backup writes. Validate readiness and the
browser journey before repointing `current` or reopening traffic. Migration
rollback is intentionally not automatic.

### Railway cutover (optional, separate operation)

Do not point users here until accounts/data are ready. Either use the fresh
provisioned database or export a verified Railway backup, stop Railway writers,
restore into a new VPS volume, preserve session/invitation secrets, and run the
restore/browser gate before changing DNS. Do not operate two independent SQLite
copies as active production writers. Keep Railway available for an explicitly
planned rollback, but do not reopen it after divergent writes without reconciliation.
