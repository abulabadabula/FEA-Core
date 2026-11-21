import { useEffect, useRef, useState } from 'react';
import type { FEAApi } from '@/lib/backend/api';
import type { HistoryReview, HistoryStatus, HistorySubmission, HistoryMetadata, HistorySlicePage, HistorySliceQuery, ModalInput, ModalOverview, RevisionDetail } from '@/lib/backend/contracts';
import { checkModalContext, checkModalReference } from '@/lib/backend/modalContext';
import { canonical } from './modalView';
import { parseHistorySettings, sameHistoryQuery } from '@/lib/backend/historyProject';
import { modalChoice } from '@/lib/backend/modalPlan';

type Pending = { body: HistorySubmission; key: string; job: string | null };
type State = { binding: string; review?: HistoryReview; status?: HistoryStatus; metadata?: HistoryMetadata; page?: HistorySlicePage; pending?: Pending; busy?: boolean; error?: string };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

export function useHistory(api: FEAApi, project: string, identity: string, source: string, overview: ModalOverview | null, revision: RevisionDetail | null) {
  const scope = `fea-history/1:${identity}:${project}:${overview?.result_id ?? ''}`;
  const binding = JSON.stringify([scope, source, revision?.metadata.revision_id]);
  const current = useRef(binding); current.current = binding;
  const request = useRef<AbortController | null>(null), epoch = useRef(0);
  const [state, setState] = useState<State>({ binding });
  const visible = state.binding === binding ? state : { binding };
  function pending(): Pending | undefined {
    const text = localStorage.getItem(scope + ':pending');
    if (!text) return;
    if (new TextEncoder().encode(text).length > 2097152) throw new Error('HISTORY_RECOVERY_INVALID');
    const value = JSON.parse(text) as Pending;
    if (!value || !uuid.test(value.key) || (value.job !== null && !uuid.test(value.job)) || !value.body?.query?.modal || !value.body.query.settings || !value.body.expected_review_hash) throw new Error('HISTORY_RECOVERY_INVALID');
    return value;
  }
  useEffect(() => {
    epoch.current++; request.current?.abort();
    try { setState({ binding, pending: pending() }); }
    catch { setState({ binding, error: 'HISTORY_RECOVERY_STORAGE_UNAVAILABLE' }); }
    return () => { epoch.current++; request.current?.abort(); };
  }, [binding]);
  function invalidate() { epoch.current++; request.current?.abort(); setState(previous => ({ binding, pending: previous.binding === binding ? previous.pending : undefined })); }
  async function run(work: (signal: AbortSignal) => Promise<Partial<State>>) {
    request.current?.abort(); const controller = new AbortController(), version = ++epoch.current; request.current = controller;
    setState(previous => ({ ...(previous.binding === binding ? previous : { binding }), busy: true, error: '' }));
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
      const patch = await work(controller.signal); controller.signal.throwIfAborted();
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, ...patch, busy: false }));
    } catch (failure) {
      controller.abort();
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, page: undefined, busy: false, error: failure instanceof Error ? failure.message : 'HISTORY_REQUEST_FAILED' }));
    } finally { clearTimeout(timer); if (request.current === controller) request.current = null; }
  }
  function checkStatus(status: HistoryStatus, id?: string) {
    if (!overview || status.job.kind !== 'modal_history' || status.job.project_id !== project || status.source.source_result_id !== overview.result_id || (id && status.job.job_id !== id) || status.job.revision_id !== overview.revision_id || status.job.plan_id !== overview.plan_id) throw new Error('HISTORY_STATUS_BINDING_INVALID');
  }
  async function send(value: Pending, signal: AbortSignal) {
    if (!overview) throw new Error('HISTORY_MODAL_PARENT_REQUIRED');
    const status = await api.submitHistory(project, overview.result_id, value.body, value.key, signal);
    checkStatus(status, value.job ?? undefined);
    if (!sameHistoryQuery(status.source.query, value.body.query)) throw new Error('HISTORY_STATUS_BINDING_INVALID');
    const acknowledged = { ...value, job: status.job.job_id };
    localStorage.setItem(scope + ':pending', JSON.stringify(acknowledged));
    return { status, pending: acknowledged, page: undefined, metadata: undefined };
  }
  return { ...visible, scope, invalidate,
    clearSamples: () => {
      epoch.current++; request.current?.abort();
      setState(previous => ({ ...(previous.binding === binding ? previous : { binding }), page: undefined, busy: false }));
    },
    reviewInput: (text: string, input: ModalInput | undefined, dirty: boolean) => run(async signal => {
      if (!overview || new TextEncoder().encode(text).length > 1048576) throw new Error('HISTORY_INPUT_INVALID');
      const settings = parseHistorySettings(text);
      const context = await api.modalContext(project, overview.result_id, signal);
      checkModalContext(context, overview); checkModalReference(context, revision, input, dirty);
      if (modalChoice({ case_id: input!.case_id, mass: settings.mass, settings: settings.modal }) !== modalChoice({ case_id: input!.case_id, mass: input!.mass, settings: input!.settings })) throw new Error('HISTORY_MODAL_SETTINGS_MISMATCH');
      const frozenInput: ModalInput = { case_id: context.provenance.summary.case_id,
        mass: context.provenance.summary.mass_definition, settings: context.provenance.summary.settings,
        ...(context.mass!.coverage ? { coverage: context.mass!.coverage.policy } : {}) };
      const query = { settings: { ...settings, mass: frozenInput.mass, modal: frozenInput.settings }, modal: { revision_id: revision!.metadata.revision_id, input: frozenInput, input_hash: context.mass!.input_hash, mass_hash: context.mass!.mass_hash, dependency_hash: context.mass!.dependency_hash, compiled_hash: context.provenance.compiled_hash, mesh_hash: context.provenance.mesh?.mesh_hash ?? null, implementation_hash: context.provenance.implementation_hash } };
      const review = await api.reviewHistory(project, overview.result_id, query, signal);
      checkModalContext(review.context, overview);
      if (!sameHistoryQuery(review.query, query)) throw new Error('HISTORY_REVIEW_BINDING_INVALID');
      return { review, metadata: undefined, page: undefined };
    }),
    submit: (wall: number, memory: number) => run(async signal => {
      if (!visible.review || !Number.isInteger(wall) || wall < 1 || wall > 120 || !Number.isInteger(memory) || memory < 32 || memory > 2048 || !navigator.locks) throw new Error('HISTORY_REVIEW_OR_LIMITS_REQUIRED');
      const body: HistorySubmission = { query: visible.review.query, expected_review_hash: visible.review.review_hash, wall_time_seconds: wall, memory_mib: memory };
      return navigator.locks.request(scope, { signal }, async () => {
        const previous = pending();
        if (previous && canonical(previous.body) !== canonical(body) && !previous.job) throw new Error('HISTORY_PENDING_REQUIRES_RECOVERY');
        const value = previous && canonical(previous.body) === canonical(body) ? previous : { body, key: crypto.randomUUID(), job: null };
        localStorage.setItem(scope + ':pending', JSON.stringify(value));
        // Persist before HTTP. Ambiguous/denied retries never erase the original request.
        return send(value, signal);
      });
    }),
    recover: () => run(async signal => {
      if (!navigator.locks) throw new Error('HISTORY_RECOVERY_LOCK_UNAVAILABLE');
      return navigator.locks.request(scope, { signal }, async () => {
        const value = pending(); if (!value) throw new Error('HISTORY_PENDING_NOT_FOUND');
        return send(value, signal);
      });
    }),
    refresh: (id: string) => run(async signal => {
      if (!uuid.test(id)) throw new Error('HISTORY_JOB_ID_INVALID');
      const status = await api.historyStatus(project, id, signal); checkStatus(status, id);
      return { status, metadata: undefined, page: undefined };
    }),
    cancel: () => run(async signal => {
      if (!visible.status) throw new Error('HISTORY_JOB_REQUIRED');
      await api.cancel(project, visible.status.job.job_id, signal);
      const status = await api.historyStatus(project, visible.status.job.job_id, signal); checkStatus(status);
      return { status, page: undefined };
    }),
    loadSamples: (query: HistorySliceQuery) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('HISTORY_RESULT_NOT_READY');
      const id = visible.status.job.job_id;
      const status = await api.historyStatus(project, id, signal); checkStatus(status, id);
      const [metadata, page] = await Promise.all([
        api.historyMetadata(project, id, signal), api.historySamples(project, id, query, signal),
      ]);
      if (!status.output || metadata.job_id !== id || page.job_id !== id || metadata.artifact_checksum !== status.output.artifact.checksum || page.artifact_checksum !== metadata.artifact_checksum || (page.chunk && (page.chunk.field !== query.field || canonical(page.chunk.entity_indices) !== canonical(query.entity_indices) || page.chunk.samples.length > (query.limit ?? 128) || page.chunk.samples.some(s => !Number.isFinite(s.time_s) || s.time_index < (query.first_time_index ?? 0) || s.time_index > (query.last_time_index ?? 50000) || s.values.length !== query.entity_indices.length || s.values.some(v => !Number.isFinite(v)))))) throw new Error('HISTORY_SAMPLE_BINDING_INVALID');
      const after = await api.historyStatus(project, id, signal); checkStatus(after, id);
      if (canonical(after.output) !== canonical(status.output) || after.job.state !== 'succeeded') throw new Error('HISTORY_OUTPUT_CHANGED');
      return { status, metadata, page };
    }),
  };
}
