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
