import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { AnalysisJob, JobResponse, ModalOverview, ResultManifest, ResultOverview, RevisionDetail } from '@/lib/backend/contracts';
import { StaticCaseResults } from './staticCaseResults';

const POSTPROCESSING_CLOSED = Symbol('postprocessing closed');

export function useStaticCaseResults(api: FEAApi, project: string, scope: string, revision: RevisionDetail | null, job: JobResponse | null, overview: ResultOverview | ModalOverview | null, manifest: ResultManifest | null, enabled: boolean, cloud: boolean) {
  const inspection = useRef<{scope: string; revision: string; jobs: AnalysisJob[]} | null>(null);
  const manager = useMemo(() => ({
    collection: new StaticCaseResults(api, project, revision ?? { metadata: { revision_id: '', content_hash: '' } } as RevisionDetail, cloud),
    mounted: false,
    revisionId: revision?.metadata.revision_id,
    inspectedJobs: new Set<string>(),
    controller: null as AbortController | null,
    status: 'idle' as 'idle' | 'loading' | 'ready' | 'error',
  }), [api, project, scope, revision?.metadata.revision_id, revision?.metadata.content_hash, cloud]);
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
    const refresh = manager.status === 'ready';
    const controller = new AbortController(); manager.controller = controller; manager.status = 'loading';
    const active = () => manager.mounted && current.current === manager;
    setState({ manager, status: 'loading', error: '', ready: 0, total: 0 });
    try {
      const saved = inspection.current;
      const matching = saved?.scope === scope && saved.revision === revision.metadata.revision_id;
      const jobs = matching && !refresh ? saved.jobs : undefined;
      const total = await manager.collection.loadAll(controller.signal, (ready, total) => { if (active()) setState({ manager, status: 'loading', error: '', ready, total }); }, jobs);
      controller.signal.throwIfAborted();
      if (active()) {
        if (jobs) manager.inspectedJobs = new Set(jobs.map(job => job.job_id));
        manager.status = 'ready';
        setState({ manager, status: 'ready', error: '', ready: total, total });
      }
    } catch (failure) {
      if (!active()) return;
      if (controller.signal.reason === POSTPROCESSING_CLOSED) {
        manager.status = 'idle';
        setState({ manager, status: 'idle', error: '', ready: 0, total: 0 });
      } else {
        manager.status = 'error';
        setState(value => ({ ...value, manager, status: 'error', error: controller.signal.aborted ? 'RESULT_SET_PAUSED' : failure instanceof Error ? failure.message : 'RESULT_SET_LOAD_FAILED' }));
      }
    } finally { if (manager.controller === controller) manager.controller = null; }
  }, [manager, revision, overview, scope]);
  const startAutomatically = useCallback(() => {
    if (enabled && overview && !document.hidden && manager.status === 'idle') void load();
  }, [enabled, overview, manager, load]);
  useEffect(() => { startAutomatically(); }, [startAutomatically, state.status]);
  const cancel = useCallback(() => { manager.controller?.abort(); manager.collection.pool.cancel(); }, [manager]);
  useEffect(() => {
    if (!enabled && manager.controller) {
      manager.controller.abort(POSTPROCESSING_CLOSED);
      manager.collection.pool.cancel();
    }
  }, [enabled, manager]);
  useEffect(() => {
    const visibility = () => {
      if (document.hidden && manager.controller) cancel();
      else startAutomatically();
    };
    document.addEventListener('visibilitychange', visibility);
    return () => document.removeEventListener('visibilitychange', visibility);
  }, [manager, cancel, startAutomatically]);
  const analyses = manager.collection.options();
  return { ...state, status: state.manager === manager ? state.status : 'idle', error: state.manager === manager ? state.error : '', pool: manager.collection.pool, modalPool: manager.collection.modalPool, analyses, entries: analyses.filter(entry => entry.kind === 'linear_static'), cached: (id: string) => manager.collection.cached(id), metadata: (id: string) => manager.collection.metadata(id), load, cancel,
    clearSeed: () => { inspection.current = null; },
    seedJobs: (revision: string, jobs: AnalysisJob[]) => {
      const scopedJobs = jobs.filter(job => job.revision_id === revision);
      inspection.current = { scope, revision, jobs: scopedJobs };
      if (revision === manager.revisionId && manager.status === 'ready' && scopedJobs.some(job =>
        job.state === 'succeeded' && (job.kind ?? 'analysis') === 'analysis' &&
        !manager.collection.metadata(job.job_id) && !manager.inspectedJobs.has(job.job_id))) {
        manager.status = 'idle';
        setState({ manager, status: 'idle', error: '', ready: 0, total: 0 });
      }
    } };
}
