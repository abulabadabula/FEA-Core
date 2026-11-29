import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { ModelResultState } from '@/lib/backend/modelLock';
import { ModelLockService } from '@/lib/backend/modelLock';

interface Context {
  api: FEAApi; project: string; model: string; scope: string; cloud: boolean;
  revision?: string; inspectionEpoch: number; preparing?: boolean; started: boolean; resultAvailable: boolean; unresolved: boolean;
  assertCanUnlock: () => void; onInvalidate: () => void; onUnlocked: () => void | Promise<void>;
}
const noTasks = (): Pick<ModelResultState, 'jobs' | 'available'> => ({ jobs: [], available: [] });
export function useModelLock(context: Context) {
  const latest = useRef(context); latest.current = context;
  const scope = `${context.scope}:${context.model || 'local-draft'}`;
  const storageKey = `fea-model-lock/1:${scope}`;
  const manager = useMemo(() => ({ service: new ModelLockService(context.api, context.project, context.model, context.cloud), controller: null as AbortController | null, mounted: false }), [context.api, scope, context.cloud, context.revision, context.inspectionEpoch]);
  const current = useRef(manager); current.current = manager;
  const [state, setState] = useState({ manager, ...noTasks(), locked: false, hasResults: false, checking: !!context.model, busy: false, error: '', done: 0, total: 0 });
  const visible = state.manager === manager ? state : { ...state, manager, ...noTasks(), locked: false, hasResults: false, checking: !!context.model, busy: false, error: '' };
  const persist = useCallback((locked: boolean, manual = false) => {
    if (locked) {
      const previous = localStorage.getItem(storageKey);
      if (!manual && previous && JSON.parse(previous)?.manual === true) return;
      localStorage.setItem(storageKey, JSON.stringify({ version: 1, locked: true, manual }));
    } else localStorage.removeItem(storageKey);
  }, [storageKey]);
  useEffect(() => {
    manager.mounted = true;
    const controller = new AbortController(); manager.controller = controller;
    let remembered = false;
    try { remembered = localStorage.getItem(storageKey) !== null; }
    catch { remembered = true; }
    setState({ manager, ...noTasks(), locked: remembered, hasResults: false, checking: !!context.model, busy: false, error: '', done: 0, total: 0 });
    if (context.model) void manager.service.inspect(controller.signal, true, latest.current.revision).then(value => {
      if (controller.signal.aborted || current.current !== manager) return;
      let rememberedNow = remembered;
      try { rememberedNow = localStorage.getItem(storageKey) !== null; } catch { rememberedNow = true; }
      const locked = rememberedNow || latest.current.started || latest.current.resultAvailable || !!value.active || !!value.results.length || !!value.pdeltaResults.length || value.unsupported;
      const activeNonPDelta = value.jobs.some(job => job.kind !== 'p_delta' &&
        !['succeeded', 'failed', 'cancelled'].includes(job.state));
      if (locked && (!context.cloud || rememberedNow || activeNonPDelta || !value.active ||
          latest.current.started || latest.current.resultAvailable || value.results.length ||
          value.pdeltaResults.length || value.unsupported)) persist(true);
      setState(valueState => ({ ...valueState, manager, jobs: value.jobs, available: value.available, locked, hasResults: value.results.length + value.pdeltaResults.length > 0 || value.unsupported, checking: false }));
    }).catch(failure => {
      if (!controller.signal.aborted && current.current === manager) setState(value => ({ ...value, manager, checking: false, locked: true, error: failure instanceof Error ? failure.message : 'MODEL_LOCK_CHECK_FAILED' }));
    }).finally(() => { if (manager.controller === controller) manager.controller = null; });
    else manager.controller = null;
    return () => { manager.mounted = false; controller.abort(); manager.controller?.abort(); };
  }, [manager, context.model, persist, storageKey]);
  useEffect(() => {
    if (!context.started && !context.resultAvailable) return;
    try { persist(true); }
    catch { /* The active session still locks; failure never enables editing. */ }
    setState(value => ({ ...value, manager, locked: true, hasResults: value.manager === manager && value.hasResults || context.resultAvailable }));
  }, [manager, context.started, context.resultAvailable, persist]);
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key !== storageKey || event.storageArea !== localStorage || current.current !== manager) return;
      if (event.newValue !== null) {
        let invalidating = false; try { invalidating = JSON.parse(event.newValue).invalidating === true; } catch { invalidating = true; }
        if (invalidating) { manager.controller?.abort(); latest.current.onInvalidate(); }
        setState(value => ({ ...value, manager, locked: true, ...(invalidating ? noTasks() : {}), hasResults: invalidating ? false : value.hasResults })); return;
      }
      manager.controller?.abort(); latest.current.onInvalidate();
      if (latest.current.unresolved) { setState(value => ({ ...value, manager, ...noTasks(), locked: true, hasResults: false, error: 'MODEL_UNLOCK_REQUIRES_RECOVERY' })); return; }
      void Promise.resolve().then(() => { latest.current.assertCanUnlock(); return latest.current.onUnlocked(); }).then(() => {
        if (manager.mounted && current.current === manager) setState({ manager, ...noTasks(), locked: false, hasResults: false, checking: false, busy: false, error: '', done: 0, total: 0 });
      }).catch(failure => { if (manager.mounted && current.current === manager) setState(value => ({ ...value, manager, ...noTasks(), locked: true, hasResults: false, error: failure instanceof Error ? failure.message : 'MODEL_UNLOCK_REQUIRES_RECOVERY' })); });
    };
    window.addEventListener('storage', changed); return () => window.removeEventListener('storage', changed);
  }, [manager, storageKey]);
  const lock = () => {
    try { persist(true, true); setState(value => ({ ...value, manager, locked: true })); }
    catch { setState(value => ({ ...value, manager, locked: true, error: 'LOCAL_MODEL_LOCK_STORAGE_UNAVAILABLE' })); }
  };
  const unlock = async () => {
    if (manager.controller || !manager.mounted || latest.current.unresolved) return false;
    const controller = new AbortController(); manager.controller = controller;
    setState(value => ({ ...value, manager, ...noTasks(), locked: true, busy: true, hasResults: false, error: '', done: 0, total: 0 }));
    try {
      latest.current.assertCanUnlock();
      if (!context.model && latest.current.resultAvailable) throw new Error('LOAD_SAVED_MODEL_TO_UNLOCK');
      localStorage.setItem(storageKey, JSON.stringify({ version: 1, locked: true, invalidating: true, operation: crypto.randomUUID() }));
      latest.current.onInvalidate();
      if (context.model) await manager.service.unlock(controller.signal, (done, total) => { if (!controller.signal.aborted && current.current === manager) setState(value => ({ ...value, done, total })); });
      controller.signal.throwIfAborted(); if (current.current !== manager) return;
      await latest.current.onUnlocked(); persist(false);
      setState({ manager, ...noTasks(), locked: false, hasResults: false, checking: false, busy: false, error: '', done: 0, total: 0 });
      return true;
    } catch (failure) {
      if (manager.mounted && current.current === manager) setState(value => ({ ...value, manager, locked: true, busy: false, error: controller.signal.aborted ? 'MODEL_UNLOCK_PAUSED' : failure instanceof Error ? failure.message : 'MODEL_UNLOCK_NOT_CONFIRMED' }));
      return false;
    } finally { if (manager.controller === controller) manager.controller = null; }
  };
  const locked = !!context.preparing || visible.locked || visible.checking || visible.busy || !!visible.error || context.started || context.resultAvailable;
  return { ...visible, locked, hasResults: (visible.hasResults || context.resultAvailable) && !visible.busy, unresolved: context.unresolved, lock, unlock, cancel: () => manager.controller?.abort(),
    assertEditable: () => { if (locked) throw new Error('MODEL_LOCKED'); } };
}
