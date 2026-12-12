import { parsePDeltaSettings, pDeltaCaseIds } from '../../lib/backend/pdeltaProject.ts';
import type { PDeltaSettings } from '../../lib/backend/contracts';
import { parseDirectDefinition } from '../../lib/backend/directProject.ts';
import type { DirectHistoryDefinition } from '../../lib/backend/contracts';
import { cartesianOpeningLoops, validateMeshDefinition } from '../fea/shared/meshDefinition.ts';
import type { MeshSettings, RectangularOpening } from '../../lib/backend/contracts';
import type { ModalInput } from '../../lib/backend/contracts';
import type { SpectrumSettings } from '../../lib/backend/contracts';
import { spectrumDefinitions } from '../../lib/backend/spectrumProject.ts';
import { historyDefinitions } from '../../lib/backend/historyProject.ts';
import { parseUnilateralSettings } from '../../lib/backend/unilateralProject.ts';
import { parseMaterialStaticDefinition, validateLayeredTargets } from '../../lib/backend/materialStaticProject.ts';
import type { HingePathDefinition, LayeredPathDefinition, CanonicalAxialSettings } from '../../lib/backend/contracts';
import type { ModalHistorySettings } from '../../lib/backend/contracts';
import { validateModalInput } from '../../lib/backend/modalPlan.ts';
import type { BuildingDefinition, FrameEndGeometry, FrameStiffnessModifiers, SurfaceStiffnessModifiers } from '../../lib/backend/contracts';
import { validateConnectedInputs } from './connectedInputs.ts';
import * as THREE from 'three';
import { validateSurfaceLoad } from './surfaceSemantics.ts';
import { selfWeightGravityIssue, validateGravity, type Gravity } from '../fea/shared/gravity.ts';
import { validateAnalysisDefinitions, type AnalysisDefinitions, type PatternFactor } from './analysisDefinitions.ts';
import { validateCombinations, type LoadCombination } from '../fea/shared/combinations.ts';

export const DOFS = ['UX', 'UY', 'UZ', 'RX', 'RY', 'RZ'] as const;
export type Dof = typeof DOFS[number];
export type Node3D = { id: number; x: number; y: number; z: number; restraints: Dof[] };
export type Frame3D = { id: number; nodes: [number, number]; sectionId: string; rotation: number; releasesI: Dof[]; releasesJ: Dof[]; formulation?: 'euler_bernoulli' | 'timoshenko'; endGeometry?: FrameEndGeometry; stiffnessModifiers?: FrameStiffnessModifiers };
export type Shell3D = { id: number; nodes: number[]; sectionId: string; stiffnessModifiers?: SurfaceStiffnessModifiers; openings?: RectangularOpening[] };
import { validateCatalogReference, type CatalogReference } from '../../core/catalog/catalogTypes.ts';
export type ShellSection = { id: number; name: string; materialId: string; thickness: number; behavior: 'Shell-Thin' | 'Shell-Thick' | 'Membrane' | 'Plate-Thin'; catalog?: CatalogReference };
export type Constraint3D = { id: number; name: string; type: 'Equal' | 'Diaphragm' | 'Body'; nodes: number[]; dofs: Dof[]; referenceNodeId?: number };
export type ObjectKey = `node:${number}` | `frame:${number}` | `shell:${number}`;
export type Group3D = { id: number; name: string; objects: ObjectKey[] };
export type LoadPattern = { id: number; name: string; type: 'Dead' | 'Live' | 'Wind' | 'Other'; selfWeight: number };
export type Load3D = { id: number; patternId: number; target: ObjectKey; values: [number, number, number, number, number, number]; kind?: 'surface_traction'|'normal_pressure'; coordinateSystem?: 'global'|'local' };
export type Model = AnalysisDefinitions & { version: 2; nodes: Node3D[]; frames: Frame3D[]; shells: Shell3D[]; shellSections: ShellSection[]; constraints: Constraint3D[]; groups: Group3D[]; patterns: LoadPattern[]; loads: Load3D[]; combinations?: LoadCombination[]; gravity?: Gravity; meshSettings?: MeshSettings; building?: BuildingDefinition; modalAnalysis?: ModalInput; spectrumDefinitions?: SpectrumSettings[]; historyDefinitions?: ModalHistorySettings[]; unilateralAnalysis?: CanonicalAxialSettings; materialStaticPath?: HingePathDefinition | LayeredPathDefinition; directHistory?: DirectHistoryDefinition; pDeltaAnalysis?: PDeltaSettings };
export const nextId = (items: { id: number }[]) => Math.max(0, ...items.map(item => item.id)) + 1;
export function emptyModel(): Model {
  return { version: 2, nodes: [], frames: [], shells: [], shellSections: [], constraints: [], groups: [], massSources: [], functions: [], loadCases: [], patterns: [{ id: 1, name: 'DEAD', type: 'Dead', selfWeight: 1 }, { id: 2, name: 'LIVE', type: 'Live', selfWeight: 0 }], loads: [] };
}
export function hasObject(model: Model, key: string): key is ObjectKey {
  const [type, raw] = key.split(':');
  const list = type === 'node' ? model.nodes : type === 'frame' ? model.frames : type === 'shell' ? model.shells : [];
  return list.some(item => item.id === Number(raw));
}
export function normalizeModel(raw: unknown): Model {
  if (!raw || typeof raw !== 'object') throw new Error('Invalid 3D model file.');
  const value = raw as Record<string, any>;
  if (value.version !== 2) {
    // Migrate the original point/line/face format without changing coordinates.
    if (!Array.isArray(value.points) || !Array.isArray(value.lines) || !Array.isArray(value.faces)) throw new Error('Unsupported model format.');
    return normalizeModel({ ...emptyModel(), nodes: value.points.map((p: Node3D) => ({ ...p, restraints: [] })), frames: value.lines.map((nodes: number[], i: number) => ({ id: i + 1, nodes, sectionId: '', rotation: 0, releasesI: [], releasesJ: [] })), shells: value.faces.map((nodes: number[], i: number) => ({ id: i + 1, nodes, sectionId: '' })) });
  }
  const model = structuredClone(value) as Model;
  validateGravity(model.gravity, 3);
  if (model.spectrumDefinitions !== undefined) model.spectrumDefinitions = spectrumDefinitions(model.spectrumDefinitions);
  validateMeshDefinition(model);
  // Older version-2 projects predate analysis definitions.
  for (const key of ['massSources','functions','loadCases'] as const) if (model[key]===undefined) model[key]=[];
  for (const name of ['nodes', 'frames', 'shells', 'shellSections', 'constraints', 'groups', 'patterns', 'loads'] as const) {
    if (!Array.isArray(model[name])) throw new Error(`Missing ${name} in model.`);
    const ids = model[name].map(item => item.id);
    if (ids.some(id => !Number.isSafeInteger(id) || id < 1) || new Set(ids).size !== ids.length) throw new Error(`Invalid or duplicate ${name} IDs.`);
  }
  const validDofs = (value: unknown): value is Dof[] => Array.isArray(value) && value.every(d => DOFS.includes(d));
  if (model.frames.some(f => f.formulation !== undefined && !['euler_bernoulli', 'timoshenko'].includes(f.formulation))) throw new Error('Invalid frame formulation.');
  if (model.nodes.some(n => ![n.x, n.y, n.z].every(Number.isFinite) || !validDofs(n.restraints))) throw new Error('Invalid node coordinates or restraints.');
  const nodeIds = new Set(model.nodes.map(n => n.id));
  const validNodes = (ids: unknown, minimum: number) => Array.isArray(ids) && ids.length >= minimum && new Set(ids).size === ids.length && ids.every(id => nodeIds.has(id));
  if (model.frames.some(f => !validNodes(f.nodes, 2) || f.nodes.length !== 2 || !Number.isFinite(f.rotation) || typeof f.sectionId !== 'string' || !validDofs(f.releasesI) || !validDofs(f.releasesJ))) throw new Error('Invalid frame connectivity or assignments.');
  if (model.shells.some(s => !validNodes(s.nodes, 3) || typeof s.sectionId !== 'string')) throw new Error('Invalid shell connectivity.');
  if (model.shellSections.some(s => typeof s.name !== 'string' || !s.name.trim() || typeof s.materialId !== 'string' || !Number.isFinite(s.thickness) || s.thickness <= 0 || !['Shell-Thin','Shell-Thick','Membrane','Plate-Thin'].includes(s.behavior))) throw new Error('Invalid shell section.');
  model.shellSections.forEach(section => validateCatalogReference(section.catalog));
  if (model.constraints.some(c => typeof c.name !== 'string' || !Array.isArray(c.nodes) || (c.nodes.length !== 0 && !validNodes(c.nodes, 2)) || !['Equal','Diaphragm','Body'].includes(c.type) || !validDofs(c.dofs) || !c.dofs.length)) throw new Error('Invalid joint constraint.');
  if (model.groups.some(g => typeof g.name !== 'string' || !Array.isArray(g.objects) || g.objects.some(k => typeof k !== 'string' || !hasObject(model,k)))) throw new Error('Invalid group membership.');
  if (model.patterns.some(p => typeof p.name !== 'string' || !p.name.trim() || !['Dead','Live','Wind','Other'].includes(p.type) || !Number.isFinite(p.selfWeight))) throw new Error('Invalid load pattern.');
  if (model.loads.some(l => !hasObject(model,l.target) || !model.patterns.some(p => p.id === l.patternId) || !Array.isArray(l.values) || l.values.length !== 6 || !l.values.every(Number.isFinite))) throw new Error('Invalid load assignment.');
  model.loads.forEach(validateSurfaceLoad);
  validateConnectedInputs(model);
  validateAnalysisDefinitions(model);
  if (model.modalAnalysis !== undefined) validateModalInput(model.modalAnalysis, new Set(model.nodes.map(n => `node:${n.id}`)), new Set(model.patterns.map(p => `pattern:${p.id}`)));
  if (model.historyDefinitions !== undefined) model.historyDefinitions = historyDefinitions(model.historyDefinitions, new Set(model.nodes.map(n => `node:${n.id}`)), new Set(model.patterns.map(p => `pattern:${p.id}`)));
  if (model.directHistory !== undefined) model.directHistory = parseDirectDefinition(JSON.stringify(model.directHistory), new Set(model.frames.map(f => `frame:${f.id}`)), new Set(model.nodes.map(n => `node:${n.id}`)), new Set(model.patterns.map(p => `pattern:${p.id}`)));
  if (model.materialStaticPath !== undefined) model.materialStaticPath = parseMaterialStaticDefinition(JSON.stringify(model.materialStaticPath), new Set(model.frames.map(f => `frame:${f.id}`)), new Set(model.nodes.map(n => `node:${n.id}`)));
  if (model.materialStaticPath) validateLayeredTargets(model.materialStaticPath, model.shells.map(shell => {
    const section = model.shellSections.find(s => String(s.id) === shell.sectionId);
    return { id: `shell:${shell.id}`, thickness: section?.thickness ?? NaN, formulation: section?.behavior ?? '', nodeCount: shell.nodes.length, modified: !!shell.stiffnessModifiers, openings: !!shell.openings?.length };
  }));
  if (model.unilateralAnalysis !== undefined) model.unilateralAnalysis = parseUnilateralSettings(JSON.stringify(model.unilateralAnalysis), new Set(model.frames.map(f => `frame:${f.id}`)));
  validateCombinations(model.combinations ?? [], model.loadCases.filter(item => item.type !== 'Nonlinear Static'));
  if (model.pDeltaAnalysis !== undefined) migrateLegacyPDelta(model);
  return model;
}
function migrateLegacyPDelta(model: Model) {
  const { case_ids, formulation: _formulation, ...pDelta } =
    parsePDeltaSettings(JSON.stringify(model.pDeltaAnalysis), pDeltaCaseIds(model));
  const linear = new Map(model.loadCases.flatMap(item => item.type === 'Linear Static' ? [[item.id, item] as const] : []));
  const names = new Set(model.loadCases.map(item => item.name.trim().toLowerCase()));
  const remaining = [];
  for (const id of case_ids) {
    const [kind, value] = id.split(':');
    const source = kind === 'case' ? linear.get(Number(value)) : model.combinations?.find(item => item.id === Number(value));
    if (!source) {
      remaining.push(id);
      continue;
    }
    const factors = new Map<number, number>();
    const addFactors = (patterns: PatternFactor[], scale: number) => {
      for (const row of patterns) factors.set(row.patternId, (factors.get(row.patternId) ?? 0) + scale * row.factor);
    };
    if ('patterns' in source) addFactors(source.patterns, 1);
    else for (const row of source.cases) addFactors(linear.get(row.caseId)?.patterns ?? [], row.factor);
    const patterns = [...factors].filter(([, factor]) => factor !== 0).map(([patternId, factor]) => ({patternId, factor}));
    if (!patterns.length || patterns.some(row => !Number.isFinite(row.factor))) {
      remaining.push(id);
      continue;
    }
    const base = `${source.name} (P-Delta)`;
    let name = base;
    for (let suffix = 2; names.has(name.toLowerCase()); suffix++) name = `${base} ${suffix}`;
    names.add(name.toLowerCase());
    model.loadCases.push({id: nextId(model.loadCases), name, type: 'Nonlinear Static', patterns,
      geometricNonlinearity: 'p_delta', pDelta: {...pDelta}});
  }
  if (remaining.length) model.pDeltaAnalysis = {...pDelta, case_ids: remaining};
  else delete model.pDeltaAnalysis;
}

export function shellGeometry(nodes: Node3D[], openings: RectangularOpening[] = []): { points: THREE.Vector3[]; triangles: number[][] } {
  if (nodes.length < 3) throw new Error('Select at least three boundary nodes.');
  const points = nodes.map(p => new THREE.Vector3(p.x, p.y, p.z));
  const origin = points[0];
  const u = points[1].clone().sub(origin);
  let normal = new THREE.Vector3();
  for (let i = 2; i < points.length; i++) {
    normal = u.clone().cross(points[i].clone().sub(origin));
    if (normal.length() > 1e-9) break;
  }
  if (normal.length() < 1e-9) throw new Error('Shell nodes must not be collinear.');
  normal.normalize(); u.normalize();
  const size = Math.max(1, ...points.map(p => p.distanceTo(origin)));
  if (points.some(p => Math.abs(p.clone().sub(origin).dot(normal)) > 1e-7 * size)) throw new Error('Shell boundary nodes must be coplanar.');
  const v = normal.clone().cross(u);
  const flat = points.map(p => { const d = p.clone().sub(origin); return new THREE.Vector2(d.dot(u), d.dot(v)); });
  const cross = (a: THREE.Vector2,b: THREE.Vector2,c: THREE.Vector2) => b.clone().sub(a).cross(c.clone().sub(a));
  for (let i = 0; i < flat.length; i++) for (let j = i + 1; j < flat.length; j++) {
    if (j === i + 1 || (i === 0 && j === flat.length - 1)) continue;
    const a = flat[i], b = flat[(i + 1) % flat.length], c = flat[j], d = flat[(j + 1) % flat.length];
    if (cross(a,b,c)*cross(a,b,d) <= 0 && cross(c,d,a)*cross(c,d,b) <= 0 && Math.max(a.x,b.x) >= Math.min(c.x,d.x) && Math.max(c.x,d.x) >= Math.min(a.x,b.x) && Math.max(a.y,b.y) >= Math.min(c.y,d.y) && Math.max(c.y,d.y) >= Math.min(a.y,b.y)) throw new Error('Shell boundary edges must not intersect.');
  }
  const holePoints=cartesianOpeningLoops(nodes.map(n=>[n.x,n.y,n.z]),openings).map(loop=>loop.map(p=>new THREE.Vector3(p[0],p[1],p[2])));
  const holes=holePoints.map(loop=>loop.map(p=>{const d=p.clone().sub(origin);return new THREE.Vector2(d.dot(u),d.dot(v));}));
  const triangles = THREE.ShapeUtils.triangulateShape(flat, holes);
  points.push(...holePoints.flat());
  if (triangles.length !== points.length + 2*holes.length - 2) throw new Error('The shell boundary cannot be triangulated.');
  return { points, triangles };
}
export function deleteObjects(model: Model, keys: ObjectKey[]): Model {
  const directMembers = new Set(model.directHistory?.settings.constitutive.hinges?.map(h => h.element_id) ?? []);
  if (model.frames.some(f => directMembers.has(`frame:${f.id}`) && (keys.includes(`frame:${f.id}`) || f.nodes.some(id => keys.includes(`node:${id}`)))) || model.directHistory?.settings.mass.nodal?.some(m => keys.includes(m.node_id as ObjectKey))) throw new Error('Remove the direct-history hinge/mass reference before deleting source entities.');
  const layeredMembers = new Set(model.materialStaticPath?.settings.constitutive.shells?.map(shell => shell.element_id) ?? []);
  if (model.shells.some(shell => layeredMembers.has(`shell:${shell.id}`) && (keys.includes(`shell:${shell.id}`) || shell.nodes.some(id => keys.includes(`node:${id}`))))) throw new Error('Remove the J2 layer assignment before deleting its source shell or node.');
  const hingeMembers = new Set(model.materialStaticPath?.settings.constitutive.hinges?.map(h => h.element_id) ?? []);
  if (model.materialStaticPath?.settings.control_node && keys.includes(model.materialStaticPath.settings.control_node as ObjectKey)) throw new Error('Remove the material-static control reference before deleting its node.');
  if (model.frames.some(f => hingeMembers.has(`frame:${f.id}`) && (keys.includes(`frame:${f.id}`) || f.nodes.some(id => keys.includes(`node:${id}`))))) throw new Error('Remove the material-static hinge definition before deleting referenced source members.');
  const axialMembers = new Set(model.unilateralAnalysis?.assignments.map(a => a.element_id) ?? []);
  if (model.frames.some(f => axialMembers.has(`frame:${f.id}`) && (keys.includes(`frame:${f.id}`) || f.nodes.some(id => keys.includes(`node:${id}`))))) throw new Error('Remove the axial-only definition before deleting referenced source members.');
  if (model.historyDefinitions?.some(h => h.mass.nodal?.some(m => keys.includes(m.node_id as ObjectKey)))) throw new Error('Remove the saved history mass reference before deleting its node.');
  if (model.modalAnalysis?.mass.nodal?.some(m => keys.includes(m.node_id as ObjectKey))) throw new Error('Remove the concentrated modal mass before deleting its node.');
  const next = structuredClone(model);
  const removed = new Set<string>(keys);
  validateConnectedInputs(model,removed);
  next.nodes = next.nodes.filter(n => !removed.has(`node:${n.id}`));
  next.frames = next.frames.filter(f => { if (removed.has(`frame:${f.id}`) || f.nodes.some(id => removed.has(`node:${id}`))) { removed.add(`frame:${f.id}`); return false; } return true; });
  next.shells = next.shells.filter(s => { if (removed.has(`shell:${s.id}`) || s.nodes.some(id => removed.has(`node:${id}`))) { removed.add(`shell:${s.id}`); return false; } return true; });
  next.constraints = next.constraints.map(c => { const nodes = c.nodes.filter(id => !removed.has(`node:${id}`)); return { ...c, nodes: nodes.length >= 2 ? nodes : [] }; });
  next.groups = next.groups.map(g => ({ ...g, objects: g.objects.filter(k => !removed.has(k)) }));
  next.loads = next.loads.filter(l => !removed.has(l.target));
  return next;
}
export type ModelIssue = { severity: 'error' | 'warning'; text: string; objects: ObjectKey[] };
export function checkModel(model: Model, sections: { id: string; materialId: string }[], materials: { id: string; density?: number }[]): ModelIssue[] {
  const issues: ModelIssue[] = [];
  const issue = (text: string, objects: ObjectKey[], severity: 'error' | 'warning' = 'warning') => issues.push({ text, objects, severity });
  const gravityIssue = selfWeightGravityIssue(model.patterns, model.gravity);
  if (gravityIssue) issue(gravityIssue, [], 'error');
  if (model.patterns.some(pattern => pattern.selfWeight !== 0)) {
    for (const material of materials) {
      const objects: ObjectKey[] = [
        ...model.frames.filter(frame => sections.some(section => section.id === frame.sectionId && section.materialId === material.id)).map(frame => `frame:${frame.id}` as ObjectKey),
        ...model.shells.filter(shell => model.shellSections.some(section => String(section.id) === shell.sectionId && section.materialId === material.id)).map(shell => `shell:${shell.id}` as ObjectKey),
      ];
      if (objects.length && (material.density === undefined || !Number.isFinite(material.density) || material.density <= 0)) {
        issue(`MASS_DENSITY_REQUIRED · Material ${material.id} needs positive density in kg/m³ for self-weight. Edit it in the Properties library or disable self-weight if it is not intended.`, objects, 'error');
      }
    }
  }
  if (!model.frames.length && !model.shells.length) issue('No structural members have been created.', []);
  if (!model.nodes.some(n => n.restraints.length)) issue('No ground restraints are assigned. Review support conditions.', []);
  const used = new Set([...model.frames.flatMap(f => f.nodes), ...model.shells.flatMap(s => s.nodes)]);
  model.nodes.forEach((n,i) => {
    if (!used.has(n.id)) issue(`N${n.id} is not connected to a frame or shell.`, [`node:${n.id}`]);
    model.nodes.slice(i+1).forEach(other => { if (Math.hypot(n.x-other.x,n.y-other.y,n.z-other.z) < 1e-7) issue(`N${n.id} and N${other.id} have coincident coordinates.`,[`node:${n.id}`,`node:${other.id}`], 'error'); });
  });
  model.frames.forEach(f => {
    const section = sections.find(s => s.id === f.sectionId);
    if (!section) issue(`F${f.id} has no valid frame section.`, [`frame:${f.id}`], 'error');
    else if (!materials.some(m => m.id === section.materialId)) issue(`F${f.id} references a section with a missing material.`, [`frame:${f.id}`], 'error');
    const [a,b] = f.nodes.map(id => model.nodes.find(n => n.id === id)!);
    if (Math.hypot(a.x-b.x,a.y-b.y,a.z-b.z) < 1e-7) issue(`F${f.id} has zero length.`, [`frame:${f.id}`], 'error');
    if (f.releasesI.length || f.releasesJ.length) issue(`F${f.id} has end releases. Review member stability.`, [`frame:${f.id}`]);
  });
  model.shells.forEach(s => {
    const section = model.shellSections.find(p => String(p.id) === s.sectionId);
    if (!section) issue(`S${s.id} has no valid shell section.`, [`shell:${s.id}`], 'error');
    else if (!materials.some(m => m.id === section.materialId)) issue(`S${s.id} has a missing material.`, [`shell:${s.id}`], 'error');
    try { shellGeometry(s.nodes.map(id => model.nodes.find(n => n.id === id)!),s.openings); } catch(error) { issue(`S${s.id}: ${(error as Error).message}`, [`shell:${s.id}`], 'error'); }
  });
  model.constraints.forEach(c => {
    if (!c.nodes.length) issue(`${c.name} is defined but has no assigned nodes.`, []);
    if (c.nodes.some(id => model.nodes.find(n => n.id === id)!.restraints.some(d => c.dofs.includes(d)))) issue(`${c.name} contains restrained DOFs. Review possible over-constraint.`, c.nodes.map(id => `node:${id}` as ObjectKey));
  });
  if (model.patterns.filter(p=>p.selfWeight!==0).length > 1) issue('Multiple patterns include self-weight. Review combinations to avoid counting it more than once.', []);
  if (!model.loads.length) issue('No external loads are assigned. Only pattern self-weight is defined.', []);
  return issues;
}
