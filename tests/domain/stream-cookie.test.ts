import assert from 'node:assert/strict';
import test from 'node:test';
import { sessionToken } from '../../workers/stream-edge/src/session-cookie.ts';

const token = 'a'.repeat(64);
const cookie = (data: unknown) => `taskflow_session=${Buffer.from(JSON.stringify(data)).toString('base64')}.timestamp.signature`;

test('edge accepts the raw bearer and FastHTML session envelope, ignoring identity claims', () => {
  assert.equal(sessionToken(`other=1; taskflow_session=${token}`), token);
  assert.equal(sessionToken(cookie({ session_id: token, csrf: 'sample', tenant_id: 'untrusted' })), token);
});

test('edge rejects malformed, missing and overlong token envelopes', () => {
  for (const header of ['', 'taskflow_session=%zz', 'taskflow_session=not-a-token',
    cookie({ tenant_id: 'untrusted' }), cookie({ session_id: 'invalid' }),
    cookie({ session_id: token, padding: 'x'.repeat(4096) })]) {
    assert.equal(sessionToken(header), null);
  }
});
