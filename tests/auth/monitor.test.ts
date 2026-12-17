import test from 'node:test';
import assert from 'node:assert/strict';
import { MonitorService } from '../../workers/auth/src/monitor.ts';

for (const state of ['active', 'pending', 'error']) {
  test(`monitor requires an active cleanup observer (${state})`, async () => {
    let metrics: any;
    const monitor = new MonitorService(async (id, payload) => {
      if (id === 'auth::ready') return { ready: state === 'active', cleanup_registration: state === 'active' ? 'active' : 'not_active' };
      if (id === 'engine::observers::list') {
        assert.deepEqual(payload, { function_id: 'cron::on-tick', worker: 'auth' });
        return { observers: [{ target: { function_id: 'auth::cleanup', namespace: 'default' }, state }] };
      }
      if (id === 'auth::state::get') return null;
      if (id === 'database::query') return { rows: [{ count: 0 }] };
      if (id === 'state::set') { metrics = payload.value; return {}; }
      throw new Error(`Unexpected function ${id}`);
    }, 'auth::state::get', () => 1000);
    await monitor.monitor();
    assert.equal(metrics.checks.cron_binding.status, state === 'active' ? 'ok' : 'missing');
    assert.equal(metrics.checks.ready_probe.status, state === 'active' ? 'ok' : 'alert');
  });
}
