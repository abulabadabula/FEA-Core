import { useEffect, useRef, useState } from 'react';
import { validateAxialDiagnostic } from '@/lib/backend/axialDiagnostic';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { FrozenPlan, AxialReview, AxialRequest, AxialSubmission, AxialStatus, AxialStatePage, AxialDofPage, AxialTransitionPage } from '@/lib/backend/contracts';
import { canonical } from './modalView';
import { parseUnilateralSettings } from '@/lib/backend/unilateralProject';

type Pending = { version: 1; body: AxialSubmission; key: string; job: string | null; attempted: boolean; rejected: boolean };
type State = { binding: string; busy?: boolean; error?: string; review?: AxialReview; status?: AxialStatus; states?: AxialStatePage; dofs?: AxialDofPage; transitions?: AxialTransitionPage };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const safeRejections = new Set(['UNILATERAL_REVIEW_CONFLICT', 'PLAN_EXPIRED', 'PLAN_LIMITS_CHANGED', 'QUEUE_BUDGET_EXCEEDED']);

export function parseAxialRequest(text: string): AxialRequest {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('UNILATERAL_INPUT_TOO_LARGE');
  const v = JSON.parse(text) as AxialRequest;
  if (!v || typeof v !== 'object' || Array.isArray(v) || Object.keys(v).some(k => !['settings', 'wall_time_seconds', 'memory_mib'].includes(k)) || !Number.isFinite(v.wall_time_seconds) || v.wall_time_seconds <= 0 || v.wall_time_seconds > 120 || !Number.isInteger(v.memory_mib) || v.memory_mib < 32 || v.memory_mib > 2048) throw new Error('UNILATERAL_SETTINGS_OR_LIMITS_INVALID');
  return { ...v, settings: parseUnilateralSettings(JSON.stringify(v.settings)) };
}

export function useAxial(api: FEAApi, project: string, identity: string, source: string, plan: FrozenPlan | null) {
  const scope = `fea-axial/1:${identity}:${project}`;
  const binding = JSON.stringify([scope, source, plan?.plan.plan_id, plan?.plan.plan_hash]);
  const current = useRef(binding); current.current = binding;
  const epoch = useRef(0), request = useRef<AbortController | null>(null);
  const [state, setState] = useState<State>({ binding });
  const visible: State = state.binding === binding ? state : { binding };
  useEffect(() => { epoch.current++; request.current?.abort(); setState({ binding }); return () => { epoch.current++; request.current?.abort(); }; }, [binding, api]);
  function read(): Pending | null {
    const text = localStorage.getItem(scope + ':pending'); if (!text) return null;
    if (new TextEncoder().encode(text).length > 1048576) throw new Error('UNILATERAL_RECOVERY_INVALID');
    const v = JSON.parse(text) as Pending;
    if (!v || v.version !== 1 || !uuid.test(v.key) || (v.job !== null && !uuid.test(v.job)) || typeof v.attempted !== 'boolean' || typeof v.rejected !== 'boolean' || (v.rejected && (!v.attempted || v.job !== null)) || !v.body?.task || !uuid.test(v.body.task.source_plan_id) || typeof v.body.expected_review_hash !== 'string') throw new Error('UNILATERAL_RECOVERY_INVALID');
    return v;
  }
  function checkStatus(value: AxialStatus, id?: string) {
    validateAxialDiagnostic(value);
    if (value.job.kind !== 'unilateral_axial' || value.job.project_id !== project || (id && value.job.job_id !== id) || value.source.source_plan_id !== value.job.plan_id || value.source.source_plan_hash !== value.job.plan_hash || value.source.revision_id !== value.job.revision_id) throw new Error('UNILATERAL_STATUS_BINDING_INVALID');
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
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, states: undefined, dofs: undefined, transitions: undefined, busy: false, error: failure instanceof Error ? failure.message : 'UNILATERAL_REQUEST_FAILED' }));
    } finally { clearTimeout(timer); if (request.current === controller) request.current = null; }
  }
  async function send(value: Pending, signal: AbortSignal) {
    const mayReject = !value.attempted || value.rejected;
    value = { ...value, attempted: true, rejected: false };
    localStorage.setItem(scope + ':pending', JSON.stringify(value));
    try {
      const status = await api.submitAxial(project, value.body.task.source_plan_id, value.body, value.key, signal);
      checkStatus(status, value.job ?? undefined);
      if (canonical(status.source) !== canonical(value.body.task)) throw new Error('UNILATERAL_STATUS_BINDING_INVALID');
      localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, job: status.job.job_id }));
      return { status, states: undefined, dofs: undefined, transitions: undefined };
    } catch (failure) {
      if (mayReject && !value.job && failure instanceof APIError && safeRejections.has(failure.code)) localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, rejected: true }));
      throw failure;
    }
  }
  return { ...visible, scope,
    invalidate: () => { epoch.current++; request.current?.abort(); setState({ binding }); },
    reviewInput: (body: AxialRequest, blocked: boolean) => run(async signal => {
      if (blocked || !plan || plan.plan.request.kind !== 'linear_static') throw new Error('UNILATERAL_FROZEN_SCOPE_REQUIRED');
      const normalized = parseAxialRequest(JSON.stringify(body));
      const review = await api.reviewAxial(project, plan.plan.plan_id, normalized, signal);
      if (review.task && (review.task.source_plan_id !== plan.plan.plan_id || review.task.source_plan_hash !== plan.plan.plan_hash || review.task.revision_id !== plan.plan.revision_id || review.task.compiled_hash !== plan.plan.execution?.compiled_hash || canonical(review.task.settings) !== canonical(normalized.settings) || review.task.wall_time_seconds !== normalized.wall_time_seconds || review.task.memory_mib !== normalized.memory_mib || !review.review_hash)) throw new Error('UNILATERAL_REVIEW_BINDING_INVALID');
      return { review, states: undefined, dofs: undefined, transitions: undefined };
    }),
    submit: () => run(async signal => {
      if (!visible.review?.task || !visible.review.review_hash || !navigator.locks) throw new Error('UNILATERAL_REVIEW_REQUIRED');
      const body: AxialSubmission = { task: visible.review.task, expected_review_hash: visible.review.review_hash };
      return navigator.locks.request(scope, { signal }, async () => {
        const before = read();
        if (before && canonical(before.body) !== canonical(body) && !before.job && !before.rejected) throw new Error('UNILATERAL_PENDING_REQUIRES_RECOVERY');
        const value: Pending = before && canonical(before.body) === canonical(body) ? before : { version: 1, body, key: crypto.randomUUID(), job: null, attempted: false, rejected: false };
        localStorage.setItem(scope + ':pending', JSON.stringify(value));
        return send(value, signal);
      });
    }),
    recover: () => run(async signal => {
      if (!navigator.locks) throw new Error('UNILATERAL_RECOVERY_LOCK_UNAVAILABLE');
      return navigator.locks.request(scope, { signal }, async () => { const value = read(); if (!value) throw new Error('UNILATERAL_PENDING_NOT_FOUND'); return send(value, signal); });
    }),
    refresh: (id: string) => run(async signal => { if (!uuid.test(id)) throw new Error('UNILATERAL_JOB_ID_INVALID'); const status = await api.axialStatus(project, id, signal); checkStatus(status, id); return { status, states: undefined, dofs: undefined, transitions: undefined }; }),
    cancel: () => run(async signal => { if (!visible.status) throw new Error('UNILATERAL_JOB_REQUIRED'); const id = visible.status.job.job_id; await api.cancel(project, id, signal); const status = await api.axialStatus(project, id, signal); checkStatus(status, id); return { status, states: undefined, dofs: undefined, transitions: undefined }; }),
    load: (caseId: string, kind: 'states' | 'dofs' | 'transitions', offset = 0) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('UNILATERAL_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.axialStatus(project, id, signal); checkStatus(before, id);
      if (!before.output || !before.source.settings.case_ids.includes(caseId)) throw new Error('UNILATERAL_CASE_INVALID');
      const query = { case_id: caseId, offset, limit: kind === 'transitions' ? 10 : 50 };
      const page = kind === 'states' ? await api.axialStates(project, id, query, signal) : kind === 'dofs' ? await api.axialDofs(project, id, query, signal) : await api.axialTransitions(project, id, query, signal);
      if (page.job_id !== id || page.case_id !== caseId || page.artifact_checksum !== before.output.artifact.checksum || page.rows.length > query.limit || (page.next_offset !== null && (!page.rows.length || page.next_offset !== offset + page.rows.length))) throw new Error('UNILATERAL_PAGE_BINDING_INVALID');
      const assignments = new Map(before.source.settings.assignments.map(a => [a.element_id, a.behavior]));
      if (kind === 'states') {
        const ordered = [...assignments.keys()].sort();
        if ((page as AxialStatePage).rows.some((r, i) => r.element_id !== ordered[offset + i] || r.behavior !== assignments.get(r.element_id) || typeof r.active !== 'boolean' || !Number.isFinite(r.extension_m) || !Number.isFinite(r.axial_force_n))) throw new Error('UNILATERAL_STATE_INVALID');
      } else if (kind === 'dofs') {
        if ((page as AxialDofPage).rows.some((r, i) => r.index !== offset + i || !['UX', 'UY', 'UZ', 'RX', 'RY', 'RZ'].includes(r.dof) || !Number.isFinite(r.displacement) || !Number.isFinite(r.support_action) || (r.dof.startsWith('R') && (r.displacement !== 0 || r.support_action !== 0)))) throw new Error('UNILATERAL_DOF_INVALID');
      } else if ((page as AxialTransitionPage).rows.some((r, i) => r.iteration !== offset + i || !Number.isFinite(r.residual_n) || r.residual_n < 0 || [r.active, r.trial_active].some(ids => !Array.isArray(ids) || new Set(ids).size !== ids.length || ids.some(id => !assignments.has(id))))) throw new Error('UNILATERAL_TRANSITION_INVALID');
      const after = await api.axialStatus(project, id, signal); checkStatus(after, id);
      if (after.job.state !== 'succeeded' || canonical(after.output) !== canonical(before.output)) throw new Error('UNILATERAL_OUTPUT_CHANGED');
      if (kind === 'states') return { status: after, states: page as AxialStatePage };
      if (kind === 'dofs') return { status: after, dofs: page as AxialDofPage };
      return { status: after, transitions: page as AxialTransitionPage };
    }),
  };
}
