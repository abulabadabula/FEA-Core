import { validateModalInput } from '../../lib/backend/modalPlan.ts';
import type { ModalInput } from '../../lib/backend/contracts';
import { validateMeshDefinition } from '../fea/shared/meshDefinition.ts';
import type { MeshSettings, RectangularOpening } from '../../lib/backend/contracts';
import { validateDefinitions2D, defaultDefinitions2D, type Definitions2D, type Load2D } from './definitions.ts';
import { selfWeightGravityIssue, validateGravity, type Gravity } from '../fea/shared/gravity.ts';
import type { PropertiesState } from '../../app/store/slices/propertiesSlice';
import { parsePropertyLibrary } from '../../core/catalog/propertyLibraryStorage.ts';
export type Restraints = { ux: boolean; uy: boolean; rz: boolean };
export type Node2D = { id: number; x: number; y: number; restraints: Restraints };
import type { PropertySource } from './assignProperties';
export type Frame2D = { id: number; nodes: [number, number]; materialSource?: PropertySource; sectionSource?: PropertySource; E: number; A: number; I: number; massDensity?: number; releasesI?: 'RZ'[]; releasesJ?: 'RZ'[] };
export type Area2D = { id: number; nodes: number[]; materialSource?: PropertySource; sectionSource?: PropertySource; E: number; nu: number; thickness: number; behavior: 'plane-stress' | 'plane-strain'; massDensity?: number; openings?: RectangularOpening[] };
export type Model2D = { modalAnalysis?: ModalInput; version: 1; nodes: Node2D[]; frames: Frame2D[]; areas: Area2D[]; definitions?: Definitions2D; loads?: Load2D[]; meshSettings?: MeshSettings; gravity?: Gravity };
export type Selection2D = { type: 'node' | 'frame' | 'area'; id: number };
export const freeRestraints = (): Restraints => ({ ux: false, uy: false, rz: false });
export const emptyModel2D = (): Model2D => ({ version: 1, nodes: [], frames: [], areas: [] });
export const nextId = (items: { id: number }[]) => Math.max(0, ...items.map(item => item.id)) + 1;

// Persist exactly the definitions used by the editor, including its visible defaults.
// Explicit user definitions (including empty cases) remain authoritative.
export function serializeModel2D(model: Model2D, space?: number, library?: PropertiesState): string {
  return JSON.stringify({ ...model, definitions: model.definitions ?? defaultDefinitions2D(), library }, null, space);
}

export function parseProject2D(value: string): { model: Model2D; library?: PropertiesState } {
  const document = JSON.parse(value);
  const validated = validateModel2D(document);
  const { library, ...model } = validated as Model2D & { library?: unknown };
  return { model, library: parsePropertyLibrary(library) };
}

export function ensureNode(model: Model2D, x: number, y: number): Node2D {
  if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error('Node coordinates must be finite.');
  const existing = model.nodes.find(n => Math.hypot(n.x - x, n.y - y) < 1e-8);
  if (existing) return existing;
  const node = { id: nextId(model.nodes), x, y, restraints: freeRestraints() };
  model.nodes.push(node);
  return node;
}

function orientation(a: Node2D, b: Node2D, c: Node2D) {
  return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
}
function intersects(a: Node2D, b: Node2D, c: Node2D, d: Node2D) {
  const on = (p: Node2D, q: Node2D, r: Node2D) => Math.abs(orientation(p, q, r)) < 1e-10 && r.x >= Math.min(p.x,q.x) && r.x <= Math.max(p.x,q.x) && r.y >= Math.min(p.y,q.y) && r.y <= Math.max(p.y,q.y);
  return orientation(a,b,c) * orientation(a,b,d) < 0 && orientation(c,d,a) * orientation(c,d,b) < 0 || on(a,b,c) || on(a,b,d) || on(c,d,a) || on(c,d,b);
}
export function validateArea(model: Model2D, ids: number[]) {
  if (ids.length < 3 || ids.length > 4 || new Set(ids).size !== ids.length) throw new Error('An area element needs 3 or 4 distinct boundary nodes.');
  const nodes = ids.map(id => model.nodes.find(n => n.id === id));
  if (nodes.some(n => !n)) throw new Error('Area connectivity references a missing node.');
  const points = nodes as Node2D[];
  for (let i = 0; i < points.length; i++) {
    if (Math.abs(orientation(points[(i + points.length - 1) % points.length], points[i], points[(i + 1) % points.length])) < 1e-10) throw new Error('Area boundary has collinear corners.');
  }
  if (points.length === 4) {
    const turns = points.map((p,i) => orientation(p,points[(i+1)%4],points[(i+2)%4]));
    if (!turns.every(v=>v>0) && !turns.every(v=>v<0)) throw new Error('A four-node area element must have a convex, ordered boundary.');
  }
  const area = points.reduce((sum,p,i) => { const q = points[(i+1)%points.length]; return sum + p.x*q.y-q.x*p.y; }, 0);
  if (Math.abs(area) < 1e-10) throw new Error('Area element has zero area.');
  if (points.length === 4 && (intersects(points[0],points[1],points[2],points[3]) || intersects(points[1],points[2],points[3],points[0]))) throw new Error('Area boundary crosses itself.');
}
export function addFrame(model: Model2D, a: number, b: number) {
  const first = model.nodes.find(n=>n.id===a), second = model.nodes.find(n=>n.id===b);
  if (!first || !second || Math.hypot(first.x-second.x,first.y-second.y)<1e-8) throw new Error('Frame needs two distinct nodes.');
  if (model.frames.some(f=>f.nodes.includes(a)&&f.nodes.includes(b))) throw new Error('A frame already connects these nodes.');
  model.frames.push({ id: nextId(model.frames), nodes: [a,b], E: 200e6, A: 0.01, I: 8.33e-6 });
}
export function addArea(model: Model2D, ids: number[]) {
  validateArea(model, ids);
  if (model.areas.some(a=>a.nodes.length===ids.length&&ids.every(id=>a.nodes.includes(id)))) throw new Error('This area element already exists.');
  model.areas.push({ id: nextId(model.areas), nodes: [...ids], E: 30e6, nu: 0.2, thickness: 0.2, behavior: 'plane-stress' });
}
export function deleteSelection(model: Model2D, selection: Selection2D): Model2D {
  const result = structuredClone(model);
  if (selection.type==='node') {
    result.nodes = result.nodes.filter(n=>n.id!==selection.id);
    result.frames = result.frames.filter(f=>!f.nodes.includes(selection.id));
    result.areas = result.areas.filter(a=>!a.nodes.includes(selection.id));
  } else if (selection.type==='frame') result.frames=result.frames.filter(f=>f.id!==selection.id);
  else result.areas=result.areas.filter(a=>a.id!==selection.id);
  if (result.loads) result.loads = result.loads.filter(l => {
    const [kind, id] = l.target.split(':');
    return (kind === 'node' ? result.nodes : kind === 'frame' ? result.frames : result.areas).some(item => item.id === Number(id));
  });
  return result;
}
export function parseModel2D(value: string): Model2D {
  return validateModel2D(JSON.parse(value));
}

function validateModel2D(value: unknown): Model2D {
  const model = value as Model2D;
  if (!model || model.version!==1 || !Array.isArray(model.nodes) || !Array.isArray(model.frames) || !Array.isArray(model.areas)) throw new Error('Invalid 2D FEA project.');
  for (const items of [model.nodes,model.frames,model.areas]) {
    if (items.some(item=>!item || !Number.isSafeInteger(item.id) || item.id<1) || new Set(items.map(item=>item.id)).size!==items.length) throw new Error('Invalid or duplicate object IDs.');
  }
  for (const element of [...model.frames,...model.areas]) {
    for (const source of [element.materialSource,element.sectionSource]) {
      if(source!==undefined&&(!source||typeof source.id!=='string'||!source.id||typeof source.name!=='string'||!source.name.trim()))throw new Error('Invalid property source.');
    }
  }
  const checked=emptyModel2D();
  validateGravity(model.gravity, 2);
  validateMeshDefinition(model);
  for (const n of model.nodes) {
    if (!n.restraints || ['ux','uy','rz'].some(key=>typeof n.restraints[key as keyof Restraints]!=='boolean')) throw new Error('Invalid node restraints.');
    if (!Number.isFinite(n.x) || !Number.isFinite(n.y) || checked.nodes.some(p=>Math.hypot(p.x-n.x,p.y-n.y)<1e-8)) throw new Error('Invalid or coincident nodes.');
    checked.nodes.push(n);
  }
  for (const f of model.frames) {
    if (!Array.isArray(f.nodes) || f.nodes.length!==2 || ![f.E,f.A,f.I].every(v=>Number.isFinite(v)&&v>0)) throw new Error('Invalid frame properties.');
    addFrame(checked,...f.nodes);
    for (const end of [f.releasesI, f.releasesJ]) if (end !== undefined && (!Array.isArray(end) || end.length > 1 || end.some(dof => dof !== 'RZ'))) throw new Error('Planar frame releases support local RZ once per end.');
  }
  for (const a of model.areas) {
    if (!Array.isArray(a.nodes) || ![a.E,a.thickness].every(v=>Number.isFinite(v)&&v>0) || !Number.isFinite(a.nu) || a.nu<=-1 || a.nu>=0.5 || !['plane-stress','plane-strain'].includes(a.behavior)) throw new Error('Invalid area properties.');
    addArea(checked,a.nodes);
  }
  for (const element of [...model.frames, ...model.areas]) if (element.massDensity !== undefined && (!Number.isFinite(element.massDensity) || element.massDensity <= 0)) throw new Error('Mass density must be positive kg/m³ when specified.');
  if (model.definitions) validateDefinitions2D(model.definitions);
  if (model.modalAnalysis) validateModalInput(model.modalAnalysis, new Set(model.nodes.map(n=>`node:${n.id}`)), new Set((model.definitions??defaultDefinitions2D()).patterns.map(p=>`pattern:${p.id}`)));
  if (model.loads !== undefined) {
    const definitions = model.definitions ?? defaultDefinitions2D();
    if (!Array.isArray(model.loads) || new Set(model.loads.map(l => l.id)).size !== model.loads.length || new Set(model.loads.map(l => `${l.target}@${l.patternId}`)).size !== model.loads.length) throw new Error('Invalid or duplicate load assignments.');
    for (const load of model.loads) {
      if (!load || !Number.isSafeInteger(load.id) || load.id < 1 || typeof load.target !== 'string' || !definitions.patterns.some(p => p.id === load.patternId) || !Array.isArray(load.values) || load.values.length !== 3 || !load.values.every(Number.isFinite)) throw new Error('Invalid planar load assignment.');
      const [kind, id] = load.target.split(':');
      const list = kind === 'node' ? model.nodes : kind === 'frame' ? model.frames : kind === 'area' ? model.areas : [];
      if (load.target !== `${kind}:${Number(id)}` || !list.some(item => item.id === Number(id)) || kind !== 'node' && load.values[2] !== 0) throw new Error('Invalid planar load target or component.');
    }
  }
  return model;
}
export function checkModel2D(model: Model2D): string[] {
  const issues: string[] = [];
  const patterns = (model.definitions ?? defaultDefinitions2D()).patterns;
  const gravityIssue = selfWeightGravityIssue(patterns, model.gravity);
  if (gravityIssue) issues.push(gravityIssue);
  if (patterns.some(pattern => pattern.selfWeight !== 0)) {
    for (const [kind, elements] of [['Frame', model.frames], ['Area', model.areas]] as const) {
      for (const element of elements) if (element.massDensity === undefined || !Number.isFinite(element.massDensity) || element.massDensity <= 0) {
        issues.push(`MASS_DENSITY_REQUIRED · ${kind} ${element.id} needs positive mass density in kg/m³ for self-weight. Set the material/element density or disable self-weight if it is not intended.`);
      }
    }
  }
  if (!model.frames.length && !model.areas.length) issues.push('No frame or area elements.');
  for (const n of model.nodes) {
    if (!model.frames.some(f=>f.nodes.includes(n.id))&&!model.areas.some(a=>a.nodes.includes(n.id))) issues.push(`Node ${n.id} is unused.`);
    if (n.restraints.rz&&!model.frames.some(f=>f.nodes.includes(n.id))) issues.push(`Node ${n.id}: RZ restraint has no attached frame; plane area elements use UX/UY only.`);
  }
  if (!model.nodes.some(n=>n.restraints.ux||n.restraints.uy)) issues.push('No translational node restraints.');
  return issues;
}
