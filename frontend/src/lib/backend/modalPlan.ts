import { freeModalIssue } from './freeModal.ts';
import type { CanonicalModel, ModalInput, PlanInput, SolverCapabilities } from './contracts';
import { engineKey } from './staticPlan.ts';

const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const finitePositive = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value) && value > 0;
const keys = (value: Record<string, unknown>, allowed: string[]) => Object.keys(value).every(key => allowed.includes(key));
function fail(message: string): never { throw new Error(message); }

export function validateModalInput(value: unknown, nodeIds?: Set<string>, patternIds?: Set<string>): asserts value is ModalInput {
  if (!object(value) || !keys(value, ['case_id', 'mass', 'settings', 'coverage']) || typeof value.case_id !== 'string' || !/^[A-Za-z0-9_][A-Za-z0-9_.:/+\-]{0,127}$/.test(value.case_id)) fail('Enter a valid distinct modal case ID.');
  const coverage = value.coverage;
  if (coverage != null && (!object(coverage) || !keys(coverage, ['directions', 'minimum_ratio', 'insufficient']) || !Array.isArray(coverage.directions) || !coverage.directions.length || coverage.directions.length > 3 || new Set(coverage.directions).size !== coverage.directions.length || coverage.directions.some(d => !['UX', 'UY', 'UZ'].includes(d)) || !finitePositive(coverage.minimum_ratio) || coverage.minimum_ratio > 1 || !['warn', 'reject'].includes(String(coverage.insufficient)))) fail('Coverage requires distinct directions, a ratio above 0 and at most 1, and an explicit warn/reject choice.');
  const mass = value.mass, settings = value.settings;
  if (!object(mass) || !keys(mass, ['model', 'element_self_mass', 'nodal', 'load_patterns', 'projection', 'gravity_m_s2']) || (mass.model !== undefined && mass.model !== 'lumped_translation_with_rigid_line_inertia/1') || (mass.element_self_mass !== undefined && typeof mass.element_self_mass !== 'boolean')) fail('Invalid explicit modal mass definition.');
  const nodal = mass.nodal ?? [], patterns = mass.load_patterns ?? [];
  if (!Array.isArray(nodal) || nodal.length > 6000 || !Array.isArray(patterns) || patterns.length > 32) fail('Modal mass source budget exceeded.');
  const seenNodes = new Set<string>(), seenPatterns = new Set<string>();
  for (const item of nodal) {
    if (!object(item) || !keys(item, ['node_id', 'mass_kg']) || typeof item.node_id !== 'string' || !item.node_id || !finitePositive(item.mass_kg) || seenNodes.has(item.node_id) || (nodeIds && !nodeIds.has(item.node_id))) fail('Each concentrated mass requires a distinct existing node ID and positive finite kg.');
    seenNodes.add(item.node_id);
  }
  for (const item of patterns) {
    if (!object(item) || !keys(item, ['pattern_id', 'factor']) || typeof item.pattern_id !== 'string' || !item.pattern_id || !finitePositive(item.factor) || seenPatterns.has(item.pattern_id) || (patternIds && !patternIds.has(item.pattern_id))) fail('Each mass load pattern requires a distinct existing ID and positive finite factor.');
    seenPatterns.add(item.pattern_id);
  }
  if (!mass.element_self_mass && !nodal.length && !patterns.length) fail('Choose at least one explicit mass source.');
  if (patterns.length) {
    if (!finitePositive(mass.gravity_m_s2) || !Array.isArray(mass.projection) || mass.projection.length !== 3 || !mass.projection.every(v => typeof v === 'number' && Number.isFinite(v)) || Math.abs(mass.projection.reduce((sum, v) => sum + v * v, 0) - 1) > 1e-12) fail('Load-derived mass requires positive gravity (m/s²) and a global unit projection vector.');
  } else if (mass.projection != null || mass.gravity_m_s2 != null) fail('Projection/gravity are only used with selected mass load patterns.');
  if (!object(settings) || !keys(settings, ['method', 'verification', 'modes', 'max_reduced_dofs', 'residual_tolerance', 'orthogonality_tolerance']) || !Number.isInteger(settings.modes) || Number(settings.modes) < 1 || Number(settings.modes) > 256) fail('Request 1–256 complete finite modes.');
  if (settings.method != null && (typeof settings.method !== 'string' || !['reciprocal_symmetric_dense/1', 'reciprocal_sparse_coordinate/1'].includes(settings.method))) fail('Choose a supported modal method and version.');
  if (settings.verification != null && (typeof settings.verification !== 'string' || !['dense_spectral/1', 'sparse_inertia/1'].includes(settings.verification))) fail('Choose a supported modal verification version.');
  if (settings.verification === 'sparse_inertia/1' && (settings.method !== 'reciprocal_sparse_coordinate/1' || Number(settings.modes) > 32)) fail('Sparse verification requires the explicit sparse method and at most 32 modes.');
  const budget = settings.max_reduced_dofs ?? 600;
  if (!Number.isInteger(budget) || Number(budget) < 1 || Number(budget) > 1200) fail('Modal budget must be 1–1200 reduced DOFs (default 600).');
  for (const key of ['residual_tolerance', 'orthogonality_tolerance']) if (settings[key] !== undefined && (typeof settings[key] !== 'number' || !Number.isFinite(settings[key]) || settings[key] < 1e-12 || settings[key] > 1e-5)) fail('Invalid modal quality tolerance.');
}

export function modalChoice(input: ModalInput, engine = ''): string {
  validateModalInput(input);
  return JSON.stringify([input.case_id, engine, !!input.mass.element_self_mass,
    [...(input.mass.nodal ?? [])].sort((a, b) => a.node_id.localeCompare(b.node_id)),
    [...(input.mass.load_patterns ?? [])].sort((a, b) => a.pattern_id.localeCompare(b.pattern_id)),
    input.mass.projection ?? null, input.mass.gravity_m_s2 ?? null, input.settings.modes,
    input.settings.max_reduced_dofs ?? 600, input.settings.residual_tolerance ?? 1e-8, input.settings.orthogonality_tolerance ?? 1e-8, input.coverage ? [[...input.coverage.directions].sort(), input.coverage.minimum_ratio, input.coverage.insufficient] : null, input.settings.method ?? null, input.settings.verification ?? null]);
}

export function buildModalPlan(model: CanonicalModel, capabilities: SolverCapabilities[], input: ModalInput, engine = '', freeCloud = false): PlanInput {
  validateModalInput(input, new Set(model.nodes.map(n => n.id)), new Set((model.load_patterns ?? []).map(p => p.id)));
  if (freeCloud && freeModalIssue(input)) throw new Error('CLOUD_MODAL_LIMIT');
  if ([...(model.load_cases ?? []), ...(model.load_combinations ?? [])].some(c => c.id === input.case_id)) throw new Error('MODAL_CASE_ID_CONFLICT');
  const native = capabilities.filter(c => c.engine.startsWith('native-') && c.verified_rules?.some(r => r.analysis === 'modal' && (r.dimension === model.dimension || model.dimension===3&&r.dimension==null)));
  const selected = native.find(c => engineKey(c) === engine);
  if (engine && !selected) throw new Error('SELECTED_NATIVE_ENGINE_UNAVAILABLE');
  if (!native.length) throw new Error('NO_DEPLOYED_MODAL_ENGINE');
  return {
    analysis: { kind: 'modal', case_ids: [input.case_id], output_fields: ['modal_summary', 'modal_shape'], wall_time_seconds: freeCloud ? 30 : 120, memory_mib: 512 },
    solver: selected ? { mode: 'explicit', engine: selected.engine, engine_version: selected.engine_version, adapter_version: selected.adapter_version } : { mode: 'auto', allowed_engines: native.map(c => c.engine) },
    settings: { modal: structuredClone(input), compiler: { constraint_policy: model.dimension === 3 ? 'spatial_rigid_3d' : 'reject', shell_policy: model.dimension === 3 && model.elements.some(e => e.kind === 'surface') ? 'planar_surface_cartesian' : 'reject' } },
  };
}

export type ModalDraft = { method: string; verification: string; caseId: string; modes: string; budget: string; selfMass: boolean; nodal: string; patterns: string; projection: string; gravity: string; coverageEnabled: boolean; coverageDirections: string; coverageRatio: string; coverageAction: string };
export function modalDraft(input?: ModalInput): ModalDraft {
  return { method: input?.settings.method ?? '', verification: input?.settings.verification ?? '', coverageEnabled: !!input?.coverage, coverageDirections: input?.coverage?.directions.join(', ') ?? '', coverageRatio: input?.coverage ? String(input.coverage.minimum_ratio) : '', coverageAction: input?.coverage?.insufficient ?? '', caseId: input?.case_id ?? 'modal:1', modes: String(input?.settings.modes ?? 1), budget: String(input?.settings.max_reduced_dofs ?? 600), selfMass: !!input?.mass.element_self_mass,
    nodal: (input?.mass.nodal ?? []).map(m => `${m.node_id}, ${m.mass_kg}`).join('\n'), patterns: (input?.mass.load_patterns ?? []).map(p => `${p.pattern_id}, ${p.factor}`).join('\n'),
    projection: input?.mass.projection?.join(', ') ?? '', gravity: input?.mass.gravity_m_s2 == null ? '' : String(input.mass.gravity_m_s2) };
}
export function parseModalDraft(draft: ModalDraft, previous?: ModalInput): { input: ModalInput | null; error: string } {
  try {
    const rows = (text: string) => text.trim() ? text.trim().split(/\r?\n/).map(line => { const parts = line.trim().split(/[\s,]+/); if (parts.length !== 2) fail('Enter one ID and positive number per line.'); return parts; }) : [];
    if (!draft.modes.trim() || !draft.budget.trim()) fail('Enter mode count and reduced DOF budget.');
    const input: ModalInput = { case_id: draft.caseId.trim(), mass: { element_self_mass: draft.selfMass,
      nodal: rows(draft.nodal).map(([node_id, kg]) => ({ node_id, mass_kg: Number(kg) })), load_patterns: rows(draft.patterns).map(([pattern_id, factor]) => ({ pattern_id, factor: Number(factor) })) },
      settings: { ...previous?.settings, modes: Number(draft.modes), max_reduced_dofs: Number(draft.budget) } };
    if (draft.method) input.settings.method = draft.method as NonNullable<ModalInput['settings']['method']>;
    else delete input.settings.method;
    if (draft.verification) input.settings.verification = draft.verification as NonNullable<ModalInput['settings']['verification']>;
    else delete input.settings.verification;
    if (draft.projection.trim()) input.mass.projection = draft.projection.trim().split(/[\s,]+/).map(Number) as [number, number, number];
    if (draft.gravity.trim()) input.mass.gravity_m_s2 = Number(draft.gravity);
    if (draft.coverageEnabled) input.coverage = { directions: draft.coverageDirections.trim().split(/[\s,]+/).filter(Boolean) as ('UX'|'UY'|'UZ')[], minimum_ratio: Number(draft.coverageRatio), insufficient: draft.coverageAction as 'warn'|'reject' };
    validateModalInput(input);
    return { input, error: '' };
  } catch (error) { return { input: null, error: (error as Error).message }; }
}
