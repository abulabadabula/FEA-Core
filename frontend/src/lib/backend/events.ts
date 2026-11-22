import { APIError, FEAApi } from './api.ts';
import type { EventPage, JobEvent, JobResponse } from './contracts';

const terminal = new Set(['succeeded', 'failed', 'cancelled']);
export function pause(ms: number, signal: AbortSignal): Promise<void> {
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    const finish = () => { signal.removeEventListener('abort', aborted); resolve(); };
    const timer = setTimeout(finish, ms);
    function aborted() { clearTimeout(timer); signal.removeEventListener('abort', aborted); reject(signal.reason); }
    signal.addEventListener('abort', aborted, { once: true });
  });
}
export async function watchJob(api: FEAApi, project: string, id: string, options: {
  pollOnly?: boolean;
  after: number; signal: AbortSignal; onEvent: (event: JobEvent) => void;
  onSequence: (sequence: number) => void; onStatus: (job: JobResponse) => void;
}): Promise<JobResponse> {
  const { signal, onEvent, onSequence, onStatus } = options;
  let after = options.after;
  if (!Number.isSafeInteger(after) || after < 0) throw new APIError('API_EVENT_CURSOR_INVALID');
  const path = api.root(project) + `/analysis-jobs/${encodeURIComponent(id)}`;
  function status(job: JobResponse) {
    if (job.job_id !== id || job.project_id !== project) throw new APIError('API_JOB_BINDING_INVALID');
    onStatus(job); return job;
  }
  function sequence(value: string) {
    if (!/^[0-9]+$/.test(value) || !Number.isSafeInteger(Number(value))) throw new APIError('API_EVENT_CURSOR_INVALID');
    after = Number(value); onSequence(after);
  }
  function event(value: JobEvent) {
    if (value.job_id !== id || !Number.isSafeInteger(value.sequence)) throw new APIError('API_EVENT_BINDING_INVALID');
    if (value.sequence <= after) return;
    onEvent(value); sequence(String(value.sequence));
  }
  async function polling(): Promise<JobResponse> {
    const started = Date.now();
    let requests = 0, timedOut = false;
    const controller = new AbortController();
    const aborted = () => controller.abort(signal.reason);
    signal.addEventListener('abort', aborted, { once: true });
    const timer = options.pollOnly ? setTimeout(() => {
      timedOut = true; controller.abort();
    }, 120000) : undefined;
    const pollingSignal = options.pollOnly ? controller.signal : signal;
    function checkBudget() {
      if (options.pollOnly && (Date.now() - started >= 120000 || requests >= 48)) throw new APIError('JOB_WATCH_PAUSED');
      signal.throwIfAborted(); pollingSignal.throwIfAborted();
    }
    try {
      while (true) {
        checkBudget();
        if (options.pollOnly && typeof document !== 'undefined' && document.hidden) {
          await pause(1000, pollingSignal); continue;
        }
        requests++;
        const current = status(await api.job(project, id, pollingSignal));
        if (after > current.event_sequence) sequence('0');
        for (let pages = 0; pages < 100 && (!options.pollOnly || after < current.event_sequence); pages++) {
          if (options.pollOnly && typeof document !== 'undefined' && document.hidden) break;
          checkBudget(); requests++;
          const page = await api.json<EventPage>(`${path}/event-history?after=${after}&limit=100`, { signal: pollingSignal });
          const before = after;
          for (const item of page.items) event(item);
          if (!page.has_more) break;
          if (after === before || pages === 99) throw new APIError('API_CURSOR_STALLED');
        }
        if (terminal.has(current.state) && after >= current.event_sequence) return current;
        await pause(options.pollOnly ? 5000 : 1000, pollingSignal);
      }
    } catch (error) {
      if (timedOut && !signal.aborted) throw new APIError('JOB_WATCH_PAUSED');
      throw error;
    } finally {
      clearTimeout(timer); signal.removeEventListener('abort', aborted);
    }
  }
  if (options.pollOnly) return polling();
  while (true) {
    signal.throwIfAborted();
    const connection = new AbortController();
    const aborted = () => connection.abort(signal.reason);
    signal.addEventListener('abort', aborted, { once: true });
    const timer = setTimeout(() => connection.abort(), 45000);
    let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
    let fallback = false;
    try {
      const response = await api.check(await api.request(path + '/events', {
        signal: connection.signal, headers: { Accept: 'text/event-stream', 'Last-Event-ID': String(after) },
      }));
      if (!response.body || !response.headers.get('Content-Type')?.startsWith('text/event-stream')) {
        await response.body?.cancel(); fallback = true;
      } else {
        reader = response.body.getReader();
        const decoder = new TextDecoder('utf-8', { fatal: true });
        let pending = '', kind = 'message', frameId: string | null = null, lines: string[] = [], size = 0, complete = false;
        while (!complete) {
          const { done, value } = await reader.read();
          pending += done ? decoder.decode() : decoder.decode(value, { stream: true });
          let end;
          while ((end = pending.indexOf('\n')) !== -1) {
            const line = pending.slice(0, end).replace(/\r$/, ''); pending = pending.slice(end + 1);
            size += line.length;
            if (size > 65536) throw new APIError('API_EVENT_TOO_LARGE');
            if (!line) {
              if (lines.length) {
                const data = JSON.parse(lines.join('\n'));
                if (kind === 'job') {
                  if (frameId !== String(data.sequence)) throw new APIError('API_EVENT_CURSOR_INVALID');
                  event(data as JobEvent);
                }
                else if (kind === 'reset') sequence(frameId ?? String(data.after));
                else if (kind === 'complete') complete = true;
                else if (kind === 'error') throw new APIError(/^[A-Z][A-Z0-9_]{0,127}$/.test(data.code) ? data.code : 'API_EVENT_ERROR', 403);
              }
              kind = 'message'; frameId = null; lines = []; size = 0;
            } else if (line.startsWith('id:')) frameId = line.slice(3).trim();
            else if (line.startsWith('event:')) kind = line.slice(6).trim();
            else if (line.startsWith('data:')) lines.push(line.slice(5).replace(/^ /, ''));
          }
          if (pending.length > 65536) throw new APIError('API_EVENT_TOO_LARGE');
          if (done) break;
        }
        const current = status(await api.job(project, id, signal));
        if (terminal.has(current.state) && after >= current.event_sequence) return current;
      }
    } catch (error) {
      if (signal.aborted || error instanceof APIError && error.status < 500) throw error;
      fallback = true;
    } finally {
      clearTimeout(timer); signal.removeEventListener('abort', aborted);
      if (reader) { await reader.cancel().catch(() => {}); reader.releaseLock(); }
    }
    if (fallback) return polling();
    await pause(1000, signal);
  }
}
