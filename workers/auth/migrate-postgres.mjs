// iii Cloud release command. Run with a direct Postgres connection, not a
// transaction pooler. This intentionally does not import data from SQLite.
import { createHash, randomBytes, randomUUID, scryptSync } from 'node:crypto';
import { readdir, readFile } from 'node:fs/promises';
import pg from 'pg';

const connectionString = process.env.TASKFLOW_POSTGRES_URL;
if (!connectionString || !/^postgres(?:ql)?:\/\//.test(connectionString)) {
  console.error('Set TASKFLOW_POSTGRES_URL to the direct connection for the primary database.');
  process.exit(1);
}
const folder = new URL('./migrations/postgres/', import.meta.url);
const files = (await readdir(folder)).filter(name => /^\d{3}_[a-z0-9_]+\.sql$/.test(name)).sort();
const client = new pg.Client({ connectionString, connectionTimeoutMillis: 10000 });
let phase = 'connect to Postgres';
try {
  await client.connect();
  phase = 'apply PostgreSQL migrations';
  await client.query('BEGIN');
  await client.query("SET LOCAL lock_timeout = '15s'");
  await client.query("SET LOCAL statement_timeout = '30s'");
  await client.query("SELECT pg_advisory_xact_lock(hashtext('taskflow-schema-v1'))");
  await client.query('CREATE TABLE IF NOT EXISTS taskflow_schema_migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL)');
  const applied = new Map((await client.query('SELECT name, sha256 FROM taskflow_schema_migrations')).rows.map(row => [row.name, row.sha256]));
  if (!files.length || [...applied.keys()].some(name => !files.includes(name))) throw new Error('incompatible schema version');
  for (const name of files) {
    const sql = await readFile(new URL(name, folder), 'utf8');
    const hash = createHash('sha256').update(sql).digest('hex');
    if (applied.has(name)) {
      if (applied.get(name) !== hash) throw new Error('migration checksum changed');
    } else {
      await client.query(sql);
      await client.query('INSERT INTO taskflow_schema_migrations (name, sha256) VALUES ($1,$2)', [name, hash]);
    }
  }
  phase = 'provision first account';
  const exists = (await client.query('SELECT 1 FROM users LIMIT 1')).rowCount > 0;
  if (!exists) {
    const email = process.env.TASKFLOW_ADMIN_EMAIL?.trim().toLowerCase() || '';
    const password = process.env.TASKFLOW_ADMIN_PASSWORD || '';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 254 ||
        password.length < 16 || Buffer.byteLength(password) > 1024) {
      phase = 'provision first account (set a valid TASKFLOW_ADMIN_EMAIL and TASKFLOW_ADMIN_PASSWORD of at least 16 characters, at most 1024 bytes)';
      throw new Error('invalid bootstrap credentials');
    }
    const tenant = randomUUID();
    const salt = randomBytes(16);
    const hash = scryptSync(password, salt, 64, { N: 16384, r: 8, p: 1 });
    const encoded = `scrypt$16384$8$1$${salt.toString('hex')}$${hash.toString('hex')}`;
    await client.query('INSERT INTO tenants (id,name) VALUES ($1,$2)', [tenant, 'Personal workspace']);
    await client.query('INSERT INTO users (id,email,tenant_id,password_hash,created_at) VALUES ($1,$2,$3,$4,$5)',
      [randomUUID(), email, tenant, encoded, new Date().toISOString()]);
  }
  phase = 'commit PostgreSQL release transaction';
  await client.query('COMMIT');
  console.info('TaskFlow PostgreSQL schema ready.');
} catch (error) {
  const sqlstate = /^[0-9A-Z]{5}$/.test(error?.code || '') ? ` (SQLSTATE ${error.code})` : '';
  console.error(`Could not ${phase}${sqlstate}. No connection string or credentials logged.`);
  process.exitCode = 1;
} finally {
  // Closing any uncommitted connection rolls back the release transaction.
  await client.end().catch(() => {});
}
