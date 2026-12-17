# TaskFlow architecture audit and modernization proposal

> **Archived:** historical evidence or retired instructions, not current production guidance. See [current deployment](../deployment/DEPLOYMENT.md).


## Executive summary

**Verdict: a credible single-node pilot with strong mutation durability, undermined by broken cross-layer contracts and operational claims that outrun their evidence.** The application is not a bad monolith pretending to be distributed. It has useful worker boundaries, real transactional idempotency, optimistic concurrency, tenant-aware queries, and durable audit recovery. Preserve those. But composing workers does not automatically make their contracts compatible, their health checks meaningful, or their deployment horizontally scalable.

The blunt version: **the task write path has been engineered for ambiguous commits while the browser-to-stream authentication path cannot agree on what a cookie contains.** Tests prove each side of an invented interface, then miss the interface users actually use.

Highest-priority findings:

1. **Browser SSE authentication is incompatible with the application's session cookie.** The edge passes the entire signed Starlette cookie to an API expecting a 64-character opaque token. The live SSE test manufactures a raw-token cookie instead of logging in through the UI.
2. **Expired UI sessions become service outages.** `SESSION_EXPIRED`, including its current SDK message-wrapped form, is not classified as terminal by the UI beforeware. Offline reproduction returned HTTP 503 with no login redirect.
3. **HTMX errors have a destination but no configured permission to swap.** Responses use real 4xx/5xx statuses and `HX-Retarget`, but neither the HTMX configuration nor browser script enables error swaps. Default HTMX behavior leaves those messages undisplayed. This is a static finding, not a browser reproduction in this audit.
4. **One monitoring query is definitively invalid.** It references `task_outbox_delivery.created_at`, a column absent from the migrations. The monitor catches the failure and still returns success for writing metrics.
5. **Scaling is a redesign, not a replica-count change.** SQLite single-writer transactions, global auth documents, same-route registration ownership, per-connection polling, and a shared persistent volume remain deliberate single-node constraints.

### System health scorecard

Scores are architectural judgments on a 0–10 scale, not measured availability, performance, or formal framework certification. Overall: **5.5/10**, weighted toward user-visible correctness and failure handling.

| Dimension | Score | Assessment |
|---|---:|---|
| Domain integrity and retry correctness | 8 | Atomic mutation/command/outbox writes, CAS versions, exact response replay, immutable audit projection |
| iii composition and worker boundaries | 7 | Reuses platform workers and stable function IDs; custom transport and operational coupling remain expensive |
| FastHTML/HTMX integration | 5 | Server rendering and progressive enhancement are appropriate; error swaps, expiry, and validation drift are not |
| Security architecture | 6 | Good password hashing, CSRF, tenant resolution, hashed stored session IDs; internal authorization assurance is incomplete |
| Streaming correctness | 3 | Durable cursor replay exists, but browser credential contract is broken and lifecycle/backpressure are incomplete |
| Scalability and performance | 4 | Bounded payloads and some concurrency limits; single writer, large auth documents, repeated verification, polling amplification |
| Operations and observability | 5 | Backups, supervisor and readiness work exist; false-positive/stale readiness and broken lag telemetry weaken confidence |
| Tests and delivery | 7 | Meaningful hermetic tests and isolated release gates; critical boundary tests use unrealistic credentials or error envelopes |
| Maintainability and documentation | 5 | Small domain contexts, but duplicated lifecycle code, transport complexity, historical debris, and some stale claims |

## 1. Scope, baseline, and evidence rules

Reviewed working tree based on commit `a83eee64a4fcfe45e775b76bac0b8b86c937a897`, including maintained Python UI, TypeScript auth/tasks/audit/stream-edge workers, migrations, runtime configuration, CI, deployment preparation/supervision, and representative tests. Existing changes to `worker-compose.yaml`, `worker-compose.lock`, `skills/fp/`, and `tools/pi-durable/` predated this audit and were not edited. References below describe this inspected tree; line numbers will move after refactoring.

External references fetched successfully:

- [iii LLM reference](https://iii.dev/llms.txt). The returned snapshot says it is a **conceptual overview**, not installation/operating guidance, and points implementers to `AGENTS.md`. It describes workers/functions/triggers, declarative routing, reusable workers, engine-mediated calls, and shared observability. It does not establish particular SDK APIs, delivery guarantees, or an application ACL implementation.
- [FastHTML LLM context](https://www.fastht.ml/docs/llms-ctx.txt). Relevant sections: routing and FT responses, form handling/data binding, sessions, Beforeware, SSE, and HTMX configuration, especially `responseHandling`. Current online guidance is not proof that a historical workaround can safely be removed from the pinned FastHTML 0.14.12 / iii SDK 0.24.5 stack.
- Baseline: [`old/spec-001.md`](spec-001.md), especially lines 13–105. **This is a reference-architecture brief, not a task-manager product backlog.** Its deployment annotations explicitly mark it historical. Missing team collaboration, OAuth, billing, and notifications are not spec violations because the brief never requires those features.

Evidence labels: **Confirmed** means established from source or an offline reproduction; **risk** means a failure mechanism is visible but its operational frequency/impact has not been measured; **design limit** means an intentional constraint, not a defect. Priorities: P0 release blocker; P1 next corrective release; P2 planned hardening; P3 cleanup. No remote production mutation, deployment, live engine test, browser journey, or load test was performed.

### Validation performed

| Check | Result | What it actually establishes |
|---|---|---|
| UI hermetic suite, from `workers/ui`: `WEBUI_OFFLINE=1 PYTHONPATH=src uv run --locked --group dev python -m pytest -c ../../tests/pytest.ini ../../tests -q` | **33 passed, 8 deselected** | Existing offline assertions pass; engine/browser markers excluded |
| Node tests: `node --import ./workers/tasks/node_modules/tsx/dist/loader.mjs --test tests/auth/auth.test.ts tests/auth/invitations.test.ts tests/domain/domain.test.ts tests/domain/lifecycle.test.ts` | **34 passed** | Auth/domain/lifecycle behavior against isolated harnesses, including invitation tests omitted by the ordinary CI command |
| `python3 -m unittest discover -s tests/domain -p 'test_*.py' -v` | **7 passed** | Migration atomicity, checksums, backup/restore and backup retention |
| `python3 -m unittest discover -s tests/deploy -p 'test_*.py' -v` | **5 passed** | Selected deployment archive/credential/invitation safeguards |
| Offline real UI login with mocked engine only | Cookie length **219** vs domain token length **64**; signed cookie contained `session_id`, but cookie itself did not equal token | Confirms cross-layer credential representation mismatch without accessing production |
| Same TestClient session, verify raises `InvocationError('invocation_failed', 'SESSION_EXPIRED: ...')` | **503**, no `Location` | Confirms expiry recovery failure for the SDK envelope described in source |
| Monitor SQL against a fresh migrated temporary SQLite DB | `no such column: created_at` | Confirms the monitoring defect against actual migrations |

The temporary probes did not modify application source. These checks do **not** re-establish the production-verification claims recorded in older documentation.

## 2. Ground-up architecture assessment

### Actual request and event flow

```mermaid
flowchart TD
    Browser[Browser: signed session cookie and HTMX] --> Ingress[TLS ingress]
    Ingress --> HTTP[iii HTTP worker]
    HTTP --> Engine[iii engine]
    Engine --> Relay[ui::http_entry: buffered relay]
    Relay --> ASGI[UDS Uvicorn / FastHTML]
    ASGI --> Auth[auth::verify]
    ASGI --> Tasks[tasks commands and queries]
    Tasks --> Auth
    Auth --> State[State: whole session/rate documents]
    Tasks --> DB[Database worker / SQLite]
    DB --> Outbox[Committed outbox and delivery lease]
    Outbox --> Dispatch[Row-change fast path and cron recovery]
    Dispatch --> Queue[Durable queue]
    Queue --> Audit[Audit projection and database acknowledgement]
    Audit --> DB
    HTTP --> Edge[stream-edge: /events-sse]
    Edge --> Tasks
    Edge --> Auth
```

Production preparation selects ten workers (`deploy/railway/prepare.py:14–29`). The larger local manifest includes agent tools and should not be described as the production dependency graph. `docs/ARCHITECTURE.md:1–110` already documents single-container, single-volume production and incomplete dashboard live wiring: those are **documented limitations**, not newly discovered scope drift.

The logical API layer is the registered `tasks::*`/`auth::*`/`audit::*` contract surface; another REST service is not required to satisfy separation. Conversely, having a database worker does not isolate ownership by itself: domain SQL and authoritative outbox acknowledgement still couple tasks and audit to the same schema.

### What deserves to survive the roast

- `workers/tasks/src/domain.ts:70–122`: mutation, idempotency fingerprint, response record, event, and delivery intent share one transaction. Lost commit acknowledgements are explicitly treated as ambiguous, not as permission to invent a new key.
- `workers/tasks/src/domain.ts:95–106`: expected versions and explicit desired `done` state avoid retry-unsafe toggles. Compatibility aliases do not silently flip state.
- `workers/audit/src/domain.ts:20–30`: the consumer loads authoritative events by ID and transactionally acknowledges the projection; a publish receipt is not confused with completed audit work.
- `workers/ui/src/auth.py:53–61` and `app.py:19–45`: CSRF verification, secure production cookies, minimum secret length, session claim pruning, and backend identity resolution are substantive protections.
- `workers/ui/src/main.py:138–199, 211–249`: request limits, strict form decoding, response bounds, header filtering, no trusted forwarded-IP fiction, and explicit pooled-cookie handling are unusually careful for an adapter.
- Business task rules remain outside the UI. Pure FT functions and complete-region updates are valid FastHTML choices. Do not rewrite this application as a client SPA to fix contract bugs.

## 3. Framework compliance matrix

“Compliant” below means aligned with the relevant reference principles, not audited against every engine release.

| Framework principle | Status | Source evidence | Judgment / action |
|---|---|---|---|
| iii: workers expose stable invocable functions | Aligned | `workers/tasks/src/index.ts:6–38`; `workers/auth/src/index.ts:9–54` | Clear service IDs and engine-mediated composition |
| iii: reuse capabilities before custom implementations | Aligned | `deploy/railway/prepare.py:14–18`; `worker-compose.yaml` | Database, state, HTTP, cron, queue reused; do not replace these with bespoke infrastructure |
| iii: triggers own routing and scheduling | Mostly aligned | `workers/tasks/src/index.ts:40–41`; `workers/audit/src/index.ts:22` | Cron recovery plus row-change hint is legitimate, not redundant by definition |
| iii: durable effects through composed workers | Aligned with caveats | `workers/tasks/src/domain.ts:161–180` | Queue retry and outbox re-publication need one documented recovery/poison-event policy |
| iii: protocol contracts are discoverable and dependable | Partial | `workers/auth/src/index.ts:34–36`; `workers/tasks/src/schemas.ts`; UI error adapters | New invitation operations lack request/response schemas; thrown errors require message parsing; caller metadata accepted by handlers but absent from strict public schemas |
| iii: one routing/transport model minimizes bespoke glue | Partial | `workers/ui/src/main.py:31–71, 202–249` | UDS bridge is justified by pinned constraints but 473 lines of HTTP semantics are a maintenance tax, not an architectural achievement |
| iii: lifecycle ownership and bounded work | Mixed | task/audit lifecycle modules; `workers/stream-edge/src/index.ts:120–247` | Domain shutdown is deliberate; stream edge lacks equivalent retained registrations, drain, and admission control |
| iii: coherent observability | Partial | `workers/ui/iii.worker.yaml:15–20`; `workers/auth/src/monitor.ts:109–165` | UI tracing disabled; broken lag metric; exceptions often flattened without diagnostic counters |
| FastHTML: return FT trees and use server-rendered components | Aligned | `workers/ui/src/components/task.py:30–86`; layout | Pure components, appropriate `to_xml` at explicit Starlette response boundaries |
| FastHTML: route methods and Beforeware | Mostly aligned | `workers/ui/src/app.py:32–45`; routes | Native `@rt` with explicit mutation methods is sensible; route inventory duplicated in relay |
| FastHTML: authoritative sessions / auth hooks | Partial | `workers/ui/src/auth.py:23–50`; stream edge | UI hook is appropriate, terminal expiry incomplete, separate edge reads the wrong cookie representation |
| FastHTML/HTMX: fragment targeting and history | Mostly aligned | `workers/ui/src/routes/tasks.py:43–69`; component mutation/filter attributes | Whole-region refresh preserves count/filter consistency; history caching disabled intentionally |
| HTMX: real HTTP failures become visible feedback | Broken under defaults | `errors.py:28–32`; `layout.py:16`; browser JS | Retargeting alone does not enable 4xx/5xx swapping |
| Forms: browser/server/domain validation agrees | Broken | `components/task.py:46–47`; `routes/tasks.py:89`; domain title max 200 | Browser advertises 500 but server/domain reject above 200 |
| FastHTML: streaming responses | Partial / separated | `main.py:207–208`; stream-edge | UI `/events` explicitly returns 501; separate endpoint exists but browser authentication is incompatible |

## 4. Findings: the architectural roast, with evidence

### F01 — P0: the SSE edge authenticates a cookie that the UI never issues

**Confirmed contract defect; production impact not re-tested.**

`workers/ui/src/routes/login.py:138–139` stores the raw engine token inside the signed session:

```python
sess.clear()
sess.update(session_id=result["session_id"], csrf=secrets.token_urlsafe(32))
```

But `workers/stream-edge/src/index.ts:130–145` treats the entire browser cookie as that raw token:

```typescript
const m = /(?:^|;\s*)taskflow_session=([^;\s]+)/.exec(cookie);
const verified = await verifySession(decodeURIComponent(m[1]));
const sessionId = decodeURIComponent(m[1]);
```

`workers/auth/src/service.ts:103–107` requires `session_id` to match `/^[0-9a-f]{64}$/`. A signed Starlette JSON session is not that value. The offline login reproduced exactly this mismatch. Meanwhile `tests/test_engine_integration.py:239–244` injects `Cookie: taskflow_session=<raw auth token>`: **the test authenticates a fictional browser**.

**Fix:** designate one owner of browser credential decoding. Prefer a small, documented auth browser-session resolver, or share a tested signature-verification contract with the edge. If implementing Starlette-cookie verification in Node, verify signature, age, secret, format, and claim types before extracting the ID; do not merely base64-decode it. Alternatively introduce a dedicated opaque edge credential with explicit issuance/revocation semantics. Do not casually replace the signed cookie while leaving CSRF state dependent on it.

**Acceptance:** a real UI login followed by `/events-sse` using the unmodified browser cookie streams an event; tampered/expired/revoked cookies fail; logout prevents subsequent replay. Add malformed percent-encoding tests: `decodeURIComponent` currently throws outside an explicit cleanup boundary.

### F02 — P1: normal session expiration is misreported as infrastructure failure

**Confirmed by offline request.** `workers/ui/src/auth.py:37–43` recognizes only `UNAUTHENTICATED`, `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`. Auth explicitly throws `SESSION_EXPIRED`; the stream edge already compensates for SDK `invocation_failed` wrapping (`stream-edge/src/index.ts:105–117`), while the UI does not.

```python
if exc.code not in {"UNAUTHENTICATED", "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND"}:
    return error_response(req, "Sign-in verification is temporarily unavailable. Please retry.", 503)
```

`routes/login.py:53–65` has yet another error decoder, whose known-code set also excludes `SESSION_EXPIRED`. Three interpreters for one error protocol is how ordinary logout becomes an incident.

**Fix:** normalize wire errors once, recognizing only known safe codes in current SDK envelopes. Long term publish typed success/error results consistently. Clear invalid sessions and redirect; preserve sessions and return 503 only for dependency failures. Regression tests must throw the actual wrapped exception, not just return `{'ok': False}` as `tests/test_landing.py:58–80` does.

### F03 — P1: HTMX error handling is wired halfway

**Static confirmed configuration gap; runtime browser verification required.** `workers/ui/src/errors.py:28–32` sends 409/422/503 with `HX-Retarget: #error-region`. `components/layout.py:16` configures security/history options but not `responseHandling`; `static/taskflow.v1.js:1–6` only handles focus after swaps. Default HTMX does not swap error responses. A target is not permission to swap.

**Fix:** configure deliberate error response handling for the known form errors, or a narrowly scoped `htmx:beforeSwap` handler. Keep non-2xx statuses; do not camouflage errors as HTTP 200. Browser-test validation errors, stale versions, expired auth, CSRF failures, and dependency outages while preserving submitted text and command IDs. Keep old task-list content intact on ambiguous mutation failure.

### F04 — P1: lag monitoring queries a nonexistent timestamp

**Confirmed with a fresh migrated database.** `workers/auth/src/monitor.ts:122–125`:

```sql
SELECT COUNT(*) as count FROM task_outbox_delivery
WHERE acknowledged_at IS NULL AND created_at < datetime('now', '-1 day')
```

`db/migrations/002_domain_durability.sql:20–24` defines delivery fields `event_id`, `next_attempt_at`, `attempts`, `acknowledged_at`—no `created_at`. Use an explicit join to `task_outbox.created_at`. Compare timestamps in a consistent representation: outbox ISO strings with `T`/`Z` should not be casually compared lexically to SQLite's space-separated datetime output.

The monitor catches query errors, stores error status, then returns `{ok:true, metrics_written:true}`. That means “snapshot stored,” not “system healthy.” Fix the query, test every monitoring query against migrations, emit aggregate degraded status, and alert on failed measurements rather than interpreting missing lag as zero lag. Also move general task/audit capacity monitoring out of auth: user authentication should not own the system's operations dashboard.

### F05 — P1: internal authorization is partly a promise in an environment variable

**Confirmed assurance gap; not a demonstrated public exploit.** `workers/auth/src/index.ts:58–60` refuses startup unless `TASKFLOW_AUTH_MESH_ACL_CONFIRMED=1`; `worker-compose.yaml` supplies that flag. Bootstrap proves private accessor contracts and usability, not the absence of unauthorized callers. `tasks::dispatch-outbox` and `audit::record` are described as internal but their handlers do not check a caller allowlist. Accepting `_caller_worker_id` is not the same as authorizing it.

Production loopback-only management binding (`deploy/railway/start.py:55–63, 100–103`) and removal of the agent stack (`prepare.py:14–18`) are real mitigations. They must be credited. They do not prove isolation between trusted workers or protect a local all-tools mesh from a compromised peer. Audit reads and task reads do enforce tenant identity; raw database capability remains more powerful than those protections.

**Fix:** document the trust model: fully trusted single-app mesh versus enforced least privilege. Enforce sensitive function/raw SQL access at an actual supported boundary, then test denials from an unauthorized worker. Do not assert that function names, descriptions, metadata, or the acknowledgement flag enforce ACLs. Keep trace payload capture disabled/redacted for credentials at every relevant layer; auth's local SDK toggle alone is not a complete secrecy guarantee.

### F06 — P2: auth state is two global JSON hot spots

**Design limit and scaling risk.** `workers/auth/src/service.ts:4–8, 128–140, 303–310`: all rate counters live under one key, all sessions under another. Every verify fetches and clones the whole session document; login/logout/cleanup CAS whole documents, retrying up to 16 times. Limits are 512 sessions, 2,048 rate entries, four concurrent password operations **per worker process**.

This is bounded and has useful race tests. It is also a global capacity ceiling and a distributed contention point, not a scalable session store. Arbitrary-email requests can fill the bounded rate document; once full, unseen legitimate accounts are rejected until expiry. The current UI transport cannot supply trusted browser IP, and `consume` deliberately omits unknown/loopback IP limits (`service.ts:199–211`). The login route comment implying a shared unknown bucket is stale; the implementation correctly avoids globally throttling unrelated users but needs another abuse control.

**Fix:** partition sessions by token digest and rates by account/IP with atomic store operations and explicit expiry, after confirming installed state contracts. Or use indexed SQL with transactional counters. Add aggregate ingress admission/rate protection without trusting forwarded headers. Load-test contention and memory before changing caps. Keep token digests and exact expiry/revocation semantics.

### F07 — P2: SQLite writer serialization plus chatty transactions sets the throughput ceiling

**Intentional correctness tradeoff; unmeasured performance risk.** `workers/tasks/src/domain.ts:56–69, 86–119` holds a transaction and obtains a single writer lock before executing numerous sequential engine-mediated SQL calls. This correctly serializes command lookup/CAS/event writes. It also holds SQLite's writer while waiting for network/engine round trips. More workers do not create more SQLite writers.

`list` (`domain.ts:125–154`) opens a transaction for counts plus page results; substring search uses `instr(lower(title), lower(?))`, which cannot use a normal title B-tree for arbitrary substring matching. Each mutation refreshes the full section and performs another full filtered aggregate. UI beforeware verifies the session, the mutation verifies again, and refresh-list verifies again: **at least three auth verifications** for a successful HTMX mutation, each currently reading the global session document. These are meaningful security boundaries, not calls to remove blindly.

**Fix:** measure engine calls/request, transaction hold time, lock retries, count-query cost, and p95/p99 latency. Keep the unit-of-work invariant; consider a transaction-capable domain persistence operation to reduce round trips, not UI-issued SQL. Introduce FTS only when search measurements justify changed semantics. PostgreSQL migration requires dialect/query/locking changes (`instr`, `?`, SQLite lock row, migrations), not a database URL swap; `tasks/src/index.ts:6–7` explicitly rejects non-SQLite dialects.

### F08 — P2: replay polling scales with connections, not changes

**Confirmed mechanism; capacity impact unmeasured.** `stream-edge/src/index.ts:22–27, 162–210` polls every 300 ms per connection, often adding auth and state calls through `tasks::events`. Rough idle demand is **3.3 replay queries/second/client**, plus verification dependencies; 1,000 idle clients imply roughly 3,333 replay queries/second before pagination bursts. This is arithmetic, not a measured benchmark. Fresh connections start at cursor zero; with append-only history, first connection cost grows indefinitely.

The `write` wrapper (`index.ts:70–76`) resolves immediately with the stream write boolean; it does not await drain. Event loops can keep writing pages after backpressure appears before the slow-write threshold closes the connection. The 25-second outer condition does not cap awaited multi-page calls in the inner loop. There is no explicit application stream-admission limit, retained-handle shutdown, or enclosing `try/finally` for channel cleanup.

**Fix:** first repair credentials. Then use bounded per-tenant notification fan-out as a wake hint while retaining the committed outbox as replay authority. Share polling where push is unavailable; add jitter, quotas, drain/close-aware writing, operation deadlines, cancellation, and always-close cleanup. Define snapshot-plus-cursor startup rather than replay-all forever. Do not substitute ephemeral pub/sub for durable replay.

### F09 — P2: the edge can remain ready on yesterday's evidence

**Confirmed logic weakness.** `stream-edge/src/index.ts:219–242` sets `bindingVerified` on any 401 from the configured route, never resets it, and stops scheduling probes after success. A different handler returning 401 can satisfy it; failures after the first success do not clear it. Contrast the UI's owner nonce and continuous fail-closed probe (`main.py:322–341`). An unauthenticated 401 does not prove auth state or replay SQL is healthy.

**Fix:** use fresh, ownership-specific evidence, clear readiness on disconnect or probe failure, and separate route binding, dependency readiness, and stream health. Keep liveness cheap. The supervisor's Compose-ready heartbeat (`deploy/railway/start.py:129–132`) is a useful aggregate signal, not proof that every user workflow works or every trigger is accepted.

### F10 — P2: the relay is a miniature web server contract maintained in parallel

**Confirmed maintenance cost, not proof UDS is wrong.** `main.py:31–71` duplicates the application route/static inventory, schemas and header rules. `/static/robots.txt` exists in the repository but is absent from `_HTTP_BINDINGS`; so are `/robots.txt` and automatic HEAD bindings. FastHTML static routing cannot make a URL public if the outer HTTP graph never sends it there. Binary content and SSE are explicitly rejected by the UI relay. Duplicate queries/headers lost upstream cannot be reconstructed downstream.

**Fix:** retain the proven UDS adapter until pinned upstream capabilities have contract tests. Give it an explicit supported HTTP feature table and tests for query multiplicity, cookies, multipart duplicates, HEAD, cancellation, media types, redirects, and size limits. Centralize route descriptors where practical. Evaluate direct in-process ASGI invocation or channel-native adaptation only with measured fidelity gains; do not replace a tested workaround with a theoretical “idiomatic” rewrite.

### F11 — P2: bounded relay concurrency is not bounded admission

**Risk.** `main.py:281, 378–409` uses 32 semaphore slots and a 15-second request timeout, but waiting tasks still enter `active`. HTTP's configured concurrency limit is 1,024 (`config/default-http.yaml:7`), so the outer provider may absorb a much larger backlog. Engine calls cap at 16 (`iii_client.py:18, 51–61`); saturation raises generic `RuntimeError`, not a typed retryable capacity failure. A task DB call timeout may exceed the UI's response deadline, and a cancelled UI await does not undo a dispatched command.

**Fix:** explicit admission limits with 429/503 and `Retry-After`, one propagated deadline budget, cancellation-safe cleanup, and tests of ambiguous command completion. Preserve same-key retry semantics. Avoid claiming the memory cost of queued requests is bounded by the semaphore alone.

### F12 — P2: immutability without an archive contract eventually becomes disk exhaustion

**Documented design limit.** `db/migrations/002_domain_durability.sql:34–39` prohibits deletion of command/outbox/audit records; `db/maintenance/retention-sqlite.sql:1–5` intentionally does nothing. `docs/ARCHITECTURE.md:108–140` describes a small persistent volume and append-only retention limits. This is not undocumented drift, but it is a growth curve with no terminal policy.

**Fix:** measure oldest unacknowledged event, rows/bytes growth and remaining capacity. Specify archival, replay watermarks, and idempotency-key lifetime before enabling retention. Preserve command responses for the advertised retry window; never delete “old” keys and silently permit duplicate commands. Backups stored on the same volume are recovery convenience, not independent disaster recovery; verify off-volume copies and restore objectives separately.

### F13 — P1/P3: small inconsistencies expose the lack of a contract source of truth

- **P1 validation:** `components/task.py:46–47` allows/advertises 500 characters while route/domain/schema cap at 200. Use one declared limit and test 200/201 plus UTF-8 byte/character decisions.
- **P2 schemas:** invitation functions registered in `auth/src/index.ts:34–36` omit schemas. Publish strict requests, explicit safe outputs, and safe error codes; suppress sensitive values in traces. Specify whether injected caller fields are exempt from public JSON Schema validation rather than assuming it.
- **P2 CI:** `.github/workflows/ci.yml:40–41` explicitly enumerates TS tests but omits `tests/auth/invitations.test.ts`. Those two tests passed when included here. Add them or use deterministic test discovery. Manual engine/browser jobs are not automatic guarantees; the separate automatic isolated pilot release gate must be credited (`ci.yml:119–137`).
- **P3 duplication:** `workers/tasks/src/lifecycle.ts` and `workers/audit/src/lifecycle.ts` are identical 41-line modules. Extract one small shared lifecycle utility only after stabilizing semantics; do not build a framework for two functions.
- **P3 debris:** tracked `workers/ui/src/main.py.bak` and `main.py.bak.b44384e9` are not version control. Remove after confirming no packaging reliance. Local backup directories were not presumed tracked, and secret files were not inspected for this audit.
- **P3 documentation:** `docs/ARCHITECTURE.md:13–17` says the UI never talks to networks or disk, while the relay/probes/static mount obviously do; say “routes do not access domain storage directly.” Historical quirk 5 describes an older async marshalling approach, while `iii_client.py:1–7, 54–66` now uses synchronous SDK trigger in an executor. Correct the document, not working code to match stale prose.

## 5. Spec-001 drift analysis

The baseline requires architectural deliverables and production-readiness strategies. It does not require every strategy to be fully implemented at pilot launch. Distinguish **missing implementation**, **documented narrowing**, and **scope expansion**.

| Spec reference | Baseline requirement | Current evidence | Drift / disposition |
|---|---|---|---|
| §1, lines 15–27 | UNIX-style responsibility separation; UI/API/business/storage/integrations; Mermaid | Dedicated custom contexts plus five platform workers; architecture diagrams in `docs/ARCHITECTURE.md` | Mostly fulfilled. API is function contracts, not a separate HTTP service; acceptable with explicit rationale |
| §2, lines 29–39 | Worker purpose, inputs/outputs/dependencies/events, worker YAML; reuse first | Worker manifests, schemas, domain READMEs, catalog | Partial: invitation operations missing schemas; no single complete contract/dependency/event reference |
| §3, lines 41–52 | Pages/components/forms/reactivity/streaming/auth/errors | FT components, Beforeware, HTMX fragments, separate stream edge | Partial: stream endpoint not browser-compatible; no live dashboard wiring; error swaps/expiry defective |
| §4, lines 54–62 | Compare direct, HTTP gateway, events and pub/sub; recommend production | `docs/ARCHITECTURE.md:115–124` integration mechanism table and production choice | Partial documentation: mechanisms identified, but explicit comparative tradeoff/selection ADR still needed |
| §5, lines 64–70 | Local dev, tests, debugging, observability, deployment | Repository guidance, tests, CI, operational docs, Compose workflow | Substantial fulfillment; commands and tracing claims need alignment; boundary regressions lack representative tests |
| §6, lines 72–79 | AuthN/AuthZ/secrets/multi-user/tenant/CSRF/session protection | Auth service, session state, tenant SQL, CSRF, secure cookies, invite signup | Partial: operational mesh restrictions not proven by flag; no team membership lifecycle; shared tenancy beyond basic tenant scoping not specified |
| §7, line 82 | Horizontal scaling strategy | Documented one replica, one volume, no overlap | Explicit pilot narrowing; future strategy is not an implementation. Requires ADR, capacity targets, routing/session/storage changes |
| §7, line 83 | Stateless frontend pattern | Signed cookie identifiers and shared authoritative state; process-local relay/readiness ownership | Mostly aligned for user state; transport ownership constrains replicas; distinguish stateless data from stateless lifecycle |
| §7, line 84 | Persistence strategy | SQLite migrations, volume, backups, restore tests | Implemented single-node scope; archival and independent recovery assurance remain incomplete |
| §7, lines 85–86 | Failure recovery/retries | Idempotent commands, outbox leases, queue retries, audit dedupe, supervisor | Strong task durability; browser error/expiry and streaming recovery are weaker |
| §7, line 87 | Backpressure | Relay sizes/semaphore, engine call cap, bounded dispatch | Partial; stream drain/admission and queueing rejection policy missing |
| §7, line 88 | Caching approach | Explicit no task-list or UI auth verification cache (`docs/ARCHITECTURE.md:144`) | Documented choice, not a missing cache implementation. Keep no sensitive public cache; benchmark before adding one |
| §8, lines 90–100 | High-level/dependency/sequence/deployment diagrams, layout, YAML, skeleton, risks | Active architecture document plus historical build steps and source | Partial artifact completeness: active architecture has flow diagram, but lacks a current end-to-end sequence diagram and one consolidated maintained reference package |
| §9, lines 102–110 | Latest conventions, composition, reuse, antipatterns, rationale | Pinned SDKs/platform workers, upgrade notes, upstream issue ledger | Reasonable version discipline; “latest” must mean reviewed upgrades, not blindly replacing compatibility code |
| Not mandated | Task CRUD, dashboards, versioned commands/outbox/audit | `workers/tasks`, `workers/audit`, UI routes | Scope expansion as concrete reference workload; largely documented and useful, not inherently excess |
| Not mandated | Credential auth, invitation request/review/replacement UI | `workers/auth/src/service.ts:158–195`; `routes/login.py:155–230` | Product expansion beyond generic authentication hooks; documented in invitation docs, but must be added to architecture contract catalog and ownership plan |
| Not mandated | Parallel local agent environment, ten-worker production filtering, multiple deployment targets | Host manifest; `prepare.py`; deployment docs | Documented operational expansion; avoid conflating host tooling with runtime requirements |
| Not specified | Message-prefix error decoding and incompatible cookie contracts | F01/F02 | Undocumented cross-layer protocol drift, not a legitimate pilot scope adjustment |

### Required decisions to ratify

1. State explicitly whether this is a **single-node reference pilot** or a production platform with availability/scaling objectives. Stop using the second description while budgeting for the first.
2. Keep direct engine calls for synchronous domain operations, outbox/queue for durable audit work, and outbox-backed replay with optional pub/sub wake hints. A new REST gateway adds no value here unless external clients need a separately governed API.
3. Treat UI `/events` returning 501 and edge `/events-sse` as an intentional, documented route split until credentials and UI consumption are completed. Do not declare the streaming requirement delivered merely because an unauthenticated probe returns 401.

## 6. Refactoring and modernization roadmap

Order matters. Repair actual user-visible contracts before replacing infrastructure. Effort estimates are rough engineering working days, not promises; include review and regression tests but exclude upstream release lead time.

| Step | Priority / owner | Concrete work | Exit criterion | Effort |
|---|---|---|---|---|
| 1 | P0 / auth + edge | Pick browser credential ownership; implement verified decoding/resolution; reject malformed cookies safely | Real UI login cookie streams, tampering/expiry/logout rejected; no synthetic-cookie shortcut | 2–4 days |
| 2 | P1 / UI + auth | Central wire-error normalizer; fix `SESSION_EXPIRED`; explicit HTMX error swaps; align title limit | Browser tests for 409/422/503, CSRF, expired-session redirect, retry key retention, 200/201 title boundaries | 1–3 days |
| 3 | P1 / operations | Fix lag SQL; run monitor queries against migrations; distinguish metric write success from health | Nonzero stale backlog measured correctly; failed query generates degraded/alert status | 1 day |
| 4 | P1 / platform security | Write threat model; prove private accessor/raw DB/internal-function restrictions, or explicitly restrict mesh to trusted peers | Unauthorized-worker negative tests; credential capture/redaction verification; no flag-only assurance | 2–5 days |
| 5 | P2 / contracts + QA | Add invitation schemas; document caller metadata; include invitation TS tests; make real-browser stream test part of isolated release gate | Published schemas match actual envelopes; automatic boundary regression fails on F01–F04 reintroduction | 2–3 days |
| 6 | P2 / edge | Continuous ownership-specific readiness; retained handles, graceful drain, channel `finally`, deadline propagation, stream admission | Disconnect, restart, stale binding, slow writer and long replay tests; readiness recovers and fails closed | 3–5 days |
| 7 | P2 / performance | Instrument call fan-out, transaction hold time, backlog age, rate/session document size, request saturation | Reproducible baseline at a declared workload with latency/error/lock/memory measurements | 2–4 days |
| 8 | P2 / auth | Partition session/rate data using verified storage primitives; preserve digest/revocation/expiry semantics | Concurrent tests plus migration/rollback; no full session document fetched for each verify; abuse/capacity behavior explicit | 3–6 days |
| 9 | P2 / events + data | Shared tenant wake/poll strategy, bounded replay startup, archive and retry-window contract | Slow-consumer bounds; replay/resume tested across reconnect; storage growth/retention targets approved | 4–8 days |
| 10 | P2 / persistence | Only if measured demand requires it: dialect abstraction, PostgreSQL migration, replica routing/ownership design | Multi-tenant concurrency and ambiguous commit tests pass on target DB; multi-replica readiness and failover validated | Separate project |
| 11 | P3 / maintainers | Small shared lifecycle module, remove tracked backups, align diagrams/catalog/docs and developer commands | One maintained contract catalog, current sequence/deployment diagrams, no stale workarounds asserted as current facts | 1–2 days |

### Target modular boundaries

- **UI:** application factory, routes, pure FT components, auth/CSRF beforeware. Keep view parsing/presentation validation here; do not move SQL or authoritative authorization into templates.
- **UI transport adapter:** HTTP envelope/schema/route registration, body handling, UDS or proven replacement, admission/deadlines/probes. This is platform integration code with its own conformance tests, not a dumping ground for route logic.
- **Auth:** typed identity/session contract, browser-credential resolver where selected, session/rate storage adapter, invitation/account lifecycle. Admin email policy should be injected configuration, not an unadvertised environment read inside domain methods.
- **Tasks:** command/query model and atomic unit of work. Preserve actor-scoped command keys, optimistic versions, replay cursors and definitive commit uncertainty semantics.
- **Audit:** idempotent projection from committed events. Make schema dependencies explicit; do not treat descriptions as access control.
- **Stream edge:** transport/push scheduling only, calling authorized replay APIs; no independent task truth or bespoke cookie guesses.
- **Operations:** monitors/metrics/readiness aggregation separate from auth; backups and archive policy explicit.

### Recommended request semantics after corrections

```mermaid
sequenceDiagram
    participant B as Browser
    participant U as FastHTML UI
    participant A as Auth
    participant T as Tasks
    participant D as Database
    participant Q as Queue/Audit
    B->>U: POST task + CSRF + stable command key
    U->>A: Verify authoritative session
    A-->>U: Typed actor or typed terminal/transient failure
    U->>T: Command + session + expected version
    T->>A: Verify session at domain boundary
    T->>D: Atomic mutation + command response + outbox
    D-->>T: Commit acknowledgement (possibly ambiguous)
    T-->>U: Result or retryable same-key failure
    U-->>B: Updated region or visible error with original key retained
    D-->>Q: Outbox delivery intent
    Q->>D: Idempotent audit projection + acknowledgement
```

### Release gates and measurement plan

Before the next release, require F01–F04 regressions and actual browser-to-edge cookies, not direct auth tokens. Preserve the existing isolated pilot and restore gates; add cases rather than replacing them with mocks. Keep live production tests read-only unless explicitly authorized.

For performance work, define tenant/task/history sizes, active and idle stream counts, mutation mix, concurrent login count, hardware, and duration. Record p50/p95/p99 response latency, failure rates, writer-lock duration/retries, engine invocations/request, replay lag, buffered bytes, auth CAS conflicts, CPU/RSS, disk growth and restore time. Declare targets before optimizing; no throughput or latency improvement is claimed by this audit.

For every storage/session migration, supply a forward path, rollback boundary, backup/restore procedure and idempotency/replay compatibility tests. Never dual-write two sources of session truth indefinitely. Never delete command history without defining when replay safety ends.

## Final architectural judgment

Keep the worker graph. Keep server-rendered FastHTML. Keep transactional idempotency and the outbox. Keep SQLite while the workload and single-node availability budget justify it.

**Stop calling a registration request readiness, a metric-write acknowledgement health, a synthetic cookie an end-to-end test, or a version pin proof that every workaround is still necessary.** The modernization priority is less clever transport and more explicit, tested contracts. This application needs boundary discipline before it needs more infrastructure.
