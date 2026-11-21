import type { ModalHistorySettings, HistoryDependencyQuery } from './contracts';
import { validateModalInput, modalChoice } from './modalPlan.ts';
import { canonical } from '../../features/fea/shared/modalView.ts';

const identifier = /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/;
const object = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
function keys(v: Record<string, unknown>, allowed: string[]) {
  if (Object.keys(v).some(k => !allowed.includes(k))) throw new Error('HISTORY_UNKNOWN_FIELD');
}

export function parseHistorySettings(text: string, nodes?: Set<string>, patterns?: Set<string>): ModalHistorySettings {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('HISTORY_INPUT_TOO_LARGE');
  const v: unknown = JSON.parse(text);
  if (!object(v) || typeof v.id !== 'string' || !identifier.test(v.id)) throw new Error('HISTORY_ID_INVALID');
  keys(v, ['id', 'mass', 'modal', 'grid', 'damping', 'initial_coordinates', 'initial_velocities', 'minimum_mass_ratio', 'insufficient_mass']);
  const modalInput = { case_id: v.id, mass: v.mass, settings: v.modal };
  validateModalInput(modalInput, nodes, patterns);
  if (modalInput.mass.nodal === null || modalInput.mass.load_patterns === null) throw new Error('HISTORY_MASS_SOURCE_INVALID');
  for (const row of modalInput.mass.nodal ?? []) if (!identifier.test(row.node_id)) throw new Error('HISTORY_MASS_REFERENCE_INVALID');
  for (const row of modalInput.mass.load_patterns ?? []) if (!identifier.test(row.pattern_id)) throw new Error('HISTORY_MASS_REFERENCE_INVALID');
  if (!finite(v.damping) || v.damping < 0 || v.damping >= 1 || !object(v.grid)) throw new Error('HISTORY_SETTINGS_INVALID');
  const grid = v.grid;
  keys(grid, ['dt', 'steps', 'output_stride', 'excitations']);
  const stride = grid.output_stride === undefined ? 1 : grid.output_stride;
  if (!finite(grid.dt) || grid.dt <= 0 || !Number.isSafeInteger(grid.steps) || Number(grid.steps) < 1 || Number(grid.steps) > 50000 || !Number.isFinite(grid.dt * Number(grid.steps)) || !Number.isSafeInteger(stride) || Number(stride) < 1 || Number(stride) > 50000) throw new Error('HISTORY_GRID_INVALID');
  const excitations = grid.excitations === undefined ? [] : grid.excitations;
  if (!Array.isArray(excitations) || excitations.length > 3) throw new Error('HISTORY_EXCITATION_INVALID');
  const directions = new Set<string>();
  for (const e of excitations) {
    if (!object(e) || typeof e.direction !== 'string' || !['UX', 'UY', 'UZ'].includes(e.direction) || directions.has(e.direction) || !finite(e.scale_m_s2) || e.scale_m_s2 <= 0 || !['reject', 'zero'].includes(String(e.extrapolation)) || !object(e.function)) throw new Error('HISTORY_EXCITATION_INVALID');
    keys(e, ['direction', 'function', 'scale_m_s2', 'extrapolation']);
    directions.add(e.direction);
    const f = e.function;
    keys(f, ['id', 'kind', 'damping', 'points']);
    if (typeof f.id !== 'string' || !identifier.test(f.id) || f.kind !== 'time_history' || !finite(f.damping) || f.damping < 0 || f.damping >= 1 || !Array.isArray(f.points) || f.points.length < 2 || f.points.length > 10000) throw new Error('HISTORY_FUNCTION_INVALID');
    let previous = -1;
    for (const point of f.points) {
      if (!Array.isArray(point) || point.length !== 2 || !point.every(finite) || point[0] < 0 || point[0] <= previous) throw new Error('HISTORY_FUNCTION_ORDER_INVALID');
      previous = point[0];
    }
  }
  for (const key of ['initial_coordinates', 'initial_velocities']) {
    const vector = v[key] === undefined ? [] : v[key];
    if (!Array.isArray(vector) || (vector.length !== 0 && vector.length !== modalInput.settings.modes) || !vector.every(finite)) throw new Error('HISTORY_INITIAL_DIMENSION');
  }
  const ratio = v.minimum_mass_ratio === undefined ? 0.9 : v.minimum_mass_ratio;
  const insufficient = v.insufficient_mass === undefined ? 'reject' : v.insufficient_mass;
  if (!finite(ratio) || ratio <= 0 || ratio > 1 || !['warn', 'reject'].includes(String(insufficient))) throw new Error('HISTORY_COVERAGE_INVALID');
  // These are the existing domain defaults, not inferred engineering inputs.
  const settings: ModalHistorySettings = {
    ...(v as unknown as ModalHistorySettings),
    mass: { model: 'lumped_translation_with_rigid_line_inertia/1', element_self_mass: false,
      nodal: [], load_patterns: [], projection: null, gravity_m_s2: null, ...modalInput.mass },
    modal: { max_reduced_dofs: 600, residual_tolerance: 1e-8, orthogonality_tolerance: 1e-8, ...modalInput.settings },
    grid: { ...(grid as unknown as ModalHistorySettings['grid']), output_stride: Number(stride), excitations: excitations as ModalHistorySettings['grid']['excitations'] },
    initial_coordinates: (v.initial_coordinates ?? []) as number[], initial_velocities: (v.initial_velocities ?? []) as number[],
    minimum_mass_ratio: ratio, insufficient_mass: insufficient as 'warn' | 'reject',
  };
  if (settings.modal.method == null) delete settings.modal.method;
  if (settings.modal.verification == null) delete settings.modal.verification;
  return settings;
}

export function sameHistoryQuery(a: HistoryDependencyQuery, b: HistoryDependencyQuery): boolean {
  const { input: ai, ...ar } = a.modal, { input: bi, ...br } = b.modal;
  return canonical(ar) === canonical(br) && modalChoice(ai) === modalChoice(bi)
    && canonical(parseHistorySettings(JSON.stringify(a.settings))) === canonical(parseHistorySettings(JSON.stringify(b.settings)));
}

export function historyDefinitions(value: unknown, nodes?: Set<string>, patterns?: Set<string>): ModalHistorySettings[] {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > 16 || new TextEncoder().encode(JSON.stringify(value)).length > 1048576) throw new Error('HISTORY_DEFINITION_BUDGET');
  const definitions = value.map(v => parseHistorySettings(JSON.stringify(v), nodes, patterns));
  if (new Set(definitions.map(v => v.id)).size !== definitions.length) throw new Error('HISTORY_DEFINITION_DUPLICATE');
  if (new TextEncoder().encode(JSON.stringify(definitions)).length > 1048576) throw new Error('HISTORY_DEFINITION_BUDGET');
  return definitions;
}

export function saveHistoryDefinition(value: unknown, definition: ModalHistorySettings, nodes?: Set<string>, patterns?: Set<string>): ModalHistorySettings[] {
  const before = historyDefinitions(value, nodes, patterns);
  const next = parseHistorySettings(JSON.stringify(definition), nodes, patterns);
  return historyDefinitions(before.some(v => v.id === next.id) ? before.map(v => v.id === next.id ? next : v) : [...before, next], nodes, patterns);
}
