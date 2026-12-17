import { registerWorker } from 'iii-sdk';
import { Tasks } from './domain.js';
import { schemas, commandResponse } from './schemas.js';
import { lifecycle } from './lifecycle.js';

// No migrations run in worker startup; apply the selected schema before deploying.
const dialect = process.env.DOMAIN_DB_DIALECT || 'sqlite';
if (!['sqlite', 'postgres'].includes(dialect)) throw new Error('Unsupported DOMAIN_DB_DIALECT');
const iii = registerWorker(process.env.III_URL ?? 'ws://localhost:49134', {
  workerName:'tasks', workerDescription:'Authenticated versioned task commands with transactional outbox and replay',
});
const life = lifecycle(iii);
const registerFunction: typeof iii.registerFunction = (id, handler, options) => {
  if (typeof handler !== 'function') throw new Error('Local handlers required');
  return life.retain(iii.registerFunction(id, life.wrap(handler), options), 'function');
};
const observe: typeof iii.observe = (source, target, options) => life.retain(iii.observe(source, target, options), 'observer');
const stop = () => {
  const deadline = setTimeout(() => process.exit(1), 30000);
  void life.stop().then(() => { clearTimeout(deadline); process.exit(process.exitCode ? Number(process.exitCode) : 0); }, () => { clearTimeout(deadline); process.exit(1); });
};
process.once('SIGTERM', stop);
process.once('SIGINT', stop);
const domain = new Tasks((function_id, payload) => iii.call({ function_id, payload, timeoutMs: function_id === 'iii::durable::publish' ? 2000 : 20000 }), dialect === 'postgres');
for (const [name, kind] of [['create','create'],['update','update'],['delete_','delete'],['toggle','update']] as const) {
  registerFunction(`tasks::${name}`, data => domain.mutate(kind, data), {
    description: name === 'toggle' ? 'Compatibility alias for explicit desired-state update; requires done, expected_version and command_id. Never flips.' : `Authenticated, idempotent task ${kind}; tenant and actor resolved from session_id.`,
    request_format: schemas[name === 'toggle' ? 'update' : name], response_format: commandResponse,
  });
}
registerFunction('tasks::list', data => domain.list(data), {
  description:'Authenticated keyset task list. Counts cover all q matches before status/pagination. No list cache.', request_format:schemas.list, response_format:schemas.listResponse,
});
registerFunction('tasks::events', data => domain.events(data), {
  description:'Authenticated replay of committed tenant events in ascending cursor order; after defaults to 0. Not SSE.', request_format:schemas.events, response_format:schemas.eventsResponse,
});
registerFunction('tasks::dispatch-outbox', () => domain.dispatch(), {
  description:'Internal bounded outbox recovery. Republishes until audit acknowledges in the database; restrict to scheduler/database worker.', request_format:schemas.dispatch, response_format:schemas.dispatchResponse,
});
// Best-effort fast path plus durable recovery. Neither is in the mutation response path.
const observers = [
  observe({ function_id:'database::on-row-changed', args:{ db:'primary', table:'task_outbox_delivery', ops:['insert'] }, capture:['input'] }, 'tasks::dispatch-outbox', { max_in_flight:1 }),
  observe({ function_id:'cron::on-tick', args:{ expression:'*/15 * * * * *' }, capture:['input'] }, 'tasks::dispatch-outbox', { max_in_flight:1 }),
];
void Promise.all(observers.map(observer => observer.ready())).then(
  () => console.log('[tasks] outbox observers active'),
  error => { console.error('[tasks] observer rejected:', error); process.exitCode = 1; stop(); },
);
