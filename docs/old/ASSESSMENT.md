# Historical assessment

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../deployment/DEPLOYMENT.md).


This review predates the Railway production cutover and records findings at that
time. It is not a current deployment-status report. Production now runs at
<https://fasthtml-on-iii-production.up.railway.app/>; [deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md) records the verified release and
remaining operational limits.

**At the time of this review, TaskFlow was architecturally aligned with both FastHTML and iii, but its implementation was not production-ready.** The strongest part is the separation between HTML presentation, task-domain logic, authentication, and audit processing. The weakest part is the integration layer: browser asset policy, HTML fragment semantics, event delivery, startup lifecycle, and deployment consistency.

This is not a case where FastHTML or iii is the wrong choice. It is a promising design whose operational guarantees currently exceed what the implementation supports.

## Scope and verification

I reviewed the UI, task/auth/audit workers, specialist worker, configuration, migrations, tests, and architecture documentation. I also inspected the running worker inventory and public login page.

Verified during this review:

- **Offline tests:** 12 passed, 1 skipped, 4 deselected.
- **Browser:** the public login page loads, but CSP blocks HTMX, FastHTML’s supporting scripts, and Pico CSS.
- **Rendering:** with the installed FastHTML 0.14.12, `str(error_partial(...))` returns **`error-note`**, not HTML.
- **Runtime:** no `stream::*` functions were registered, and the compose file does not declare the stream worker.
- **Deployment drift:** the specialist worker’s deployed API differs from its current source.

I did not mutate application records, run the live integration/browser journey tests, or conduct load and multi-replica failover tests.

---

## 1. What the implementation gets right

### Idiomatic FastHTML presentation

The application follows FastHTML’s central model:

- Python functions produce FT component trees.
- Routes return HTML rather than JSON for a separate client-side application.
- HTMX attributes express interactions declaratively.
- Async route handlers await domain calls.
- `Beforeware` centralizes authentication and CSRF checks.
- Components are largely free of I/O.

The split between `components/`, `routes/`, `auth.py`, and `iii_client.py` is sensible. Using explicit imports rather than wildcard imports is not unidiomatic, and using iii’s database worker rather than FastHTML’s optional database integration is appropriate here.

**The presentation architecture is idiomatic; several details of its implementation are not yet correct.**

### Good iii worker boundaries

The principal responsibilities are well chosen:

| Worker | Responsibility | Assessment |
|---|---|---|
| UI | HTTP adaptation and HTML rendering | Correct boundary, overly complicated adapter |
| Tasks | Task operations and persistence coordination | Good domain ownership |
| Auth | Credentials and authoritative sessions | Sensible separation |
| Audit | Asynchronous audit persistence | Appropriate queue consumer |
| Database/state/queue | Shared infrastructure | Good ecosystem reuse |

The UI does not contain SQL or bypass the domain workers. Calls travel through the engine rather than direct worker-to-worker network connections.

Keeping synchronous user-facing operations separate from asynchronous audit processing is also the right idea. Queue grouping, retry configuration, and event-ID-based audit deduplication are useful foundations.

### Several worthwhile safeguards

The code includes:

- Parameterized SQL and tenant predicates.
- Server-verified tenant identity on browser requests.
- CSRF protection, including login and logout.
- Password hashing with scrypt and timing-safe comparison.
- Atomic login-attempt updates through compare-and-set.
- Database-enforced create idempotency.
- Bounded SSE client queues.
- Preservation of repeated `Set-Cookie` headers through the relay.
- Browser-safe relay failures with correlation IDs.

These are substantive strengths, not merely architectural intentions.

---

## 2. Highest-priority defects

### A. CSP currently disables the application’s interaction layer

**Confirmed in the live browser.**

`workers/ui/src/app.py:44–49` allows scripts and styles only from `'self'`, while `fast_app()` injects CDN-hosted assets by default.

The browser blocked:

- HTMX.
- FastHTML JavaScript.
- Surreal and CSS-scope scripts.
- Pico CSS.

The task forms depend on HTMX and generally lack ordinary `action`/`method` fallbacks. Consequently, the login page can look partially functional while task interactions fail.

**Recommendation**

Prefer self-hosted, pinned assets with matching public static routes. Alternatively, explicitly allow the required asset origins and review the resulting security policy.

Do not just remove CSP. Test the complete browser journey with the production CSP enabled.

**Important:** `_HTTP_BINDINGS` currently exposes no static route, so self-hosting assets requires an edge-routing change too.

### B. Error fragments are serialized incorrectly

**Confirmed against the installed FastHTML version.**

`workers/ui/src/errors.py:45–46, 56–57, 71–72` constructs responses with:

```python
HTMLResponse(str(error_partial(message)), ...)
```

For this FT component, `str(...)` produces its element ID, `error-note`.

**Recommendation**

Serialize FT trees with `to_xml(...)` when constructing a raw `HTMLResponse`.

Also make the HTMX error policy coherent. Some handlers return 200 to force swapping; others return 404/500, which HTMX normally does not swap without configuration. Preserve useful HTTP semantics and explicitly configure error rendering into a stable error region.

### C. Task creation uses incorrect OOB insertion semantics

`workers/ui/src/routes/tasks.py:59–62` places:

```python
hx_swap_oob="afterbegin:#task-list"
```

on the `<li>` itself.

For non-`outerHTML` OOB strategies, HTMX strips the enclosing element. This inserts the row’s contents, not the intended `<li>` carrying its identity and classes.

**Recommendation**

Put the OOB instruction on a wrapper containing the complete row, or use a simpler primary-swap arrangement. Avoid replacing the creation form both through the primary target and nested OOB behavior.

Browser tests should verify:

- Exactly one complete `<li>` is inserted.
- Its toggle/delete targets remain valid.
- The empty-state message disappears.
- Retried creates do not duplicate DOM IDs.
- Active filters remain consistent.

Reference: [HTMX OOB swap semantics](https://htmx.org/attributes/hx-swap-oob/).

### D. The live-update pipeline is incomplete at multiple layers

There are independent blockers:

1. `/events` is deliberately absent from public HTTP bindings.
2. No `stream::*` functions were registered during inspection.
3. The compose file does not declare the stream worker.
4. The dashboard requests the HTMX SSE extension, but the app does not explicitly load it.
5. The existing CSP would also need to permit or self-host that extension.

See `main.py:36–48`, `routes/index.py:37–39`, and `app.py:23–35`.

**Recommendation**

Choose and implement one supported streaming ingress architecture. Do not treat adding `/events` to the existing buffered request/response relay as sufficient.

Until then, label live activity as unavailable rather than presenting it as an operational feature.

---

## 3. iii communication and consistency

### Post-commit publication is not reliable delivery

`workers/tasks/src/index.ts:63–82` performs:

1. Cache invalidation.
2. Ephemeral publication.
3. Audit enqueue.

All occur **after** the task mutation commits.

This leaves failure windows where:

- The task changes but the caller receives an error.
- The audit event never reaches the durable queue.
- Cache failure prevents later publication.
- Retrying create returns the existing row and skips publication, so missing side effects remain missing.

The queue can guarantee retries **after enqueue acceptance**. It cannot close the database-commit-to-enqueue gap.

**Recommendation: transactional outbox**

Commit the task change and an immutable outbox event in one database transaction. Dispatch the outbox through durable processing, with retries and idempotent consumers.

Keep ephemeral live notifications from determining mutation success.

Also replace non-idempotent “toggle” commands with an explicit desired state, ideally with an expected version. A retry should not reverse a successful update.

### Cache invalidation is race-prone and unbounded

`tasks/src/index.ts:25–45, 147–166` maintains a tenant’s cache-key index through ordinary read/modify/write operations.

Concurrent requests can:

- Overwrite each other’s index additions.
- Leave cached results untracked.
- Repopulate stale data after invalidation.

There is no expiry, and arbitrary search strings create more cache entries. Invalidation also performs one sequential bus call per key.

**Recommendation**

For this application’s current scale, **remove list caching until measurements justify it**.

If caching becomes necessary, use bounded retention and a concurrency-safe generation/version strategy rather than a mutable list of keys. Cache failures should normally degrade to database reads, not fail otherwise valid task mutations.

### Worker contracts are under-specified

The domain workers register functions without descriptions or request/response schemas. Runtime inspection of @fn(tasks::create) returned only its identifier.

Heavy use of `any`, dictionaries, and string-prefixed exceptions further weakens the Python/TypeScript boundary.

**Recommendation**

Publish explicit schemas for:

- Commands and query parameters.
- Task and event envelopes.
- Pagination.
- Stable error codes.
- Required identity and idempotency fields.

Validate at the worker boundary and generate or share corresponding Python/TypeScript types. A function-existence test is not a schema-compatibility test.

### Tenant filtering is not complete authorization

The UI correctly derives tenant identity from verified auth state. However, task and audit functions themselves accept arbitrary `tenant_id` values.

That can be valid inside a tightly controlled trusted mesh, but **the reviewed domain code does not enforce caller authorization**. I did not verify deployment-wide engine RBAC.

**Recommendation**

Document and enforce the trust boundary:

- Restrict which worker identities may invoke privileged domain functions.
- Restrict database and auth-state access.
- Where needed, pass verifiable actor context rather than trusting tenant strings.
- Include the authenticated actor in audit events; the current create handler receives `actor` but discards it.

“One writer per table” is currently a convention, not a demonstrated enforcement boundary.

---

## 4. Lifecycle, scaling, and orchestration

### Startup is fragile

`workers/ui/src/main.py:176–309` combines import-time registration, a background binding thread, a Uvicorn thread, and an indefinitely blocked main thread.

Problems include:

- Function registration can precede HTTP readiness.
- Failed binding registration is logged as “deferred,” without an explicit retry mechanism in that routine.
- Checking existing bindings before registration is not atomic.
- Existing bindings may belong to another process lifecycle.
- Registration handles are discarded.
- Graceful shutdown and failure propagation are not coordinated.

`iii_client.py:74–85` also depends on private SDK fields, `_loop` and `_thread`.

**Recommendation**

Introduce an explicit bootstrap/shutdown lifecycle with readiness checks. Isolate SDK compatibility logic behind a tested adapter using public APIs where possible.

Use stable, ownership-aware trigger registration and documented reconnection behavior. Do not rely on manual stream-name increments as the normal recovery mechanism.

### Horizontal scaling is not established

The source claims every UI replica receives every event because it has its own engine connection. That does not follow from iii’s function routing: workers sharing a function ID may load-balance invocations.

A callback to @fn(ui::on_task_event) therefore needs an explicit broadcast design if every replica must receive it.

Other scaling constraints include:

- No explicitly configured shared session-signing secret.
- Process-local SSE subscribers.
- A fixed `/tmp/ui.sock` path, requiring isolation between replicas.
- Tenant filtering after events enter every subscriber queue.
- No replay/resynchronization handling.
- No periodic auth revalidation on long-lived SSE connections.

**Recommendation**

Prove broadcast behavior with two replicas before claiming support. Configure shared signing secrets securely, partition subscriptions by tenant, and define reconnection semantics.

The SSE queue is bounded, but the documented repeated-overflow disconnection is not implemented.

### The relay is an expensive compatibility boundary

The public path is:

```text
Browser → HTTP worker → engine → UI relay → UDS → FastHTML
```

This is defensible when it preserves sandbox isolation. It is not inherently an anti-pattern. However, it duplicates HTTP transport semantics and currently loses important capabilities:

- Streaming.
- Static assets.
- HTMX response headers such as `HX-Redirect` and `HX-Retarget`.
- Request headers such as `X-CSRF-Token`.
- General binary response handling.

It also creates a new HTTP client per request and has fallback body-reading branches without consistent timeout bounds.

**Recommendation**

Keep the isolation model if required, but make the adapter a deliberately supported transport component with conformance tests, bounded bodies, connection reuse, header policy, cancellation, and streaming decisions.

---

## 5. FastHTML conventions and UX

Beyond the critical fragment defects:

- **Progressive enhancement:** task forms should have ordinary actions/methods and full-page POST/redirect/GET behavior, with HTMX enhancing them.
- **Expired sessions:** a 303 on an HTMX request may insert a login page into a fragment target. Use a deliberate whole-page navigation response and preserve its headers through the relay.
- **Filter state:** the full tasks route accepts filters but `tasks_page()` resets displayed controls to defaults.
- **Filtered mutations:** toggling a task in an “open” view leaves a now-done row visible.
- **Statistics:** dashboard totals are calculated from a query limited to 200 rows, so they stop being actual totals.
- **Accessibility:** add labels, descriptive accessible names for icon buttons, a status select, and useful error associations.
- **HTML semantics:** dashboard task rows are `<li>` elements inside a `<div>` rather than a list.
- **Responsive behavior:** the navigation and rows have little explicit narrow-screen handling.

These do not require a client-side framework. They are well suited to small FastHTML components and carefully designed server responses.

---

## 6. Security and maintainability

### Production security needs explicit configuration

- Demo user provisioning is unconditional, not gated by a demo-mode setting.
- Session cookies currently use `https_only=False`.
- Signing keys default to local `.sesskey` behavior.
- Login rate limiting trusts forwarded IP data supplied through the relay.
- Synchronous scrypt blocks the auth worker’s Node event loop.
- Expired session and rate-limit records lack general cleanup.
- Logout suppresses revocation failures and can leave a server-side session valid.

Use secure production defaults, trusted proxy handling, asynchronous password hashing, bounded state retention, and observable revocation failures.

### Clean deployment is incomplete

The committed migration does not create `audit_log`, although the audit worker writes to it. An existing database can hide this defect.

The advertised PostgreSQL switch is also not configuration-only: the audit worker uses SQLite-specific `INSERT OR IGNORE`.

**Recommendation**

Add complete, versioned migrations and clean-database tests for every claimed database backend.

### Documentation and deployed code have drifted

The architecture documentation contains obsolete claims about session caching, worker APIs, isolation, error exposure, and streaming topology.

The specialist source now exposes a stateless preparation/hook design, while the running worker still exposes the older delegation/result API. The new source design is a good boundary: **expertise belongs in the specialist; execution and lifecycle remain with Harness.** It is not yet the deployed reality.

Keep development tooling separate from the minimal application deployment, and expose build/version information so source/runtime mismatches are obvious.

---

## 7. Testing and recommended sequence

The passing offline suite is useful but narrow. It did not catch broken asset loading, incorrect error serialization, or OOB DOM semantics. Live tests are manual-only, and the “contract” test primarily checks function presence.

### Priority 1 — Restore browser correctness

1. Fix CSP and asset delivery.
2. Correct FT error serialization.
3. Correct OOB creation and filter behavior.
4. Handle session expiry explicitly for HTMX.
5. Run login/create/toggle/delete/logout through the real public edge in CI.

### Priority 2 — Establish reliable data guarantees

1. Add complete migrations.
2. Introduce an outbox for audit delivery.
3. Make update commands retry-safe.
4. Remove or redesign the cache.
5. Add validated worker schemas and stable errors.

### Priority 3 — Harden operations and scaling

1. Implement the chosen streaming architecture.
2. Add lifecycle/readiness management.
3. Verify two-replica event delivery and shared sessions.
4. Enable useful tracing and metrics.
5. Test worker restarts, queue outages, duplicate delivery, and slow clients.

## Bottom line

**Preserve the current architectural direction, but simplify and harden its integration mechanisms.** FastHTML is being used appropriately as the HTML presentation layer, and iii provides useful domain and infrastructure boundaries. The main anti-pattern is not the framework choice—it is relying on undocumented assumptions and post-commit side effects while describing them as durable, transparent, and horizontally scalable.

The best next investment is browser correctness and failure semantics, not additional workers or abstraction layers.
Deployment scope: historical evidence above is unchanged. For current Railway,
OVHcloud VPS, and local-host differences, see [deployment/DEPLOYMENT.md](../deployment/DEPLOYMENT.md).
