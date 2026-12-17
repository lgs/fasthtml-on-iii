// No SDK connection at import time: lifecycle behavior is isolated-testable.
export function lifecycle(client: { shutdown(): Promise<void> }, graceMs = 25000) {
  const functions: { unregister(): void }[] = [];
  const observers: { dispose(): Promise<void> }[] = [];
  const active = new Set<Promise<unknown>>();
  let stopping = false;
  let stopped: Promise<void> | undefined;
  function retain<T extends { unregister(): void } | { dispose(): Promise<void> }>(ref: T, type: 'function' | 'observer'): T {
    if (type === 'function') functions.push(ref as { unregister(): void });
    else observers.push(ref as { dispose(): Promise<void> });
    return ref;
  }
  function wrap<T>(handler: (data: T) => any | Promise<any>) {
    return async (data: T) => {
      if (stopping) throw new Error('WORKER_DRAINING');
      const work = Promise.resolve().then(() => handler(data));
      active.add(work);
      try { return await work; } finally { active.delete(work); }
    };
  }
  function stop(): Promise<void> {
    if (stopped) return stopped;
    stopping = true;
    stopped = (async () => {
      await Promise.allSettled(observers.map(async ref => { await ref.dispose(); }));
      for (const ref of functions) {
        try { ref.unregister(); } catch { /* Best effort; disconnect is the final cleanup. */ }
      }
      let deadline: ReturnType<typeof setTimeout> | undefined;
      try {
        await Promise.race([
          Promise.allSettled([...active]),
          new Promise<void>(resolve => { deadline = setTimeout(resolve, graceMs); }),
        ]);
      } finally {
        if (deadline) clearTimeout(deadline);
        await client.shutdown();
      }
    })();
    return stopped;
  }
  return { retain, wrap, stop };
}
