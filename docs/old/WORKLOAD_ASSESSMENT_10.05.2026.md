# Historical workload assessment

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../deployment/DEPLOYMENT.md).


## Verdict

**TaskFlow is deployed and healthy, with a credible foundation for a small, single-replica production pilot. It is not yet fully production-hardened for business-critical use or growth.**

The Railway deployment is a real milestone—not merely a Docker build. However, a successful deployment and smoke test do not establish recoverability, sustained capacity, or continuous reliability.

**Scope:** October 1–5, 2026, through current HEAD `5088c29`: **19 commits, including 2 merges**. I reviewed the current source, deployment configuration, CI, and documentation; ran local regression checks; and made read-only requests to the live site. No application records or deployment settings were changed.

## 1. Commit summary since October

| Period | Main changes | Significance |
|---|---|---|
| **Oct 1–2** | Removed learning-project scaffolding and extracted specialist remnants; updated worker versions and locks; cleaned old router configurations. | Reduced repository clutter and refreshed dependencies. |
| **Oct 3** | Added the landing page, login presentation, responsive styling, and landing tests (`10aaca6`). Added Docker/Compose packaging, Caddy reverse proxy, and missing worker copies (`4b5e10c`, `8d6013a`, `dccd8a2`). | Improved public UX and established deployment packaging. |
| **Oct 4 — runtime** | Upgraded engine and SDKs to **0.24.4**, added readiness tests and lifecycle improvements (`7a14f78`). Documented Compose management and added supervised host startup (`e0e8857`, `cd7d851`). | Better startup, shutdown, and readiness guarantees. |
| **Oct 4 — Railway** | Added production Dockerfile, infrastructure definition, persistent-volume validation, migrations, initial account provisioning, and process supervision (`5b377e5`). Fixed startup configuration races (`20100ab`). Filtered production to **10 required workers**, excluding the agent stack (`d82d1b1`). | Established the current lean Railway production runtime. |
| **Oct 4–5 — documentation/cleanup** | Aligned guides with the live deployment (`7667b87`); removed archived configurations (`5088c29`). | Clarified production versus local development, though some documentation drift remains. |

**Overall:** October’s work primarily moved the project from a development stack to an explicitly packaged, supervised, persistent production deployment.

The documented deployed release is **`d82d1b1`**. Current HEAD is newer; the intervening commits are documentation and archived-config cleanup. I did not independently verify Railway’s current deployment SHA.

## 2. What I verified

### Live production

At [the Railway site](https://fasthtml-on-iii-production.up.railway.app/):

| Check | Result |
|---|---|
| `/` | **200**, landing page and login form rendered |
| `/healthz` | **200**, `alive` |
| `/readyz` | **200**, reports engine connected and HTTP bindings verified |
| `/edge-readyz` | **200** |
| `/tasks`, unauthenticated | **303** redirect to `/login` |
| `/events-sse`, unauthenticated | **401** |
| Session cookie | **Secure, HttpOnly, SameSite=Lax** |
| Page security headers | CSP, nosniff, frame denial, same-origin referrer policy present |

The deployment guide records a successful October 4 HTTPS browser journey covering login, create, complete, delete, and logout. **I did not repeat that authenticated journey today**, so that evidence is historical acceptance evidence, not a fresh result.

### Current-checkout tests

- **Python hermetic suite:** 22 passed, 8 deselected.
- **Isolated TypeScript auth/domain/lifecycle tests:** 28 passed.
- **Migration unittest suite:** 5 passed.
- **Typechecks:** auth, tasks, audit, and stream-edge all passed.

These establish useful local correctness—not production load capacity or live outage recovery.

### Important improvements already present

Several severe findings in the old assessment are now addressed:

- Transactional task commands and outbox.
- Retry-safe desired-state updates with version checks.
- Session-derived tenant and actor authorization.
- No task-list cache in the current implementation.
- Explicit worker schemas.
- Async scrypt, bounded login work, and bounded session/rate records.
- Secure production cookies and required signing secret.
- Checksummed migrations before writers start.
- Persistent-volume requirement and supervised runtime.

**The historical assessment should not be used as today’s blocker list.**

## 3. Production-readiness gap analysis

### Highest-priority gaps

| Priority | Gap and evidence | Required next step |
|---|---|---|
| **P0 — release gate** | **CI references a removed directory.** The `specialist-unit` job runs in `workers/web-specialist`, which no longer exists in the checkout. | Remove the obsolete job or point it to its maintained external project. Require a fresh green run on current HEAD. |
| **P0 — recovery** | Backup/rollback instructions exist, but **scheduled backups and a successful production restore drill were not established**. The app’s durable data depends on one SQLite volume. | Configure consistent backups; restore into an isolated environment; verify tasks, users, audit, and configuration. Define acceptable data loss and recovery time. |
| **P0 — security verification** | The manifest sets `TASKFLOW_AUTH_MESH_ACL_CONFIRMED=1`, while auth source explicitly says this flag is **not enforcement**. I found no committed ACL policy demonstrating the restriction. | Verify effective production restrictions on private auth-state accessors, raw database access, and internal dispatch/consumer functions. Record evidence rather than relying on the flag. |
| **P1 — availability/security** | **Login limiting has no trusted end-user IP.** The relay intentionally drops forwarded-IP headers, so browser logins share a local/unknown IP bucket. Auth limits that bucket to **50 attempts per 15 minutes**. | Keep the anti-spoofing behavior, but add a trusted ingress identity mechanism or appropriate edge controls. Otherwise an attacker can exhaust the shared login budget for everyone. |
| **P1 — monitoring** | Railway deployment health checks are configured, but continuous external monitoring remains operator work. | Add uptime alerts and application metrics: disk growth, memory, SQLite contention, queue/DLQ depth, oldest unacknowledged outbox event, and scheduler/consumer health. |
| **P1 — storage** | A **500 MB volume** holds an append-only audit/command/outbox model. Retention scripts intentionally do nothing. | Measure growth and runway, verify alert routing, and define an archival contract preserving replay and idempotency guarantees. Do not simply delete old rows. |
| **P1 — validation** | No established sustained-load or live fault-recovery envelope. The documented ~644 MiB memory result is a startup/runtime observation, not a concurrency benchmark. | Test representative concurrency, SQLite writer contention, queue interruption, worker/container restart, and recovery latency in staging. |
| **P1 — automated coverage** | CI does not run the isolated auth/domain suites, migration unittest suite, stream-edge typecheck, or DLQ suite. Live/browser jobs are manual; browser target defaults to local HTTP. | Add missing regression jobs and a staging HTTPS release gate matching production cookies and ingress behavior. |

### Additional issues and accepted limits

**Security-header transport mismatch.**  
`app.py` sets HSTS in production, but the relay response-header allowlist omits `Strict-Transport-Security`. The live page response also lacked it. Preserve the header through the relay or deliberately configure it at the ingress.

**Single-instance availability.**  
One container, one engine, one volume, and deployment overlap disabled mean downtime during replacement is an accepted possibility. This can be reasonable for a pilot; it is not high availability.

**PostgreSQL is not a configuration-only upgrade.**  
Current task code explicitly supports SQLite and rejects other declared dialects. PostgreSQL needs implementation and migration validation, not merely a connection-string change.

**Live-update feature is incomplete.**  
The authenticated SSE edge exists and responds, but dashboard live-update integration remains follow-up work. Readiness’s `"streaming": "disabled"` refers to the UI bridge; it should not be interpreted as proof that the separate SSE edge is broken.

**Documentation still contradicts source.**  
At the time of this assessment, the TODO and architecture documents still described a task cache and a 60-second UI session-verification cache. The implementation had neither. The current architecture and next-steps guides now reflect the implemented per-request verification and uncached task listing.

**Container hardening remains worthwhile.**  
The Railway Dockerfile has no non-root `USER` and installs development tooling for TypeScript runtime execution. A restricted runtime user and dependency/image vulnerability scanning would reduce exposure.

## 4. Recommended order of work

1. **Repair CI and add the missing isolated regression suites.**
2. **Prove backup/restore and confirm production mesh access controls.**
3. **Fix shared login-throttle behavior and HSTS forwarding.**
4. **Activate continuous monitoring and storage-capacity alerts.**
5. **Run staging load and fault-recovery tests; publish supported operating limits.**
6. **Correct stale documentation and define archival/replay policy.**
7. Pursue dashboard SSE, PostgreSQL, and replica scaling only when requirements justify them.

## Bottom line

**You have shipped a functioning production deployment, not just a prototype.** The architecture and current correctness safeguards are substantially stronger than the historical assessment suggests.

My recommendation is **a conditional go for a controlled, low-volume pilot with explicit downtime limits**, but **not yet a broad or business-critical production sign-off**. The next investment should be recovery, enforceable security boundaries, monitoring, and release gates—not more workers or a database migration for its own sake.



## October 5 pilot-hardening follow-up

This follow-up preserves the assessment above as the original review. The
implementation now adds invite-only registration with transactional one-use
redemption and separate tenants, shared proxy-bucket correction, HSTS relay,
loopback-only management/stream listeners, daily consistent SQL/config backups,
and a private off-volume download/restore timer. See [deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md) for
operator commands and explicit RPO/downtime/recovery targets.

Local validation: 32 auth/domain/lifecycle tests; 26 UI tests; seven migration and
backup tests; four worker typechecks. The isolated HTTPS gate passed invitation
abuse cases, tenant isolation, real credentials, Secure/HttpOnly cookies, task
operations, listener/public-route restrictions, five live integration/DLQ tests,
and browser sign-in/task access after restoration into a fresh container. One
live test skips the deliberately disabled UI events bridge; authenticated SSE
edge coverage passes. The obsolete CI job is removed and these checks are now
included in the push workflow. A production release still requires green CI for
its reviewed revision and verification of the exact Railway deployment.

An actual production SQL/config snapshot was restored off-volume with matching
users, tasks, audit, commands/outbox, and configuration. An incident also found
the 500 MB volume full from a 443 MB diagnostic trace database. Both diagnostic
and application data were archived off-volume before diagnostic-only recovery;
application integrity and original row counts were preserved. Bounded tracing
is enforced by the new entrypoint. Managed Railway backup schedules and project
backup tokens remain unavailable (`Not Authorized`); the host timer provides the
separate copy and depends on operator-host availability.

Effective access evidence applies to untrusted public/network callers. All
native workers in the one container are trusted peers; no per-worker RBAC policy
is claimed. Open signup, account/email recovery, aggregate abuse defenses,
continuous alert delivery, business-data archival, measured load limits,
disaster recovery time, and high availability remain follow-up work. The
recommendation remains a controlled, low-volume invite-only pilot, with admission
halted when backup age, readiness, disk, or downtime limits fail.

Production verification then passed for implementation `08abde6`: fresh
[CI run 37319792740](https://github.com/lgs/fasthtml-on-iii/actions/runs/37319792740),
Railway deployment `ee52473c-0e0f-453e-b196-c10d2590d3ac` at `SUCCESS`, ten ready
workers, runtime hash checks, management/stream peer denial, absent public
control paths, preserved owner credentials/tasks, and invited registration
with tenant isolation. The actual post-release production snapshot also passed
browser sign-in/task visibility/logout in a fresh isolated restored container.
The daily off-volume timer is installed, enabled, and has an observed successful
restore-verifying run. The disk incident exceeded the proposed five-minute
interruption budget; sustained capacity, alerting, and disaster recovery timing
remain pilot acceptance concerns, not closed by functional restore evidence.

This dated assessment is historical Railway evidence, not a description of
the independent VPS release. See [deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md) for both
provider configurations and [deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md) for VPS operations.
