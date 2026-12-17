import { createHash, randomUUID } from 'node:crypto';

export type Call = (id: string, payload: Record<string, unknown>) => Promise<any>;
type Row = Record<string, any>;
export class DomainError extends Error {
  constructor(public code: string, message: string, public retryable = false) { super(message); }
}
export const invalid = (message: string): never => { throw new DomainError('INVALID_ARGUMENT', message); };
export function object(value: unknown, allowed: string[]): Row {
  if (!value || typeof value !== 'object' || Array.isArray(value)) invalid('Expected an object');
  const data = value as Row;
  if (Object.keys(data).some(k => !allowed.includes(k))) invalid('Unexpected field');
  return data;
}
export function text(value: unknown, name: string, max = 128): string {
  if (typeof value !== 'string' || !value.trim() || value.length > max) invalid(`Invalid ${name}`);
  return value as string;
}
export function integer(value: unknown, name: string, min: number, max = Number.MAX_SAFE_INTEGER): number {
  if (!Number.isSafeInteger(value) || (value as number) < min || (value as number) > max) invalid(`Invalid ${name}`);
  return value as number;
}
export async function guarded(work: () => Promise<any>) {
  try { return await work(); } catch (error) {
    const e = error instanceof DomainError ? error : new DomainError('UNAVAILABLE', 'Operation unavailable; retry with the same command key', true);
    return { ok: false, error: { code: e.code, message: e.message, retryable: e.retryable } };
  }
}
function task(row: Row) {
  return { id: row.id, tenant_id: row.tenant_id, title: row.title, done: row.done === 1,
    version: row.version, created_at: row.created_at, updated_at: row.updated_at };
}
function encode(value: unknown) { return Buffer.from(JSON.stringify(value)).toString('base64url'); }
function decode(value: unknown): Row {
  text(value, 'cursor', 2048);
  try { return object(JSON.parse(Buffer.from(value as string, 'base64url').toString()), ['v','tenant','q','status','created_at','id']); }
  catch { return invalid('Invalid cursor'); }
}

export class Tasks {
  constructor(private call: Call, private postgres = false) {}
  private async db(id: string, payload: Row) {
    if (this.postgres && typeof payload.sql === 'string') {
      let index = 0;
      // All SQL templates below are static; user data only enters through params.
      payload = { ...payload, sql: payload.sql.replace(/\?/g, () => `$${++index}`) };
    }
    const result = await this.call(`database::${id}`, payload);
    if (!result || result.ok === false || result.error) throw new Error('Database operation failed');
    return result;
  }
  private async actor(session: unknown) {
    text(session, 'session_id', 512);
    let actor: Row;
    try { actor = await this.call('auth::verify', { session_id: session }); }
    catch { throw new DomainError('UNAUTHENTICATED', 'A valid session is required'); }
    if (!actor || actor.ok === false || typeof actor.tenant_id !== 'string' || !actor.tenant_id || typeof actor.user_id !== 'string' || !actor.user_id)
      throw new DomainError('UNAUTHENTICATED', 'A valid session is required');
    return { tenant_id: actor.tenant_id, user_id: actor.user_id };
  }
  private async transaction<T>(work: (query: (sql: string, params?: unknown[]) => Promise<Row[]>, execute: (sql: string, params?: unknown[]) => Promise<Row[]>) => Promise<T>, write = false): Promise<T> {
    // The writer locks the singleton before reading. In Postgres READ COMMITTED
    // sees the prior writer's commit after waiting; list still needs a snapshot.
    const isolation = this.postgres && write ? 'read_committed' : 'serializable';
    const begun = await this.db('beginTransaction', { db: 'primary', isolation, timeout_ms: 15000 });
    // beginTransaction returns { transaction: { id, expires_at } }; the old transaction_id field never existed.
    const transaction_id = begun?.transaction?.id;
    if (typeof transaction_id !== 'string') throw new Error('Invalid transaction handle');
    const query = async (sql: string, params: unknown[] = []) => (await this.db('transactionQuery', { transaction_id, sql, params })).rows as Row[];
    const execute = async (sql: string, params: unknown[] = []) => (await this.db('transactionExecute', { transaction_id, sql, params })).returned_rows as Row[];
    try {
      const result = await work(query, execute);
      await this.db('commitTransaction', { transaction_id });
      return result;
    } catch (error) {
      // A lost commit acknowledgement is ambiguous. Never invent a new command key.
      try { await this.db('rollbackTransaction', { transaction_id }); } catch { /* expired/already committed */ }
      throw error;
    }
  }
  async mutate(kind: 'create' | 'update' | 'delete', input: unknown) {
    return guarded(async () => {
      // The engine stamps every invocation with the caller's worker id (see auth commit 0373b58).
      const data = object(input, kind === 'create' ? ['session_id','title','idempotency_key','_caller_worker_id'] : ['session_id','task_id','expected_version','command_id', ...(kind === 'update' ? ['done'] : []), '_caller_worker_id']);
      const actor = await this.actor(data.session_id);
      const key = text(kind === 'create' ? data.idempotency_key : data.command_id, 'command key');
      const title = kind === 'create' ? text(data.title, 'title', 200).trim() : undefined;
      const taskId = kind !== 'create' ? text(data.task_id, 'task_id') : undefined;
      const version = kind !== 'create' ? integer(data.expected_version, 'expected_version', 1, Number.MAX_SAFE_INTEGER - 1) : undefined;
      if (kind === 'update' && typeof data.done !== 'boolean') invalid('done must be boolean');
      const fingerprint = createHash('sha256').update(JSON.stringify({ kind, title, taskId, version, done: kind === 'update' ? data.done : undefined })).digest('hex');
      return this.transaction(async (query, execute) => {
        // Acquire the writer lock BEFORE reading; serializes command lookup + CAS + event sequence.
        await execute('UPDATE domain_write_lock SET token = token WHERE id = 1');
        const prior = (await query('SELECT fingerprint, response_json FROM task_commands WHERE tenant_id = ? AND actor_user_id = ? AND command_id = ?', [actor.tenant_id, actor.user_id, key]))[0];
        if (prior) {
          if (prior.fingerprint !== fingerprint) throw new DomainError('IDEMPOTENCY_CONFLICT', 'Command key already used for a different request');
          return JSON.parse(prior.response_json);
        }
        const now = new Date().toISOString();
        let row: Row | undefined;
        if (kind === 'create') {
          // Old pre-migration keys lack actor and request fingerprints; never adopt them silently.
          const legacy = (await query('SELECT id FROM tasks WHERE tenant_id = ? AND idempotency_key = ?', [actor.tenant_id, key]))[0];
          if (legacy) throw new DomainError('IDEMPOTENCY_CONFLICT', 'Legacy command key cannot be replayed');
          row = (await execute('INSERT INTO tasks (id,tenant_id,title,done,idempotency_key,created_at,updated_at,version) VALUES (?,?,?,0,NULL,?,?,1) RETURNING *', [randomUUID(),actor.tenant_id,title,now,now]))[0];
        } else {
          const previous = (await query('SELECT * FROM tasks WHERE tenant_id = ? AND id = ?', [actor.tenant_id, taskId]))[0];
          if (!previous) throw new DomainError('NOT_FOUND', 'Task not found');
          if (previous.version !== version) throw new DomainError('VERSION_CONFLICT', 'Task changed; reload before issuing a new command');
          if (kind === 'update') row = (await execute('UPDATE tasks SET done = ?, version = version + 1, updated_at = ? WHERE tenant_id = ? AND id = ? AND version = ? RETURNING *', [data.done ? 1 : 0, now, actor.tenant_id, taskId, version]))[0];
          else {
            row = (await execute('DELETE FROM tasks WHERE tenant_id = ? AND id = ? AND version = ? RETURNING *', [actor.tenant_id,taskId,version]))[0];
            if (row) row = { ...row, version: row.version + 1, updated_at: now };
          }
        }
        if (!row) throw new DomainError('VERSION_CONFLICT', 'Task changed; reload before issuing a new command');
        const shaped = task(row);
        const eventId = randomUUID();
        const action = kind === 'create' ? 'created' : kind === 'update' ? 'updated' : 'deleted';
        const event = { event_id: eventId, tenant_id: actor.tenant_id, actor_user_id: actor.user_id, action, task: shaped, created_at: now };
        const outbox = (await execute('INSERT INTO task_outbox (event_id,tenant_id,actor_user_id,action,task_id,task_version,payload_json,created_at) VALUES (?,?,?,?,?,?,?,?) RETURNING seq', [eventId,actor.tenant_id,actor.user_id,action,row.id,row.version,JSON.stringify(event),now]))[0];
        const seq = outbox?.seq;
        if (!/^[1-9][0-9]*$/.test(String(seq)) || !Number.isSafeInteger(Number(seq))) throw new Error('Invalid event sequence');
        await execute('INSERT INTO task_outbox_delivery (event_id,next_attempt_at) VALUES (?,?)', [eventId,now]);
        const response = { ok: true, task: shaped, event_id: eventId, event_cursor: String(seq) };
        await execute('INSERT INTO task_commands (tenant_id,actor_user_id,command_id,fingerprint,response_json,created_at) VALUES (?,?,?,?,?,?)', [actor.tenant_id,actor.user_id,key,fingerprint,JSON.stringify(response),now]);
        return response;
      }, true);
    });
  }
  async list(input: unknown) {
    return guarded(async () => {
      const data = object(input, ['session_id','q','status','limit','cursor','_caller_worker_id']);
      const actor = await this.actor(data.session_id);
      const q = data.q ?? '';
      if (typeof q !== 'string' || q.length > 200) invalid('Invalid q');
      const status = data.status ?? 'all';
      if (!['all','open','done'].includes(status)) invalid('Invalid status');
      const limit = integer(data.limit ?? 50, 'limit', 1, 200);
      let cursor: Row | undefined;
      if (data.cursor !== undefined && data.cursor !== null) {
        cursor = decode(data.cursor);
        if (cursor.v !== 1 || cursor.tenant !== actor.tenant_id || cursor.q !== q || cursor.status !== status) invalid('Cursor does not match this list');
        text(cursor.created_at, 'cursor timestamp', 64); text(cursor.id, 'cursor id');
      }
      return this.transaction(async query => {
        const filter = this.postgres ? 'tenant_id = ? AND strpos(lower(title), lower(?)) > 0' : 'tenant_id = ? AND instr(lower(title), lower(?)) > 0';
        const countsRow = (await query(`SELECT count(*) AS total, coalesce(sum(CASE WHEN done = 0 THEN 1 ELSE 0 END),0) AS open, coalesce(sum(CASE WHEN done = 1 THEN 1 ELSE 0 END),0) AS done FROM tasks WHERE ${filter}`, [actor.tenant_id,q]))[0];
        let where = filter;
        const params: unknown[] = [actor.tenant_id,q];
        if (status !== 'all') { where += ' AND done = ?'; params.push(status === 'done' ? 1 : 0); }
        if (cursor) { where += ' AND (created_at < ? OR (created_at = ? AND id < ?))'; params.push(cursor.created_at,cursor.created_at,cursor.id); }
        const rows = await query(`SELECT * FROM tasks WHERE ${where} ORDER BY created_at DESC,id DESC LIMIT ?`, [...params,limit + 1]);
        const page = rows.slice(0,limit);
        const last = page.at(-1);
        return { ok: true, tasks: page.map(task), counts: { total: Number(countsRow.total), open: Number(countsRow.open), done: Number(countsRow.done) }, next_cursor: rows.length > limit && last ? encode({ v:1, tenant:actor.tenant_id,q,status,created_at:last.created_at,id:last.id }) : null };
      });
    });
  }
  async events(input: unknown) {
    return guarded(async () => {
      const data = object(input, ['session_id','after','limit','_caller_worker_id']);
      const actor = await this.actor(data.session_id);
      const after = data.after ?? '0';
      if (typeof after !== 'string' || !/^(0|[1-9][0-9]{0,15})$/.test(after) || !Number.isSafeInteger(Number(after))) invalid('Invalid after');
      const limit = integer(data.limit ?? 100, 'limit', 1, 200);
      const res = await this.db('query', { db:'primary', sql:'SELECT seq,payload_json FROM task_outbox WHERE tenant_id = ? AND seq > ? ORDER BY seq LIMIT ?', params:[actor.tenant_id,Number(after),limit + 1] });
      const rows = res.rows.slice(0,limit) as Row[];
      return { ok:true, events:rows.map(r => ({ ...JSON.parse(r.payload_json), cursor:String(r.seq) })), next_cursor: rows.length ? String(rows.at(-1)!.seq) : after, has_more:res.rows.length > limit };
    });
  }
  async dispatch() {
    // Claim a bounded batch using a lease. A publish receipt is NOT an audit acknowledgement.
    const now = new Date().toISOString();
    const lease = new Date(Date.now() + 60000).toISOString();
    const res = await this.db('execute', { db:'primary', sql:'UPDATE task_outbox_delivery SET next_attempt_at = ?, attempts = attempts + 1 WHERE event_id IN (SELECT event_id FROM task_outbox_delivery WHERE acknowledged_at IS NULL AND next_attempt_at <= ? ORDER BY next_attempt_at,event_id LIMIT 50) AND acknowledged_at IS NULL AND next_attempt_at <= ? RETURNING event_id', params:[lease,now,now] });
    let published = 0;
    // At most five publications in flight; 50 claims per invocation, no forever loop.
    for (let offset = 0; offset < res.returned_rows.length; offset += 5) {
      await Promise.all(res.returned_rows.slice(offset,offset + 5).map(async (row: Row) => {
        try {
          const receipt = await this.call('iii::durable::publish', { topic:'task-audit-v1', data:{ event_id:row.event_id } });
          if (receipt?.ok === false || receipt?.error) throw new Error('Publish rejected');
          published++;
        } catch { /* Keep unacknowledged; scheduled recovery retries after the lease. */ }
      }));
    }
    return { ok:true, claimed:res.returned_rows.length, published };
  }
}
