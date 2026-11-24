import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { ResultManifest, ResultOverview, ResultQuery } from '@/lib/backend/contracts';
import type { QueryPage } from './resultLoading';
import { queryResultData, type ResultData } from './resultData';
import { StaticResultPool } from './staticResultPool';

export function useStaticResultData(api: FEAApi, project: string, identity: string, overview: ResultOverview | null, manifest: ResultManifest | null, enabled: boolean, sharedPool?: StaticResultPool) {
  const owned = useMemo(() => ({ pool: new StaticResultPool(api, project, overview?.revision_id ?? '', false), mounted: false }), [api, project, identity, overview?.revision_id]);
  const pool = sharedPool ?? owned.pool;
  useSyncExternalStore(pool.subscribe, pool.snapshot, pool.snapshot);
  useEffect(() => {
    owned.mounted = true;
    return () => { owned.mounted = false; queueMicrotask(() => { if (!owned.mounted) owned.pool.dispose(); }); };
  }, [owned]);
  const binding = overview && manifest ? JSON.stringify([identity, project, overview.result_id, overview.revision_id, overview.provenance, manifest.artifacts]) : '';
  const current = useRef(binding); current.current = binding;
  const manager = useMemo(() => ({ value: null as ResultData | null, promise: null as Promise<ResultData> | null, disposed: false }), [binding, api, pool]);
  const [state, setState] = useState<{ binding: string; status: 'loading' | 'ready' | 'error'; error: string }>({ binding: '', status: 'loading', error: '' });
  useEffect(() => {
    manager.disposed = false;
    return () => {
      manager.disposed = true; manager.value = null;
    };
  }, [manager]);
  const load = useCallback(async (): Promise<ResultData> => {
    if (!binding || !overview || !manifest || manager.disposed) throw new Error('RESULT_UNAVAILABLE');
    const cached = pool.get(overview, manifest); if (cached) return cached;
    if (manager.value) return manager.value;
    if (manager.promise) return manager.promise;
    setState({ binding, status: 'loading', error: '' });
    manager.promise = (async () => {
      try {
        const data = await pool.load(overview, manifest);
        if (current.current !== binding || manager.disposed) throw new DOMException('Result changed', 'AbortError');
        manager.value = data; setState({ binding, status: 'ready', error: '' });
        return data;
      } catch (error) {
        if (current.current === binding && !manager.disposed) setState({ binding, status: 'error', error: error instanceof Error ? error.message : 'RESULT_DOWNLOAD_FAILED' });
        throw error;
      }
    })();
    const flight = manager.promise;
    const clear = () => { if (manager.promise === flight) manager.promise = null; };
    void flight.then(clear, clear);
    return flight;
  }, [binding, manager, manifest, overview, pool]);
  useEffect(() => { if (enabled && binding) void load().catch(() => {}); }, [enabled, binding, load]);
  const query: QueryPage = useCallback(async (request: ResultQuery, signal, observe) => {
    signal.throwIfAborted(); const data = await load(); signal.throwIfAborted();
    if (!overview || current.current !== binding) throw new Error('RESULT_BINDING_INVALID');
    const page = queryResultData(data, overview, request);
    observe({ receivedBytes: 0, decodedBytes: new TextEncoder().encode(JSON.stringify(page)).length, decodeMs: 0, elapsedMs: 0, cacheValidated: true });
    return page;
  }, [binding, load, overview]);
  const cached = overview && manifest ? pool.get(overview, manifest) : null;
  return { binding, data: cached ?? (state.binding === binding && state.status === 'ready' ? manager.value : null), status: cached ? 'ready' : !binding ? 'idle' : state.binding === binding ? state.status : 'idle', error: cached ? '' : state.binding === binding ? state.error : '', load, query, cancel: () => { if (overview && manifest) pool.cancel(overview, manifest); } };
}
export type StaticResultData = ReturnType<typeof useStaticResultData>;
