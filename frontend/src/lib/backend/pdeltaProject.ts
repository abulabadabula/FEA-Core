import type { PDeltaSettings } from './contracts';

export type PDeltaParameters = Omit<Required<PDeltaSettings>, 'case_ids' | 'formulation'>;

export const defaultPDeltaParameters: Readonly<PDeltaParameters> = {
  load_steps: 4,
  max_iterations: 30,
  displacement_tolerance: 1e-8,
  residual_tolerance: 1e-8,
  max_reduced_dofs: 600,
};

export function pDeltaSettingsForCase(id: string, parameters: Partial<PDeltaParameters>): Required<PDeltaSettings> {
  return parsePDeltaSettings(JSON.stringify({ ...parameters, case_ids: [id] }));
}

export function freePDeltaIssue(settings: Pick<Required<PDeltaSettings>, 'load_steps' | 'max_iterations' | 'max_reduced_dofs'>) {
  if (settings.max_reduced_dofs > 600 || settings.load_steps * settings.max_iterations > 1200) {
    return 'Online P-Delta allows 600 reduced DOFs and up to 1,200 step-iterations. Edit the load case to continue.';
  }
  return '';
}

const identifier = /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/;

export function parsePDeltaSettings(text: string, cases?: Set<string>): Required<PDeltaSettings> {
  if (new TextEncoder().encode(text).length > 65536) throw new Error('PDELTA_DEFINITION_BUDGET');
  const value: unknown = JSON.parse(text);
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !['case_ids', 'formulation', 'load_steps', 'max_iterations', 'displacement_tolerance', 'residual_tolerance', 'max_reduced_dofs'].includes(key))) throw new Error('PDELTA_SETTINGS_INVALID');
  const s = { formulation: 'iterated_initial_force_eb/1' as const, ...defaultPDeltaParameters, ...value } as Required<PDeltaSettings>;
  if (!Array.isArray(s.case_ids) || !s.case_ids.length || s.case_ids.length > 32 || new Set(s.case_ids).size !== s.case_ids.length || s.case_ids.some(id => typeof id !== 'string' || !identifier.test(id) || (cases && !cases.has(id))) || s.formulation !== 'iterated_initial_force_eb/1' || !Number.isInteger(s.load_steps) || s.load_steps < 1 || s.load_steps > 100 || !Number.isInteger(s.max_iterations) || s.max_iterations < 2 || s.max_iterations > 100 || !Number.isInteger(s.max_reduced_dofs) || s.max_reduced_dofs < 1 || s.max_reduced_dofs > 1200 || [s.displacement_tolerance, s.residual_tolerance].some(t => typeof t !== 'number' || !Number.isFinite(t) || t < 1e-12 || t > 1e-5) || s.load_steps * s.max_iterations * s.case_ids.length > 100000) throw new Error('PDELTA_SETTINGS_OR_CASES_INVALID');
  return s;
}

export function pDeltaCaseIds(model: {
  loadCases: { id: number; type: string }[];
  combinations?: { id: number; method: string; cases: { caseId: number }[] }[];
}): Set<string> {
  const cases = new Set(model.loadCases.filter(c => c.type === 'Linear Static').map(c => `case:${c.id}`));
  for (const combination of model.combinations ?? []) {
    if (combination.method === 'Linear Add' && combination.cases.every(c => cases.has(`case:${c.caseId}`))) cases.add(`combination:${combination.id}`);
  }
  return cases;
}
