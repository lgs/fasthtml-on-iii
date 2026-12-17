import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import test from 'node:test';
import { Audit } from '../../workers/audit/src/domain.ts';
import { AuthService, withPostgresBindings } from '../../workers/auth/src/service.ts';
import { Tasks } from '../../workers/tasks/src/domain.ts';
import { initializePostgres } from '../../workers/auth/src/postgres-bootstrap.ts';

const databaseUrl = process.env.TASKFLOW_TEST_POSTGRES_URL;
const password = 'isolated-test-password';
const email = 'admin@example.test';
const { Pool } = createRequire(new URL('../../workers/auth/package.json', import.meta.url))('pg');

test('PostgreSQL release, login, concurrent commands, queue leases and audit projection', { skip: !databaseUrl }, async () => {
  const pool = new Pool({ connectionString: databaseUrl });
  const handles = new Map<string, any>();
  const state = new Map<string, unknown>();
  const published: string[] = [];
  const release = (adminPassword?: string) => spawnSync(process.execPath, ['workers/auth/migrate-postgres.mjs'], {
    env: { ...process.env, TASKFLOW_POSTGRES_URL: databaseUrl, TASKFLOW_ADMIN_EMAIL: email,
      TASKFLOW_ADMIN_PASSWORD: adminPassword || '' },
    encoding: 'utf8',
  });
  // Exercise driver-native numbered parameters and bigint string results against
  // a real PostgreSQL server. The iii call transport itself is emulated here.
  const run = async (connection: any, sql: string, params = []) => {
    const response = await connection.query(sql, params);
    return { rows: response.rows, returned_rows: response.rows, affected_rows: response.rowCount };
  };
  const call = async (name: string, payload: any): Promise<any> => {
    if (name === 'auth::verify') return auth.verify(payload);
    if (name === 'iii::durable::publish') { published.push(payload.data.event_id); return {}; }
    const key = `${payload.scope}/${payload.key}`;
    if (name === 'state:get') return structuredClone(state.get(key) ?? null);
    if (name === 'state:cas') {
      assert.deepEqual(payload.expected ?? null, state.get(key) ?? null);
      state.set(key, structuredClone(payload.value));
      return { swapped: true };
    }
    if (!payload.transaction_id) assert.equal(payload.db, 'primary');
    if (name === 'database::beginTransaction') {
      const client = await pool.connect();
      const id = randomUUID();
      handles.set(id, client);
      await client.query(payload.isolation === 'read_committed' ? 'BEGIN ISOLATION LEVEL READ COMMITTED' : 'BEGIN ISOLATION LEVEL SERIALIZABLE');
      return { transaction: { id } };
    }
    if (name === 'database::commitTransaction' || name === 'database::rollbackTransaction') {
      const client = handles.get(payload.transaction_id);
      try { await client.query(name === 'database::commitTransaction' ? 'COMMIT' : 'ROLLBACK'); }
      finally { handles.delete(payload.transaction_id); client.release(); }
      return {};
    }
    if (name === 'database::transaction') {
      const client = await pool.connect();
      try {
        await client.query('BEGIN');
        for (const statement of payload.statements) await run(client, statement.sql, statement.params);
        await client.query('COMMIT');
        return {};
      } catch (error) { await client.query('ROLLBACK'); throw error; }
      finally { client.release(); }
    }
    return run(payload.transaction_id ? handles.get(payload.transaction_id) : pool, payload.sql, payload.params);
  };
  const auth = new AuthService(withPostgresBindings(call), { get: 'state:get', cas: 'state:cas' }, false);
  const tasks = new Tasks(call, true);
  const audit = new Audit(call, true);
  try {
    assert.equal(release().status, 1, 'first release requires credentials');
    const schema = await pool.query("SELECT to_regclass('users') AS users");
    assert.equal(schema.rows[0].users, null, 'failed bootstrap rolls back DDL');
    await assert.rejects(initializePostgres(call, { TASKFLOW_ADMIN_EMAIL: email }), /first account/);
    assert.equal((await pool.query("SELECT to_regclass('users') AS users")).rows[0].users, null);
    await initializePostgres(call, { TASKFLOW_ADMIN_EMAIL: email, TASKFLOW_ADMIN_PASSWORD: password });
    await initializePostgres(call, {});
    const again = release('test-different-unused-password');
    assert.equal(again.status, 0, again.stderr);
    const login = await auth.login({ email, password, client_ip: '192.0.2.1' });
    const session_id = login.session_id;
    await auth.signup({ email: 'new@example.test', password, client_ip: '192.0.2.2' });
    const newcomer = await auth.login({ email: 'new@example.test', password });
    assert.notEqual(newcomer.tenant_id, login.tenant_id);
    const identity = { provider: 'github', subject: 'github-123', email: 'github@example.test', email_verified: true };
    const entry = async (data = identity) => {
      const state = randomUUID().replace(/-/g, '');
      await auth.oauthBeginSignup({ state });
      return { result: await auth.oauthSignup({ ...data, state }), state };
    };
    const first = await entry();
    assert.notEqual(first.result.tenant_id, login.tenant_id);
    assert.notEqual(first.result.tenant_id, newcomer.tenant_id);
    assert.equal((await entry()).result.user_id, first.result.user_id);
    await assert.rejects(auth.oauthSignup({ ...identity, state: first.state }), /INVALID_CREDENTIALS/);
    await assert.rejects(entry({ ...identity, subject: 'collision', email: 'new@example.test' }), /ACCOUNT_EXISTS/);
    await assert.rejects(entry({ ...identity, subject: 'wrong', email_verified: false }), /INVALID_SIGNUP/);
    await assert.rejects(auth.signup({ email: identity.email, password }), /ACCOUNT_EXISTS/);
    await auth.oauthLink({ ...identity, subject: 'linked-456', email: 'new@example.test', session_id: newcomer.session_id });
    assert.equal((await entry({ ...identity, subject:'linked-456', email:'new@example.test' })).result.user_id, newcomer.user_id);
    const create = { session_id, title: '100%_ literal', idempotency_key: 'command-1' };
    const [left, right] = await Promise.all([tasks.mutate('create', create), tasks.mutate('create', create)]);
    assert.equal(left.ok, true);
    assert.deepEqual(left, right);
    const listed = await tasks.list({ session_id, q: '%_' });
    assert.deepEqual(listed.counts, { total: 1, open: 1, done: 0 });
    const replay = await tasks.events({ session_id, after: '0' });
    assert.equal(replay.next_cursor, left.event_cursor);
    const claims = await Promise.all([tasks.dispatch(), tasks.dispatch()]);
    assert.equal(claims[0].claimed + claims[1].claimed, 1);
    assert.deepEqual(published, [left.event_id]);
    await audit.record({ event_id: left.event_id });
    await audit.record({ event_id: left.event_id });
    const history = await audit.list({ session_id });
    assert.equal(history.events.length, 1);
    assert.equal(history.events[0].event_seq, Number(left.event_cursor));
    await assert.rejects(pool.query('DELETE FROM audit_log'), /immutable TaskFlow history/);
    await assert.rejects(pool.query('TRUNCATE task_commands'), /immutable TaskFlow history/);
  } finally {
    for (const handle of handles.values()) handle.release(true);
    await pool.end();
  }
});
