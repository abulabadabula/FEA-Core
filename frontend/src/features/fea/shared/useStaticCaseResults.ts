import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { AnalysisJob, JobResponse, ModalOverview, ResultManifest, ResultOverview, RevisionDetail } from '@/lib/backend/contracts';
import { StaticCaseResults } from './staticCaseResults';

export function useStaticCaseResults(api: FEAApi, project: string, scope: string, revision: RevisionDetail | null, job: JobResponse | null, overview: ResultOverview | ModalOverview | null, manifest: ResultManifest | null, enabled: boolean, cloud: boolean) {
  const inspection = useRef<{scope: string; revision: string; jobs: AnalysisJob[]; recent: boolean} | null>(null);
  const manager = useMemo(() => ({ collection: new StaticCaseResults(api, project, revision ?? { metadata: { revision_id: '', content_hash: '' } } as RevisionDetail, cloud), mounted: false, controller: null as AbortController | null, status: 'idle' as 'idle' | 'indexed' | 'loading' | 'ready' | 'error' }), [api, project, scope, revision?.metadata.revision_id, revision?.metadata.content_hash, cloud]);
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
  const load = useCallback(async (metadataOnly = false) => {
    if (manager.controller || !manager.mounted || !revision || !overview) return;
    const refresh = manager.status === 'ready';
    const controller = new AbortController(); manager.controller = controller; manager.status = 'loading';
    const active = () => manager.mounted && current.current === manager;
    setState({ manager, status: 'loading', error: '', ready: 0, total: 0 });
    try {
      const saved = inspection.current;
      const matching = saved?.scope === scope && saved.revision === revision.metadata.revision_id;
      const jobs = matching && !refresh ? saved.jobs : undefined;
      if (metadataOnly) {
        if (jobs) await manager.collection.loadRunMetadata(jobs, controller.signal);
        if (active()) {
          manager.status = 'indexed';
          setState({ manager, status: 'indexed', error: '', ready: 0, total: jobs?.length ?? 0 });
        }
        return;
      }
      const total = await manager.collection.loadAll(controller.signal, (ready, total) => { if (active()) setState({ manager, status: 'loading', error: '', ready, total }); }, jobs);
      if (active()) { manager.status = 'ready'; setState({ manager, status: 'ready', error: '', ready: total, total }); }
    } catch (failure) {
      if (active()) { manager.status = 'error'; setState(value => ({ ...value, manager, status: 'error', error: controller.signal.aborted ? 'RESULT_SET_PAUSED' : failure instanceof Error ? failure.message : 'RESULT_SET_LOAD_FAILED' })); }
    } finally { if (manager.controller === controller) manager.controller = null; }
  }, [manager, revision, overview, scope]);
  useEffect(() => {
    const saved = inspection.current;
    if (enabled && overview && !document.hidden && manager.status === 'idle' &&
        saved?.recent && saved.scope === scope && saved.revision === overview.revision_id)
      void load(true);
  }, [enabled, overview, manager, load, scope]);
  const cancel = useCallback(() => { manager.controller?.abort(); manager.collection.pool.cancel(); }, [manager]);
  useEffect(() => { if (!enabled && manager.controller) cancel(); }, [enabled, manager, cancel]);
  useEffect(() => {
    const hidden = () => { if (document.hidden && manager.controller) cancel(); };
    document.addEventListener('visibilitychange', hidden); return () => document.removeEventListener('visibilitychange', hidden);
  }, [manager, cancel]);
  const analyses = manager.collection.options();
  return { ...state, status: state.manager === manager ? state.status : 'idle', error: state.manager === manager ? state.error : '', pool: manager.collection.pool, modalPool: manager.collection.modalPool, analyses, entries: analyses.filter(entry => entry.kind === 'linear_static'), cached: (id: string) => manager.collection.cached(id), metadata: (id: string) => manager.collection.metadata(id), load: () => load(), cancel,
    clearSeed: () => { inspection.current = null; },
    seedJobs: (revision: string, jobs: AnalysisJob[], recent = false) => {
      inspection.current = { scope, revision, jobs: jobs.filter(job => job.revision_id === revision), recent };
    } };
}
