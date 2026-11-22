import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { ResultManifest, ResultOverview, ResultQuery } from '@/lib/backend/contracts';
import type { QueryPage } from './resultLoading';
import { decodeResultData, queryResultData, RESULT_DATA_BYTES, type ResultData } from './resultData';

export function useStaticResultData(api: FEAApi, project: string, identity: string, overview: ResultOverview | null, manifest: ResultManifest | null, enabled: boolean) {
  const binding = overview && manifest ? JSON.stringify([identity, project, overview.result_id, overview.revision_id, overview.provenance, manifest.artifacts]) : '';
  const current = useRef(binding); current.current = binding;
  const manager = useMemo(() => ({ value: null as ResultData | null, promise: null as Promise<ResultData> | null, controller: null as AbortController | null, disposed: false }), [binding, api]);
  const [state, setState] = useState<{ binding: string; status: 'loading' | 'ready' | 'error'; error: string }>({ binding: '', status: 'loading', error: '' });
  useEffect(() => {
    manager.disposed = false;
    return () => {
      manager.disposed = true; manager.value = null;
      // React development replay remounts effects synchronously; retain its single request.
      queueMicrotask(() => { if (manager.disposed) manager.controller?.abort(); });
    };
  }, [manager]);
  const load = useCallback(async (): Promise<ResultData> => {
    if (!binding || !overview || !manifest || manager.disposed) throw new Error('RESULT_UNAVAILABLE');
    if (manager.value) return manager.value;
    if (manager.promise) return manager.promise;
    const controller = new AbortController(); manager.controller = controller;
    setState({ binding, status: 'loading', error: '' });
    manager.promise = (async () => {
      try {
        const reference = manifest.artifacts[0];
        if (!reference || reference.byte_length > RESULT_DATA_BYTES) throw new Error('RESULT_DATA_TOO_LARGE');
        const blob = await api.downloadArtifact(project, reference, controller.signal, RESULT_DATA_BYTES);
        const data = await decodeResultData(await blob.arrayBuffer(), overview, manifest, controller.signal);
        controller.signal.throwIfAborted();
        if (current.current !== binding || manager.disposed) throw new DOMException('Result changed', 'AbortError');
        manager.value = data; setState({ binding, status: 'ready', error: '' });
        return data;
      } catch (error) {
        if (current.current === binding && !manager.disposed) setState({ binding, status: 'error', error: controller.signal.aborted ? 'Result download stopped. Retry when ready.' : error instanceof Error ? error.message : 'RESULT_DOWNLOAD_FAILED' });
        throw error;
      } finally { if (manager.controller === controller) manager.controller = null; }
    })();
    const flight = manager.promise;
    const clear = () => { if (manager.promise === flight) manager.promise = null; };
    void flight.then(clear, clear);
    return flight;
  }, [api, binding, manager, manifest, overview, project]);
  useEffect(() => { if (enabled && binding) void load().catch(() => {}); }, [enabled, binding, load]);
  const query: QueryPage = useCallback(async (request: ResultQuery, signal, observe) => {
    signal.throwIfAborted(); const data = await load(); signal.throwIfAborted();
    if (!overview || current.current !== binding) throw new Error('RESULT_BINDING_INVALID');
    const page = queryResultData(data, overview, request);
    observe({ receivedBytes: 0, decodedBytes: new TextEncoder().encode(JSON.stringify(page)).length, decodeMs: 0, elapsedMs: 0, cacheValidated: true });
    return page;
  }, [binding, load, overview]);
  return { binding, data: state.binding === binding && state.status === 'ready' ? manager.value : null, status: !binding ? 'idle' : state.binding === binding ? state.status : 'idle', error: state.binding === binding ? state.error : '', load, query, cancel: () => manager.controller?.abort() };
}
export type StaticResultData = ReturnType<typeof useStaticResultData>;
