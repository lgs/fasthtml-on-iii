import test from 'node:test';
import assert from 'node:assert/strict';
import { Harness } from './harness.ts';

const create = (h:Harness,key='create-1',title='First task',session_id='alice') => h.tasks.mutate('create',{session_id,title,idempotency_key:key});
const count = (h:Harness,table:string) => (h.rows(`SELECT count(*) AS n FROM ${table}`)[0] as any).n;

test('create/update/delete replay exact responses and immutable actor events',async t=>{
 const h=new Harness(); t.after(()=>h.close());
 const first=await create(h); assert.equal(first.ok,true); assert.equal(first.task.version,1);
 assert.deepEqual(await create(h),first);
 assert.equal((await create(h,'create-1','Different')).error.code,'IDEMPOTENCY_CONFLICT');
 const command={session_id:'alice',task_id:first.task.id,done:true,expected_version:1,command_id:'update-1'};
 const updated=await h.tasks.mutate('update',command); assert.equal(updated.task.done,true); assert.equal(updated.task.version,2);
 assert.deepEqual(await h.tasks.mutate('update',command),updated);
 assert.equal((await h.tasks.mutate('update',{...command,done:false})).error.code,'IDEMPOTENCY_CONFLICT');
 assert.equal((await h.tasks.mutate('update',{...command,command_id:'stale'})).error.code,'VERSION_CONFLICT');
 const deletion={session_id:'alice',task_id:first.task.id,expected_version:2,command_id:'delete-1'};
 const deleted=await h.tasks.mutate('delete',deletion); assert.equal(deleted.task.version,3);
 assert.deepEqual(await h.tasks.mutate('delete',deletion),deleted);
 assert.deepEqual(await create(h),first); // Stored response survives deletion, never recreates.
 assert.equal(count(h,'tasks'),0); assert.equal(count(h,'task_outbox'),3); assert.equal(count(h,'task_commands'),3);
 const events=await h.tasks.events({session_id:'alice'}); assert.deepEqual(events.events.map((e:any)=>e.actor_user_id),['alice','alice','alice']);
 for(const table of ['task_outbox','task_commands']) assert.throws(()=>h.db.exec(`DELETE FROM ${table}`),/immutable/);
});

test('each durable write failure rolls back mutation, command and event',async t=>{
 for (const fail of ['INSERT INTO tasks','INSERT INTO task_outbox (','INSERT INTO task_outbox_delivery','INSERT INTO task_commands']) {
  const h=new Harness();
  try { h.failSQL=fail; const result=await create(h); assert.equal(result.error.code,'UNAVAILABLE');
   for(const table of ['tasks','task_outbox','task_commands','task_outbox_delivery']) assert.equal(count(h,table),0,fail+table);
   assert.equal((await create(h)).ok,true);
  } finally { h.close(); }
 }
});

test('lost commit acknowledgement is safely resolved by same-key retry',async t=>{
 const h=new Harness(); t.after(()=>h.close()); h.loseCommit=true;
 assert.equal((await create(h)).error.code,'UNAVAILABLE'); assert.equal(count(h,'tasks'),1);
 const replay=await create(h); assert.equal(replay.ok,true); assert.equal(count(h,'task_outbox'),1); assert.equal(count(h,'task_commands'),1);
});

test('concurrent commands use SQLite writer serialization and version CAS',async t=>{
 const h=new Harness(); t.after(()=>h.close()); const first=await create(h);
 const commands=['one','two'].map(command_id=>({session_id:'alice',task_id:first.task.id,done:true,expected_version:1,command_id}));
 const results=await Promise.all(commands.map(c=>h.tasks.mutate('update',c)));
 assert.equal(results.filter(r=>r.ok).length,1);
 const loser=results.findIndex(r=>!r.ok); assert.ok(['UNAVAILABLE','VERSION_CONFLICT'].includes(results[loser].error.code));
 assert.equal((await h.tasks.mutate('update',commands[loser])).error.code,'VERSION_CONFLICT');
 assert.equal(count(h,'task_outbox'),2); assert.equal((h.rows('SELECT version FROM tasks')[0] as any).version,2);
 const a=await Promise.all([create(h,'parallel'),create(h,'parallel')]);
 assert.ok(a.some(r=>r.ok)); const replay=await create(h,'parallel'); assert.equal(replay.ok,true);
 assert.equal(count(h,'tasks'),2);
});

test('authorization gates every public read/write and rejects tenant/actor spoofing',async t=>{
 const h=new Harness(); t.after(()=>h.close()); const first=await create(h);
 assert.equal((await h.tasks.list({session_id:'missing'})).error.code,'UNAUTHENTICATED');
 assert.equal((await h.tasks.events({session_id:'missing'})).error.code,'UNAUTHENTICATED');
 assert.equal((await h.audit.list({session_id:'missing'})).error.code,'UNAUTHENTICATED');
 assert.equal((await create(h,'bad','x','missing')).error.code,'UNAUTHENTICATED');
 assert.equal((await h.tasks.list({session_id:'alice',tenant_id:'other'})).error.code,'INVALID_ARGUMENT');
 assert.equal((await h.tasks.mutate('create',{session_id:'alice',title:'x',idempotency_key:'x',actor:'eve'})).error.code,'INVALID_ARGUMENT');
 assert.equal((await h.tasks.mutate('update',{session_id:'eve',task_id:first.task.id,done:true,expected_version:1,command_id:'x'})).error.code,'NOT_FOUND');
 assert.equal((await h.tasks.list({session_id:'eve'})).tasks.length,0);
 assert.equal((await h.tasks.events({session_id:'eve'})).events.length,0);
 assert.equal((await create(h,'create-1','Bob task','bob')).ok,true); // actor-scoped command keys
 for(const data of [{limit:0},{limit:201},{limit:1.5},{q:4},{status:'invalid'},{cursor:'garbage'}]) assert.equal((await h.tasks.list({session_id:'alice',...data})).error.code,'INVALID_ARGUMENT');
 assert.equal((await h.tasks.mutate('update',{session_id:'alice',task_id:first.task.id,expected_version:1,command_id:'no-flip'})).error.code,'INVALID_ARGUMENT');
});

test('pagination is stable on timestamp ties, counts are not page/status limited, search is literal',async t=>{
 const h=new Harness(); t.after(()=>h.close());
 for(let i=0;i<7;i++) await create(h,String(i),i===0?'100% literal':'Task '+i);
 h.db.exec("UPDATE tasks SET created_at='2026-01-01T00:00:00.000Z'");
 const one=await h.tasks.list({session_id:'alice',limit:2}); assert.equal(one.counts.total,7);
 const second=await h.tasks.list({session_id:'alice',limit:2,cursor:one.next_cursor});
 assert.equal(new Set([...one.tasks,...second.tasks].map((r:any)=>r.id)).size,4);
 const all:any[]=[]; let cursor:any=null;
 do { const page=await h.tasks.list({session_id:'alice',limit:2,cursor}); all.push(...page.tasks); cursor=page.next_cursor; } while(cursor);
 assert.equal(new Set(all.map(r=>r.id)).size,7);
 assert.equal((await h.tasks.list({session_id:'alice',status:'done'})).counts.open,7);
 assert.equal((await h.tasks.list({session_id:'alice',q:'%'})).tasks.length,1);
 assert.equal((await h.tasks.list({session_id:'eve',cursor:one.next_cursor})).error.code,'INVALID_ARGUMENT');
 assert.equal((await h.tasks.list({session_id:'alice',q:'x',cursor:one.next_cursor})).error.code,'INVALID_ARGUMENT');
 const events=await h.tasks.events({session_id:'alice',limit:2}); assert.equal(events.has_more,true);
 const rest=await h.tasks.events({session_id:'alice',after:events.next_cursor}); assert.equal(rest.events.length,5);
 assert.equal((await h.tasks.events({session_id:'alice',after:'9007199254740992'})).error.code,'INVALID_ARGUMENT');
});

test('queue outage, queue loss, duplicate audit and atomic acknowledgement recovery',async t=>{
 const h=new Harness(); t.after(()=>h.close()); h.queueDown=true;
 const first=await create(h); assert.equal(first.ok,true); assert.ok(!h.calls.includes('iii::durable::publish'));
 const failed=await h.tasks.dispatch(); assert.equal(failed.published,0);
 assert.equal(count(h,'audit_log'),0); h.queueDown=false; h.expireLeases();
 await h.tasks.dispatch(); assert.equal(h.queue.length,1); h.queue=[]; // volatile queue restart loses message
 h.expireLeases(); await h.tasks.dispatch(); assert.equal(h.queue.length,1);
 h.failSQL='UPDATE task_outbox_delivery SET acknowledged_at';
 await assert.rejects(h.audit.record(h.queue[0])); assert.equal(count(h,'audit_log'),0);
 await h.audit.record(h.queue[0]); await h.audit.record(h.queue[0]); assert.equal(count(h,'audit_log'),1);
 assert.equal((h.rows('SELECT actor_user_id FROM audit_log')[0] as any).actor_user_id,'alice');
 assert.ok((h.rows('SELECT acknowledged_at FROM task_outbox_delivery')[0] as any).acknowledged_at);
 h.expireLeases(); assert.equal((await h.tasks.dispatch()).claimed,0);
 await assert.rejects(h.audit.record({event_id:first.event_id,tenant_id:'evil',actor_user_id:'evil'}));
 await assert.rejects(h.audit.record({event_id:'unknown'}));
 assert.equal((await h.audit.list({session_id:'alice'})).events.length,1);
 assert.equal((await h.audit.list({session_id:'eve'})).events.length,0);
 assert.throws(()=>h.db.exec("UPDATE audit_log SET actor_user_id='evil'"),/immutable/);
});

test('dispatcher claims are bounded and concurrent dispatch does not double-claim live leases',async t=>{
 const h=new Harness(); t.after(()=>h.close());
 for(let i=0;i<55;i++) await create(h,'bulk'+i);
 const batches=await Promise.all([h.tasks.dispatch(),h.tasks.dispatch()]);
 assert.equal(batches.reduce((n,b)=>n+b.claimed,0),55); assert.ok(batches.every(b=>b.claimed<=50));
 assert.equal(new Set(h.queue.map(e=>e.event_id)).size,55);
});
