import { useEffect, useRef, useState } from 'react';
import { acceptRunStatus, followServerRun, type RunPollTiming } from '@/lib/backend/analysisRun';
import { APIError, type FEAApi } from '@/lib/backend/api';
import { pause, watchJob } from '@/lib/backend/events';
import type { AnalysisJob, FrozenPlan, PrescribedDisplacement, RevisionDetail } from '@/lib/backend/contracts';
import { canReplaceBatch, CLOUD_BATCH_SUBMISSION_INTERVAL, createStaticBatch, parseStaticBatch, runStaticBatch, selectedBatchCases, staticBatchChoice, type StaticBatch } from '@/lib/backend/staticBatch';

interface Context {
  api: FEAApi; project: string; scope: string; cloud: boolean;
  revision: RevisionDetail | null; source: string;
  assertAvailable: () => void;
  onFailure?: (error: unknown) => void;
  reviewPlans: (ids: string[], engine: string, prescribed: PrescribedDisplacement[], signal: AbortSignal, revision?: RevisionDetail) => Promise<FrozenPlan[]>;
  onUpdate?: (batch: StaticBatch) => void;
  onCompleted?: (batch: StaticBatch, jobs: AnalysisJob[]) => void;
  onPollTiming?: (timing: RunPollTiming) => void;
  beforeRequest?: (write:boolean, signal:AbortSignal) => Promise<void>;
  onProgress?: (job:string,state:string,phase?:string|null,error?:string|null) => void;
}
interface State { scope: string; batch: StaticBatch | null; active: boolean; error: string }
const message = (error: unknown) => error instanceof Error && /^[A-Z_]+$/.test(error.message) ? error.message : 'BATCH_REQUEST_UNCONFIRMED';

export function useStaticBatch(context: Context) {
  const latest = useRef(context); latest.current = context;
  const storageKey = `fea-static-batch/1:${context.scope}`;
  const request = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const read = () => parseStaticBatch(localStorage.getItem(storageKey), context.scope);
  const [state, setState] = useState<State>(() => {
    try { return { scope: context.scope, batch: read(), active: false, error: '' }; }
    catch (error) { return { scope: context.scope, batch: null, active: false, error: message(error) }; }
  });
  useEffect(() => {
    mounted.current = true;
    try { setState({ scope: context.scope, batch: read(), active: false, error: '' }); }
    catch (error) { setState({ scope: context.scope, batch: null, active: false, error: message(error) }); }
    return () => { mounted.current = false; request.current?.abort(); request.current = null; };
  }, [context.scope, context.api]);
  const visible = state.scope === context.scope ? state : { scope: context.scope, batch: null, active: false, error: '' };
  function assertIdentity() {
    if (!mounted.current || latest.current.scope !== context.scope || latest.current.api !== context.api) throw new APIError('ANALYSIS_IDENTITY_CHANGED');
  }
  function persist(batch: StaticBatch, expected: string | null) {
    assertIdentity();
    const previous = read();
    if ((previous?.id ?? null) !== expected) throw new APIError('BATCH_RECOVERY_CHANGED');
    const text = JSON.stringify(batch); parseStaticBatch(text, context.scope);
    try { localStorage.setItem(storageKey, text); } catch { throw new APIError('BATCH_STORAGE_UNAVAILABLE'); }
    setState(value => ({ ...value, scope: context.scope, batch, error: '' }));
    latest.current.onUpdate?.(batch);
  }
  async function operate<T>(work: (batch: StaticBatch | null, signal: AbortSignal) => Promise<T>): Promise<T | undefined> {
    if (request.current) return;
    const controller = new AbortController(); request.current = controller;
    setState(value => ({ ...value, scope: context.scope, active: true, error: '' }));
    try {
      // Serialize across tabs as well as React event handlers. No unsafe fallback.
      if (!navigator.locks) throw new APIError('BATCH_BROWSER_LOCK_REQUIRED');
      return await navigator.locks.request(storageKey, { ifAvailable: true }, async lock => {
        if (!lock) throw new APIError('BATCH_OTHER_TAB_BUSY');
        controller.signal.throwIfAborted(); assertIdentity();
        const stored = read();
        if ((stored?.id ?? null) !== (visible.batch?.id ?? null)) {
          setState(value => ({ ...value, batch: stored }));
          throw new APIError('BATCH_RECOVERY_CHANGED');
        }
        return await work(stored, controller.signal);
      });
    } catch (error) {
      if (mounted.current && latest.current.scope === context.scope && latest.current.api === context.api) {
        setState(value => ({ ...value, error: controller.signal.aborted ? 'BATCH_PAUSED' : message(error) }));
        if (!controller.signal.aborted) latest.current.onFailure?.(error);
      }
    } finally {
      if (request.current === controller) request.current = null;
      if (mounted.current && latest.current.scope === context.scope && latest.current.api === context.api) setState(value => ({ ...value, active: false }));
    }
  }
  function assertCurrentSource(batch?: StaticBatch, prepared?: RevisionDetail) {
    assertIdentity();
    const current = latest.current;
    current.assertAvailable();
    const revision = prepared ?? current.revision;
    if (!revision || revision.source_document !== current.source || batch && revision.metadata.revision_id !== batch.revisionId) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
    if (typeof document !== 'undefined' && document.hidden) throw new APIError('BATCH_TAB_HIDDEN');
  }
  async function executeBatch(batch: StaticBatch, choice: string, signal: AbortSignal, prepared?: RevisionDetail, freshPlans: FrozenPlan[] = []) {
    const reviewed=new Map(freshPlans.map(value=>[value.plan.plan_id,value]));
    const progress=(id:string,state:string,phase?:string|null,error?:string|null)=>{assertIdentity();latest.current.onProgress?.(id,state,phase,error);};
    if (context.cloud && (batch.serverManaged || !batch.entries.some(entry => entry.attempted))) {
      if (!batch.serverManaged) {
        assertCurrentSource(batch, prepared);
        if (choice !== batch.choice) throw new APIError('BATCH_SELECTION_CHANGED');
      }
      await latest.current.beforeRequest?.(true, signal);
      return followServerRun(context.api, context.project, batch, signal,
        next => persist(next, batch.id), progress, assertIdentity, {
          onCompleted: jobs => latest.current.onCompleted?.(batch, jobs),
          onPollTiming: timing => latest.current.onPollTiming?.(timing),
        });
    }
    return runStaticBatch(batch, {
        project: context.project, signal, interval: context.cloud ? CLOUD_BATCH_SUBMISSION_INTERVAL : 0, now: Date.now,
        assertIdentity, assertCurrentSource: () => { assertCurrentSource(batch, prepared); if (choice !== batch.choice) throw new APIError('BATCH_SELECTION_CHANGED'); },
        save: next => persist(next, batch.id),
        plan: async (id, s) => {const fresh=reviewed.get(id);if(fresh){reviewed.delete(id);return fresh;}await latest.current.beforeRequest?.(false,s);return context.api.frozenPlan(context.project,id,s);},
        submit: async (plan, key, s) => {await latest.current.beforeRequest?.(true,s);assertIdentity();s.throwIfAborted();const value=await context.api.submit(context.project,plan,key,s);progress(value.job_id,value.state,value.phase,value.error_code);return value;},
        job: async (id, s) => {const value=await context.api.job(context.project,id,s);progress(id,value.state,value.phase,value.error_code);return value;},
        watch: (id, after, s, onJob, onSequence) => watchJob(context.api, context.project, id, { pollOnly: context.cloud, after, signal: s, onEvent: event => progress(id,event.state,event.phase), onStatus: value=>{onJob(value);progress(id,value.state,value.phase,value.error_code);}, onSequence }),
        delay: pause,
      });
  }
  function assertFinished() {
    assertIdentity(); const stored = read();
    if (request.current || !canReplaceBatch(stored)) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
    if (!stored && canReplaceBatch(visible.batch)) return;
    if ((stored?.id ?? null) !== (visible.batch?.id ?? null)) throw new APIError('BATCH_RECOVERY_CHANGED');
  }
  return {
    ...visible, replaceable: canReplaceBatch(visible.batch), assertFinished,
    refreshStatus: () => operate(async (batch, signal) => {
      if (!batch?.serverManaged) return;
      const status = await context.api.runStatus(context.project, batch.id, signal);
      signal.throwIfAborted();
      const updated = acceptRunStatus(batch, status, context.project);
      persist(updated, batch.id);
      if (updated.status === 'completed') latest.current.onCompleted?.(updated, status.jobs.filter(job => job !== null));
    }),
    stopRemaining: () => operate(async (batch, signal) => {
      if (!batch?.serverManaged) return;
      const value = await context.api.pauseRun(context.project, batch.id, signal);
      persist(acceptRunStatus(batch, value, context.project), batch.id);
    }),
    clearFinished: async (modelLoad?: { signal: AbortSignal; backup: () => void; cleanedRuns: ReadonlySet<string> }) => {
      const assertCurrent = () => {
        modelLoad?.signal.throwIfAborted();
        assertIdentity();
        if (request.current) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
      };
      assertCurrent();
      const expected = visible.batch;
      if (!expected && !read()) {
        modelLoad?.backup();
        return;
      }
      if (!navigator.locks) throw new APIError('BATCH_BROWSER_LOCK_REQUIRED');
      await navigator.locks.request(storageKey, { ifAvailable: true }, async lock => {
        if (!lock) throw new APIError('BATCH_OTHER_TAB_BUSY');
        assertCurrent();
        let stored = read();
        const confirmed = (value: StaticBatch | null) => !!value && modelLoad?.cleanedRuns.has(value.id);
        if (stored ? stored.id !== expected?.id : !canReplaceBatch(expected) && !confirmed(expected)) {
          throw new APIError('BATCH_RECOVERY_CHANGED');
        }
        if (modelLoad && stored?.serverManaged && !canReplaceBatch(stored) && !confirmed(stored)) {
          // Loading a model may confirm the saved run. Only explicit resume may advance it.
          const status = await context.api.runStatus(context.project, stored.id, modelLoad.signal);
          assertCurrent();
          stored = acceptRunStatus(stored, status, context.project);
          if (!canReplaceBatch(stored)) persist(stored, stored.id);
        }
        if (!canReplaceBatch(stored) && !confirmed(stored)) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
        modelLoad?.backup();
        if (stored) localStorage.removeItem(storageKey);
        setState({ scope: context.scope, batch: null, active: false, error: '' });
      });
    },
    review: (ids: string[], engine: string, prescribed: PrescribedDisplacement[]) => operate(async (old, signal) => {
      selectedBatchCases(ids);
      if (!canReplaceBatch(old)) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
      assertCurrentSource(); const revision = latest.current.revision!;
      const plans = await latest.current.reviewPlans(ids, engine, prescribed, signal);
      signal.throwIfAborted(); assertCurrentSource();
      if (latest.current.revision?.metadata.revision_id !== revision.metadata.revision_id) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
      const batch = createStaticBatch(context.scope, staticBatchChoice(ids, engine, prescribed), ids, plans);
      persist(batch, old?.id ?? null);
    }),
    start: (choice: string) => operate(async (batch, signal) => {
      if (!batch) throw new APIError('BATCH_REVIEW_REQUIRED');
      latest.current.assertAvailable();
      return executeBatch(batch, choice, signal);
    }),
    execute: (ids: string[], engine: string, prescribed: PrescribedDisplacement[], prepare: (signal: AbortSignal) => Promise<RevisionDetail | {revision:RevisionDetail;plans:FrozenPlan[]}>, choice = staticBatchChoice(ids, engine, prescribed)) => operate(async (old, signal) => {
      selectedBatchCases(ids);
      if (!canReplaceBatch(old)) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
      latest.current.assertAvailable();
      const startedAt = Date.now(), preparing = performance.now();
      const response = await prepare(signal), prepared='metadata' in response?response:response.revision;
      signal.throwIfAborted(); assertCurrentSource(undefined, prepared);
      const plans = 'metadata' in response?await latest.current.reviewPlans(ids, engine, prescribed, signal, prepared):response.plans;
      signal.throwIfAborted(); assertCurrentSource(undefined, prepared);
      if(plans.some(value=>value.plan.revision_id!==prepared.metadata.revision_id||value.plan.revision_hash!==prepared.metadata.content_hash))throw new APIError('PLAN_INPUT_BINDING_INVALID');
      const batch = createStaticBatch(context.scope, choice, ids, plans);
      batch.startedAt = startedAt;
      batch.preparationMs = performance.now() - preparing;
      persist(batch, old?.id ?? null);
      return executeBatch(batch, batch.choice, signal, prepared, plans);
    }),
    pause: () => request.current?.abort(),
    clear: () => operate(async batch => {
      if (!canReplaceBatch(batch)) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
      assertIdentity(); localStorage.removeItem(storageKey);
      setState({ scope: context.scope, batch: null, active: false, error: '' });
    }),
  };
}
