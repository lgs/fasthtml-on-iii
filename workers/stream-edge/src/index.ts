// STREAM-EDGE — production SSE edge for TaskFlow (task-transport-3).
// GET <ROUTE_PATH, default /events> streams the tenant's committed task events
// as Server-Sent Events, replayed from the durable tasks::events cursor API.
// Protocol facts proven by the spike (src/spike.ts, spike-run.log):
//   - set_status/set_headers control messages are TEXT frames on the response
//     channel; SSE body bytes must be BINARY frames via writer.stream.write.
//   - a streaming handler returns null; the channel owns the response.
//   - client disconnect surfaces as writer stream 'close' (~6s latency), never
//     as an immediate write error — 'close' is the terminal signal.
//   - the http worker drains with a 30s idle bound; keepalives stay under it.
// Connections are bounded (25s) so every reconnect re-verifies the session and
// the EventSource Last-Event-ID cursor makes delivery at-least-once dedupable.
// Readiness requires active observers plus a successful HTTP self-probe.
import { randomUUID } from 'node:crypto';
import { registerWorker } from 'iii-sdk';
import { sessionToken } from './session-cookie.js';

// Session bearer tokens must not be captured in SDK trace payloads.
process.env.III_DISABLE_TRACE_PAYLOADS = '1';

const iii = registerWorker(process.env.III_URL ?? 'ws://127.0.0.1:49134', {
  workerName: 'stream-edge',
  workerDescription: 'TaskFlow SSE streaming edge: authenticated cursor replay of tasks::events over the http provider',
});

const POLL_MS = 300;
const KEEPALIVE_MS = 20_000;      // < 30s http-worker idle bound
const MAX_LIFETIME_MS = 25_000;   // rotate below the 30s invocation bound
const PAGE_LIMIT = 100;           // tasks::events limit cap is 200
const PAGE_CAP_PER_TICK = 5;      // warm-up drain pages per poll tick
const MAX_POLL_FAILURES = 5;
function probeBase(): URL {
  try {
    const base = new URL(process.env.HTTP_EDGE_URL ?? 'http://127.0.0.1:3111');
    if (!['http:', 'https:'].includes(base.protocol) || base.username || base.password || base.search || base.hash) throw new Error();
    return base;
  } catch {
    throw new Error('HTTP_EDGE_URL must be an HTTP(S) base URL without credentials, query, or fragment');
  }
}
const PROBE_BASE = probeBase();
const PROBE_URL = PROBE_BASE.href.replace(/\/+$/, '');
const PROBE_TOKEN = randomUUID();
const ROUTE_PATH = process.env.ROUTE_PATH ?? '/events';
const PROBE_FIRST_MS = 2_000;
const PROBE_INTERVAL_MS = 30_000;

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const CURSOR_RE = /^(0|[1-9][0-9]{0,15})$/;

interface Writer {
  stream: {
    write: (b: Buffer, cb?: (e?: unknown) => void) => boolean;
    on: (ev: string, cb: (a?: unknown) => void) => void;
    destroyed?: boolean;
  };
  sendMessage: (m: string) => void;
  close: () => void;
}
interface VerifyOk { ok: true; user_id: string; tenant_id: string; email: string }
interface EventsPage {
  ok: boolean;
  events?: { event_id: string; cursor: string; action: string; task: unknown; created_at: string }[];
  next_cursor?: string;
  has_more?: boolean;
  error?: { code: string; message: string; retryable?: boolean };
}

type WriterGuard = { writer: Writer; tornDown: string | null };

function guard(writer: Writer, started: number): WriterGuard {
  const g: WriterGuard = { writer, tornDown: null };
  writer.stream.on('error', (err) => {
    g.tornDown = g.tornDown ?? 'stream error';
    console.error('[edge] writer error at', Date.now() - started, 'ms:', (err as { message?: string })?.message ?? err);
  });
  writer.stream.on('close', () => {
    g.tornDown = g.tornDown ?? 'stream close';
    console.log('[edge] writer closed at', Date.now() - started, 'ms');
  });
  return g;
}

const write = (w: Writer, buf: Buffer) =>
  new Promise<boolean>((resolve) => {
    if (w.stream.destroyed) { resolve(false); return; }
    const full = w.stream.write(buf, () => {});
    resolve(full);
  });

const frame = (body: string) => Buffer.from(body, 'utf8');

function buffered(status: number, payload: string) {
  return { status_code: status, body: payload, headers: ['Content-Type: application/json', 'Cache-Control: no-store'] };
}

function first(v: string | string[] | undefined): string {
  return Array.isArray(v) ? (v[0] ?? '') : (v ?? '');
}

function reject401(w: Writer): void {
  w.sendMessage(JSON.stringify({ type: 'set_status', status_code: 401 }));
  w.sendMessage(JSON.stringify({ type: 'set_headers', headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store', 'x-taskflow-edge-probe': PROBE_TOKEN } }));
  w.stream.write(Buffer.from('unauthorized\n'), () => {});
  w.close();
}

async function verifySession(sessionId: string): Promise<VerifyOk | 'unauthenticated' | 'unavailable'> {
  try {
    const v = (await iii.call({ function_id: 'auth::verify', payload: { session_id: sessionId }, timeoutMs: 3000 })) as Record<string, unknown> | null;
    // Authoritative auth::verify response schema is {user_id,email,tenant_id,created_at,expires_at}, additionalProperties:false - no 'ok' field ever rides on success.
    // A schema-conforming object IS the success case; an explicit ok:false stays the future-compat unauthenticated path.
    if (v && typeof v.user_id === 'string' && typeof v.tenant_id === 'string' && typeof v.email === 'string') return v as unknown as VerifyOk;
    if (v && (v as { ok?: unknown }).ok === false) return 'unauthenticated';
    return 'unavailable';
  } catch (err) {
    // Handler-thrown errors may arrive with wire code 'invocation_failed';
    // auth's real code rides the message prefix ('SESSION_EXPIRED: ...'). Honor
    // both: a future SDK that preserves the code, and today's message prefix.
    const code = (err as { code?: string })?.code ?? '';
    const msgCode = /(?:^|[:\s])([A-Z][A-Z_]{2,}):\s/.exec((err as Error)?.message ?? '')?.[1] ?? '';
    console.error('[edge] auth::verify error code=', code, 'msgCode=', msgCode, 'msg=', (err as Error)?.message);
    const terminal = ['SESSION_EXPIRED', 'INVALID_SESSION', 'UNAUTHENTICATED', 'UNAUTHORIZED', 'FORBIDDEN', 'NOT_FOUND', 'INVALID_CREDENTIALS', 'INVALID_ARGUMENT'];
    if (terminal.includes(msgCode) || terminal.includes(code)) return 'unauthenticated';
    return 'unavailable';
  }
}

iii.registerFunction('stream-edge::events', async (data: any) => {
  const started = Date.now();
  const writer = data?.response as Writer | undefined;
  if (!writer || !writer.stream || typeof writer.sendMessage !== 'function') {
    console.error('[edge] response channel not resolved for /events request');
    return buffered(500, JSON.stringify({ error: 'response channel not resolved' }));
  }
  const g = guard(writer, started);

  const sessionId = sessionToken(first(data?.headers?.cookie));
  if (!sessionId) { reject401(writer); return null; }
  const verified = await verifySession(sessionId);
  if (verified === 'unauthenticated') { reject401(writer); return null; }
  if (verified === 'unavailable') {
    writer.sendMessage(JSON.stringify({ type: 'set_status', status_code: 503 }));
    writer.sendMessage(JSON.stringify({ type: 'set_headers', headers: { 'content-type': 'text/plain', 'cache-control': 'no-store' } }));
    writer.stream.write(Buffer.from('auth verification unavailable\n'), () => {});
    writer.close();
    return null;
  }

  writer.sendMessage(JSON.stringify({ type: 'set_status', status_code: 200 }));
  writer.sendMessage(JSON.stringify({ type: 'set_headers', headers: {
    'content-type': 'text/event-stream; charset=utf-8',
    'cache-control': 'no-store',
    'x-accel-buffering': 'no',
  } }));
  await write(writer, frame('retry: 3000\n\n'));
  await write(writer, frame(`: connected tenant=${verified.tenant_id}\n\n`));

  // Resume point: EventSource replays Last-Event-ID on reconnect; a fresh
  // connection (no header) replays from cursor 0 and drains to the tail.
  const lastEventId = first(data?.headers?.['last-event-id']) || first(data?.query_params?.last_event_id);
  let cursor = CURSOR_RE.test(lastEventId) ? lastEventId : '0';

  let lastWrite = Date.now();
  let pollFailures = 0;
  let slowPolls = 0;
  while (Date.now() - started < MAX_LIFETIME_MS) {
    await sleep(POLL_MS);
    if (g.tornDown) break;
    const now = Date.now();
    if (now - lastWrite >= KEEPALIVE_MS) {
      if (!(await write(writer, frame(`: keepalive {"t":${now - started}}\n\n`)))) break;
      lastWrite = now;
    }
    let page: EventsPage | null = null;
    try {
      page = await iii.call({ function_id: 'tasks::events', payload: { session_id: sessionId, after: cursor, limit: PAGE_LIMIT }, timeoutMs: 5000 }) as EventsPage;
    } catch (err) {
      page = { ok: false, error: { code: (err as { code?: string })?.code ?? 'UNAVAILABLE', message: 'replay call failed', retryable: true } };
    }
    if (!page || page.ok !== true || !Array.isArray(page.events)) {
      const code = page?.error?.code ?? 'UNKNOWN';
      if (code === 'UNAUTHENTICATED') {
        await write(writer, frame('event: auth_expired\ndata: {}\n\n'));
        break;
      }
      pollFailures += 1;
      if (pollFailures >= MAX_POLL_FAILURES) {
        await write(writer, frame(`event: upstream_unavailable\ndata: {"code":"${code}"}\n\n`));
        break;
      }
      continue;
    }
    pollFailures = 0;
    let pages = 0;
    let events = page.events;
    let hasMore = page.has_more === true;
    let drained = false;
    while (events.length > 0 && !g.tornDown && pages < PAGE_CAP_PER_TICK) {
      pages += 1;
      for (const ev of events) {
        if (g.tornDown) break;
        if (CURSOR_RE.test(ev.cursor) && BigInt(ev.cursor) > BigInt(cursor)) {
          cursor = ev.cursor;
          const okWrite = await write(writer, frame(`event: task\nid: ${ev.cursor}\ndata: ${JSON.stringify({ event_id: ev.event_id, action: ev.action, task: ev.task, created_at: ev.created_at })}\n\n`));
          lastWrite = Date.now();
          if (!okWrite) slowPolls += 1;
        }
      }
      if (!hasMore) { drained = true; break; }
      try {
        page = await iii.call({ function_id: 'tasks::events', payload: { session_id: sessionId, after: cursor, limit: PAGE_LIMIT }, timeoutMs: 5000 }) as EventsPage;
        events = page.ok === true && Array.isArray(page.events) ? page.events : [];
        hasMore = page.ok === true && page.has_more === true;
      } catch { drained = false; break; }
    }
    if (g.tornDown || slowPolls >= 3) break;
    if (!drained && events.length === 0 && hasMore) continue; // drain continues next tick
  }
  if (!g.tornDown) await write(writer, frame(': stream-rotate\n\n')).catch(() => {});
  writer.close();
  console.log('[edge] connection ended after', Date.now() - started, 'ms; tornDown=', g.tornDown);
  return null;
});

iii.registerFunction('stream-edge::healthz', async () => buffered(200, JSON.stringify({ alive: true })));

let bindingVerified = false;
let bindingNote = 'unverified: self-probe has not observed the expected 401 yet';
iii.registerFunction('stream-edge::readyz', async () => {
  const ready = bindingVerified && iii.getConnectionState() === 'connected' && observers.every(observer => observer.state === 'active');
  return buffered(ready ? 200 : 503, JSON.stringify({ ready, binding_verified: bindingVerified, binding_note: bindingNote, route: ROUTE_PATH }));
});

let probeStopped = false;
let probeTimer: ReturnType<typeof setTimeout>;
async function selfProbe(): Promise<void> {
  const previouslyVerified = bindingVerified;
  try {
    const res = await fetch(`${PROBE_URL}${ROUTE_PATH}`, {
      method: 'GET', redirect: 'manual', signal: AbortSignal.timeout(5000),
    });
    bindingVerified = res.status === 401 && res.headers.get('x-taskflow-edge-probe') === PROBE_TOKEN;
    await res.body?.cancel();
    bindingNote = bindingVerified
      ? 'verified: this edge returned the expected 401'
      : `unexpected status or route owner (${res.status})`;
  } catch {
    bindingVerified = false;
    bindingNote = 'self-probe could not reach the configured HTTP worker';
  }
  if (!bindingVerified || !previouslyVerified) console.info('[edge] HTTP probe:', bindingNote);
  if (!probeStopped) probeTimer = setTimeout(() => void selfProbe(), PROBE_INTERVAL_MS);
}

console.info('[edge] HTTP probe target', PROBE_BASE.origin);
probeTimer = setTimeout(() => void selfProbe(), PROBE_FIRST_MS);

const observers = [['stream-edge::events', ROUTE_PATH], ['stream-edge::healthz', '/edge-healthz'], ['stream-edge::readyz', '/edge-readyz']].map(([fn, path]) =>
  iii.observe({ function_id: 'http::on-request', args: { path, method: 'GET' } }, fn),
);
void Promise.all(observers.map(observer => observer.ready())).catch(error => {
  console.error('[edge] HTTP observer rejected:', error);
  process.exitCode = 1;
  void iii.shutdown();
});
async function shutdown() {
  probeStopped = true;
  clearTimeout(probeTimer);
  await Promise.allSettled(observers.map(observer => observer.dispose()));
  await iii.shutdown();
}
process.once('SIGTERM', () => { void shutdown(); });
process.once('SIGINT', () => { void shutdown(); });
console.log(`[edge] registered stream-edge functions; http bindings requested: ${ROUTE_PATH} (events), /edge-healthz, /edge-readyz — acceptance unverified until self-probe`);
