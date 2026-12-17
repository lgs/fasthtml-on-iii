import { registerWorker } from "iii-sdk";
import { AuthError, AuthService, object, SCOPES, STATE_KEY, withPostgresBindings, type Call } from "./service.js";
import { MonitorService } from "./monitor.js";
import { contracts } from "./contracts.js";
import { initializePostgres } from "./postgres-bootstrap.js";

// The installed SDK captures inputs/outputs unless explicitly disabled. Tokens and
// password hashes must also be redacted/disabled at the engine, UI and DB layers.
process.env.III_DISABLE_TRACE_PAYLOADS = "1";
const dialect = process.env.DOMAIN_DB_DIALECT || "sqlite";
if (!["sqlite", "postgres"].includes(dialect)) throw new Error("Unsupported DOMAIN_DB_DIALECT");
const iii = registerWorker(process.env.III_URL ?? "ws://localhost:49134", {
  workerName: "auth", workerDescription: "Bounded credential authentication and authoritative sessions.",
  invocationTimeoutMs: 5000,
});
const invoke: Call = (function_id, payload) => iii.call({ function_id, payload, timeoutMs: 5000 });
const call = dialect === "postgres" ? withPostgresBindings(invoke) : invoke;
let service: AuthService | undefined;
let stopping = false;
let monitorService: MonitorService | undefined;
let cleanupObserver: ReturnType<typeof iii.observe> | undefined;
let monitorObserver: ReturnType<typeof iii.observe> | undefined;
const active = new Set<Promise<unknown>>();
function track<T>(work: () => Promise<T>): Promise<T> {
  if (stopping) return Promise.reject(new AuthError("AUTH_UNAVAILABLE"));
  const promise = Promise.resolve().then(work).catch(error => {
    throw error instanceof AuthError ? error : new AuthError("AUTH_UNAVAILABLE");
  });
  active.add(promise);
  void promise.then(() => active.delete(promise), () => active.delete(promise));
  return promise;
}
function current(): AuthService {
  if (!service || stopping) throw new AuthError("AUTH_UNAVAILABLE");
  return service;
}
const metadata = { trace_hidden: true };
const refs = [
  iii.registerFunction("auth::request-invitation", data => track(() => current().requestInvitation(data)), { description: "Submit a rate-limited invitation request", metadata }),
  iii.registerFunction("auth::list-invitations", data => track(() => current().listInvitations(data)), { description: "List invitation requests for the configured admin session only", metadata }),
  iii.registerFunction("auth::review-invitation", data => track(() => current().reviewInvitation(data)), { description: "Approve or reject a pending request, or generate a replacement for an approved request without an account, as the configured admin; returns a private 24-hour invitation", metadata }),
  iii.registerFunction("auth::signup", data => track(() => current().signup(data)), { ...contracts.signup, metadata }),
  iii.registerFunction("auth::oauth-begin-signup", data => track(() => current().oauthBeginSignup(data)), { ...contracts.oauthBeginSignup, metadata }),
  iii.registerFunction("auth::oauth-signup", data => track(() => current().oauthSignup(data)), { ...contracts.oauthSignup, metadata }),
  iii.registerFunction("auth::oauth-link", data => track(() => current().oauthLink(data)), { ...contracts.oauthLink, metadata }),
  iii.registerFunction("auth::oauth-link-status", data => track(() => current().oauthLinkStatus(data)), { ...contracts.oauthLinkStatus, metadata }),
  iii.registerFunction("auth::oauth-login", data => track(() => current().oauthLogin(data)), { ...contracts.oauthLogin, metadata }),
  iii.registerFunction("auth::login", data => track(() => current().login(data)), { ...contracts.login, metadata }),
  iii.registerFunction("auth::verify", data => track(() => current().verify(data)), { ...contracts.verify, metadata }),
  iii.registerFunction("auth::logout", data => track(() => current().logout(data)), { ...contracts.logout, metadata }),
  iii.registerFunction("auth::cleanup", () => track(() => current().cleanup()), { ...contracts.cleanup, metadata: { ...metadata, internal: true } }),
  iii.registerFunction("auth::monitor", () => track(async () => {
    if (!monitorService) throw new AuthError("AUTH_UNAVAILABLE");
    return monitorService.monitor();
  }), { ...contracts.monitor, metadata: { ...metadata, internal: true } }),
  iii.registerFunction("auth::ready", () => track(async () => {
    if (!service || iii.getConnectionState() !== "connected") return { ready: false, cleanup_registration: "not_submitted" };
    try {
      await call("database::query", { db: "primary", sql: "SELECT id,email,tenant_id,password_hash FROM users LIMIT 0", timeout_ms: 5000 });
      for (const scope of Object.values(SCOPES)) await call(access.get, { scope, key: STATE_KEY });
      const active = cleanupObserver?.state === "active" && monitorObserver?.state === "active";
      return { ready: active, cleanup_registration: active ? "active" : "not_active" };
    } catch { return { ready: false, cleanup_registration: "not_active" }; }
  }), { ...contracts.ready, metadata }),
];
let access = { get: "", cas: "" };
async function bootstrap(): Promise<void> {
  // An acknowledgement is NOT enforcement. Deployment must restrict the private
  // accessor IDs and raw database access before setting this flag (README).
  if (process.env.TASKFLOW_AUTH_MESH_ACL_CONFIRMED !== "1") throw new AuthError("AUTH_UNAVAILABLE");
  console.error("[auth] bootstrap: claiming state namespace");
  const claimed = await call("state::claim-namespace", { functions_prefix: "auth", scopes: Object.values(SCOPES) }).catch(e => { console.error("[auth] claim failed:", e); throw e; });
  if (!object(claimed) || !Array.isArray(claimed.functions)) throw new AuthError("AUTH_UNAVAILABLE");
  const get = claimed.functions.find(id => typeof id === "string" && id === "auth::state::get");
  const cas = claimed.functions.find(id => typeof id === "string" && id === "auth::state::compare-and-set");
  if (typeof get !== "string" || typeof cas !== "string") throw new AuthError("AUTH_UNAVAILABLE");
  // Dynamic private IDs only exist after the real claim; read their installed contracts.
  console.error("[auth] bootstrap: claimed, verifying accessor contracts");
  const info = await call("engine::functions::info", { function_ids: [get, cas] }).catch(e => { console.error("[auth] info failed:", e); throw e; });
  const functions = object(info) && Array.isArray(info.functions) ? info.functions : [];
  if (![get, cas].every(id => functions.some(
    (item: unknown) => object(item) && item.function_id === id && object(item.request_schema))))
    throw new AuthError("AUTH_UNAVAILABLE");
  access = { get, cas };
  const candidate = new AuthService(call, access, process.env.TASKFLOW_DEMO_MODE === "1", Date.now,
    process.env.TASKFLOW_SIGNUP_ENABLED === "1", process.env.TASKFLOW_INVITE_SECRET ?? "");
  if (dialect === "postgres") {
    console.info("[auth] bootstrap: initializing managed PostgreSQL schema");
    await initializePostgres(invoke);
    console.info("[auth] PostgreSQL schema ready");
  }
  console.error("[auth] bootstrap: verifying database access");
  await call("database::query", { db: "primary", sql: "SELECT id,email,tenant_id,password_hash FROM users LIMIT 0", timeout_ms: 5000 }).catch(e => { console.error("[auth] db failed:", e); throw e; });
  // Sweeps also prove private get/CAS access before public functions become usable.
  console.error("[auth] bootstrap: running cleanup sweep");
  await candidate.cleanup().catch(e => { console.error("[auth] cleanup failed:", e); throw e; });
  if (stopping) return;
  monitorService = new MonitorService(call, access.get);
  service = candidate;
  cleanupObserver = iii.observe({ function_id: "cron::on-tick", args: { expression: "0 * * * * *" }, capture: ["input"] }, "auth::cleanup", { max_in_flight: 1 });
  monitorObserver = iii.observe({ function_id: "cron::on-tick", args: { expression: "0 * * * * *" }, capture: ["input"] }, "auth::monitor", { max_in_flight: 1 });
  await Promise.all([cleanupObserver.ready(), monitorObserver.ready()]);
  console.info("[auth] initialized; cleanup and monitor observers active");
}
async function shutdown(): Promise<void> {
  if (stopping) return;
  stopping = true;
  await monitorObserver?.dispose();
  await cleanupObserver?.dispose();
  for (const ref of refs) ref.unregister();
  let deadline: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([Promise.allSettled([...active]), new Promise<void>(resolve => { deadline = setTimeout(resolve, 10_000); })]);
  if (deadline) clearTimeout(deadline);
  await iii.shutdown();
}
process.once("SIGTERM", () => { void shutdown(); });
process.once("SIGINT", () => { void shutdown(); });
void bootstrap().catch(async (error: unknown) => {
  console.error("[auth] initialization failed:", error instanceof Error ? error.message : error);
  process.exitCode = 1;
  await shutdown();
});
