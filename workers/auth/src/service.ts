import { createHash, createHmac, randomBytes, randomUUID, scrypt, timingSafeEqual } from "node:crypto";
import { isIP } from "node:net";

export const LIMITS = Object.freeze({ windowMs: 900_000, accountAttempts: 10, ipAttempts: 50,
  rateEntries: 2048, sessions: 512, sessionsPerUser: 10, sessionTtlMs: 604_800_000,
  concurrentLogins: 4, casRetries: 16, passwordBytes: 1024 });
export const SCOPES = { rates: "auth:v2:rates", sessions: "auth:v2:sessions", oauth: "auth:v2:oauth" } as const;
export const STATE_KEY = "records";
export type Call = (functionId: string, payload: Record<string, unknown>) => Promise<unknown>;

export function withPostgresBindings(call: Call): Call {
  return (id, payload) => {
    if (id.startsWith("database::") && typeof payload.sql === "string") {
      let index = 0;
      // Only our static SQL uses these markers; values are bound separately.
      payload = { ...payload, sql: payload.sql.replace(/\?/g, () => `$${++index}`) };
    }
    return call(id, payload);
  };
}
export type StateAccess = { get: string; cas: string };
export type Session = { user_id: string; email: string; tenant_id: string; created_at: number; expires_at: number };
type Counter = { count: number; expires_at: number };
type PendingOAuth = { invitation: string; expires_at: number };
type Document<T> = { version: 1; entries: Record<string, T> };
const messages = { INVALID_CREDENTIALS: "Invalid email or password.", SESSION_EXPIRED: "Session is invalid or expired.",
  INVALID_SIGNUP: "Enter a valid email and a password of at least twelve characters.",
  ACCOUNT_EXISTS: "An account with this email already exists. Sign in instead.",
  SIGNUP_DISABLED: "Account registration is unavailable.",
  INVITE_INVALID: "Invitation is invalid, expired, used, or for another email.",
  RATE_LIMITED: "Too many attempts. Try again later.", AUTH_UNAVAILABLE: "Authentication is temporarily unavailable.",
  AUTH_CAPACITY: "Authentication capacity reached. Try again later." } as const;
export class AuthError extends Error {
  constructor(readonly code: keyof typeof messages) {
    super(`${code}: ${messages[code]}`);
    this.name = "AuthError";
    // The installed SDK forwards Error.stack; never send internals or dependency errors.
    this.stack = undefined;
  }
}
export function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
export function normalizeEmail(value: unknown): string | null {
  if (typeof value !== "string" || value.length > 254) return null;
  const email = value.trim().toLowerCase();
  if (!/^[\x21-\x7e]+$/.test(email) || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)
    || email.split("@")[0].length > 64) return null;
  return email;
}
export function validPassword(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= LIMITS.passwordBytes
    && Buffer.byteLength(value, "utf8") <= LIMITS.passwordBytes;
}
export function normalizeIp(value: unknown): string {
  if (typeof value !== "string" || value.length > 45 || value.includes("%") || !isIP(value)) return "unknown";
  if (isIP(value) === 4) return value;
  const canonical = new URL(`http://[${value}]/`).hostname.slice(1, -1);
  const mapped = /^::ffff:([0-9a-f]+):([0-9a-f]+)$/.exec(canonical);
  if (mapped) {
    const n = parseInt(mapped[1], 16) * 65536 + parseInt(mapped[2], 16);
    return [n >>> 24, (n >>> 16) & 255, (n >>> 8) & 255, n & 255].join(".");
  }
  return canonical;
}
export const digest = (value: string): string => createHash("sha256").update(value).digest("hex");
export function invitationNonce(token: unknown, email: string, secret: string, now: number): string | null {
  if (secret.length < 32 || typeof token !== "string" || token.length > 2048) return null;
  const match = /^v1\.([A-Za-z0-9_-]+)\.([0-9a-f]{64})$/.exec(token);
  if (!match) return null;
  const expected = createHmac("sha256", secret).update(`v1.${match[1]}`).digest();
  if (!timingSafeEqual(expected, Buffer.from(match[2], "hex"))) return null;
  try {
    const claim: unknown = JSON.parse(Buffer.from(match[1], "base64url").toString("utf8"));
    if (!object(claim) || claim.email !== email || !Number.isSafeInteger(claim.exp)
      || Number(claim.exp) <= now || Number(claim.exp) > now + 7 * 86400_000
      || typeof claim.nonce !== "string" || !/^[0-9a-f]{64}$/.test(claim.nonce)) return null;
    return claim.nonce;
  } catch { return null; }
}
function derive(password: string, salt: Buffer): Promise<Buffer> {
  return new Promise((resolve, reject) => scrypt(password, salt, 64,
    { N: 16384, r: 8, p: 1, maxmem: 32 * 1024 * 1024 },
    (error, key) => error ? reject(error) : resolve(key)));
}
export async function hashPassword(password: string): Promise<string> {
  if (!validPassword(password)) throw new AuthError("INVALID_CREDENTIALS");
  const salt = randomBytes(16);
  const key = await derive(password, salt);
  return `scrypt$16384$8$1$${salt.toString("hex")}$${key.toString("hex")}`;
}
export async function verifyPassword(password: string, stored: unknown): Promise<boolean> {
  if (!validPassword(password)) return false;
  // Strict grammar and fixed parameters: malformed hashes cannot control cost or buffer length.
  const match = typeof stored === "string" && stored.length <= 180
    ? /^(?:scrypt\$16384\$8\$1\$([0-9a-f]{32})\$([0-9a-f]{128})|([0-9a-f]{32}):([0-9a-f]{128}))$/.exec(stored) : null;
  const salt = Buffer.from(match ? match[1] ?? match[3] : "00".repeat(16), "hex");
  const expected = Buffer.from(match ? match[2] ?? match[4] : "00".repeat(64), "hex");
  const actual = await derive(password, salt);
  return timingSafeEqual(actual, expected) && match !== null;
}
function validIdentity(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= 128 && !/[\x00-\x1f\x7f]/.test(value);
}
export function validSession(value: unknown, now: number): value is Session {
  return object(value) && validIdentity(value.user_id) && validIdentity(value.tenant_id)
    && normalizeEmail(value.email) === value.email && typeof value.email === "string"
    && Number.isSafeInteger(value.created_at) && Number.isSafeInteger(value.expires_at)
    && Number(value.created_at) >= 0 && Number(value.created_at) <= now
    && Number(value.expires_at) > now && Number(value.expires_at) > Number(value.created_at)
    && Number(value.expires_at) - Number(value.created_at) <= LIMITS.sessionTtlMs;
}
function sessionInput(data: unknown): string {
  if (!object(data) || typeof data.session_id !== "string" || !/^[0-9a-f]{64}$/.test(data.session_id)
    || Object.keys(data).some(k => k !== "session_id" && k !== "_caller_worker_id")) throw new AuthError("SESSION_EXPIRED");
  return data.session_id;
}
function document<T>(raw: unknown, cap: number): Document<T> {
  if (raw === null) return { version: 1, entries: {} };
  if (!object(raw) || raw.version !== 1 || !object(raw.entries) || Object.keys(raw.entries).length > cap)
    throw new AuthError("AUTH_UNAVAILABLE");
  return structuredClone(raw) as Document<T>;
}

/** No engine connection or environment reads on import; the caller injects all I/O. */
export class AuthService {
  private logins = 0;
  constructor(private readonly call: Call, private readonly state: StateAccess,
    private readonly demoMode = false, private readonly clock = Date.now,
    private readonly signupEnabled = false, private readonly inviteSecret = "") {}

  private async boundary<T>(work: () => Promise<T>): Promise<T> {
    try { return await work(); } catch (error) {
      throw error instanceof AuthError ? error : new AuthError("AUTH_UNAVAILABLE");
    }
  }
  private async mutate<T, R>(scope: string, cap: number, change: (doc: Document<T>) => R): Promise<R> {
    let current = await this.call(this.state.get, { scope, key: STATE_KEY });
    for (let i = 0; i < LIMITS.casRetries; i++) {
      const next = document<T>(current, cap);
      const result = change(next);
      const response = await this.call(this.state.cas, { scope, key: STATE_KEY, value: next,
        ...(current === null ? {} : { expected: current }) });
      if (!object(response) || typeof response.swapped !== "boolean") throw new AuthError("AUTH_UNAVAILABLE");
      if (response.swapped) return result;
      if (!("current" in response)) throw new AuthError("AUTH_UNAVAILABLE");
      current = response.current;
    }
    throw new AuthError("AUTH_UNAVAILABLE");
  }
  private pruneRates(doc: Document<Counter>, now: number): void {
    for (const [key, value] of Object.entries(doc.entries)) {
      if (!/^[ai]:[0-9a-f]{64}$/.test(key) || !object(value) || !Number.isSafeInteger(value.count)
        || value.count < 1 || value.count > LIMITS.ipAttempts || !Number.isSafeInteger(value.expires_at)
        || value.expires_at <= now || value.expires_at > now + LIMITS.windowMs) delete doc.entries[key];
    }
  }
  private pruneSessions(doc: Document<Session>, now: number): void {
    for (const [key, value] of Object.entries(doc.entries))
      if (!/^[0-9a-f]{64}$/.test(key) || !validSession(value, now)) delete doc.entries[key];
  }
  async requestInvitation(data: unknown): Promise<{ok: true}> {
    const email = object(data) ? normalizeEmail(data.email) : null;
    if (!email || !object(data)) throw new AuthError("INVALID_SIGNUP");
    const access = data.access === undefined ? ["sandbox"] : data.access;
    if (!Array.isArray(access) || access.length === 0 || access.some(item => item !== "sandbox" && item !== "repository"))
      throw new AuthError("INVALID_SIGNUP");
    await this.consume("invite:" + email, normalizeIp(data.client_ip));
    await this.call("database::execute", { db: "primary",
      sql: "INSERT INTO invitation_requests (id,email,created_at,sandbox_access,repository_access) VALUES (?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET sandbox_access=CASE WHEN excluded.sandbox_access=1 THEN 1 ELSE invitation_requests.sandbox_access END, repository_access=CASE WHEN excluded.repository_access=1 THEN 1 ELSE invitation_requests.repository_access END",
      params: [randomUUID(), email, new Date(this.clock()).toISOString(), Number(access.includes("sandbox")), Number(access.includes("repository"))] });
    return {ok: true};
  }
  private async invitationAdmin(data: unknown): Promise<void> {
    if (!object(data)) throw new AuthError("INVALID_CREDENTIALS");
    const actor = await this.verify({session_id: data.session_id});
    const admin = normalizeEmail(process.env.TASKFLOW_ADMIN_EMAIL);
    if (!admin || actor.email !== admin) throw new AuthError("INVALID_CREDENTIALS");
  }
  async listInvitations(data: unknown): Promise<unknown> {
    await this.invitationAdmin(data);
    return this.call("database::query", {db: "primary",
      sql: "SELECT id,email,status,created_at,reviewed_at,sandbox_access,repository_access FROM invitation_requests ORDER BY created_at DESC LIMIT 200"});
  }
  async reviewInvitation(data: unknown): Promise<unknown> {
    await this.invitationAdmin(data);
    if (!object(data) || typeof data.id !== "string" || data.id.length > 64
      || !["approve", "reject", "replace"].includes(String(data.decision))) throw new AuthError("INVALID_SIGNUP");
    if (data.decision !== "reject" && this.inviteSecret.length < 32) throw new AuthError("SIGNUP_DISABLED");
    const result = await this.call("database::execute", {db: "primary",
      sql: data.decision === "replace"
        ? "UPDATE invitation_requests SET reviewed_at=? WHERE id=? AND status='approved' AND NOT EXISTS (SELECT 1 FROM users WHERE users.email=invitation_requests.email) RETURNING email"
        : "UPDATE invitation_requests SET status=?,reviewed_at=? WHERE id=? AND status='pending' RETURNING email",
      params: data.decision === "replace"
        ? [new Date(this.clock()).toISOString(), data.id]
        : [data.decision === "approve" ? "approved" : "rejected", new Date(this.clock()).toISOString(), data.id]});
    const rows = object(result) && Array.isArray(result.returned_rows) ? result.returned_rows : [];
    if (!object(rows[0]) || typeof rows[0].email !== "string") throw new AuthError("INVALID_SIGNUP");
    if (data.decision === "reject") return {ok: true};
    const claim = Buffer.from(JSON.stringify({email: rows[0].email, exp: this.clock() + 86400_000,
      nonce: randomBytes(32).toString("hex")})).toString("base64url");
    const signed = "v1." + claim;
    return {ok: true, email: rows[0].email,
      invitation: signed + "." + createHmac("sha256", this.inviteSecret).update(signed).digest("hex")};
  }

  private prunePendingOAuth(doc: Document<PendingOAuth>, now: number): void {
    for (const [key, value] of Object.entries(doc.entries))
      if (!/^[0-9a-f]{64}$/.test(key) || !object(value) || typeof value.invitation !== "string"
        || value.invitation.length > 2048 || !Number.isSafeInteger(value.expires_at) || value.expires_at <= now
        || value.expires_at > now + 600_000) delete doc.entries[key];
  }
  private async consume(email: string, ip: string): Promise<void> {
    await this.mutate<Counter, void>(SCOPES.rates, LIMITS.rateEntries, doc => {
      const now = this.clock();
      this.pruneRates(doc, now);
      // A UDS/proxy peer is not an end-user IP. Never combine every browser
      // into one throttle, and never trust forwarded headers to bypass limits.
      const keys: [string, number][] = [[`a:${digest(email)}`, LIMITS.accountAttempts]];
      if (!["unknown", "127.0.0.1", "::1"].includes(ip)) keys.push([`i:${digest(ip)}`, LIMITS.ipAttempts]);
      for (const [key, maximum] of keys)
        if ((doc.entries[key]?.count ?? 0) >= maximum) throw new AuthError("RATE_LIMITED");
      if (Object.keys(doc.entries).length + keys.filter(([key]) => !doc.entries[key]).length > LIMITS.rateEntries)
        throw new AuthError("RATE_LIMITED");
      for (const [key] of keys) {
        const previous = doc.entries[key];
        doc.entries[key] = { count: (previous?.count ?? 0) + 1, expires_at: previous?.expires_at ?? now + LIMITS.windowMs };
      }
    });
  }
  private async findUser(email: string): Promise<Record<string, unknown> | undefined> {
    const result = await this.call("database::query", { db: "primary",
      sql: "SELECT id, email, tenant_id, password_hash FROM users WHERE email = ? LIMIT 1", params: [email], timeout_ms: 5000 });
    if (!object(result) || !Array.isArray(result.rows) || result.rows.length > 1) throw new AuthError("AUTH_UNAVAILABLE");
    const row: unknown = result.rows[0];
    if (row !== undefined && !object(row)) throw new AuthError("AUTH_UNAVAILABLE");
    return row;
  }
  private async issueSession(user: Record<string, unknown>, email: string): Promise<Session & { session_id: string }> {
    if (!validIdentity(user.id) || !validIdentity(user.tenant_id)) throw new AuthError("AUTH_UNAVAILABLE");
    const session_id = randomBytes(32).toString("hex");
    const now = this.clock();
    const session: Session = { user_id: user.id, email, tenant_id: user.tenant_id,
      created_at: now, expires_at: now + LIMITS.sessionTtlMs };
    await this.mutate<Session, void>(SCOPES.sessions, LIMITS.sessions, doc => {
      this.pruneSessions(doc, this.clock());
      const owned = Object.entries(doc.entries).filter(([, s]) => s.user_id === session.user_id)
        .sort(([a, x], [b, y]) => x.created_at - y.created_at || a.localeCompare(b));
      while (owned.length >= LIMITS.sessionsPerUser) delete doc.entries[owned.shift()![0]];
      if (Object.keys(doc.entries).length >= LIMITS.sessions) throw new AuthError("AUTH_CAPACITY");
      doc.entries[digest(session_id)] = session;
    });
    return { session_id, ...session };
  }
  signup(data: unknown): Promise<{ ok: true }> {
    return this.boundary(async () => {
      if (!this.signupEnabled || this.inviteSecret.length < 32) throw new AuthError("SIGNUP_DISABLED");
      if (this.logins >= LIMITS.concurrentLogins) throw new AuthError("RATE_LIMITED");
      this.logins++;
      let transaction_id: string | undefined;
      try {
        const email = object(data) ? normalizeEmail(data.email) : null;
        if (!email || !object(data) || !validPassword(data.password) || data.password.length < 12
          || Object.keys(data).some(k => !["email", "password", "invitation", "client_ip", "_caller_worker_id"].includes(k)))
          throw new AuthError("INVALID_SIGNUP");
        await this.consume(email, normalizeIp(data.client_ip));
        const nonce = invitationNonce(data.invitation, email, this.inviteSecret, this.clock());
        if (!nonce) throw new AuthError("INVITE_INVALID");
        const passwordHash = await hashPassword(data.password);
        const begun = await this.call("database::beginTransaction", { db: "primary", isolation: "serializable", timeout_ms: 15000 });
        if (!object(begun) || !object(begun.transaction) || typeof begun.transaction.id !== "string")
          throw new AuthError("AUTH_UNAVAILABLE");
        transaction_id = begun.transaction.id;
        const redeemed = await this.call("database::transactionExecute", { transaction_id,
          sql: "INSERT INTO used_invitations (nonce,email,used_at) VALUES (?,?,?) ON CONFLICT(nonce) DO NOTHING RETURNING nonce",
          params: [nonce, email, new Date(this.clock()).toISOString()] });
        if (!object(redeemed) || !Array.isArray(redeemed.returned_rows)) throw new AuthError("AUTH_UNAVAILABLE");
        if (redeemed.returned_rows.length !== 1) throw new AuthError("INVITE_INVALID");
        const tenant = randomUUID();
        await this.call("database::transactionExecute", { transaction_id,
          sql: "INSERT INTO tenants (id,name) VALUES (?,?)", params: [tenant, "Personal workspace"] });
        const inserted = await this.call("database::transactionExecute", { transaction_id,
          sql: "INSERT INTO users (id,email,tenant_id,password_hash,created_at) VALUES (?,?,?,?,?) ON CONFLICT(email) DO NOTHING RETURNING id",
          params: [randomUUID(), email, tenant, passwordHash, new Date(this.clock()).toISOString()] });
        if (!object(inserted) || !Array.isArray(inserted.returned_rows)) throw new AuthError("AUTH_UNAVAILABLE");
        if (inserted.returned_rows.length === 0) throw new AuthError("ACCOUNT_EXISTS");
        await this.call("database::commitTransaction", { transaction_id });
        transaction_id = undefined;
        return { ok: true };
      } finally {
        if (transaction_id) {
          try { await this.call("database::rollbackTransaction", { transaction_id }); } catch { /* expired transaction */ }
        }
        this.logins--;
      }
    });
  }
  login(data: unknown): Promise<Session & { session_id: string }> {
    return this.boundary(async () => {
      if (this.logins >= LIMITS.concurrentLogins) throw new AuthError("RATE_LIMITED");
      this.logins++;
      try {
        const email = object(data) ? normalizeEmail(data.email) : null;
        if (!email || !object(data) || !validPassword(data.password)
          || Object.keys(data).some(k => !["email", "password", "client_ip", "_caller_worker_id"].includes(k)))
          throw new AuthError("INVALID_CREDENTIALS");
        await this.consume(email, normalizeIp(data.client_ip));
        let user = await this.findUser(email);
        if (!user && this.demoMode && data.password.length >= 12) {
          const passwordHash = await hashPassword(data.password);
          // Ignore only uniqueness races via SQL. Never assume our candidate won.
          await this.call("database::execute", { db: "primary",
            sql: "INSERT INTO users (id,email,tenant_id,password_hash,created_at) VALUES (?,?,?,?,?) ON CONFLICT(email) DO NOTHING",
            params: [randomUUID(), email, "t-demo", passwordHash, new Date(this.clock()).toISOString()] });
          user = await this.findUser(email);
        }
        const verified = await verifyPassword(data.password, user?.password_hash);
        if (!verified || !user || user.email !== email || !validIdentity(user.id) || !validIdentity(user.tenant_id))
          throw new AuthError("INVALID_CREDENTIALS");
        return await this.issueSession(user, email);
      } finally { this.logins--; }
    });
  }
  oauthBeginSignup(data: unknown): Promise<{ ok: true }> {
    return this.boundary(async () => {
      if (!this.signupEnabled || this.inviteSecret.length < 32 || !object(data) || typeof data.invitation !== "string"
        || typeof data.state !== "string" || !/^[A-Za-z0-9_-]{32,256}$/.test(data.state)
        || Object.keys(data).some(k => !["invitation", "state", "_caller_worker_id"].includes(k))) throw new AuthError("SIGNUP_DISABLED");
      const invitation = data.invitation, state = data.state;
      await this.mutate<PendingOAuth, void>(SCOPES.oauth, LIMITS.rateEntries, doc => {
        const now = this.clock(); this.prunePendingOAuth(doc, now);
        if (Object.keys(doc.entries).length >= LIMITS.rateEntries) throw new AuthError("AUTH_UNAVAILABLE");
        doc.entries[digest(state)] = { invitation, expires_at: now + 600_000 };
      });
      return { ok: true };
    });
  }
  oauthSignup(data: unknown): Promise<Session & { session_id: string }> {
    return this.boundary(async () => {
      if (!this.signupEnabled || this.inviteSecret.length < 32 || !object(data) || data.provider !== "github"
        || !validIdentity(data.subject) || data.email_verified !== true || typeof data.state !== "string"
        || !/^[A-Za-z0-9_-]{32,256}$/.test(data.state) || Object.keys(data).some(k => !["provider", "subject", "email", "email_verified", "state", "_caller_worker_id"].includes(k))) throw new AuthError("INVALID_SIGNUP");
      const email = normalizeEmail(data.email);
      if (!email) throw new AuthError("INVALID_SIGNUP");
      const state = data.state;
      let pending: PendingOAuth | undefined;
      await this.mutate<PendingOAuth, void>(SCOPES.oauth, LIMITS.rateEntries, doc => {
        const now = this.clock(); this.prunePendingOAuth(doc, now);
        pending = doc.entries[digest(state)]; delete doc.entries[digest(state)];
      });
      const nonce = invitationNonce(pending?.invitation, email, this.inviteSecret, this.clock());
      if (!nonce) throw new AuthError("INVITE_INVALID");
      const passwordHash = await hashPassword(randomBytes(32).toString("hex"));
      let transaction_id: string | undefined;
      try {
        const begun = await this.call("database::beginTransaction", { db: "primary", isolation: "serializable", timeout_ms: 15000 });
        if (!object(begun) || !object(begun.transaction) || typeof begun.transaction.id !== "string") throw new AuthError("AUTH_UNAVAILABLE");
        transaction_id = begun.transaction.id;
        const redeemed = await this.call("database::transactionExecute", { transaction_id, sql: "INSERT INTO used_invitations (nonce,email,used_at) VALUES (?,?,?) ON CONFLICT(nonce) DO NOTHING RETURNING nonce", params: [nonce, email, new Date(this.clock()).toISOString()] });
        if (!object(redeemed) || !Array.isArray(redeemed.returned_rows) || redeemed.returned_rows.length !== 1) throw new AuthError("INVITE_INVALID");
        const tenant = randomUUID(), user_id = randomUUID(), now = new Date(this.clock()).toISOString();
        await this.call("database::transactionExecute", { transaction_id, sql: "INSERT INTO tenants (id,name) VALUES (?,?)", params: [tenant, "Personal workspace"] });
        const inserted = await this.call("database::transactionExecute", { transaction_id, sql: "INSERT INTO users (id,email,tenant_id,password_hash,created_at) VALUES (?,?,?,?,?) ON CONFLICT(email) DO NOTHING RETURNING id", params: [user_id, email, tenant, passwordHash, now] });
        if (!object(inserted) || !Array.isArray(inserted.returned_rows)) throw new AuthError("AUTH_UNAVAILABLE");
        if (inserted.returned_rows.length === 0) throw new AuthError("ACCOUNT_EXISTS");
        const linked = await this.call("database::transactionExecute", { transaction_id, sql: "INSERT INTO oauth_identities (provider,subject,user_id,email,created_at,last_login_at) VALUES (?,?,?,?,?,?) ON CONFLICT(provider,subject) DO NOTHING RETURNING subject", params: ["github", data.subject, user_id, email, now, now] });
        if (!object(linked) || !Array.isArray(linked.returned_rows) || linked.returned_rows.length !== 1) throw new AuthError("ACCOUNT_EXISTS");
        await this.call("database::commitTransaction", { transaction_id }); transaction_id = undefined;
        return this.issueSession({ id: user_id, tenant_id: tenant }, email);
      } finally { if (transaction_id) try { await this.call("database::rollbackTransaction", { transaction_id }); } catch { /* expired */ } }
    });
  }
  oauthLink(data: unknown): Promise<{ ok: true }> {
    return this.boundary(async () => {
      if (!object(data) || data.provider !== "github" || !validIdentity(data.subject) || data.email_verified !== true
        || Object.keys(data).some(k => !["session_id", "provider", "subject", "email", "email_verified", "_caller_worker_id"].includes(k)))
        throw new AuthError("INVALID_CREDENTIALS");
      const email = normalizeEmail(data.email);
      if (!email) throw new AuthError("INVALID_CREDENTIALS");
      const actor = await this.verify({ session_id: data.session_id });
      if (actor.email !== email) throw new AuthError("INVALID_CREDENTIALS");
      const now = new Date(this.clock()).toISOString();
      const inserted = await this.call("database::execute", { db: "primary",
        sql: "INSERT INTO oauth_identities (provider,subject,user_id,email,created_at,last_login_at) VALUES (?,?,?,?,?,?) ON CONFLICT(provider,subject) DO NOTHING RETURNING subject",
        params: ["github", data.subject, actor.user_id, email, now, now], timeout_ms: 5000 });
      if (!object(inserted) || !Array.isArray(inserted.returned_rows) || inserted.returned_rows.length !== 1)
        throw new AuthError("INVALID_CREDENTIALS");
      return { ok: true };
    });
  }
  oauthLinkStatus(data: unknown): Promise<{ linked: boolean }> {
    return this.boundary(async () => {
      const actor = await this.verify(data);
      const result = await this.call("database::query", { db: "primary",
        sql: "SELECT subject FROM oauth_identities WHERE provider=? AND user_id=? LIMIT 1",
        params: ["github", actor.user_id], timeout_ms: 5000 });
      if (!object(result) || !Array.isArray(result.rows) || result.rows.length > 1) throw new AuthError("AUTH_UNAVAILABLE");
      return { linked: result.rows.length === 1 };
    });
  }
  oauthLogin(data: unknown): Promise<Session & { session_id: string }> {
    return this.boundary(async () => {
      if (!object(data) || data.provider !== "github" || !validIdentity(data.subject)
        || data.email_verified !== true || Object.keys(data).some(k => !["provider", "subject", "email", "email_verified", "_caller_worker_id"].includes(k)))
        throw new AuthError("INVALID_CREDENTIALS");
      const email = normalizeEmail(data.email);
      if (!email) throw new AuthError("INVALID_CREDENTIALS");
      const result = await this.call("database::query", { db: "primary",
        sql: "SELECT u.id,u.email,u.tenant_id FROM oauth_identities oi JOIN users u ON u.id=oi.user_id WHERE oi.provider=? AND oi.subject=? LIMIT 1",
        params: ["github", data.subject], timeout_ms: 5000 });
      if (!object(result) || !Array.isArray(result.rows) || result.rows.length > 1 || !object(result.rows[0]))
        throw new AuthError("INVALID_CREDENTIALS");
      const user = result.rows[0];
      if (user.email !== email) {
        // Never infer an account link from a matching email. A changed provider
        // email must be resolved through an explicit future linking workflow.
        throw new AuthError("INVALID_CREDENTIALS");
      }
      await this.call("database::execute", { db: "primary",
        sql: "UPDATE oauth_identities SET last_login_at=? WHERE provider=? AND subject=?",
        params: [new Date(this.clock()).toISOString(), "github", data.subject], timeout_ms: 5000 });
      return this.issueSession(user, email);
    });
  }
  verify(data: unknown): Promise<Session> {
    return this.boundary(async () => {
      const id = sessionInput(data);
      const raw = await this.call(this.state.get, { scope: SCOPES.sessions, key: STATE_KEY });
      const doc = document<Session>(raw, LIMITS.sessions);
      const session = doc.entries[digest(id)];
      if (!validSession(session, this.clock())) throw new AuthError("SESSION_EXPIRED");
      // Explicit projection: corrupted/extra stored fields can never escape.
      return { user_id: session.user_id, email: session.email, tenant_id: session.tenant_id,
        created_at: session.created_at, expires_at: session.expires_at };
    });
  }
  logout(data: unknown): Promise<{ ok: true }> {
    return this.boundary(async () => {
      const id = sessionInput(data);
      await this.mutate<Session, void>(SCOPES.sessions, LIMITS.sessions, doc => {
        this.pruneSessions(doc, this.clock());
        delete doc.entries[digest(id)];
      });
      return { ok: true };
    });
  }
  cleanup(): Promise<{ ok: true; removed_rates: number; removed_sessions: number }> {
    return this.boundary(async () => {
      const removed_rates = await this.mutate<Counter, number>(SCOPES.rates, LIMITS.rateEntries, doc => {
        const before = Object.keys(doc.entries).length;
        this.pruneRates(doc, this.clock());
        return before - Object.keys(doc.entries).length;
      });
      const removed_sessions = await this.mutate<Session, number>(SCOPES.sessions, LIMITS.sessions, doc => {
        const before = Object.keys(doc.entries).length;
        this.pruneSessions(doc, this.clock());
        return before - Object.keys(doc.entries).length;
      });
      return { ok: true, removed_rates, removed_sessions };
    });
  }
}
