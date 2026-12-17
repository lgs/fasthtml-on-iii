import { registerWorker } from 'iii-sdk';
import { Audit } from './domain.js';
import { schemas } from './schemas.js';
import { lifecycle } from './lifecycle.js';
const dialect = process.env.DOMAIN_DB_DIALECT || 'sqlite';
if (!['sqlite', 'postgres'].includes(dialect)) throw new Error('Unsupported DOMAIN_DB_DIALECT');
const iii = registerWorker(process.env.III_URL ?? 'ws://localhost:49134', { workerName:'audit',workerDescription:'Idempotent immutable task audit projection from committed outbox events' });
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
const domain = new Audit((function_id,payload) => iii.call({function_id,payload,timeoutMs:20000}), dialect === 'postgres');
registerFunction('audit::record', data => domain.record(data), { description:'Internal queue consumer. Accepts only event_id; loads authoritative event/actor from the database and atomically acknowledges. Failures reject for retry.',request_format:schemas.record,response_format:schemas.recordResponse });
registerFunction('audit::list', data => domain.list(data), { description:'Authenticated tenant audit history, keyset paginated; tenant resolved only by auth::verify.',request_format:schemas.list,response_format:schemas.listResponse });
const subscriber = observe({ function_id:'queue::on-message', args:{topic:'task-audit-v1',max_retries:5,backoff_ms:1000} }, 'audit::record');
// queue::on-message delivers message data directly; do not unwrap Observed.input.
void subscriber.ready().then(
  () => console.log('[audit] subscriber active'),
  error => { console.error('[audit] subscriber rejected:', error); process.exitCode = 1; stop(); },
);
