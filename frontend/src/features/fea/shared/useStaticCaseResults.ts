import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { AnalysisJob, JobResponse, ModalOverview, ResultManifest, ResultOverview, RevisionDetail } from '@/lib/backend/contracts';
import { StaticCaseResults } from './staticCaseResults';

export function useStaticCaseResults(api: FEAApi, project: string, scope: string, revision: RevisionDetail | null, job: JobResponse | null, overview: ResultOverview | ModalOverview | null, manifest: ResultManifest | null, enabled: boolean, cloud: boolean) {
  const inspection = useRef<{scope: string; revision: string; jobs: AnalysisJob[]} | null>(null);
  const manager = useMemo(() => ({ collection: new StaticCaseResults(api, project, revision ?? { metadata: { revision_id: '', content_hash: '' } } as RevisionDetail, cloud), mounted: false, controller: null as AbortController | null, status: 'idle' as 'idle' | 'loading' | 'ready' | 'error' }), [api, project, scope, revision?.metadata.revision_id, revision?.metadata.content_hash, cloud]);
  const current = useRef(manager); current.current = manager;
  const [state, setState] = useState({ manager, status: 'idle', error: '', ready: 0, total: 0 });
  useSyncExternalStore(manager.collection.pool.subscribe, manager.collection.pool.snapshot, manager.collection.pool.snapshot);
  useEffect(() => {
    manager.mounted = true;
    return () => {
      manager.mounted = false;
      queueMicrotask(() => { if (!manager.mounted) { manager.controller?.abort(); manager.collection.dispose(); } });
    };
  }, [manager]);
  useEffect(() => {
    if (revision && job?.state === 'succeeded' && overview && manifest && job.job_id === overview.job_id && job.revision_id === revision.metadata.revision_id) {
      try { manager.collection.remember({ job, revision, overview, manifest }, true); }
      catch (failure) { manager.status = 'error'; setState(value => ({ ...value, manager, status: 'error', error: failure instanceof Error ? failure.message : 'RESULT_BINDING_INVALID' })); }
    }
  }, [manager, revision, job, overview, manifest]);
  const load = useCallback(async () => {
    if (manager.controller || !manager.mounted || !revision || !overview) return;
    const controller = new AbortController(); manager.controller = controller; manager.status = 'loading';
    const active = () => manager.mounted && current.current === manager;
    setState({ manager, status: 'loading', error: '', ready: 0, total: 0 });
    try {
      const saved = inspection.current;
      inspection.current = null;
      const jobs = saved?.scope === scope && saved.revision === revision.metadata.revision_id ? saved.jobs : undefined;
      const total = await manager.collection.loadAll(controller.signal, (ready, total) => { if (active()) setState({ manager, status: 'loading', error: '', ready, total }); }, jobs);
      if (active()) { manager.status = 'ready'; setState({ manager, status: 'ready', error: '', ready: total, total }); }
    } catch (failure) {
      if (active()) { manager.status = 'error'; setState(value => ({ ...value, manager, status: 'error', error: controller.signal.aborted ? 'RESULT_SET_PAUSED' : failure instanceof Error ? failure.message : 'RESULT_SET_LOAD_FAILED' })); }
    } finally { if (manager.controller === controller) manager.controller = null; }
  }, [manager, revision, overview, scope]);
  useEffect(() => { if (enabled && overview && !document.hidden && manager.status === 'idle') void load(); }, [enabled, overview, manager, load]);
  const cancel = useCallback(() => { manager.controller?.abort(); manager.collection.pool.cancel(); }, [manager]);
  useEffect(() => { if (!enabled && manager.controller) cancel(); }, [enabled, manager, cancel]);
  useEffect(() => {
    const hidden = () => { if (document.hidden && manager.controller) cancel(); };
    document.addEventListener('visibilitychange', hidden); return () => document.removeEventListener('visibilitychange', hidden);
  }, [manager, cancel]);
  const analyses = manager.collection.options();
  return { ...state, status: state.manager === manager ? state.status : 'idle', error: state.manager === manager ? state.error : '', pool: manager.collection.pool, modalPool: manager.collection.modalPool, analyses, entries: analyses.filter(entry => entry.kind === 'linear_static'), cached: (id: string) => manager.collection.cached(id), metadata: (id: string) => manager.collection.metadata(id), load, cancel,
    seedJobs: (revision: string, jobs: AnalysisJob[]) => { inspection.current = {scope, revision, jobs: jobs.filter(job => job.revision_id === revision)}; } };
}
