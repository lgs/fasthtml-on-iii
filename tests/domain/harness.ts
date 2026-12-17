import { DatabaseSync } from 'node:sqlite';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { Tasks } from '../../workers/tasks/src/domain.ts';
import { Audit } from '../../workers/audit/src/domain.ts';

// Contract-shaped test adapter, not a claim of live database-worker integration.
export class Harness {
  dir = mkdtempSync(join(tmpdir(),'domain-test-'));
  path = join(this.dir,'test.sqlite');
  handles = new Map<string, DatabaseSync>();
  db: DatabaseSync;
  next = 0;
  queue: any[] = [];
  calls: string[] = [];
  failSQL: string | null = null;
  loseCommit = false;
  queueDown = false;
  tasks: Tasks;
  audit: Audit;
  constructor() {
    execFileSync('python3',['db/migrate.py','--sqlite',this.path]);
    this.db = this.open();
    this.tasks = new Tasks(this.call);
    this.audit = new Audit(this.call);
  }
  open() { const db = new DatabaseSync(this.path); db.exec('PRAGMA busy_timeout=0; PRAGMA foreign_keys=ON;'); return db; }
  rows(sql: string, params: any[] = []) { return this.db.prepare(sql).all(...params); }
  expireLeases() { this.db.exec("UPDATE task_outbox_delivery SET next_attempt_at = '2000-01-01T00:00:00.000Z'"); }
  close() { for (const db of this.handles.values()) db.close(); this.db.close(); rmSync(this.dir,{recursive:true,force:true}); }
  call = async (id:string,p:any): Promise<any> => {
    this.calls.push(id);
    if (id === 'auth::verify') {
      if (!['alice','bob','eve'].includes(p.session_id)) return {ok:false};
      return {user_id:p.session_id,tenant_id:p.session_id === 'eve' ? 'other' : 'team',expires_at:Date.now()+100000};
    }
    if (id === 'iii::durable::publish') {
      if (this.queueDown) throw new Error('queue offline');
      this.queue.push(p.data); return {message_id:'receipt'};
    }
    const operation = id.replace('database::','');
    if (!p.transaction_id && p.db !== 'primary') throw new Error('Wrong database selector');
    if (operation === 'beginTransaction') {
      const db = this.open(); db.exec('BEGIN'); const transaction_id = String(++this.next); this.handles.set(transaction_id,db); return {transaction:{id:transaction_id,expires_at:new Date(Date.now()+15000).toISOString()}};
    }
    if (operation === 'commitTransaction' || operation === 'rollbackTransaction') {
      const db = this.handles.get(p.transaction_id);
      if (!db) throw new Error('Transaction closed');
      db.exec(operation === 'commitTransaction' ? 'COMMIT' : 'ROLLBACK'); db.close(); this.handles.delete(p.transaction_id);
      if (operation === 'commitTransaction' && this.loseCommit) { this.loseCommit=false; throw new Error('lost commit acknowledgement'); }
      return {ok:true};
    }
    const run = (db: DatabaseSync, sql: string, params: any[] = []) => {
      if (this.failSQL && sql.includes(this.failSQL)) { this.failSQL=null; throw new Error('injected statement failure'); }
      const statement = db.prepare(sql);
      if (statement.columns().length) {
        const rows = statement.all(...params);
        return {rows,returned_rows:rows,affected_rows:rows.length};
      }
      const result = statement.run(...params); return {rows:[],returned_rows:[],affected_rows:Number(result.changes)};
    };
    if (operation === 'transaction') {
      const db = this.open();
      try { db.exec('BEGIN'); const results=p.statements.map((s:any)=>run(db,s.sql,s.params)); db.exec('COMMIT'); return {ok:true,results}; }
      catch(e) { if(db.isTransaction) db.exec('ROLLBACK'); throw e; } finally { db.close(); }
    }
    const db = p.transaction_id ? this.handles.get(p.transaction_id)! : this.db;
    if (!db) throw new Error('Transaction closed');
    return run(db,p.sql,p.params);
  };
}
