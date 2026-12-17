import test from 'node:test';
import assert from 'node:assert/strict';
import { AuthService, invitationNonce, type Call } from '../../workers/auth/src/service.js';

test('review fails closed and approves pending requests with redeemable email-bound codes', async () => {
  const secret = 'test-only-invitation-secret-32-characters';
  let writes = 0;
  const call: Call = async (fn, payload) => {
    assert.equal(fn, 'database::execute');
    assert.match(String(payload.sql), /status='pending'/);
    writes++;
    return {returned_rows: writes === 1 ? [{email: 'visitor@example.com'}] : []};
  };
  const service = new AuthService(call, {get:'get',cas:'cas'}, false, () => 1000000, true, secret);
  service.verify = async () => ({email:'admin@example.com',user_id:'u',tenant_id:'t',created_at:0,expires_at:2000000});
  const previous = process.env.TASKFLOW_ADMIN_EMAIL;
  try {
    delete process.env.TASKFLOW_ADMIN_EMAIL;
    await assert.rejects(service.listInvitations({session_id:'s'}));
    process.env.TASKFLOW_ADMIN_EMAIL = 'other@example.com';
    await assert.rejects(service.reviewInvitation({session_id:'s',id:'r',decision:'approve'}));
    assert.equal(writes, 0);
    process.env.TASKFLOW_ADMIN_EMAIL = 'admin@example.com';
    const result = await service.reviewInvitation({session_id:'s',id:'r',decision:'approve'}) as any;
    assert.ok(invitationNonce(result.invitation,'visitor@example.com',secret,1000000));
    assert.equal(invitationNonce(result.invitation,'other@example.com',secret,1000000), null);
    await assert.rejects(service.reviewInvitation({session_id:'s',id:'r',decision:'approve'}));
  } finally {
    if (previous === undefined) delete process.env.TASKFLOW_ADMIN_EMAIL;
    else process.env.TASKFLOW_ADMIN_EMAIL = previous;
  }
});

test('replacement requires admin, an approved request, and no existing account; codes are fresh', async () => {
  const secret = 'test-only-invitation-secret-32-characters';
  let status = 'approved', registered = false, writes = 0;
  const call: Call = async (fn, payload) => {
    writes++;
    assert.equal(fn, 'database::execute');
    assert.match(String(payload.sql), /status='approved'/);
    assert.match(String(payload.sql), /NOT EXISTS \(SELECT 1 FROM users/);
    assert.deepEqual(payload.params, [new Date(1000000).toISOString(), 'r']);
    return {returned_rows: status === 'approved' && !registered ? [{email:'visitor@example.com'}] : []};
  };
  const service = new AuthService(call, {get:'get',cas:'cas'}, false, () => 1000000, true, secret);
  let actor = 'other@example.com';
  service.verify = async () => ({email:actor,user_id:'u',tenant_id:'t',created_at:0,expires_at:2000000});
  const previous = process.env.TASKFLOW_ADMIN_EMAIL;
  const request = {session_id:'s',id:'r',decision:'replace'};
  try {
    process.env.TASKFLOW_ADMIN_EMAIL = 'admin@example.com';
    await assert.rejects(service.reviewInvitation(request));
    assert.equal(writes, 0);
    actor = 'admin@example.com';
    const first = await service.reviewInvitation(request) as any;
    const second = await service.reviewInvitation(request) as any;
    assert.notEqual(first.invitation, second.invitation);
    assert.ok(invitationNonce(second.invitation,'visitor@example.com',secret,1000000));
    assert.equal(invitationNonce(second.invitation,'visitor@example.com',secret,1000000+86400000), null);
    for (status of ['pending','rejected']) await assert.rejects(service.reviewInvitation(request));
    status = 'approved'; registered = true;
    await assert.rejects(service.reviewInvitation(request));
    const disabled = new AuthService(call, {get:'get',cas:'cas'}, false, () => 1000000, true, '');
    disabled.verify = service.verify;
    const before = writes;
    await assert.rejects(disabled.reviewInvitation(request));
    assert.equal(writes, before);
  } finally {
    if (previous === undefined) delete process.env.TASKFLOW_ADMIN_EMAIL;
    else process.env.TASKFLOW_ADMIN_EMAIL = previous;
  }
});


test('request access validates selections before dependencies and persists both flags', async () => {
  const writes: any[] = [];
  const service = new AuthService(async (fn, payload) => {
    if (fn === 'get') return null;
    if (fn === 'cas') return {swapped: true, current: null};
    assert.equal(fn, 'database::execute');
    writes.push(payload);
    return {};
  }, {get:'get',cas:'cas'}, false, () => 1000000);
  for (const access of [[], ['invalid'], 'sandbox']) {
    await assert.rejects(service.requestInvitation({email:'visitor@example.com', access}));
  }
  assert.equal(writes.length, 0);
  for (const access of [['sandbox'], ['repository'], ['sandbox', 'repository']]) {
    await service.requestInvitation({email:'visitor@example.com', access});
    assert.deepEqual(writes.at(-1).params.slice(-2), [Number(access.includes('sandbox')), Number(access.includes('repository'))]);
    assert.match(writes.at(-1).sql, /ON CONFLICT\(email\) DO UPDATE/);
  }
});
