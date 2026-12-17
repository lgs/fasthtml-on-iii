import test from "node:test";
import { createHmac, randomBytes } from "node:crypto";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AuthService, AuthError, LIMITS, SCOPES, STATE_KEY, digest, hashPassword,
  verifyPassword, normalizeEmail, normalizeIp, validPassword, type Call, type Session } from "../../workers/auth/src/service.js";
import { contracts } from "../../workers/auth/src/contracts.js";

const PASSWORD = "isolated-test-password";
const INVITE_SECRET = "test-only-invitation-secret-32-characters";
function invite(email: string, now=1_000_000, expires=now+86400_000): string {
  const payload = Buffer.from(JSON.stringify({email: email.trim().toLowerCase(), exp: expires, nonce: randomBytes(32).toString("hex")})).toString("base64url");
  const signed = "v1." + payload;
  return signed + "." + createHmac("sha256", INVITE_SECRET).update(signed).digest("hex");
}
const signup = (email="user@example.com", password=PASSWORD, client_ip="192.0.2.1") =>
  ({...login(email,password,client_ip), invitation: invite(email)});
const access = { get: "auth::state::get", cas: "auth::state::compare-and-set" };
const fixtureHash = hashPassword(PASSWORD);
class FakeBus {
  state = new Map<string, unknown>();
  oauthIdentities = new Map<string, { user_id: string; email: string }>();
  users = new Map<string, Record<string, unknown>>();
  tenants = new Set<string>();
  usedInvitations = new Set<string>();
  transactions = new Map<string, { users: Map<string, Record<string, unknown>>; tenants: Set<string>; usedInvitations: Set<string> }>();
  calls: { id: string; payload: Record<string, unknown> }[] = [];
  conflicts = 0;
  fail = "";
  now = 1_000_000;
  key(scope: string): string { return `${scope}/${STATE_KEY}`; }
  set(scope: string, entries: Record<string, unknown>): void { this.state.set(this.key(scope), { version: 1, entries }); }
  entries(scope: string): Record<string, any> { return (this.state.get(this.key(scope)) as any)?.entries ?? {}; }
  call: Call = async (id, payload) => {
    this.calls.push({ id, payload: structuredClone(payload) });
    if (id === this.fail) throw new Error("database secret password=LEAK backend details");
    if (id === access.get) return structuredClone(this.state.get(`${payload.scope}/${payload.key}`) ?? null);
    if (id === access.cas) {
      const key = `${payload.scope}/${payload.key}`;
      const current = this.state.get(key) ?? null;
      if (this.conflicts-- > 0) return { swapped: false, current: structuredClone(current) };
      if (!assertEqual(current, payload.expected ?? null)) return { swapped: false, current: structuredClone(current) };
      this.state.set(key, structuredClone(payload.value));
      return { swapped: true, current: null };
    }
    if (id === "database::beginTransaction") {
      const id = String(this.transactions.size + 1);
      this.transactions.set(id, { users: new Map(this.users), tenants: new Set(this.tenants), usedInvitations: new Set(this.usedInvitations) });
      return { transaction: { id } };
    }
    if (id === "database::commitTransaction" || id === "database::rollbackTransaction") {
      const key = String(payload.transaction_id), transaction = this.transactions.get(key)!;
      if (id === "database::commitTransaction") { this.users = transaction.users; this.tenants = transaction.tenants; this.usedInvitations = transaction.usedInvitations; }
      this.transactions.delete(key);
      return {};
    }
    if (id === "database::transactionExecute") {
      const transaction = this.transactions.get(String(payload.transaction_id))!;
      const params = payload.params as string[];
      if (String(payload.sql).startsWith("INSERT INTO used_invitations")) {
        if (transaction.usedInvitations.has(params[0])) return {returned_rows: []};
        transaction.usedInvitations.add(params[0]);
        return {returned_rows: [{nonce: params[0]}]};
      }
      if (String(payload.sql).startsWith("INSERT INTO tenants")) {
        transaction.tenants.add(params[0]);
        return { returned_rows: [] };
      }
      const [userId, email, tenant, hash] = params;
      if (transaction.users.has(email)) return { returned_rows: [] };
      assert.equal(transaction.tenants.has(tenant), true);
      transaction.users.set(email, { id: userId, email, tenant_id: tenant, password_hash: hash });
      return { returned_rows: [{ id: userId }] };
    }
    assert.equal(payload.db, "primary");
    const params = payload.params as unknown[];
    if (id === "database::query") {
      if (String(payload.sql).startsWith("SELECT u.id,u.email,u.tenant_id FROM oauth_identities")) {
        const identity = this.oauthIdentities.get(String(params[1]));
        const user = identity && this.users.get(identity.email);
        return { rows: user ? [{ id: user.id, email: user.email, tenant_id: user.tenant_id }] : [] };
      }
      return { rows: this.users.has(String(params[0])) ? [structuredClone(this.users.get(String(params[0])))] : [] };
    }
    if (id === "database::execute") {
      if (String(payload.sql).startsWith("UPDATE oauth_identities SET last_login_at")) return { affected_rows: 1 };
      assert.match(String(payload.sql), /ON CONFLICT\(email\) DO NOTHING/);
      const [userId, email, tenant, hash] = params;
      if (!this.users.has(String(email))) this.users.set(String(email), { id: userId, email, tenant_id: tenant, password_hash: hash });
      return { affected_rows: 1 };
    }
    throw new Error(`Unexpected function ${id}`);
  };
  service(demo = false, signup = false): AuthService { return new AuthService(this.call, access, demo, () => this.now, signup, INVITE_SECRET); }
  async user(email = "user@example.com", id = "user-1"): Promise<void> {
    this.users.set(email, { id, email, tenant_id: "tenant-1", password_hash: await fixtureHash });
  }
}
function assertEqual(a: unknown, b: unknown): boolean { try { assert.deepEqual(a, b); return true; } catch { return false; } }
const login = (email = "user@example.com", password = PASSWORD, client_ip = "192.0.2.1") => ({ email, password, client_ip });
function rejects(promise: Promise<unknown>, code: string): Promise<void> {
  return assert.rejects(promise, (error: unknown) => error instanceof AuthError && error.code === code && error.stack === undefined);
}
function session(now: number, user_id = "other"): Session {
  return { user_id, email: "other@example.com", tenant_id: "tenant-1", created_at: now, expires_at: now + LIMITS.sessionTtlMs };
}

test("async scrypt supports versioned and strict legacy hashes without blocking the timer queue", async () => {
  let timerFired = false;
  const timer = new Promise<void>(resolve => setTimeout(() => { timerFired = true; resolve(); }, 0));
  const pending = hashPassword(PASSWORD);
  const hash = await pending;
  assert.equal(timerFired, true);
  await timer;
  assert.match(hash, /^scrypt\$16384\$8\$1\$/);
  assert.equal(await verifyPassword(PASSWORD, hash), true);
  const parts = hash.split("$");
  assert.equal(await verifyPassword(PASSWORD, `${parts[4]}:${parts[5]}`), true);
  assert.equal(await verifyPassword("wrong", hash), false);
  for (const bad of [null, {}, "", "aa:bb", `${parts[4]}:${parts[5]}:extra`, hash + "z", hash.replace("16384", "999999"), `${parts[4]}:${"z".repeat(128)}`])
    assert.equal(await verifyPassword(PASSWORD, bad), false);
});

test("bounded email/password validation and canonical IPs", () => {
  assert.equal(normalizeEmail(" User@Example.COM "), "user@example.com");
  for (const bad of [null, {}, "bad", "a\n@b.co", "ü@b.co", "a".repeat(65) + "@b.co", "x".repeat(255)]) assert.equal(normalizeEmail(bad), null);
  assert.equal(validPassword("x".repeat(1024)), true);
  for (const bad of [null, {}, "", "x".repeat(1025), "ü".repeat(513)]) assert.equal(validPassword(bad), false);
  assert.equal(normalizeIp("::ffff:192.0.2.1"), "192.0.2.1");
  assert.equal(normalizeIp("2001:0db8:0:0::1"), "2001:db8::1");
  for (const bad of [null, "spoofed", "fe80::1%eth0", "192.0.2.1, 10.0.0.1"]) assert.equal(normalizeIp(bad), "unknown");
});

test("default production never provisions, credentials fail uniformly, invalid inputs never reach dependencies", async () => {
  const bus = new FakeBus(); const auth = bus.service();
  for (const bad of [null, {}, login("invalid"), login("user@example.com", ""), { ...login(), tenant_id: "forged" }])
    await rejects(auth.login(bad), "INVALID_CREDENTIALS");
  assert.equal(bus.calls.length, 0);
  await rejects(auth.login(login()), "INVALID_CREDENTIALS");
  await bus.user();
  await rejects(auth.login(login(undefined, "wrong")), "INVALID_CREDENTIALS");
  bus.users.get("user@example.com")!.password_hash = "malformed";
  await rejects(auth.login(login()), "INVALID_CREDENTIALS");
  assert.equal(bus.calls.some(c => c.id === "database::execute"), false);
});

test("demo opt-in provisions only long credentials, then verifies the stored winner", async () => {
  const bus = new FakeBus(); const auth = bus.service(true);
  await rejects(auth.login(login("short@example.com", "short")), "INVALID_CREDENTIALS");
  assert.equal(bus.users.size, 0);
  const result = await auth.login(login(" Demo@Example.com "));
  assert.equal(result.email, "demo@example.com");
  assert.equal(result.tenant_id, "t-demo");
  assert.equal("password_hash" in result, false);
  assert.equal("password" in result, false);
  const raceBus = new FakeBus();
  const original = raceBus.call;
  raceBus.call = async (id, payload) => {
    if (id === "database::execute") await raceBus.user("user@example.com");
    return original(id, payload);
  };
  await rejects(raceBus.service(true).login(login(undefined, "different-long-password")), "INVALID_CREDENTIALS");
});

test("normalized login returns authoritative identity; tokens stored only as digests; logout is shared and idempotent", async () => {
  const bus = new FakeBus(); await bus.user(); const auth = bus.service();
  const result = await auth.login(login(" User@Example.COM "));
  assert.match(result.session_id, /^[a-f0-9]{64}$/);
  assert.equal(result.expires_at, bus.now + LIMITS.sessionTtlMs);
  assert.equal(JSON.stringify([...bus.state.values()]).includes(result.session_id), false);
  assert.equal((await bus.service().verify({ session_id: result.session_id })).tenant_id, "tenant-1");
  await auth.logout({ session_id: result.session_id });
  await rejects(bus.service().verify({ session_id: result.session_id }), "SESSION_EXPIRED");
  assert.deepEqual(await auth.logout({ session_id: result.session_id }), { ok: true });
});

test("expiry is inclusive and malformed sessions fail closed with explicit projection", async () => {
  const bus = new FakeBus(); const auth = bus.service(); const token = "a".repeat(64); const valid = session(bus.now);
  for (const corrupt of [{ ...valid, expires_at: bus.now }, { ...valid, expires_at: null }, { ...valid, expires_at: Infinity },
    { ...valid, created_at: bus.now + 1 }, { ...valid, expires_at: valid.expires_at + 1 }, { ...valid, tenant_id: "" },
    { ...valid, email: null }, {}]) {
    bus.set(SCOPES.sessions, { [digest(token)]: corrupt });
    await rejects(auth.verify({ session_id: token }), "SESSION_EXPIRED");
  }
  for (const bad of [null, {}, { session_id: "legacy-uuid" }, { session_id: token, tenant_id: "forged" }]) await rejects(auth.verify(bad), "SESSION_EXPIRED");
  bus.set(SCOPES.sessions, { [digest(token)]: { ...valid, password: "must not escape" } });
  assert.deepEqual(await auth.verify({ session_id: token }), valid);
  bus.now = valid.expires_at;
  await rejects(auth.verify({ session_id: token }), "SESSION_EXPIRED");
});

test("account limit cannot be bypassed by IP rotation and is not reset by successful login", async () => {
  const bus = new FakeBus(); await bus.user(); const auth = bus.service();
  for (let n = 0; n < LIMITS.accountAttempts; n++) await auth.login(login(undefined, PASSWORD, `192.0.2.${n + 1}`));
  await rejects(auth.login(login(undefined, PASSWORD, "198.51.100.1")), "RATE_LIMITED");
  bus.now += LIMITS.windowMs;
  await auth.login(login());
});

test("IP limit independently blocks account rotation; counters never grow on rejected attempts", async () => {
  const bus = new FakeBus(); const auth = bus.service();
  bus.set(SCOPES.rates, { [`i:${digest("192.0.2.1")}`]: { count: LIMITS.ipAttempts, expires_at: bus.now + LIMITS.windowMs } });
  for (let n = 0; n < 3; n++) await rejects(auth.login(login(`rotated${n}@example.com`)), "RATE_LIMITED");
  assert.equal(Object.keys(bus.entries(SCOPES.rates)).length, 1);
  assert.equal(bus.calls.some(c => c.id === "database::query"), false);
});

test("CAS retries recompute, simultaneous replicas cannot exceed account budget", async () => {
  const bus = new FakeBus(); await bus.user();
  bus.conflicts = 2;
  await bus.service().login(login());
  bus.set(SCOPES.rates, { [`a:${digest("user@example.com")}`]: { count: 9, expires_at: bus.now + LIMITS.windowMs } });
  const results = await Promise.allSettled(Array.from({ length: 6 }, (_, n) => bus.service().login(login(undefined, PASSWORD, `192.0.2.${n + 1}`))));
  assert.equal(results.filter(r => r.status === "fulfilled").length, 1);
  assert.equal(bus.entries(SCOPES.rates)[`a:${digest("user@example.com")}`].count, 10);
});

test("conflict exhaustion and dependency failures are bounded and sanitized", async () => {
  const bus = new FakeBus(); bus.conflicts = 1000;
  await rejects(bus.service().login(login()), "AUTH_UNAVAILABLE");
  assert.equal(bus.calls.filter(c => c.id === access.cas).length, LIMITS.casRetries);
  bus.conflicts = 0; bus.fail = "database::query";
  await assert.rejects(bus.service().login(login()), error => error instanceof AuthError && error.code === "AUTH_UNAVAILABLE"
    && !String(error).includes("LEAK") && error.stack === undefined);
  bus.fail = access.cas;
  await rejects(bus.service().logout({ session_id: "a".repeat(64) }), "AUTH_UNAVAILABLE");
});

test("local login work bound prevents an unbounded scrypt or dependency queue", async () => {
  const bus = new FakeBus();
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const original = bus.call;
  bus.call = async (id, payload) => { if (id === access.get) await gate; return original(id, payload); };
  const auth = bus.service();
  const pending = Array.from({ length: 4 }, () => auth.login(login()).catch(e => e));
  await rejects(auth.login(login()), "RATE_LIMITED");
  release(); await Promise.all(pending);
});

test("global rate capacity rejects unseen keys, cleanup frees space and uses only two fixed documents", async () => {
  const bus = new FakeBus(); const auth = bus.service();
  bus.set(SCOPES.rates, Object.fromEntries(Array.from({ length: LIMITS.rateEntries }, (_, n) => [`a:${digest(String(n))}`, { count: 1, expires_at: bus.now + LIMITS.windowMs }])));
  await rejects(auth.login(login()), "RATE_LIMITED");
  assert.equal(Object.keys(bus.entries(SCOPES.rates)).length, LIMITS.rateEntries);
  bus.now += LIMITS.windowMs;
  const result = await auth.cleanup();
  assert.equal(result.removed_rates, LIMITS.rateEntries);
  assert.equal(bus.state.size, 2);
  assert.deepEqual(Object.keys(bus.entries(SCOPES.rates)), []);
});

test("session capacity fails closed; per-user cap evicts oldest; cleanup removes expiry", async () => {
  const bus = new FakeBus(); await bus.user(); const auth = bus.service();
  bus.set(SCOPES.sessions, Object.fromEntries(Array.from({ length: LIMITS.sessions }, (_, n) => [digest(String(n)), session(bus.now, `other-${n}`)])));
  await rejects(auth.login(login()), "AUTH_CAPACITY");
  assert.equal(Object.keys(bus.entries(SCOPES.sessions)).length, LIMITS.sessions);
  const oldToken = "f".repeat(64);
  bus.set(SCOPES.sessions, Object.fromEntries(Array.from({ length: LIMITS.sessionsPerUser }, (_, n) => [n === 0 ? digest(oldToken) : digest(String(n)),
    { ...session(bus.now, "user-1"), created_at: bus.now - 100 + n, expires_at: bus.now + 1000 }])));
  await auth.login(login());
  assert.equal(Object.keys(bus.entries(SCOPES.sessions)).length, LIMITS.sessionsPerUser);
  await rejects(auth.verify({ session_id: oldToken }), "SESSION_EXPIRED");
  bus.now += LIMITS.sessionTtlMs;
  assert.equal((await auth.cleanup()).removed_sessions, LIMITS.sessionsPerUser);
});

test("cleanup and logout concurrent with login cannot resurrect revoked sessions", async () => {
  const bus = new FakeBus(); await bus.user(); const a = bus.service(); const b = bus.service();
  const first = await a.login(login());
  await Promise.all([a.logout({ session_id: first.session_id }), b.cleanup(), b.login(login())]);
  await rejects(a.verify({ session_id: first.session_id }), "SESSION_EXPIRED");
  assert.equal(Object.keys(bus.entries(SCOPES.sessions)).length, 1);
});

test("invalid shared-state documents never degrade to unauthenticated or unlimited operation", async () => {
  const bus = new FakeBus(); bus.state.set(bus.key(SCOPES.rates), { wrong: true });
  await rejects(bus.service().login(login()), "AUTH_UNAVAILABLE");
  bus.state.set(bus.key(SCOPES.sessions), { version: 0, entries: {} });
  await rejects(bus.service().verify({ session_id: "a".repeat(64) }), "AUTH_UNAVAILABLE");
});

test("schemas publish every operation and actual installed SDK envelopes are not wrapped twice", () => {
  for (const contract of Object.values(contracts)) {
    assert.ok(contract.description.length > 30);
    assert.equal(contract.request_format.type, "object");
    assert.equal(contract.response_format.type, "object");
  }
  const sdk = readFileSync(new URL("../../workers/auth/node_modules/iii-sdk/dist/index.mjs", import.meta.url), "utf8");
  assert.match(sdk, /else invocation.resolve\(result\)/);
  assert.match(sdk, /code: "invocation_failed"/);
  assert.match(sdk, /message: isError \? error.message : String\(error\)/);
  const runtime = readFileSync(new URL("../../workers/auth/src/index.ts", import.meta.url), "utf8");
  assert.match(runtime, /III_DISABLE_TRACE_PAYLOADS = "1"/);
  assert.match(runtime, /TASKFLOW_AUTH_MESH_ACL_CONFIRMED !== "1"/);
  assert.match(runtime, /TASKFLOW_DEMO_MODE === "1"/);
  assert.match(runtime, /expression: "0 \* \* \* \* \*"/);
});

test("signup is explicit, private per account, hashed, and cannot overwrite credentials", async () => {
  const bus = new FakeBus();
  await rejects(bus.service().signup(signup()), "SIGNUP_DISABLED");
  assert.equal(bus.calls.length, 0);
  const auth = bus.service(false, true);
  await rejects(auth.login(login()), "INVALID_CREDENTIALS");
  assert.equal(bus.users.size, 0);
  assert.deepEqual(await auth.signup(signup(" First@Example.COM ")), { ok: true });
  await auth.signup(signup("second@example.com"));
  const first = bus.users.get("first@example.com")!;
  assert.notEqual(first.password_hash, PASSWORD);
  assert.equal(await verifyPassword(PASSWORD, first.password_hash), true);
  assert.notEqual(first.tenant_id, "t-demo");
  assert.notEqual(first.tenant_id, bus.users.get("second@example.com")!.tenant_id);
  const original = structuredClone(first);
  await rejects(auth.signup(signup("FIRST@example.com", "different-password")), "ACCOUNT_EXISTS");
  assert.deepEqual(bus.users.get("first@example.com"), original);
  assert.equal(bus.tenants.size, 2);
  assert.equal(bus.transactions.size, 0);
  await rejects(auth.login(login("first@example.com", "wrong-password")), "INVALID_CREDENTIALS");
  const signedIn = await auth.login(login("first@example.com"));
  assert.equal((await auth.verify({ session_id: signedIn.session_id })).tenant_id, first.tenant_id);
});

test("signup rejects forged scope and weak inputs, rolls back failure, and shares attempt limits", async () => {
  const bus = new FakeBus(); const auth = bus.service(false, true);
  for (const data of [null, {}, login("invalid"), login(undefined, "too-short"), {...login(), tenant_id: "forged"}])
    await rejects(auth.signup(data), "INVALID_SIGNUP");
  assert.equal(bus.calls.length, 0);
  bus.fail = "database::transactionExecute";
  await rejects(auth.signup(signup()), "AUTH_UNAVAILABLE");
  assert.equal(bus.users.size, 0);
  assert.equal(bus.tenants.size, 0);
  assert.equal(bus.transactions.size, 0);
  assert.ok(bus.calls.some(c => c.id === "database::rollbackTransaction"));
  bus.fail = "";
  for (let i = 1; i < LIMITS.accountAttempts; i++) await rejects(auth.login(login()), "INVALID_CREDENTIALS");
  await rejects(auth.signup(signup()), "RATE_LIMITED");
  assert.equal(bus.users.size, 0);
});

test("invitations are email-bound, expire, reject tampering, and redeem once atomically", async () => {
  const bus = new FakeBus(); const auth = bus.service(false, true);
  for (const token of ["", "v1.bad."+"0".repeat(64), invite("other@example.com"), invite("user@example.com", bus.now, bus.now), invite("user@example.com", bus.now, bus.now+8*86400_000)])
    await rejects(auth.signup({...signup(), invitation: token}), "INVITE_INVALID");
  assert.equal(bus.users.size, 0);
  const input = signup();
  await auth.signup(input);
  await rejects(auth.signup(input), "INVITE_INVALID");
  assert.equal(bus.users.size, 1);
  assert.equal(bus.tenants.size, 1);
  assert.equal(bus.usedInvitations.size, 1);
});

test("unknown/proxy peers cannot exhaust a shared bucket across unrelated accounts", async () => {
  const bus = new FakeBus(); const auth = bus.service();
  for (let i=0; i<60; i++) await rejects(auth.login(login(`account${i}@example.com`, PASSWORD, "unknown")), "INVALID_CREDENTIALS");
  await bus.user();
  assert.ok((await auth.login(login(undefined, PASSWORD, "127.0.0.1"))).session_id);
  for (let i=0; i<LIMITS.accountAttempts; i++) await rejects(auth.login(login("target@example.com", PASSWORD, "unknown")), "INVALID_CREDENTIALS");
  await rejects(auth.login(login("target@example.com", PASSWORD, "unknown")), "RATE_LIMITED");
});

test("linked GitHub identity issues the standard revocable session without email auto-linking", async () => {
  const bus = new FakeBus(); await bus.user("linked@example.com", "github-user");
  bus.oauthIdentities.set("123", { user_id: "github-user", email: "linked@example.com" });
  const result = await bus.service().oauthLogin({ provider: "github", subject: "123", email: "linked@example.com", email_verified: true });
  assert.equal(result.user_id, "github-user");
  assert.equal((await bus.service().verify({ session_id: result.session_id })).email, "linked@example.com");
  await bus.service().logout({ session_id: result.session_id });
  await rejects(bus.service().verify({ session_id: result.session_id }), "SESSION_EXPIRED");
  await rejects(bus.service().oauthLogin({ provider: "github", subject: "missing", email: "linked@example.com", email_verified: true }), "INVALID_CREDENTIALS");
  await rejects(bus.service().oauthLogin({ provider: "github", subject: "123", email: "changed@example.com", email_verified: true }), "INVALID_CREDENTIALS");
  await rejects(bus.service().oauthLogin({ provider: "github", subject: "123", email: "linked@example.com", email_verified: false }), "INVALID_CREDENTIALS");
});
