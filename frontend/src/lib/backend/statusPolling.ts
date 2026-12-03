/** One in-flight status read; cloud polling has a wall deadline and pauses when hidden. */
export function startStatusPolling(
  step: (signal: AbortSignal) => Promise<boolean>,
  failed: (failure: unknown) => void,
  paused: () => void,
  cloud: boolean,
): () => void {
  let stopped = false;
  let nextAllowed = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let request: AbortController | undefined;
  const deadline = cloud ? setTimeout(() => { stop(); paused(); }, 120000) : undefined;
  function stop() {
    stopped = true;
    clearTimeout(timer); clearTimeout(deadline); request?.abort();
    document.removeEventListener('visibilitychange', visibility);
  }
  function schedule() {
    if (stopped || request || (cloud && document.hidden)) return;
    clearTimeout(timer);
    timer = setTimeout(() => void poll(), Math.max(0, nextAllowed - Date.now()));
  }
  function visibility() {
    if (document.hidden) { clearTimeout(timer); request?.abort(); }
    else schedule();
  }
  async function poll() {
    if (stopped || (cloud && document.hidden)) return;
    const controller = new AbortController(); request = controller;
    nextAllowed = Date.now() + (cloud ? 5000 : 1000);
    try {
      if (await step(controller.signal)) { stop(); return; }
    } catch (failure) {
      if (!controller.signal.aborted) { stop(); failed(failure); }
    } finally {
      request = undefined;
      schedule();
    }
  }
  if (cloud) document.addEventListener('visibilitychange', visibility);
  schedule();
  return stop;
}


/** A hidden tab only schedules the deadline. Visibility changes rearm the next eligible read. */
export function waitForVisiblePoll(
  notBefore: number, deadline: number, signal: AbortSignal, now = () => performance.now(),
): Promise<boolean> {
  signal.throwIfAborted();
  const page = typeof document === 'undefined' ? undefined : document;
  return new Promise((resolve, reject) => {
    let timer: ReturnType<typeof setTimeout>;
    let wasHidden = !!page?.hidden;
    const cleanup = () => {
      clearTimeout(timer);
      page?.removeEventListener('visibilitychange', schedule);
      signal.removeEventListener('abort', abort);
    };
    const abort = () => { cleanup(); reject(signal.reason); };
    function schedule() {
      clearTimeout(timer);
      const tick = now();
      if (tick >= deadline) {
        cleanup();
        reject(new Error('JOB_WATCH_PAUSED'));
        return;
      }
      if (page?.hidden) wasHidden = true;
      else if (tick >= notBefore) {
        cleanup();
        resolve(wasHidden);
        return;
      }
      timer = setTimeout(schedule, (page?.hidden ? deadline : Math.min(notBefore, deadline)) - tick);
    }
    signal.addEventListener('abort', abort, { once: true });
    page?.addEventListener('visibilitychange', schedule);
    schedule();
  });
}
