import type { CanonicalAxialSettings } from './contracts';

const identifier = /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/;
export function parseUnilateralSettings(text: string, frames?: Set<string>, cases?: Set<string>): CanonicalAxialSettings {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('UNILATERAL_DEFINITION_BUDGET');
  const value = JSON.parse(text) as CanonicalAxialSettings;
  if (!value || typeof value !== 'object' || Array.isArray(value) || typeof value.id !== 'string' || !identifier.test(value.id) || Object.keys(value).some(k => !['id', 'idealization', 'assignments', 'case_ids', 'max_iterations', 'force_tolerance_n', 'extension_tolerance_m', 'member_load_policy', 'mass_policy', 'geometric_policy'].includes(k)) || value.idealization !== 'axial_only_from_eb_geometry/1' || value.member_load_policy !== 'reject_member_loads_and_active_self_weight' || value.mass_policy !== 'not_used_in_static_axial_analysis' || value.geometric_policy !== 'fixed_geometry_no_pdelta') throw new Error('UNILATERAL_EXPLICIT_AXIAL_POLICY_REQUIRED');
  if (!Array.isArray(value.assignments) || !value.assignments.length || value.assignments.length > 1000 || new Set(value.assignments.map(a => a?.element_id)).size !== value.assignments.length || value.assignments.some(a => !a || Object.keys(a).some(k => !['element_id', 'behavior'].includes(k)) || typeof a.element_id !== 'string' || !identifier.test(a.element_id) || (frames && !frames.has(a.element_id)) || !['bilateral', 'tension_only', 'compression_only'].includes(a.behavior))) throw new Error('UNILATERAL_ASSIGNMENT_INVALID');
  if (!Array.isArray(value.case_ids) || !value.case_ids.length || value.case_ids.length > 32 || new Set(value.case_ids).size !== value.case_ids.length || value.case_ids.some(id => typeof id !== 'string' || !identifier.test(id) || (cases && !cases.has(id)))) throw new Error('UNILATERAL_CASE_INVALID');
  const iterations = value.max_iterations === undefined ? 40 : value.max_iterations;
  const force = value.force_tolerance_n === undefined ? 1e-7 : value.force_tolerance_n;
  const extension = value.extension_tolerance_m === undefined ? 1e-12 : value.extension_tolerance_m;
  if (!Number.isInteger(iterations) || iterations < 2 || iterations > 100 || !Number.isFinite(force) || force <= 0 || !Number.isFinite(extension) || extension <= 0) throw new Error('UNILATERAL_ITERATION_CONTROLS_INVALID');
  return { ...value, max_iterations: iterations, force_tolerance_n: force, extension_tolerance_m: extension };
}
