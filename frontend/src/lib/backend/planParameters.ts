import type { CanonicalModel, PrescribedDisplacement } from './contracts';

export type DisplacementDraft = { node_id: string; dof: PrescribedDisplacement['dof']; value: string };

export function defaultStaticCase(model: CanonicalModel | undefined, requested: string[] = []): string {
  const cases = [...(model?.load_cases ?? []), ...(model?.load_combinations ?? [])];
  const dependencies = new Set((model?.load_combinations ?? []).filter(c => requested.includes(c.id)).flatMap(c => c.cases.map(f => f.case_id)));
  return cases.find(c => c.kind === 'linear_add' && requested.includes(c.id) && !dependencies.has(c.id))?.id
    ?? cases.find(c => requested.includes(c.id) && !dependencies.has(c.id))?.id
    ?? cases.find(c => c.kind === 'linear_static')?.id ?? '';
}

export function parseDisplacements(rows: DisplacementDraft[], model: Pick<CanonicalModel, 'supports'> | null): { values: PrescribedDisplacement[]; error: string } {
  const values: PrescribedDisplacement[] = [];
  if (rows.length > 32) return { values, error: 'At most 32 prescribed displacements per plan.' };
  const seen = new Set<string>();
  for (const row of rows) {
    const key = `${row.node_id}:${row.dof}`;
    if (!model?.supports?.some(s => s.node_id === row.node_id && s.fixed_dofs.includes(row.dof))) return { values, error: 'Prescribed displacements require an existing restrained node and DOF.' };
    if (seen.has(key)) return { values, error: 'Each prescribed node/DOF may appear once.' };
    if (!row.value.trim() || !Number.isFinite(Number(row.value))) return { values, error: 'Enter a finite displacement in m or rotation in rad.' };
    seen.add(key); values.push({ node_id: row.node_id, dof: row.dof, value: Number(row.value) });
  }
  return { values, error: '' };
}

export function staticPlanChoice(caseId: string, engine: string, displacements: PrescribedDisplacement[] = []): string {
  const ordered = displacements.map(d => [d.node_id, d.dof, d.value] as const).sort((a, b) => `${a[0]}:${a[1]}`.localeCompare(`${b[0]}:${b[1]}`));
  return JSON.stringify([caseId, engine, ordered]);
}
