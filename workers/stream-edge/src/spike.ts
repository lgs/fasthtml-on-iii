// STREAM-EDGE SPIKE (timeboxed feasibility probe, answers two unknowns only):
//   (a) Do incremental response-channel writes reach the browser as chunked
//       SSE, or does the http worker buffer until the handler returns?
//   (b) Is a client disconnect observable at the handler (writer error/close,
//       and how fast)?
// Route is the spike-only literal path /events-probe (GET). ui::http_entry owns
// literal /events and the http provider rejects same-route/different-id
// bindings. NOT a production edge: when a session cookie is present it is
// verified through auth::verify, but with no cookie the request continues in
// probe mode. The production edge must reject unverified connections.
import { registerWorker } from 'iii-sdk';
// No ChannelWriter type export; use a structural local interface instead.
interface ChannelWriter { stream: { write: (b: Buffer, cb?: (e?: unknown) => void) => boolean; on: (ev: string, cb: (a?: unknown) => void) => void; destroyed?: boolean }; sendMessage: (m: string) => void; close: () => void }

const iii = registerWorker(process.env.III_URL ?? 'ws://127.0.0.1:49134', {
  workerName: 'stream-edge',
  workerDescription: 'SSE spike: chunked streaming + disconnect observability over the http provider',
});

const KEEPALIVE_MS = 2000;   // must stay far below the http worker idle bound
const MAX_HOLD_MS = 90_000;

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

function sseFrame(event: string, data: string): Buffer {
  return Buffer.from(`event: ${event}\ndata: ${data}\n\n`, 'utf8');
}

interface VerifyResult { ok: boolean; user_id?: string; tenant_id?: string; email?: string; }

// One-shot auth reachability probe at startup (evidence for the report).
setTimeout(() => {
  iii.call({ function_id: 'auth::verify', payload: { session_id: 'spike-probe' }, timeoutMs: 3000 })
    .then((res) => console.log('[spike] auth::verify reachable, result:', JSON.stringify(res)))
    .catch((err: any) => console.log('[spike] auth::verify probe failed:', err?.code ?? err?.message ?? String(err)));
}, 1500);

iii.registerFunction('stream-edge::events_probe', async (data: any) => {
  const started = Date.now();
  console.log('[spike] request keys:', Object.keys(data ?? {}).join(','),
    '| method:', data?.method, '| query:', JSON.stringify(data?.query_params ?? {}));

  const writer = data?.response as ChannelWriter | undefined as unknown as { stream: NodeJS.WritableStream & { write: (b: Buffer, cb?: (e?: unknown) => void) => boolean; on: (ev: string, cb: (a?: unknown) => void) => void; destroyed?: boolean }; sendMessage: (m: string) => void; close: () => void } | undefined;
  if (!writer || typeof writer.sendMessage !== 'function' || !writer.stream) {
    console.error('[spike] FATAL: response channel not resolved in payload. raw keys:',
      Object.keys(data ?? {}), 'response typeof:', typeof data?.response);
    try { console.error('[spike] response value:', JSON.stringify(data?.response)); } catch { /* cyclic */ }
    return { status_code: 500, body: 'response channel not resolved' };
  }

  // (b) observability: channel teardown destroys this stream.
  let tornDown: string | null = null;
  writer.stream.on('error', (err: any) => {
    tornDown = tornDown ?? `stream error: ${err?.code ?? err?.message ?? 'unknown'}`;
    console.error('[spike] WRITER ERROR at', Date.now() - started, 'ms:', err?.code ?? '', err?.message ?? '');
  });
  writer.stream.on('close', () => {
    tornDown = tornDown ?? 'stream close';
    console.error('[spike] WRITER CLOSED at', Date.now() - started, 'ms; tornDown=', tornDown);
  });

  // Session cookie -> auth::verify; absence -> explicit probe mode.
  const cookieRaw = Array.isArray(data?.headers?.cookie) ? String(data.headers.cookie[0]) : String(data?.headers?.cookie ?? '');
  const m = /(?:^|;\s*)taskflow_session=([^;]+)/.exec(cookieRaw);
  let authNote = 'probe-mode (no session cookie presented)';
  if (m) {
    try {
      const verified = await iii.call({ function_id: 'auth::verify', payload: { session_id: m[1] }, timeoutMs: 3000 }) as VerifyResult;
      if (verified && verified.ok) {
        authNote = `authenticated tenant=${verified.tenant_id} user=${verified.user_id}`;
      } else {
        writer.sendMessage(JSON.stringify({ type: 'set_status', status_code: 401 }));
        writer.sendMessage(JSON.stringify({ type: 'set_headers', headers: { 'content-type': 'text/plain', 'cache-control': 'no-store' } }));
        writer.stream.write(Buffer.from('unauthorized'));
        writer.close();
        return null;
      }
    } catch (err: any) {
      authNote = `probe-mode (auth::verify unavailable: ${err?.code ?? err?.message ?? 'error'})`;
    }
  }

  // Control is TEXT frames; SSE body is BINARY frames (non-control text is
  // skipped by the reader, so SSE bytes must never ride sendMessage).
  writer.sendMessage(JSON.stringify({ type: 'set_status', status_code: 200 }));
  writer.sendMessage(JSON.stringify({ type: 'set_headers', headers: {
    'content-type': 'text/event-stream; charset=utf-8',
    'cache-control': 'no-store',
    'x-accel-buffering': 'no',
  } }));

  const write = (buf: Buffer) => new Promise<void>((resolve, reject) => {
    if (writer.stream.destroyed) { reject(new Error('writer destroyed')); return; }
    writer.stream.write(buf, (err) => (err ? reject(err) : resolve()));
  });

  await write(Buffer.from(`: probe connected auth=${authNote}\n\n`, 'utf8'));
  await write(sseFrame('probe', JSON.stringify({ note: 'first event', t: Date.now() - started })));
  console.log('[spike] initial frames written at', Date.now() - started, 'ms');

  let seq = 0;
  while (Date.now() - started < MAX_HOLD_MS) {
    await sleep(KEEPALIVE_MS);
    if (tornDown) { console.error('[spike] teardown observed; leaving hold loop at', Date.now() - started, 'ms'); break; }
    seq += 1;
    try {
      await write(sseFrame('keepalive', JSON.stringify({ seq, t: Date.now() - started })));
      if (seq <= 3) console.log('[spike] keepalive', seq, 'written at', Date.now() - started, 'ms');
    } catch (err: any) {
      console.error('[spike] write failed at', Date.now() - started, 'ms:', err?.message ?? String(err));
      break;
    }
  }
  console.log('[spike] handler returning after', Date.now() - started, 'ms; tornDown=', tornDown);
  return null;
});

console.log('[spike] stream-edge registered function + pending http binding (binding unverified until first request)');

const route = iii.observe({ function_id: 'http::on-request', args: { path: '/events-probe', method: 'GET' } }, 'stream-edge::events_probe');
void route.ready().catch(error => { console.error(error); process.exitCode = 1; void iii.shutdown(); });
