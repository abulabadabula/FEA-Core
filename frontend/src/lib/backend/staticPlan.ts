import type { CanonicalModel, CompileSettings, Issue, PlanInput, SolverCapabilities, PrescribedDisplacement } from './contracts';

export const engineKey = (c: SolverCapabilities) => `${c.engine}@${c.engine_version}/${c.adapter_version}`;

// Only declarative requirements live here. Geometry, stability and final eligibility
// belong to the authorized server preview, using the frozen canonical revision.
export function buildStaticPlan(model: CanonicalModel, capabilities: SolverCapabilities[], caseId: string, engine = '', prescribed: PrescribedDisplacement[] = [], forceSpatial = false, extraCases: string[] = []): PlanInput {
  const frames = model.elements.filter(e => e.kind === 'frame2d' || e.kind === 'frame3d' || e.kind === 'truss2d');
  const surfaces = model.elements.filter(e => e.kind === 'surface');
  const constraints = model.constraints ?? [];
  const spatial = model.dimension === 3 && (forceSpatial || constraints.length > 0 || model.building || model.elements.some(e => e.kind === 'frame3d' && (e.formulation === 'timoshenko' || e.end_geometry || e.stiffness_modifiers)) || surfaces.some(e => e.kind === 'surface' && (e.stiffness_modifiers || ['Membrane', 'Plate-Thin', 'Shell-Thin'].includes(e.formulation ?? ''))));
  const policies: Record<string, CompileSettings['constraint_policy']> = { Equal: 'equal_2d', Body: 'body_rigid_2d', Diaphragm: 'diaphragm_xy_2d' };
  const compiler: CompileSettings = {
    ...(prescribed.length ? { prescribed_displacements: prescribed } : {}),
    shell_policy: model.dimension === 3 && surfaces.length ? 'planar_surface_cartesian' : 'reject',
    constraint_policy: spatial ? 'spatial_rigid_3d' : constraints.length ? policies[constraints[0].kind] ?? 'reject' : 'reject',
  };
  const rotation = frames.length > 0 || surfaces.some(e => ['Plate-Thin', 'Shell-Thin', 'Shell-Thick'].includes(e.formulation ?? ''));
  const outputs = ['nodal_translation', 'support_force'];
  if (rotation) outputs.push('nodal_rotation', 'support_moment');
  if (frames.length) outputs.push('member_force', 'member_displacement');
  if (spatial) outputs.push('constraint_force','constraint_moment');
  if (model.building) {
    outputs.push('story_translation','story_rotation','story_drift','story_drift_ratio','story_max_drift_ratio','story_force','story_moment');
    if(model.building.piers?.length) outputs.push('pier_force','pier_moment');
  }
  if (surfaces.length && model.dimension === 2) outputs.push('plane_stress', 'plane_strain');
  if (surfaces.length && model.dimension === 3) {
    outputs.push('shell_surface_stress');
    if (surfaces.some(e => ['Membrane', 'Shell-Thin', 'Shell-Thick'].includes(e.formulation ?? ''))) outputs.push('shell_membrane_force');
    if (surfaces.some(e => ['Plate-Thin', 'Shell-Thin', 'Shell-Thick'].includes(e.formulation ?? ''))) outputs.push('shell_bending_moment', 'shell_shear_force');
  }
  const native = capabilities.filter(c => c.engine.startsWith('native-'));
  if (!native.length) throw new Error('NO_DEPLOYED_NATIVE_ENGINE');
  const selected = native.find(c => engineKey(c) === engine);
  // A stale explicit choice must never silently become auto selection.
  if (engine && !selected) throw new Error('SELECTED_NATIVE_ENGINE_UNAVAILABLE');
  const tags = {
    elements: model.elements.map(e => `${e.kind}:${e.formulation}`),
    materials: [...model.materials.map(m => m.kind ?? 'isotropic_elastic'), ...(model.building ? ['building_aggregation', ...(model.building.piers?.length ? ['pier_aggregation'] : [])] : []), ...(model.elements.some(e => (e.kind === 'frame3d' || e.kind === 'surface') && e.stiffness_modifiers) ? ['element_stiffness_modifiers'] : [])],
    constraints: [...constraints.map(c => `mpc:${c.kind}`), ...(prescribed.length ? ['prescribed_displacement'] : []), ...((model.supports ?? []).some(s => s.fixed_dofs.length) ? ['global_fixed'] : []), ...model.elements.flatMap(e => e.kind === 'frame2d' || e.kind === 'frame3d' ? [...(e.releases_i ?? []), ...(e.releases_j ?? [])].map(d => `local_end_release:${d}`) : []), ...(model.elements.some(e => e.kind === 'frame3d' && e.end_geometry) ? ['mpc:rigid_end_geometry'] : [])],
    loads: [...(model.loads ?? []).map(l => `${l.kind}:${l.coordinate_system ?? 'global'}`), ...((model.load_patterns ?? []).some(p => p.self_weight_multiplier !== 0) ? ['self_weight'] : [])],
    analyses: ['linear_static', ...(model.load_cases ?? []).map(c => c.kind ?? 'linear_static'), ...(model.load_combinations ?? []).map(c => c.kind)],
    mass: (model.mass_sources ?? []).flatMap(m => ['mass_source', ...(m.element_self_mass ? ['element_self_mass'] : []), ...(m.from_loads ? ['from_loads'] : [])]),
    outputs,
  };
  const compatible = native.filter(c => c.verified_rules?.some(rule =>
    rule.dimension === model.dimension &&
    rule.shell_policies?.includes(compiler.shell_policy ?? 'reject') &&
    rule.constraint_policies?.includes(compiler.constraint_policy ?? 'reject') &&
    (!rule.requires_any_elements?.length || rule.requires_any_elements.some(e => tags.elements.includes(e))) &&
    (rule.requires_materials ?? []).every(m => tags.materials.includes(m)) &&
    (Object.keys(tags) as (keyof typeof tags)[]).every(key => tags[key].every(tag => rule[key]?.includes(tag)))
  ));
  return {
    analysis: { kind: 'linear_static', case_ids: [...new Set([caseId, ...extraCases])], output_fields: outputs, wall_time_seconds: 120, memory_mib: 512 },
    // When no whole rule matches, retain the intended request for authoritative,
    // located server diagnostics; never discard an object or a requested field.
    solver: selected ? { mode: 'explicit', engine: selected.engine, engine_version: selected.engine_version, adapter_version: selected.adapter_version } : { mode: 'auto', allowed_engines: (compatible.length ? compatible : native).map(c => c.engine) },
    settings: { compiler },
  };
}

export type LocatedIssue = Pick<Issue, 'code' | 'pointer'> & Partial<Pick<Issue, 'message' | 'entity_ids' | 'severity'>>;
export function issueEntity(issue: LocatedIssue, model?: CanonicalModel, source?: string): string | null {
  let id = issue.entity_ids?.[0];
  const pointerText = issue.pointer ?? '';
  const match = /^\/(nodes|elements|constraints|sections|materials)\/(\d+)(?:\/|$)/.exec(pointerText);
  if (!id && match && model) id = model[match[1] as 'nodes' | 'elements' | 'constraints' | 'sections' | 'materials']?.[Number(match[2])]?.id;
  if (id && model) {
    const constraint = model.constraints?.find(c => c.id === id);
    if (constraint) id = constraint.body?.reference_node_id ?? constraint.diaphragm?.reference_node_id ?? constraint.node_ids[0];
    const element = model.elements.find(e => e.section_id === id || model.sections.some(s => s.id === e.section_id && s.material_id === id));
    if (element) id = element.id;
  }
  if (id && /^(node|frame|area|shell):\d+$/.test(id)) return id;
  if (source) try {
    type Row = { id: string | number; nodes?: number[]; sectionId?: string };
    type Snapshot = { nodes?: Row[]; frames?: Row[]; areas?: Row[]; shells?: Row[]; constraints?: Row[] };
    const parsed = JSON.parse(source) as Snapshot & { model?: Snapshot; library?: { sections?: Row[] } };
    const local = parsed.model ?? parsed;
    const pointer = /^\/(?:model\/)?(nodes|frames|areas|shells|constraints)\/(\d+)(?:\/|$)/.exec(pointerText);
    if (pointer) {
      const row = local[pointer[1] as keyof Snapshot]?.[Number(pointer[2])];
      if (row) return pointer[1] === 'constraints' ? `node:${row.nodes?.[0]}` : `${({ nodes: 'node', frames: 'frame', areas: 'area', shells: 'shell' } as Record<string, string>)[pointer[1]]}:${row.id}`;
    }
    const library = /^\/library\/sections\/(\d+)(?:\/|$)/.exec(pointerText);
    if (library) {
      const section = parsed.library?.sections?.[Number(library[1])];
      const frame = local.frames?.find(f => f.sectionId === section?.id);
      if (frame) return `frame:${frame.id}`;
    }
  } catch { /* Unsaved malformed source has no reliable entity mapping. */ }
  return null;
}
