/** Browser example. Use memory-held credentials; no token in URLs or persisted storage. */
export function createApi({ baseUrl, getToken = async () => null, getCsrf = () => null }) {
  const base = new URL(baseUrl);
  async function request(path, { headers: supplied, ...options } = {}) {
    const url = new URL(path, base);
    if (url.origin !== base.origin || !url.pathname.startsWith('/api/v1/')) {
      throw new Error('API URL outside configured origin');
    }
    const headers = new Headers(supplied);
    const token = await getToken();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const csrf = getCsrf();
    if (csrf && options.method && options.method !== 'GET') headers.set('X-CSRF-Token', csrf);
    return fetch(url, { ...options, headers, credentials: 'same-origin', cache: 'no-store' });
  }
  async function check(response) {
    if (response.ok) return response;
    const body = await response.json().catch(() => ({}));
    const error = new Error(body.code || `HTTP_${response.status}`);
    error.status = response.status;
    error.traceId = body.trace_id;
    throw error;
  }
  async function json(path, options) {
    return (await check(await request(path, options))).json();
  }
  async function post(path, body, { headers, ...options } = {}) {
    return json(path, {
      ...options, method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  }
  return { request, check, json, post };
}

const terminal = new Set(['succeeded', 'failed', 'cancelled']);
function delay(ms, signal) {
  signal?.throwIfAborted();
  return new Promise((resolve, reject) => {
    const done = () => { signal?.removeEventListener('abort', aborted); resolve(); };
    const timer = setTimeout(done, ms);
    function aborted() {
      clearTimeout(timer);
      signal.removeEventListener('abort', aborted);
      reject(signal.reason);
    }
    signal?.addEventListener('abort', aborted, { once: true });
  });
}

/** Persistent sequence is per job. Callbacks may store IDs/sequence, never the token. */
export async function watchJob(api, jobUrl, {
  after = 0, signal, onEvent = () => {}, onSequence = () => {}, onStatus = () => {},
  pollingOnly = false,
} = {}) {
  if (!Number.isSafeInteger(after) || after < 0) throw new Error('Invalid saved sequence');
  async function emit(type, data, id) {
    if (id != null) {
      if (!/^[0-9]+$/.test(id) || !Number.isSafeInteger(Number(id))) {
        throw new Error('Event sequence exceeds JavaScript integer precision');
      }
      const sequence = Number(id);
      if (type === 'job' && sequence <= after) return;
      after = sequence;
    }
    // Persist the sequence only after the consumer successfully applies the event.
    await onEvent(type, data);
    if (id != null) await onSequence(after);
    if (type === 'error') {
      const error = new Error(data.code);
      error.stopWatching = true;
      throw error;
    }
  }
  async function poll() {
    while (true) {
      signal?.throwIfAborted();
      const status = await api.json(jobUrl, { signal });
      if (status.event_sequence < after) {
        await emit('reset', { after: 0 }, '0');
      }
      let page;
      do {
        page = await api.json(`${jobUrl}/event-history?after=${after}&limit=100`, { signal });
        for (const event of page.items) await emit('job', event, String(event.sequence));
      } while (page.has_more);
      await onStatus(status);
      if (terminal.has(status.state) && after >= status.event_sequence) return status;
      await delay(1000, signal);
    }
  }
  if (pollingOnly) return poll();
  while (true) {
    signal?.throwIfAborted();
    let reader;
    try {
      const response = await api.check(await api.request(`${jobUrl}/events`, {
        signal, headers: { Accept: 'text/event-stream', 'Last-Event-ID': String(after) },
      }));
      if (!response.body || !response.headers.get('Content-Type')?.startsWith('text/event-stream')) {
        await response.body?.cancel();
        return poll();
      }
      reader = response.body.getReader();
      const decoder = new TextDecoder();
      let pending = '', kind = 'message', id = null, data = [], frameBytes = 0;
      let complete = false;
      async function line(value) {
        frameBytes += value.length;
        if (frameBytes > 65536) throw new Error('Oversized SSE frame');
        if (value === '') {
          if (data.length) {
            await emit(kind, JSON.parse(data.join('\n')), id);
            if (kind === 'complete') complete = true;
          }
          kind = 'message'; id = null; data = []; frameBytes = 0;
        } else if (value.startsWith('id:')) id = value.slice(3).trim();
        else if (value.startsWith('event:')) kind = value.slice(6).trim();
        else if (value.startsWith('data:')) data.push(value.slice(5).replace(/^ /, ''));
      }
      while (!complete) {
        const { done, value } = await reader.read();
        pending += done ? decoder.decode() : decoder.decode(value, { stream: true });
        let end;
        while ((end = pending.indexOf('\n')) !== -1) {
          const value = pending.slice(0, end).replace(/\r$/, '');
          pending = pending.slice(end + 1);
          await line(value);
        }
        if (pending.length > 65536) throw new Error('Oversized SSE line');
        if (done) break; // A partial final frame is not committed; replay resumes from last ID.
      }
      if (complete) {
        const status = await api.json(jobUrl, { signal });
        await onStatus(status);
        if (terminal.has(status.state)) return status;
      }
    } catch (error) {
      if (signal?.aborted || error.stopWatching ||
          (error.status && error.status < 500)) throw error;
      // Proxy/network failure: keep durable sequence and switch to bounded polling.
      return poll();
    } finally {
      if (reader) {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
      }
    }
    await delay(1000, signal); // Includes the server's normal maximum-duration reconnect.
  }
}
