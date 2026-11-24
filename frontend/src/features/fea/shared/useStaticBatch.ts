import { useEffect, useRef, useState } from 'react';
import { APIError, type FEAApi } from '@/lib/backend/api';
import { pause, watchJob } from '@/lib/backend/events';
import type { FrozenPlan, PrescribedDisplacement, RevisionDetail } from '@/lib/backend/contracts';
import { canReplaceBatch, CLOUD_BATCH_SUBMISSION_INTERVAL, createStaticBatch, parseStaticBatch, runStaticBatch, selectedBatchCases, staticBatchChoice, type StaticBatch } from '@/lib/backend/staticBatch';

interface Context {
  api: FEAApi; project: string; scope: string; cloud: boolean;
  revision: RevisionDetail | null; source: string;
  assertAvailable: () => void;
  onFailure?: (error: unknown) => void;
  reviewPlans: (ids: string[], engine: string, prescribed: PrescribedDisplacement[], signal: AbortSignal) => Promise<FrozenPlan[]>;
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
  }
  async function operate(work: (batch: StaticBatch | null, signal: AbortSignal) => Promise<void>) {
    if (request.current) return;
    const controller = new AbortController(); request.current = controller;
    setState(value => ({ ...value, scope: context.scope, active: true, error: '' }));
    try {
      // Serialize across tabs as well as React event handlers. No unsafe fallback.
      if (!navigator.locks) throw new APIError('BATCH_BROWSER_LOCK_REQUIRED');
      await navigator.locks.request(storageKey, { ifAvailable: true }, async lock => {
        if (!lock) throw new APIError('BATCH_OTHER_TAB_BUSY');
        controller.signal.throwIfAborted(); assertIdentity();
        const stored = read();
        if ((stored?.id ?? null) !== (visible.batch?.id ?? null)) {
          setState(value => ({ ...value, batch: stored }));
          throw new APIError('BATCH_RECOVERY_CHANGED');
        }
        await work(stored, controller.signal);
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
  function assertCurrentSource(batch?: StaticBatch) {
    assertIdentity();
    const current = latest.current;
    current.assertAvailable();
    if (!current.revision || current.revision.source_document !== current.source || batch && current.revision.metadata.revision_id !== batch.revisionId) throw new APIError('SAVE_CURRENT_EDITS_FIRST');
    if (typeof document !== 'undefined' && document.hidden) throw new APIError('BATCH_TAB_HIDDEN');
  }
  return {
    ...visible, replaceable: canReplaceBatch(visible.batch),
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
      await runStaticBatch(batch, {
        project: context.project, signal, interval: context.cloud ? CLOUD_BATCH_SUBMISSION_INTERVAL : 0, now: Date.now,
        assertIdentity, assertCurrentSource: () => { assertCurrentSource(batch); if (choice !== batch.choice) throw new APIError('BATCH_SELECTION_CHANGED'); },
        save: next => persist(next, batch.id),
        plan: (id, s) => context.api.frozenPlan(context.project, id, s),
        submit: (plan, key, s) => context.api.submit(context.project, plan, key, s),
        job: (id, s) => context.api.job(context.project, id, s),
        watch: (id, after, s, onJob, onSequence) => watchJob(context.api, context.project, id, { pollOnly: context.cloud, after, signal: s, onEvent: () => {}, onStatus: onJob, onSequence }),
        delay: pause,
      });
    }),
    pause: () => request.current?.abort(),
    clear: () => operate(async batch => {
      if (!canReplaceBatch(batch)) throw new APIError('BATCH_RESOLVE_CURRENT_TASK_FIRST');
      assertIdentity(); localStorage.removeItem(storageKey);
      setState({ scope: context.scope, batch: null, active: false, error: '' });
    }),
  };
}
