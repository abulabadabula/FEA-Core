import type { DirectHistoryDefinition, DirectRequest } from './contracts';
import { parseMaterialStaticDefinition } from './materialStaticProject.ts';
import { parseHistorySettings } from './historyProject.ts';

function object(value: unknown, fields: string[]): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !fields.includes(key))) throw new Error('DIRECT_HISTORY_FIELDS_INVALID');
  return value as Record<string, unknown>;
}
export function parseDirectDefinition(text: string, frames?: Set<string>, nodes?: Set<string>, patterns?: Set<string>): DirectHistoryDefinition {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('DIRECT_HISTORY_DEFINITION_BUDGET');
  const v = object(JSON.parse(text), ['material_policy', 'settings', 'hinge_sources', 'initial_state', 'line_search']);
  if (v.material_policy !== 'fixed_geometry_bilinear_hinge_dynamics' || v.initial_state !== 'zero_displacement_zero_velocity_unstrained' || v.line_search !== 'armijo_20_halvings_fixed_time_step') throw new Error('DIRECT_HISTORY_EXPLICIT_POLICY_REQUIRED');
  const s = object(v.settings, ['id', 'constitutive', 'mass', 'grid', 'damping_mass_per_s', 'newton']);
  // Reuse boundary normalization only; these synthetic wrappers are never analysis requests.
  const hinges = parseMaterialStaticDefinition(JSON.stringify({ material_policy: 'fixed_geometry_bilinear_hinges', hinge_sources: v.hinge_sources, settings: { id: s.id, constitutive: s.constitutive, case_id: 'validation:unused', control: 'load', targets: [0], newton: s.newton } }), frames);
  const history = parseHistorySettings(JSON.stringify({ id: s.id, mass: s.mass, grid: s.grid, modal: { modes: 1 }, damping: 0 }), nodes, patterns);
  const damping = s.damping_mass_per_s === undefined ? 0 : s.damping_mass_per_s;
  if (typeof damping !== 'number' || !Number.isFinite(damping) || damping < 0 || history.grid.steps * (hinges.settings.newton?.max_iterations ?? 30) > 100000) throw new Error('DIRECT_HISTORY_DAMPING_OR_STEP_BUDGET');
  return { ...v, settings: { id: s.id, constitutive: hinges.settings.constitutive, newton: hinges.settings.newton, mass: history.mass, grid: history.grid, damping_mass_per_s: damping } } as DirectHistoryDefinition;
}

export function parseDirectRequest(text: string): DirectRequest {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('DIRECT_HISTORY_INPUT_BUDGET');
  const v = object(JSON.parse(text), ['definition', 'wall_time_seconds', 'memory_mib']);
  if (typeof v.wall_time_seconds !== 'number' || !Number.isFinite(v.wall_time_seconds) || v.wall_time_seconds <= 0 || v.wall_time_seconds > 120 || typeof v.memory_mib !== 'number' || !Number.isInteger(v.memory_mib) || v.memory_mib < 32 || v.memory_mib > 2048) throw new Error('DIRECT_HISTORY_LIMITS_INVALID');
  return { definition: parseDirectDefinition(JSON.stringify(v.definition)), wall_time_seconds: v.wall_time_seconds, memory_mib: v.memory_mib };
}
