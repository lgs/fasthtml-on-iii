import test from 'node:test';
import assert from 'node:assert/strict';
import { lifecycle as tasks } from '../../workers/tasks/src/lifecycle.ts';
import { lifecycle as audit } from '../../workers/audit/src/lifecycle.ts';
for (const [name, lifecycle] of [['tasks',tasks],['audit',audit]] as const) {
 test(`${name}: dispose observers first, drain in-flight work, stop once`, async () => {
  const calls:string[]=[];
  const life=lifecycle({shutdown:async()=>{calls.push('shutdown');}},100);
  life.retain({unregister:()=>{calls.push('function');}},'function');
  life.retain({dispose:async()=>{calls.push('observer');}},'observer');
  let release!:()=>void;
  const work=life.wrap(async()=>new Promise<void>(resolve=>{release=resolve;}));
  const pending=work(undefined); await Promise.resolve();
  const stop=life.stop(); assert.equal(life.stop(),stop);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(calls,['observer','function']);
  await assert.rejects(work(undefined),/WORKER_DRAINING/);
  release(); await pending; await stop;
  assert.deepEqual(calls,['observer','function','shutdown']);
 });
 test(`${name}: stuck work drains only until deadline; unregister failure still shuts down`, async () => {
  let shutdown=false;
  const life=lifecycle({shutdown:async()=>{shutdown=true;}},5);
  life.retain({dispose:async()=>{throw new Error('disconnected');}},'observer');
  void life.wrap(async()=>new Promise(()=>{}))(undefined);
  await life.stop(); assert.equal(shutdown,true);
 });
}
