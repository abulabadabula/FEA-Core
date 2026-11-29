import { validatePDeltaDiagnostic } from '@/lib/backend/pdeltaDiagnostic';
import { pDeltaMemberScene, type PDeltaActionComponent } from './pdeltaMember';
import type { PDeltaMemberPage } from '@/lib/backend/contracts';
import { pDeltaDeformationScene } from './pdeltaDeformation';
import type { PDeltaDeformation } from '@/lib/backend/contracts';
import { useEffect, useRef, useState } from 'react';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { FrozenPlan, PDeltaReview, PDeltaRequest, PDeltaSubmission, PDeltaStatus, PDeltaResponsePage, PDeltaIterationPage } from '@/lib/backend/contracts';
import { canonical } from './modalView';
import { parsePDeltaSettings } from '@/lib/backend/pdeltaProject';

type Pending = { version: 1; body: PDeltaSubmission; key: string; job: string | null; attempted: boolean; rejected: boolean };
type State = { binding: string; member?: PDeltaMemberPage; deformation?: PDeltaDeformation; busy?: boolean; error?: string; review?: PDeltaReview; status?: PDeltaStatus; responses?: PDeltaResponsePage; iterations?: PDeltaIterationPage };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const safeRejections = new Set(['PDELTA_REVIEW_CONFLICT', 'PLAN_EXPIRED', 'PLAN_LIMITS_CHANGED', 'QUEUE_BUDGET_EXCEEDED']);

export function parsePDeltaRequest(text: string): PDeltaRequest {
  if (new TextEncoder().encode(text).length > 65536) throw new Error('PDELTA_INPUT_TOO_LARGE');
  const v = JSON.parse(text) as PDeltaRequest;
  if (!v || typeof v !== 'object' || Array.isArray(v) || Object.keys(v).some(k => !['settings', 'wall_time_seconds', 'memory_mib'].includes(k)) || !v.settings || typeof v.settings !== 'object' || Array.isArray(v.settings)) throw new Error('PDELTA_INPUT_INVALID');
  if (!Number.isFinite(v.wall_time_seconds) || v.wall_time_seconds <= 0 || v.wall_time_seconds > 120 || !Number.isInteger(v.memory_mib) || v.memory_mib < 32 || v.memory_mib > 2048) throw new Error('PDELTA_SETTINGS_OR_LIMITS_INVALID');
  return { ...v, settings: parsePDeltaSettings(JSON.stringify(v.settings)) };
}

export function usePDelta(api: FEAApi, project: string, identity: string, source: string, plan: FrozenPlan | null) {
  const scope = `fea-pdelta/1:${identity}:${project}`;
  const binding = JSON.stringify([scope, source, plan?.plan.plan_id, plan?.plan.plan_hash]);
  const current = useRef(binding); current.current = binding;
  const epoch = useRef(0), request = useRef<AbortController | null>(null);
  const [state, setState] = useState<State>({ binding });
  const [displayScale, setDisplayScale] = useState(1);
  const [memberSettings, setMemberSettings] = useState<{ component: PDeltaActionComponent; scale: number; ordinate: 'y' | 'z' }>({ component: 'FX', scale: 1, ordinate: 'y' });
  const visible: State = state.binding === binding ? state : { binding };
  useEffect(() => { epoch.current++; request.current?.abort(); setState({ binding }); return () => { epoch.current++; request.current?.abort(); }; }, [binding]);
  function read(): Pending | null {
    const text = localStorage.getItem(scope + ':pending'); if (!text) return null;
    if (new TextEncoder().encode(text).length > 65536) throw new Error('PDELTA_RECOVERY_INVALID');
    const v = JSON.parse(text) as Pending;
    if (!v || v.version !== 1 || !uuid.test(v.key) || (v.job !== null && !uuid.test(v.job)) || typeof v.attempted !== 'boolean' || typeof v.rejected !== 'boolean' || (v.rejected && (!v.attempted || v.job !== null)) || !v.body?.task || !uuid.test(v.body.task.source_plan_id) || typeof v.body.expected_review_hash !== 'string') throw new Error('PDELTA_RECOVERY_INVALID');
    return v;
  }
  function checkStatus(value: PDeltaStatus, id?: string) {
    if (value.job.kind !== 'p_delta' || value.job.project_id !== project || (id && value.job.job_id !== id) || value.source.source_plan_id !== value.job.plan_id || value.source.source_plan_hash !== value.job.plan_hash || value.source.revision_id !== value.job.revision_id) throw new Error('PDELTA_STATUS_BINDING_INVALID');
    validatePDeltaDiagnostic(value);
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
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, responses: undefined, iterations: undefined, deformation: undefined, member: undefined, busy: false, error: failure instanceof Error ? failure.message : 'PDELTA_REQUEST_FAILED' }));
    } finally { clearTimeout(timer); if (request.current === controller) request.current = null; }
  }
  async function send(value: Pending, signal: AbortSignal) {
    const mayReject = !value.attempted || value.rejected;
    value = { ...value, attempted: true, rejected: false };
    localStorage.setItem(scope + ':pending', JSON.stringify(value));
    try {
      const status = await api.submitPDelta(project, value.body.task.source_plan_id, value.body, value.key, signal);
      checkStatus(status, value.job ?? undefined);
      if (canonical(status.source) !== canonical(value.body.task)) throw new Error('PDELTA_STATUS_BINDING_INVALID');
      localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, job: status.job.job_id }));
      return { status, responses: undefined, iterations: undefined, deformation: undefined, member: undefined };
    } catch (failure) {
      if (mayReject && !value.job && failure instanceof APIError && safeRejections.has(failure.code)) localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, rejected: true }));
      throw failure;
    }
  }
  let deformationScene: ReturnType<typeof pDeltaDeformationScene> | null = null;
  if (visible.deformation && visible.status) {
    try { deformationScene = pDeltaDeformationScene(visible.deformation, visible.status, visible.deformation.case_id, displayScale); }
    catch { /* Refuse unsafe display; request validation reports source errors. */ }
  }
  let memberScene: ReturnType<typeof pDeltaMemberScene> | null = null;
  if (visible.member && visible.status) {
    try { memberScene = pDeltaMemberScene(visible.member, visible.status, memberSettings.component, memberSettings.scale, memberSettings.ordinate); }
    catch { /* A mismatched or unsafe result cannot reach the viewport. */ }
  }
  return { ...visible, scope, displayScale, deformationScene, memberScene, memberSettings,
    clear: () => { epoch.current++; request.current?.abort(); setState({ binding }); },
    setMemberSettings: (patch: Partial<typeof memberSettings>) => {
      const next = { ...memberSettings, ...patch };
      try {
        if (!Number.isFinite(next.scale) || next.scale < 0 || next.scale > 1e6) throw new Error('PDELTA_MEMBER_DISPLAY_INVALID');
        if (visible.member && visible.status) pDeltaMemberScene(visible.member, visible.status, next.component, next.scale, next.ordinate);
        setMemberSettings(next); setState(previous => ({ ...previous, error: '' }));
      } catch (failure) { setState(previous => ({ ...previous, error: failure instanceof Error ? failure.message : 'PDELTA_MEMBER_DISPLAY_INVALID' })); }
    },
    loadMember: (caseId: string, analysisId: string) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('PDELTA_RESULT_NOT_READY');
      const id = visible.status.job.job_id;
      const before = await api.pdeltaStatus(project, id, signal); checkStatus(before, id);
      const member = await api.pdeltaMember(project, id, { case_id: caseId, analysis_id: analysisId }, signal);
      if (member.case_id !== caseId || member.member.analysis_id !== analysisId) throw new Error('PDELTA_MEMBER_BINDING_INVALID');
      pDeltaMemberScene(member, before, memberSettings.component, memberSettings.scale, memberSettings.ordinate);
      const after = await api.pdeltaStatus(project, id, signal); checkStatus(after, id);
      if (after.job.state !== 'succeeded' || canonical(after.output) !== canonical(before.output)) throw new Error('PDELTA_OUTPUT_CHANGED');
      return { status: after, member, deformation: undefined };
    }),
    setDisplayScale: (value: number) => {
      try {
        if (!Number.isFinite(value) || value < 0 || value > 1e6) throw new Error('PDELTA_DISPLAY_SCALE_INVALID');
        if (visible.deformation && visible.status) pDeltaDeformationScene(visible.deformation, visible.status, visible.deformation.case_id, value);
        setDisplayScale(value); setState(previous => ({ ...previous, error: '' }));
      } catch (failure) { setState(previous => ({ ...previous, error: failure instanceof Error ? failure.message : 'PDELTA_DISPLAY_RANGE_INVALID' })); }
    },
    hideDeformation: () => setState(previous => ({ ...previous, deformation: undefined, member: undefined })),
    loadDeformation: (caseId: string) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('PDELTA_RESULT_NOT_READY');
      const id = visible.status.job.job_id;
      const before = await api.pdeltaStatus(project, id, signal); checkStatus(before, id);
      const deformation = await api.pdeltaDeformation(project, id, { case_id: caseId }, signal);
      pDeltaDeformationScene(deformation, before, caseId, displayScale);
      const after = await api.pdeltaStatus(project, id, signal); checkStatus(after, id);
      if (canonical(after.output) !== canonical(before.output) || after.job.state !== 'succeeded') throw new Error('PDELTA_OUTPUT_CHANGED');
      return { status: after, deformation, member: undefined };
    }),
    invalidate: () => { epoch.current++; request.current?.abort(); setState({ binding }); },
    reviewInput: (body: PDeltaRequest, blocked: boolean) => run(async signal => {
      if (blocked || !plan || plan.plan.request.kind !== 'linear_static') throw new Error('PDELTA_FROZEN_SCOPE_REQUIRED');
      const normalized = parsePDeltaRequest(JSON.stringify(body));
      const review = await api.reviewPDelta(project, plan.plan.plan_id, normalized, signal);
      if (review.task && (review.task.source_plan_id !== plan.plan.plan_id || review.task.source_plan_hash !== plan.plan.plan_hash || review.task.revision_id !== plan.plan.revision_id || review.task.compiled_hash !== plan.plan.execution?.compiled_hash || canonical(review.task.settings) !== canonical(normalized.settings) || review.task.wall_time_seconds !== normalized.wall_time_seconds || review.task.memory_mib !== normalized.memory_mib || !review.review_hash)) throw new Error('PDELTA_REVIEW_BINDING_INVALID');
      return { review, responses: undefined, iterations: undefined, deformation: undefined, member: undefined };
    }),
    submit: () => run(async signal => {
      if (!visible.review?.task || !visible.review.review_hash || !navigator.locks) throw new Error('PDELTA_REVIEW_REQUIRED');
      const body: PDeltaSubmission = { task: visible.review.task, expected_review_hash: visible.review.review_hash };
      return navigator.locks.request(scope, { signal }, async () => {
        const before = read();
        if (before && canonical(before.body) !== canonical(body) && !before.job && !before.rejected) throw new Error('PDELTA_PENDING_REQUIRES_RECOVERY');
        const value: Pending = before && canonical(before.body) === canonical(body) ? before : { version: 1, body, key: crypto.randomUUID(), job: null, attempted: false, rejected: false };
        localStorage.setItem(scope + ':pending', JSON.stringify(value));
        return send(value, signal);
      });
    }),
    recover: () => run(async signal => {
      if (!navigator.locks) throw new Error('PDELTA_RECOVERY_LOCK_UNAVAILABLE');
      return navigator.locks.request(scope, { signal }, async () => { const value = read(); if (!value) throw new Error('PDELTA_PENDING_NOT_FOUND'); return send(value, signal); });
    }),
    refresh: (id: string) => run(async signal => { if (!uuid.test(id)) throw new Error('PDELTA_JOB_ID_INVALID'); const status = await api.pdeltaStatus(project, id, signal); checkStatus(status, id); return { status, responses: undefined, iterations: undefined, deformation: undefined, member: undefined }; }),
    cancel: () => run(async signal => { if (!visible.status) throw new Error('PDELTA_JOB_REQUIRED'); const id = visible.status.job.job_id; await api.cancel(project, id, signal); const status = await api.pdeltaStatus(project, id, signal); checkStatus(status, id); return { status, responses: undefined, iterations: undefined, deformation: undefined, member: undefined }; }),
    load: (caseId: string, offset = 0, iterations = false) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('PDELTA_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.pdeltaStatus(project, id, signal); checkStatus(before, id);
      if (!before.output || !before.source.settings.case_ids.includes(caseId)) throw new Error('PDELTA_CASE_INVALID');
      const query = { case_id: caseId, offset, limit: 100 };
      const page = iterations ? await api.pdeltaIterations(project, id, query, signal) : await api.pdeltaResponses(project, id, query, signal);
      if (page.job_id !== id || page.case_id !== caseId || page.artifact_checksum !== before.output.artifact.checksum || page.rows.length > 100 || (page.next_offset !== null && (!page.rows.length || page.next_offset !== offset + page.rows.length))) throw new Error('PDELTA_PAGE_BINDING_INVALID');
      if (!iterations && (page as PDeltaResponsePage).rows.some((r, i) => r.index !== offset + i || !Number.isFinite(r.value))) throw new Error('PDELTA_RESPONSE_INVALID');
      if (iterations && (page as PDeltaIterationPage).rows.some(r => !Number.isFinite(r.residual_relative) || !Number.isFinite(r.displacement_change) || !Number.isFinite(r.scaled_stiffness_condition))) throw new Error('PDELTA_ITERATION_INVALID');
      const after = await api.pdeltaStatus(project, id, signal); checkStatus(after, id);
      if (after.job.state !== 'succeeded' || canonical(after.output) !== canonical(before.output)) throw new Error('PDELTA_OUTPUT_CHANGED');
      return iterations ? { status: after, iterations: page as PDeltaIterationPage } : { status: after, responses: page as PDeltaResponsePage };
    }),
  };
}
