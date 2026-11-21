import { directDisplaySafe, validateDirectGeometry } from './directMotion';
import { useEffect, useRef, useState } from 'react';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { FrozenPlan, DirectReview, DirectRequest, DirectSubmission, DirectStatus, DirectMetadata, DirectChannelPage, DirectChannelQuery, DirectPeak, DirectPeakQuery, DirectHingePage, DirectMotionPage } from '@/lib/backend/contracts';
import { canonical } from './modalView';
import { parseDirectRequest } from '@/lib/backend/directProject';

type Pending = { version: 1; body: DirectSubmission; key: string; job: string | null; attempted: boolean; rejected: boolean };
type State = { binding: string; busy?: boolean; error?: string; review?: DirectReview; status?: DirectStatus; metadata?: DirectMetadata; channel?: DirectChannelPage; peak?: DirectPeak; hinges?: DirectHingePage; motion?: DirectMotionPage; motionIndex?: number; motionScale?: number; motionVisible?: boolean };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const safeRejections = new Set(['DIRECT_HISTORY_REVIEW_CONFLICT', 'PLAN_EXPIRED', 'PLAN_LIMITS_CHANGED', 'QUEUE_BUDGET_EXCEEDED']);

export function useDirectHistory(api: FEAApi, project: string, identity: string, source: string, plan: FrozenPlan | null) {
  const scope = `fea-direct/1:${identity}:${project}`;
  const binding = JSON.stringify([scope, source, plan?.plan.plan_id, plan?.plan.plan_hash]);
  const current = useRef(binding); current.current = binding;
  const epoch = useRef(0), request = useRef<AbortController | null>(null);
  const [state, setState] = useState<State>({ binding });
  const visible: State = state.binding === binding ? state : { binding };
  useEffect(() => { epoch.current++; request.current?.abort(); setState({ binding }); return () => { epoch.current++; request.current?.abort(); }; }, [binding, api]);
  function read(): Pending | null {
    const text = localStorage.getItem(scope + ':pending'); if (!text) return null;
    if (new TextEncoder().encode(text).length > 1048576) throw new Error('DIRECT_HISTORY_RECOVERY_INVALID');
    const v = JSON.parse(text) as Pending;
    if (!v || v.version !== 1 || !uuid.test(v.key) || (v.job !== null && !uuid.test(v.job)) || typeof v.attempted !== 'boolean' || typeof v.rejected !== 'boolean' || (v.rejected && (!v.attempted || v.job !== null)) || !v.body?.task || !uuid.test(v.body.task.source_plan_id) || typeof v.body.expected_review_hash !== 'string') throw new Error('DIRECT_HISTORY_RECOVERY_INVALID');
    return v;
  }
  function checkStatus(value: DirectStatus, id?: string) {
    if (value.job.kind !== 'direct_history' || value.job.project_id !== project || (id && value.job.job_id !== id) || value.source.source_plan_id !== value.job.plan_id || value.source.source_plan_hash !== value.job.plan_hash || value.source.revision_id !== value.job.revision_id) throw new Error('DIRECT_HISTORY_STATUS_BINDING_INVALID');
    if (value.diagnostic) {
      const report = value.diagnostic.report, trace = report.diagnostic, grid = value.source.definition.settings.grid;
      if (value.job.state !== 'failed' || value.output || report.revision_id !== value.source.revision_id || report.compiled_hash !== value.source.compiled_hash || report.runtime_source_hash !== value.source.runtime_source_hash || trace.error_code !== value.job.error_code || trace.failed_step < 1 || trace.failed_step > grid.steps || trace.failed_time !== trace.failed_step * grid.dt || trace.last_committed_step !== trace.failed_step - 1 || trace.iterations.length > (value.source.definition.settings.newton?.max_iterations ?? 30) || trace.iterations.some((row, i) => row.iteration !== i)) throw new Error('DIRECT_DIAGNOSTIC_BINDING_INVALID');
    }
  }
  async function run(work: (signal: AbortSignal) => Promise<Partial<State>>) {
    request.current?.abort(); const controller = new AbortController(), version = ++epoch.current; request.current = controller;
    setState(previous => ({ ...(previous.binding === binding ? previous : { binding }), busy: true, error: '' }));
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
      const patch = await work(controller.signal); controller.signal.throwIfAborted();
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, ...patch, busy: false }));
    } catch (failure) {
      controller.abort();
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, metadata: undefined, channel: undefined, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false, busy: false, error: failure instanceof Error ? failure.message : 'DIRECT_HISTORY_REQUEST_FAILED' }));
    } finally { clearTimeout(timer); if (request.current === controller) request.current = null; }
  }
  async function send(value: Pending, signal: AbortSignal) {
    const mayReject = !value.attempted || value.rejected;
    value = { ...value, attempted: true, rejected: false };
    localStorage.setItem(scope + ':pending', JSON.stringify(value));
    try {
      const status = await api.submitDirect(project, value.body.task.source_plan_id, value.body, value.key, signal);
      checkStatus(status, value.job ?? undefined);
      if (canonical(status.source) !== canonical(value.body.task)) throw new Error('DIRECT_HISTORY_STATUS_BINDING_INVALID');
      localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, job: status.job.job_id }));
      return { status, metadata: undefined, channel: undefined, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false };
    } catch (failure) {
      if (mayReject && !value.job && failure instanceof APIError && safeRejections.has(failure.code)) localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, rejected: true }));
      throw failure;
    }
  }
  const motionFrame = visible.motion?.frames[visible.motionIndex ?? 0];
  const candidateMotion = visible.motionVisible && visible.metadata?.geometry && visible.motion && motionFrame && visible.status?.output && visible.motion.artifact_checksum === visible.status.output.artifact.checksum ? {
    jobId: visible.status.job.job_id, revisionId: visible.status.source.revision_id,
    checksum: visible.motion.artifact_checksum, geometry: visible.metadata.geometry,
    frame: motionFrame, scale: visible.motionScale ?? 1,
  } : null;
  const motionScene = candidateMotion && directDisplaySafe(candidateMotion) ? candidateMotion : null;
  const motionDisplayError = candidateMotion && !motionScene ? 'DIRECT_DISPLAY_RANGE_EXCEEDED: check coordinates and display scale' : '';
  return { ...visible, scope, motionScene, motionDisplayError,
    hideMotion: () => setState(previous => previous.binding === binding ? { ...previous, motionVisible: false } : previous),
    selectMotion: (index: number) => {
      if (!Number.isInteger(index) || index < 0 || index >= (visible.motion?.frames.length ?? 0)) return;
      setState(previous => previous.binding === binding && previous.motion === visible.motion ? { ...previous, motionIndex: index, motionVisible: true } : previous);
    },
    setMotionScale: (scale: number) => {
      if (!Number.isFinite(scale) || scale < 0 || scale > 1000000) return;
      setState(previous => previous.binding === binding ? { ...previous, motionScale: scale } : previous);
    },
    invalidate: () => { epoch.current++; request.current?.abort(); setState({ binding }); },
    reviewInput: (body: DirectRequest, blocked: boolean) => run(async signal => {
      if (blocked || !plan || plan.plan.request.kind !== 'linear_static') throw new Error('DIRECT_HISTORY_FROZEN_SCOPE_REQUIRED');
      const normalized = parseDirectRequest(JSON.stringify(body));
      const review = await api.reviewDirect(project, plan.plan.plan_id, normalized, signal);
      if (review.task && (review.task.source_plan_id !== plan.plan.plan_id || review.task.source_plan_hash !== plan.plan.plan_hash || review.task.revision_id !== plan.plan.revision_id || review.task.compiled_hash !== plan.plan.execution?.compiled_hash || canonical(review.task.definition) !== canonical(normalized.definition) || review.task.wall_time_seconds !== normalized.wall_time_seconds || review.task.memory_mib !== normalized.memory_mib || !review.review_hash)) throw new Error('DIRECT_HISTORY_REVIEW_BINDING_INVALID');
      return { review, metadata: undefined, channel: undefined, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false };
    }),
    submit: () => run(async signal => {
      if (!visible.review?.task || !visible.review.review_hash || !navigator.locks) throw new Error('DIRECT_HISTORY_REVIEW_REQUIRED');
      const body: DirectSubmission = { task: visible.review.task, expected_review_hash: visible.review.review_hash };
      return navigator.locks.request(scope, { signal }, async () => {
        const before = read();
        if (before && canonical(before.body) !== canonical(body) && !before.job && !before.rejected) throw new Error('DIRECT_HISTORY_PENDING_REQUIRES_RECOVERY');
        const value: Pending = before && canonical(before.body) === canonical(body) ? before : { version: 1, body, key: crypto.randomUUID(), job: null, attempted: false, rejected: false };
        localStorage.setItem(scope + ':pending', JSON.stringify(value));
        return send(value, signal);
      });
    }),
    recover: () => run(async signal => {
      if (!navigator.locks) throw new Error('DIRECT_HISTORY_RECOVERY_LOCK_UNAVAILABLE');
      return navigator.locks.request(scope, { signal }, async () => { const value = read(); if (!value) throw new Error('DIRECT_HISTORY_PENDING_NOT_FOUND'); return send(value, signal); });
    }),
    refresh: (id: string) => run(async signal => { if (!uuid.test(id)) throw new Error('DIRECT_HISTORY_JOB_ID_INVALID'); const status = await api.directStatus(project, id, signal); checkStatus(status, id); return { status, metadata: undefined, channel: undefined, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false }; }),
    cancel: () => run(async signal => { if (!visible.status) throw new Error('DIRECT_HISTORY_JOB_REQUIRED'); const id = visible.status.job.job_id; await api.cancel(project, id, signal); const status = await api.directStatus(project, id, signal); checkStatus(status, id); return { status, metadata: undefined, channel: undefined, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false }; }),
    loadMetadata: () => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_RESULT_NOT_READY');
      const id = visible.status.job.job_id, status = await api.directStatus(project, id, signal); checkStatus(status, id);
      const metadata = await api.directMetadata(project, id, signal);
      validateDirectGeometry(metadata);
      if (!status.output || canonical(metadata.source) !== canonical(status.source) || metadata.receipt_hash !== status.output.receipt_hash || metadata.dependency_hash !== status.output.dependency_hash || canonical(metadata.quality) !== canonical(status.output.quality)) throw new Error('DIRECT_HISTORY_METADATA_BINDING_INVALID');
      return { status, metadata, channel: undefined, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false };
    }),
    loadChannel: (query: DirectChannelQuery) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.directStatus(project, id, signal); checkStatus(before, id);
      const page = await api.directChannel(project, id, query, signal), offset = query.offset ?? 0;
      if (!before.output || page.job_id !== id || page.artifact_checksum !== before.output.artifact.checksum || page.node_id !== query.node_id || page.dof !== query.dof || page.field !== query.field || page.rows.length > (query.limit ?? 64) || page.rows.some((r, i) => r.step !== Math.min((offset + i) * (before.source.definition.settings.grid.output_stride ?? 1), before.source.definition.settings.grid.steps) || r.time !== r.step * before.source.definition.settings.grid.dt || !Number.isFinite(r.value)) || (page.next_offset !== null && page.next_offset !== offset + page.rows.length)) throw new Error('DIRECT_HISTORY_PAGE_BINDING_INVALID');
      const after = await api.directStatus(project, id, signal); checkStatus(after, id);
      if (canonical(after.output) !== canonical(before.output) || after.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_OUTPUT_CHANGED');
      return { status: after, channel: page, peak: undefined, hinges: undefined, motion: undefined, motionVisible: false };
    }),
    loadPeak: (query: DirectPeakQuery) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.directStatus(project, id, signal); checkStatus(before, id);
      const peak = await api.directPeak(project, id, query, signal), grid = before.source.definition.settings.grid;
      if (!before.output || peak.job_id !== id || peak.artifact_checksum !== before.output.artifact.checksum || canonical(peak.query) !== canonical(query) || peak.basis !== 'all_committed_internal_steps' || !Number.isFinite(peak.minimum) || !Number.isFinite(peak.maximum) || peak.minimum > peak.maximum || [peak.minimum_step, peak.maximum_step].some(i => !Number.isInteger(i) || i < 0 || i > grid.steps) || peak.minimum_time !== peak.minimum_step * grid.dt || peak.maximum_time !== peak.maximum_step * grid.dt) throw new Error('DIRECT_HISTORY_PEAK_BINDING_INVALID');
      const after = await api.directStatus(project, id, signal); checkStatus(after, id);
      if (canonical(after.output) !== canonical(before.output) || after.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_OUTPUT_CHANGED');
      return { status: after, peak };
    }),
    loadMotion: (offset = 0) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded' || !visible.metadata?.geometry) throw new Error('DIRECT_GEOMETRY_REQUIRED');
      const id = visible.status.job.job_id, before = await api.directStatus(project, id, signal); checkStatus(before, id);
      const geometry = visible.metadata.geometry;
      const page = await api.directMotion(project, id, { offset, limit: 4 }, signal), grid = before.source.definition.settings.grid;
      if (!before.output || page.job_id !== id || page.artifact_checksum !== before.output.artifact.checksum || page.revision_id !== before.source.revision_id || page.frames.length > 4 || page.frames.some((frame, i) => frame.sample_index !== offset + i || frame.step !== Math.min((offset + i) * (grid.output_stride ?? 1), grid.steps) || frame.time !== frame.step * grid.dt || frame.translations.length !== geometry.nodes.length || frame.translations.some(v => v.length !== 3 || v.some(x => !Number.isFinite(x)))) || (page.next_offset !== null && page.next_offset !== offset + page.frames.length)) throw new Error('DIRECT_MOTION_BINDING_INVALID');
      const after = await api.directStatus(project, id, signal); checkStatus(after, id);
      if (canonical(after.output) !== canonical(before.output) || after.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_OUTPUT_CHANGED');
      return { status: after, motion: page, motionIndex: 0, motionVisible: true };
    }),
    loadHinges: (sampleIndex: number, offset = 0) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.directStatus(project, id, signal); checkStatus(before, id);
      const page = await api.directHinges(project, id, { sample_index: sampleIndex, offset, limit: 50 }, signal);
      if (!before.output || page.job_id !== id || page.artifact_checksum !== before.output.artifact.checksum || page.sample_index !== sampleIndex || page.rows.length > 50 || (page.next_offset !== null && page.next_offset !== offset + page.rows.length)) throw new Error('DIRECT_HISTORY_HINGE_BINDING_INVALID');
      const after = await api.directStatus(project, id, signal); checkStatus(after, id);
      if (canonical(after.output) !== canonical(before.output) || after.job.state !== 'succeeded') throw new Error('DIRECT_HISTORY_OUTPUT_CHANGED');
      return { status: after, hinges: page };
    }),
  };
}
