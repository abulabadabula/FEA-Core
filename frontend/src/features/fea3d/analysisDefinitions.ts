import { pDeltaSettingsForCase, type PDeltaParameters } from '../../lib/backend/pdeltaProject.ts';

export type PatternFactor = { patternId: number; factor: number };
export type MassSource = { id: number; name: string; elementSelfMass: boolean; fromLoads: boolean; gravity: number; patterns: PatternFactor[] };
export type DynamicFunction = { id: number; name: string; type: 'Response Spectrum' | 'Time History'; damping: number; points: [number, number][] };
export type Excitation = { direction: 'UX' | 'UY' | 'UZ'; functionId: number; scale: number };
export type LoadCase = { id: number; name: string } & (
  { type: 'Linear Static'; patterns: PatternFactor[] } |
  { type: 'Nonlinear Static'; patterns: PatternFactor[] } & (
    { geometricNonlinearity: 'none'; pDelta?: never } |
    { geometricNonlinearity: 'p_delta'; pDelta: PDeltaParameters }
  ) |
  { type: 'Modal'; massSourceId: number; modes: number; method: 'Eigen' } |
  { type: 'Response Spectrum'; modalCaseId: number; damping: number; modalCombination: 'CQC' | 'SRSS'; directionCombination: 'SRSS' | 'ABS'; excitations: Excitation[] } |
  { type: 'Linear Modal Time History'; modalCaseId: number; damping: number; timeStep: number; steps: number; excitations: Excitation[] }
);
export type AnalysisDefinitions = { massSources: MassSource[]; functions: DynamicFunction[]; loadCases: LoadCase[] };

export function parseFunctionPoints(text: string): [number, number][] {
  const points = text.trim().split(/\r?\n/).filter(line=>line.trim()).map(line=>line.trim().split(/[\s,;]+/).map(Number));
  if (points.length < 2 || points.some(row=>row.length!==2 || !row.every(Number.isFinite))) throw new Error('Enter at least two rows, each containing exactly two finite numbers.');
  return points as [number, number][];
}

export function validateAnalysisDefinitions(model: AnalysisDefinitions & { patterns: { id: number; selfWeight: number }[] }) {
  const fail = (message: string): never => { throw new Error(message); };
  const named = (items: {id:number; name:string}[], label:string) => {
    if (!Array.isArray(items)) fail(`Invalid ${label}.`);
    const names = new Set<string>(), ids = new Set<number>();
    for (const item of items) {
      if (!item || !Number.isSafeInteger(item.id) || item.id<1 || ids.has(item.id) || typeof item.name!=='string' || !item.name.trim() || names.has(item.name.trim().toLowerCase())) fail(`Invalid or duplicate ${label} name or ID.`);
      names.add(item.name.trim().toLowerCase()); ids.add(item.id);
    }
  };
  const factors = (rows: PatternFactor[], mass = false) => {
    if (!Array.isArray(rows) || !rows.length || new Set(rows.map(r=>r.patternId)).size!==rows.length || rows.some(r=>!model.patterns.some(p=>p.id===r.patternId)||!Number.isFinite(r.factor)||(mass&&r.factor<0)) || rows.every(r=>r.factor===0)) fail('Choose valid, unique load patterns with nonzero total factors. Mass factors must be nonnegative.');
  };
  const damping = (value:number) => { if (!Number.isFinite(value)||value<0||value>=1) fail('Damping ratio must be between 0 (inclusive) and 1 (exclusive).'); };
  named(model.massSources,'mass source'); named(model.functions,'function'); named(model.loadCases,'load case');
  for (const source of model.massSources) {
    if (typeof source.elementSelfMass!=='boolean'||typeof source.fromLoads!=='boolean'||(!source.elementSelfMass&&!source.fromLoads)||!Number.isFinite(source.gravity)||source.gravity<=0||!Array.isArray(source.patterns)) fail('Choose a mass contribution and a positive gravity conversion.');
    if (source.fromLoads) factors(source.patterns,true);
  }
  for (const fn of model.functions) {
    if (!['Response Spectrum','Time History'].includes(fn.type) || !Array.isArray(fn.points)||fn.points.length<2) fail('Invalid dynamic function.');
    damping(fn.damping);
    fn.points.forEach((point,i)=>{
      if (!Array.isArray(point)||point.length!==2||!point.every(Number.isFinite)||point[0]<0||(i>0&&point[0]<=fn.points[i-1][0])||(fn.type==='Response Spectrum'&&point[1]<0)) fail('Function coordinates must be finite, with nonnegative, strictly increasing time or period. Spectrum ordinates must be nonnegative.');
    });
  }
  for (const item of model.loadCases) {
    if (item.type==='Linear Static') factors(item.patterns);
    else if (item.type === 'Nonlinear Static') {
      factors(item.patterns);
      if (item.geometricNonlinearity === 'p_delta') {
        if (!item.pDelta || Object.keys(item.pDelta).length !== 5) fail('Complete the P-Delta solution controls.');
        pDeltaSettingsForCase(`case:${item.id}`, item.pDelta);
      } else if (item.geometricNonlinearity !== 'none' || item.pDelta !== undefined) {
        fail('Choose an available geometric nonlinearity option.');
      }
    } else if (item.type==='Modal') {
      if (item.method!=='Eigen'||!model.massSources.some(s=>s.id===item.massSourceId)||!Number.isSafeInteger(item.modes)||item.modes<1) fail('Modal cases require a mass source and a positive integer mode count.');
    } else if (item.type==='Response Spectrum'||item.type==='Linear Modal Time History') {
      if (!model.loadCases.some(c=>c.id===item.modalCaseId&&c.type==='Modal')) fail('Dynamic cases require an existing modal case.');
      damping(item.damping);
      const type = item.type==='Response Spectrum'?'Response Spectrum':'Time History';
      if (!Array.isArray(item.excitations)||!item.excitations.length||item.excitations.some(e=>!['UX','UY','UZ'].includes(e.direction)||!model.functions.some(f=>f.id===e.functionId&&f.type===type)||!Number.isFinite(e.scale)||e.scale===0)) fail('Choose a compatible function, global direction and nonzero acceleration scale for each excitation.');
      if (item.type==='Response Spectrum'&&(!['CQC','SRSS'].includes(item.modalCombination)||!['SRSS','ABS'].includes(item.directionCombination))) fail('Invalid spectrum combination method.');
      if (item.type==='Linear Modal Time History'&&(!Number.isFinite(item.timeStep)||item.timeStep<=0||!Number.isSafeInteger(item.steps)||item.steps<1)) fail('Time history requires a positive time step and integer output step count.');
    } else fail('Unsupported load case type.');
  }
}
