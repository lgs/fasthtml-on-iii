export type Call = (id: string, payload: Record<string, unknown>) => Promise<any>;
class AuditError extends Error {
  constructor(public code: string, message: string, public retryable = false) { super(message); }
}
function input(value: unknown, allowed: string[]): Record<string, any> {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(k => !allowed.includes(k))) throw new AuditError('INVALID_ARGUMENT','Invalid request');
  return value as Record<string, any>;
}
function text(value: unknown, max = 128): string {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new AuditError('INVALID_ARGUMENT','Invalid string');
  return value;
}
export class Audit {
  constructor(private call: Call, private postgres = false) {}
  private bind(sql: string) {
    let index = 0;
    return this.postgres ? sql.replace(/\?/g, () => `$${++index}`) : sql;
  }
  private async db(id: string, payload: Record<string, unknown>) {
    if (typeof payload.sql === 'string') payload = { ...payload, sql: this.bind(payload.sql) };
    const res = await this.call(`database::${id}`, payload);
    if (!res || res.ok === false || res.error) throw new Error('Database operation failed');
    return res;
  }
  async record(value: unknown) {
    // Queue errors must reject, not return {ok:false}, so delivery is retried.
    const data = input(value, ['event_id','_caller_worker_id']);
    const id = text(data.event_id);
    const now = new Date().toISOString();
    await this.db('transaction', { db:'primary', isolation:this.postgres ? 'read_committed' : 'serializable', statements:[
      { sql:'INSERT INTO audit_log (id,tenant_id,action,task_id,payload_json,created_at,actor_user_id,event_seq) SELECT event_id,tenant_id,action,task_id,payload_json,created_at,actor_user_id,seq FROM task_outbox WHERE event_id = ? ON CONFLICT(id) DO NOTHING', params:[id] },
      { sql:'UPDATE task_outbox_delivery SET acknowledged_at = coalesce(acknowledged_at, ?) WHERE event_id = ? AND EXISTS (SELECT 1 FROM task_outbox o JOIN audit_log a ON a.id = o.event_id AND a.event_seq = o.seq AND a.tenant_id = o.tenant_id AND a.actor_user_id = o.actor_user_id AND a.payload_json = o.payload_json AND a.action = o.action AND a.task_id = o.task_id AND a.created_at = o.created_at WHERE o.event_id = task_outbox_delivery.event_id)', params:[now,id] },
    ].map(stmt => ({ ...stmt, sql: this.bind(stmt.sql) })) });
    const checked = await this.db('query', { db:'primary', sql:'SELECT acknowledged_at FROM task_outbox_delivery WHERE event_id = ?', params:[id] });
    if (!checked.rows?.[0]?.acknowledged_at) throw new Error('AUDIT_EVENT_NOT_ACKNOWLEDGED');
    return { ok:true, event_id:id };
  }
  async list(value: unknown) {
    try {
      const data = input(value, ['session_id','limit','cursor','_caller_worker_id']);
      const session_id = text(data.session_id,512);
      let actor: any;
      try { actor = await this.call('auth::verify', { session_id }); }
      catch { throw new AuditError('UNAUTHENTICATED','A valid session is required'); }
      if (!actor || actor.ok === false || typeof actor.tenant_id !== 'string' || !actor.tenant_id || typeof actor.user_id !== 'string' || !actor.user_id) throw new AuditError('UNAUTHENTICATED','A valid session is required');
      const limit = data.limit ?? 100;
      if (!Number.isSafeInteger(limit) || limit < 1 || limit > 200) throw new AuditError('INVALID_ARGUMENT','limit must be 1..200');
      let where = 'tenant_id = ?';
      const params: unknown[] = [actor.tenant_id];
      if (data.cursor !== undefined && data.cursor !== null) {
        let c: any;
        try { c = input(JSON.parse(Buffer.from(text(data.cursor,2048),'base64url').toString()), ['v','tenant','created_at','id']); }
        catch { throw new AuditError('INVALID_ARGUMENT','Invalid cursor'); }
        if (c.v !== 1 || c.tenant !== actor.tenant_id) throw new AuditError('INVALID_ARGUMENT','Cursor tenant mismatch');
        text(c.created_at,64); text(c.id);
        where += ' AND (created_at < ? OR (created_at = ? AND id < ?))'; params.push(c.created_at,c.created_at,c.id);
      }
      const res = await this.db('query',{ db:'primary',sql:`SELECT * FROM audit_log WHERE ${where} ORDER BY created_at DESC,id DESC LIMIT ?`,params:[...params,limit+1] });
      const events = res.rows.slice(0,limit).map((row: Record<string, unknown>) => {
        if (!this.postgres || row.event_seq === null) return row;
        const seq = Number(row.event_seq);
        if (!Number.isSafeInteger(seq) || seq < 1) throw new Error('Invalid audit event sequence');
        return { ...row, event_seq: seq };
      });
      const last = events.at(-1);
      return { ok:true, events, next_cursor:res.rows.length > limit && last ? Buffer.from(JSON.stringify({v:1,tenant:actor.tenant_id,created_at:last.created_at,id:last.id})).toString('base64url') : null };
    } catch (error) {
      const e = error instanceof AuditError ? error : new AuditError('UNAVAILABLE','Audit history unavailable',true);
      return { ok:false,error:{code:e.code,message:e.message,retryable:e.retryable} };
    }
  }
}
