import { createHash, randomUUID } from "node:crypto";
import { readdir, readFile } from "node:fs/promises";
import { hashPassword, normalizeEmail, object, validPassword, type Call } from "./service.js";

/** Apply the same checksummed schema as the direct release command through the
 * managed database worker. No database URL or raw administrator password crosses
 * the engine boundary. An advisory transaction lock serializes all releases. */
export async function initializePostgres(call: Call, env: NodeJS.ProcessEnv = process.env): Promise<void> {
  const folder = new URL("../migrations/postgres/", import.meta.url);
  const files = (await readdir(folder)).filter(name => /^\d{3}_[a-z0-9_]+\.sql$/.test(name)).sort();
  if (!files.length) throw new Error("No PostgreSQL migrations found");
  const begun = await call("database::beginTransaction", { db: "primary", isolation: "read_committed", timeout_ms: 30000 });
  if (!object(begun) || !object(begun.transaction) || typeof begun.transaction.id !== "string")
    throw new Error("Could not begin PostgreSQL schema transaction");
  const transaction_id = begun.transaction.id;
  const execute = (sql: string, params: unknown[] = []) => call("database::transactionExecute", { transaction_id, sql, params });
  const query = async (sql: string, params: unknown[] = []) => {
    const result = await call("database::transactionQuery", { transaction_id, sql, params });
    if (!object(result) || !Array.isArray(result.rows)) throw new Error("Invalid PostgreSQL schema query result");
    return result.rows;
  };
  let committed = false;
  try {
    await execute("SET LOCAL lock_timeout = '4s'");
    await execute("SET LOCAL statement_timeout = '4s'");
    await query("SELECT 1 AS locked FROM pg_advisory_xact_lock(hashtext('taskflow-schema-v1'))");
    await execute("CREATE TABLE IF NOT EXISTS taskflow_schema_migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL)");
    const applied = new Map((await query("SELECT name, sha256 FROM taskflow_schema_migrations")).map(row => [row.name, row.sha256]));
    if ([...applied.keys()].some(name => !files.includes(name))) throw new Error("Incompatible PostgreSQL schema version");
    for (const name of files) {
      const sql = await readFile(new URL(name, folder), "utf8");
      const hash = createHash("sha256").update(sql).digest("hex");
      if (applied.has(name)) {
        if (applied.get(name) !== hash) throw new Error("PostgreSQL migration checksum changed");
        continue;
      }
      // PostgreSQL's extended protocol accepts one statement; a DO block keeps
      // trusted, versioned SQL intact, including dollar-quoted function bodies.
      if (sql.includes("$taskflow_migration$")) throw new Error("Reserved migration delimiter");
      await execute(`DO $taskflow_migration$ BEGIN\n${sql}\nEND; $taskflow_migration$`);
      await execute("INSERT INTO taskflow_schema_migrations (name, sha256) VALUES ($1,$2)", [name, hash]);
    }
    if (!(await query("SELECT 1 AS present FROM users LIMIT 1")).length) {
      const email = normalizeEmail(env.TASKFLOW_ADMIN_EMAIL);
      const password = env.TASKFLOW_ADMIN_PASSWORD;
      if (!email || !validPassword(password) || password.length < 16)
        throw new Error("Set TASKFLOW_ADMIN_EMAIL and TASKFLOW_ADMIN_PASSWORD (at least 16 characters) for the first account");
      const tenant = randomUUID();
      const passwordHash = await hashPassword(password);
      await execute("INSERT INTO tenants (id,name) VALUES ($1,$2)", [tenant, "Personal workspace"]);
      await execute("INSERT INTO users (id,email,tenant_id,password_hash,created_at) VALUES ($1,$2,$3,$4,$5)",
        [randomUUID(), email, tenant, passwordHash, new Date().toISOString()]);
    }
    await call("database::commitTransaction", { transaction_id });
    committed = true;
  } finally {
    if (!committed) await call("database::rollbackTransaction", { transaction_id }).catch(() => {});
  }
}
