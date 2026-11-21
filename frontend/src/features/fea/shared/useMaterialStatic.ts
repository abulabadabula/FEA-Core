import { useEffect, useRef, useState } from 'react';
import { APIError, type FEAApi } from '@/lib/backend/api';
import type { FrozenPlan, MaterialStaticReview, MaterialStaticRequest, MaterialStaticSubmission, MaterialStaticStatus, MaterialPathPage, MaterialHingePage, MaterialDofPage, MaterialIterationPage, MaterialLayerPage } from '@/lib/backend/contracts';
import { canonical } from './modalView';
import { parseMaterialStaticDefinition } from '@/lib/backend/materialStaticProject';
import { materialPathPoints, type MaterialPathMonitor } from '@/lib/backend/materialPath';
import { validateMaterialStaticDiagnostic } from '@/lib/backend/materialStaticDiagnostic';

type Pending = { version: 1; body: MaterialStaticSubmission; key: string; job: string | null; attempted: boolean; rejected: boolean };
type State = { binding: string; busy?: boolean; error?: string; review?: MaterialStaticReview; status?: MaterialStaticStatus; path?: MaterialPathPage; hinges?: MaterialHingePage; dofs?: MaterialDofPage; iterations?: MaterialIterationPage; layers?: MaterialLayerPage };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const safeRejections = new Set(['MATERIAL_STATIC_REVIEW_CONFLICT', 'PLAN_EXPIRED', 'PLAN_LIMITS_CHANGED', 'QUEUE_BUDGET_EXCEEDED']);

export function parseMaterialStaticRequest(text: string): MaterialStaticRequest {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('MATERIAL_STATIC_INPUT_TOO_LARGE');
  const v = JSON.parse(text) as MaterialStaticRequest;
  if (!v || typeof v !== 'object' || Array.isArray(v) || Object.keys(v).some(k => !['definition', 'wall_time_seconds', 'memory_mib'].includes(k)) || !Number.isFinite(v.wall_time_seconds) || v.wall_time_seconds <= 0 || v.wall_time_seconds > 120 || !Number.isInteger(v.memory_mib) || v.memory_mib < 32 || v.memory_mib > 2048) throw new Error('MATERIAL_STATIC_LIMITS_INVALID');
  return { ...v, definition: parseMaterialStaticDefinition(JSON.stringify(v.definition)) };
}

export function useMaterialStatic(api: FEAApi, project: string, identity: string, source: string, plan: FrozenPlan | null) {
  const scope = `fea-material-static/1:${identity}:${project}`;
  const binding = JSON.stringify([scope, source, plan?.plan.plan_id, plan?.plan.plan_hash]);
  const current = useRef(binding); current.current = binding;
  const epoch = useRef(0), request = useRef<AbortController | null>(null);
  const [state, setState] = useState<State>({ binding });
  const visible: State = state.binding === binding ? state : { binding };
  useEffect(() => { epoch.current++; request.current?.abort(); setState({ binding }); return () => { epoch.current++; request.current?.abort(); }; }, [binding, api]);
  function read(): Pending | null {
    const text = localStorage.getItem(scope + ':pending'); if (!text) return null;
    if (new TextEncoder().encode(text).length > 1048576) throw new Error('MATERIAL_STATIC_RECOVERY_INVALID');
    const v = JSON.parse(text) as Pending;
    if (!v || v.version !== 1 || !uuid.test(v.key) || (v.job !== null && !uuid.test(v.job)) || typeof v.attempted !== 'boolean' || typeof v.rejected !== 'boolean' || (v.rejected && (!v.attempted || v.job !== null)) || !v.body?.task || !uuid.test(v.body.task.source_plan_id) || typeof v.body.expected_review_hash !== 'string') throw new Error('MATERIAL_STATIC_RECOVERY_INVALID');
    return v;
  }
  function checkStatus(value: MaterialStaticStatus, id?: string) {
    validateMaterialStaticDiagnostic(value);
    if (value.job.kind !== 'material_static' || value.job.project_id !== project || (id && value.job.job_id !== id) || value.source.source_plan_id !== value.job.plan_id || value.source.source_plan_hash !== value.job.plan_hash || value.source.revision_id !== value.job.revision_id) throw new Error('MATERIAL_STATIC_STATUS_BINDING_INVALID');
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
      if (current.current === binding && epoch.current === version) setState(previous => ({ ...previous, path: undefined, hinges: undefined, dofs: undefined, iterations: undefined, layers: undefined, busy: false, error: failure instanceof Error ? failure.message : 'MATERIAL_STATIC_REQUEST_FAILED' }));
    } finally { clearTimeout(timer); if (request.current === controller) request.current = null; }
  }
  async function send(value: Pending, signal: AbortSignal) {
    const mayReject = !value.attempted || value.rejected;
    value = { ...value, attempted: true, rejected: false };
    localStorage.setItem(scope + ':pending', JSON.stringify(value));
    try {
      const status = await api.submitMaterialStatic(project, value.body.task.source_plan_id, value.body, value.key, signal);
      checkStatus(status, value.job ?? undefined);
      if (canonical(status.source) !== canonical(value.body.task)) throw new Error('MATERIAL_STATIC_STATUS_BINDING_INVALID');
      localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, job: status.job.job_id }));
      return { status, path: undefined, hinges: undefined, dofs: undefined, iterations: undefined, layers: undefined };
    } catch (failure) {
      if (mayReject && !value.job && failure instanceof APIError && safeRejections.has(failure.code)) localStorage.setItem(scope + ':pending', JSON.stringify({ ...value, rejected: true }));
      throw failure;
    }
  }
  return { ...visible, scope,
    invalidate: () => { epoch.current++; request.current?.abort(); setState({ binding }); },
    reviewInput: (body: MaterialStaticRequest, blocked: boolean) => run(async signal => {
      if (blocked || !plan || plan.plan.request.kind !== 'linear_static') throw new Error('MATERIAL_STATIC_FROZEN_SCOPE_REQUIRED');
      const normalized = parseMaterialStaticRequest(JSON.stringify(body));
      const review = await api.reviewMaterialStatic(project, plan.plan.plan_id, normalized, signal);
      if (review.task && (review.task.source_plan_id !== plan.plan.plan_id || review.task.source_plan_hash !== plan.plan.plan_hash || review.task.revision_id !== plan.plan.revision_id || review.task.compiled_hash !== plan.plan.execution?.compiled_hash || canonical(review.task.definition) !== canonical(normalized.definition) || review.task.wall_time_seconds !== normalized.wall_time_seconds || review.task.memory_mib !== normalized.memory_mib || !review.review_hash)) throw new Error('MATERIAL_STATIC_REVIEW_BINDING_INVALID');
      return { review, path: undefined, hinges: undefined, dofs: undefined, iterations: undefined, layers: undefined };
    }),
    submit: () => run(async signal => {
      if (!visible.review?.task || !visible.review.review_hash || !navigator.locks) throw new Error('MATERIAL_STATIC_REVIEW_REQUIRED');
      const body: MaterialStaticSubmission = { task: visible.review.task, expected_review_hash: visible.review.review_hash };
      return navigator.locks.request(scope, { signal }, async () => {
        const before = read();
        if (before && canonical(before.body) !== canonical(body) && !before.job && !before.rejected) throw new Error('MATERIAL_STATIC_PENDING_REQUIRES_RECOVERY');
        const value: Pending = before && canonical(before.body) === canonical(body) ? before : { version: 1, body, key: crypto.randomUUID(), job: null, attempted: false, rejected: false };
        localStorage.setItem(scope + ':pending', JSON.stringify(value));
        return send(value, signal);
      });
    }),
    recover: () => run(async signal => {
      if (!navigator.locks) throw new Error('MATERIAL_STATIC_RECOVERY_LOCK_UNAVAILABLE');
      return navigator.locks.request(scope, { signal }, async () => { const value = read(); if (!value) throw new Error('MATERIAL_STATIC_PENDING_NOT_FOUND'); return send(value, signal); });
    }),
    refresh: (id: string) => run(async signal => { if (!uuid.test(id)) throw new Error('MATERIAL_STATIC_JOB_ID_INVALID'); const status = await api.materialStaticStatus(project, id, signal); checkStatus(status, id); return { status, path: undefined, hinges: undefined, dofs: undefined, iterations: undefined, layers: undefined }; }),
    cancel: () => run(async signal => { if (!visible.status) throw new Error('MATERIAL_STATIC_JOB_REQUIRED'); const id = visible.status.job.job_id; await api.cancel(project, id, signal); const status = await api.materialStaticStatus(project, id, signal); checkStatus(status, id); return { status, path: undefined, hinges: undefined, dofs: undefined, iterations: undefined, layers: undefined }; }),
    loadPath: (offset = 0, monitor?: MaterialPathMonitor) => run(async signal => {
      if (monitor && (!/^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/.test(monitor.node_id) || !['UX', 'UY', 'UZ'].includes(monitor.dof))) throw new Error('MATERIAL_STATIC_MONITOR_INVALID');
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('MATERIAL_STATIC_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.materialStaticStatus(project, id, signal); checkStatus(before, id);
      if (!before.output) throw new Error('MATERIAL_STATIC_RESULT_NOT_READY');
      const page = await api.materialStaticPath(project, id, { offset, limit: 50, ...(monitor ? { monitor_node: monitor.node_id, monitor_dof: monitor.dof } : {}) }, signal);
      if (page.monitor_node !== (monitor?.node_id ?? null) || page.monitor_dof !== (monitor?.dof ?? null)) throw new Error('MATERIAL_STATIC_PAGE_BINDING_INVALID');
      materialPathPoints(page);
      if (page.job_id !== id || page.artifact_checksum !== before.output.artifact.checksum || canonical(page.definition) !== canonical(before.source.definition) || page.rows.length > 50 || page.rows.some((r, i) => r.step !== offset + i || !Number.isFinite(r.load_factor) || !Number.isFinite(r.residual) || r.base_wrench_global_origin.some(v => !Number.isFinite(v))) || (page.next_offset !== null && page.next_offset !== offset + page.rows.length)) throw new Error('MATERIAL_STATIC_PAGE_BINDING_INVALID');
      const after = await api.materialStaticStatus(project, id, signal); checkStatus(after, id);
      if (after.job.state !== 'succeeded' || canonical(after.output) !== canonical(before.output)) throw new Error('MATERIAL_STATIC_OUTPUT_CHANGED');
      return { status: after, path: page };
    }),
    loadLayers: (step: number, elementId: string, offset = 0) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('MATERIAL_STATIC_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.materialStaticStatus(project, id, signal); checkStatus(before, id);
      const assignment = before.source.definition.settings.constitutive.shells?.find(s => s.element_id === elementId);
      if (!before.output || !assignment) throw new Error('LAYERED_SOURCE_SHELL_REQUIRED');
      const page = await api.materialStaticLayers(project, id, { step, element_id: elementId, offset, limit: 50 }, signal);
      if (page.job_id !== id || page.step !== step || page.element_id !== elementId || page.artifact_checksum !== before.output.artifact.checksum || page.rows.length > 50 || (page.next_offset !== null && page.next_offset !== offset + page.rows.length)) throw new Error('LAYERED_PAGE_BINDING_INVALID');
      const expected = assignment.layers.flatMap((layer, layerIndex) => Array.from({length: layer.points ?? 3}, (_, thicknessPoint) => [layerIndex, thicknessPoint] as const));
      for (let i = 0; i < page.rows.length; i++) {
        const row = page.rows[i], index = offset + i, point = Math.floor(index / expected.length), pair = expected[index % expected.length];
        if (!pair || row.element_id !== elementId || row.in_plane_point !== point || row.layer_index !== pair[0] || row.thickness_point !== pair[1] || row.constitutive !== 'plane_stress_j2_isotropic_hardening/1' || row.transverse_shear !== 'elastic' || !Number.isFinite(row.z) || !Number.isFinite(row.equivalent_plastic_strain) || row.equivalent_plastic_strain < 0 || [...row.stress, ...row.strain, ...row.plastic_strain].some(v => !Number.isFinite(v))) throw new Error('LAYERED_STATE_INVALID');
      }
      const after = await api.materialStaticStatus(project, id, signal); checkStatus(after, id);
      if (after.job.state !== 'succeeded' || canonical(after.output) !== canonical(before.output)) throw new Error('MATERIAL_STATIC_OUTPUT_CHANGED');
      return { status: after, layers: page };
    }),
    loadState: (step: number, kind: 'hinges' | 'dofs' | 'iterations', offset = 0) => run(async signal => {
      if (!visible.status || visible.status.job.state !== 'succeeded') throw new Error('MATERIAL_STATIC_RESULT_NOT_READY');
      const id = visible.status.job.job_id, before = await api.materialStaticStatus(project, id, signal); checkStatus(before, id);
      if (!before.output) throw new Error('MATERIAL_STATIC_RESULT_NOT_READY');
      const query = { step, offset, limit: 50 };
      const page = kind === 'hinges' ? await api.materialStaticHinges(project, id, query, signal) : kind === 'dofs' ? await api.materialStaticDofs(project, id, query, signal) : await api.materialStaticIterations(project, id, query, signal);
      if (page.job_id !== id || page.step !== step || page.artifact_checksum !== before.output.artifact.checksum || page.rows.length > 50 || (page.next_offset !== null && page.next_offset !== offset + page.rows.length)) throw new Error('MATERIAL_STATIC_PAGE_BINDING_INVALID');
      const after = await api.materialStaticStatus(project, id, signal); checkStatus(after, id);
      if (after.job.state !== 'succeeded' || canonical(after.output) !== canonical(before.output)) throw new Error('MATERIAL_STATIC_OUTPUT_CHANGED');
      if (kind === 'hinges') return { status: after, hinges: page as MaterialHingePage };
      if (kind === 'dofs') return { status: after, dofs: page as MaterialDofPage };
      return { status: after, iterations: page as MaterialIterationPage };
    }),
  };
}
