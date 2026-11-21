import type { HingePathDefinition, LayeredPathDefinition } from './contracts';

const identifier = /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/;
function object(v: unknown, keys: string[]): Record<string, unknown> {
  if (!v || typeof v !== 'object' || Array.isArray(v) || Object.keys(v).some(k => !keys.includes(k))) throw new Error('MATERIAL_STATIC_FIELDS_INVALID');
  return v as Record<string, unknown>;
}
function id(v: unknown) { if (typeof v !== 'string' || !identifier.test(v)) throw new Error('MATERIAL_STATIC_REFERENCE_INVALID'); return v; }
function number(v: unknown, lo: number, hi: number, integer = false) {
  if (typeof v !== 'number' || !Number.isFinite(v) || v < lo || v > hi || (integer && !Number.isInteger(v))) throw new Error('MATERIAL_STATIC_NUMBER_INVALID');
  return v;
}
export function parseMaterialStaticDefinition(text: string, frames?: Set<string>, nodes?: Set<string>, cases?: Set<string>): HingePathDefinition | LayeredPathDefinition {
  if (new TextEncoder().encode(text).length > 1048576) throw new Error('MATERIAL_STATIC_DEFINITION_BUDGET');
  const raw = JSON.parse(text);
  if (raw?.material_policy === 'fixed_geometry_j2_mitc4_layers') return parseLayeredDefinition(raw, frames, nodes, cases);
  const v = object(raw, ['material_policy', 'settings', 'hinge_sources']);
  if (v.material_policy !== 'fixed_geometry_bilinear_hinges') throw new Error('MATERIAL_STATIC_POLICY_REQUIRED');
  const s = object(v.settings, ['id', 'constitutive', 'case_id', 'control', 'targets', 'control_node', 'control_dof', 'preload_case_id', 'preload_steps', 'newton', 'line_search_reductions']);
  id(s.id); const main = id(s.case_id);
  if (cases && !cases.has(main)) throw new Error('MATERIAL_STATIC_CASE_MISSING');
  if (s.preload_case_id != null && (id(s.preload_case_id), cases && !cases.has(s.preload_case_id as string))) throw new Error('MATERIAL_STATIC_PRELOAD_MISSING');
  if (!['load', 'displacement'].includes(s.control as string)) throw new Error('MATERIAL_STATIC_CONTROL_INVALID');
  if (s.control === 'displacement') {
    const node = id(s.control_node);
    if (!['UX', 'UY', 'UZ'].includes(s.control_dof as string) || (nodes && !nodes.has(node))) throw new Error('MATERIAL_STATIC_CONTROL_INVALID');
  } else if (s.control_node != null || s.control_dof != null) throw new Error('MATERIAL_STATIC_UNUSED_CONTROL');
  if (!Array.isArray(s.targets) || !s.targets.length || s.targets.length > 2000) throw new Error('MATERIAL_STATIC_TARGETS_INVALID');
  s.targets.forEach(v => number(v, -Number.MAX_VALUE, Number.MAX_VALUE));
  const c = object(s.constitutive, ['hinges', 'shells', 'max_dofs']);
  const hinges = c.hinges === undefined ? [] : c.hinges;
  if (!Array.isArray(hinges) || hinges.length > 256 || (c.shells !== undefined && (!Array.isArray(c.shells) || c.shells.length))) throw new Error('MATERIAL_STATIC_HINGE_SUBSET_REQUIRED');
  const ids = new Set<string>(), positions = new Set<string>();
  for (const value of hinges) {
    const h = object(value, ['id', 'element_id', 'end', 'axis', 'stiffness_nm_rad', 'yield_moment_nm', 'hardening_ratio']);
    const key = id(h.id), member = id(h.element_id), position = `${member}/${h.end}/${h.axis}`;
    if (ids.has(key) || positions.has(position) || !['I', 'J'].includes(h.end as string) || !['RY', 'RZ'].includes(h.axis as string) || (frames && !frames.has(member))) throw new Error('MATERIAL_STATIC_HINGE_REFERENCE_INVALID');
    ids.add(key); positions.add(position);
    if (number(h.stiffness_nm_rad, 0, Number.MAX_VALUE) === 0 || number(h.yield_moment_nm, 0, Number.MAX_VALUE) === 0 || number(h.hardening_ratio, 0, 1) === 1) throw new Error('MATERIAL_STATIC_HINGE_PARAMETERS_INVALID');
  }
  if (!Array.isArray(v.hinge_sources) || v.hinge_sources.length !== ids.size) throw new Error('MATERIAL_STATIC_SOURCE_COVERAGE');
  const sources = new Set<string>();
  for (const value of v.hinge_sources) {
    const source = object(value, ['hinge_id', 'stiffness_basis', 'yield_basis', 'hardening_basis']);
    const key = id(source.hinge_id);
    if (!ids.has(key) || sources.has(key) || ['stiffness_basis', 'yield_basis', 'hardening_basis'].some(k => typeof source[k] !== 'string' || !(source[k] as string).trim() || (source[k] as string).length > 2048)) throw new Error('MATERIAL_STATIC_SOURCE_REQUIRED');
    sources.add(key);
  }
  const n = object(s.newton ?? {}, ['max_iterations', 'force_tolerance', 'displacement_tolerance']);
  const newton = { max_iterations: number(n.max_iterations ?? 30, 2, 100, true), force_tolerance: number(n.force_tolerance ?? 1e-8, 1e-12, 1e-5), displacement_tolerance: number(n.displacement_tolerance ?? 1e-9, 1e-12, 1e-5) };
  const reductions = number(s.line_search_reductions ?? 8, 1, 12, true);
  return { material_policy: 'fixed_geometry_bilinear_hinges', hinge_sources: v.hinge_sources as HingePathDefinition['hinge_sources'], settings: {
    id: id(s.id), case_id: main, control: s.control as 'load' | 'displacement', targets: s.targets as number[],
    constitutive: { hinges, shells: [], max_dofs: number(c.max_dofs ?? 300, 1, 600, true) },
    control_node: s.control_node == null ? null : id(s.control_node), control_dof: (s.control_dof ?? null) as 'UX' | 'UY' | 'UZ' | null,
    preload_case_id: s.preload_case_id == null ? null : id(s.preload_case_id), preload_steps: number(s.preload_steps ?? 5, 1, 100, true),
    newton, ...(reductions === 8 ? {} : { line_search_reductions: reductions }),
  } };
}

function parseLayeredDefinition(raw: unknown, frames?: Set<string>, nodes?: Set<string>, cases?: Set<string>): LayeredPathDefinition {
  const v = object(raw, ['material_policy', 'settings', 'layer_sources', 'mass_policy', 'transverse_shear']);
  if (v.mass_policy !== 'not_used_in_static_material_path' || v.transverse_shear !== 'elastic_layer_integrated_5_over_6') throw new Error('LAYERED_STATIC_POLICY_REQUIRED');
  const settings = object(v.settings, ['id', 'constitutive', 'case_id', 'control', 'targets', 'control_node', 'control_dof', 'preload_case_id', 'preload_steps', 'newton', 'line_search_reductions']);
  const c = object(settings.constitutive, ['hinges', 'shells', 'max_dofs']);
  if ((c.hinges !== undefined && (!Array.isArray(c.hinges) || c.hinges.length)) || !Array.isArray(c.shells) || !c.shells.length || c.shells.length > 256) throw new Error('LAYERED_STATIC_ASSIGNMENTS_INVALID');
  const expected = new Set<string>(), members = new Set<string>();
  let pointCount = 0;
  const shells = c.shells.map(value => {
    const shell = object(value, ['element_id', 'layers']), member = id(shell.element_id);
    if (members.has(member) || !Array.isArray(shell.layers) || !shell.layers.length || shell.layers.length > 32) throw new Error('LAYERED_STATIC_ASSIGNMENTS_INVALID');
    members.add(member);
    const layers = shell.layers.map((value, i) => {
      const l = object(value, ['thickness', 'E', 'nu', 'yield_stress', 'hardening_pa', 'points']);
      if (number(l.thickness, 0, Number.MAX_VALUE) === 0 || number(l.E, 0, Number.MAX_VALUE) === 0 || number(l.yield_stress, 0, Number.MAX_VALUE) === 0 || number(l.nu, -1, 0.49) === -1 || l.nu === 0.49) throw new Error('LAYERED_STATIC_MATERIAL_INVALID');
      number(l.hardening_pa, 0, Number.MAX_VALUE);
      const points = l.points ?? 3;
      if (points !== 2 && points !== 3) throw new Error('LAYERED_STATIC_INTEGRATION_INVALID');
      pointCount += 4 * points; expected.add(`${member}/${i}`);
      return { ...l, points };
    });
    return { element_id: member, layers };
  });
  if (pointCount > 6000 || !Array.isArray(v.layer_sources) || v.layer_sources.length !== expected.size || v.layer_sources.length > 1500) throw new Error('LAYERED_STATIC_SOURCE_COVERAGE');
  const supplied = new Set<string>();
  for (const value of v.layer_sources) {
    const source = object(value, ['element_id', 'layer_index', 'thickness_basis', 'elastic_basis', 'yield_basis', 'hardening_basis', 'integration_basis']);
    const key = `${id(source.element_id)}/${number(source.layer_index, 0, 31, true)}`;
    if (!expected.has(key) || supplied.has(key) || ['thickness_basis', 'elastic_basis', 'yield_basis', 'hardening_basis', 'integration_basis'].some(k => typeof source[k] !== 'string' || !(source[k] as string).trim() || (source[k] as string).length > 2048)) throw new Error('LAYERED_STATIC_SOURCE_REQUIRED');
    supplied.add(key);
  }
  const common = parseMaterialStaticDefinition(JSON.stringify({ material_policy: 'fixed_geometry_bilinear_hinges', hinge_sources: [], settings: { ...settings, constitutive: { hinges: [], shells: [], max_dofs: c.max_dofs ?? 300 } } }), frames, nodes, cases);
  return { ...v, settings: { ...common.settings, constitutive: { ...common.settings.constitutive, shells } } } as LayeredPathDefinition;
}

export type LayerShellTarget = { id: string; thickness: number; formulation: string; nodeCount: number; modified: boolean; openings: boolean };
export function validateLayeredTargets(definition: HingePathDefinition | LayeredPathDefinition, targets: LayerShellTarget[]) {
  if (definition.material_policy !== 'fixed_geometry_j2_mitc4_layers') return;
  const known = new Map(targets.map(t => [t.id, t]));
  for (const assignment of definition.settings.constitutive.shells ?? []) {
    const target = known.get(assignment.element_id);
    if (!target || !Number.isFinite(target.thickness) || target.thickness <= 0 || target.formulation !== 'Shell-Thick' || target.nodeCount !== 4 || target.modified || target.openings) throw new Error('LAYERED_SHELL_REQUIRES_ORIGINAL_UNMODIFIED_Q4_THICK');
    const thickness = assignment.layers.reduce((sum, layer) => sum + layer.thickness, 0);
    if (!Number.isFinite(thickness) || Math.abs(thickness - target.thickness) > 1e-10 * Math.max(Math.abs(thickness), Math.abs(target.thickness))) throw new Error('LAYER_THICKNESS_MISMATCH');
  }
}
