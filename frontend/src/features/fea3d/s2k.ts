import type { Material, PropertiesState, Section } from '../../app/store/slices/propertiesSlice';
import { DOFS, emptyModel, type Load3D, type LoadPattern, type Model, type Node3D } from './model.ts';
import { parseProject } from './projectStorage.ts';
import { Vector3 } from 'three';
import { surfaceLoadVector } from './surfaceSemantics.ts';

type Row = Record<string, string>;
type Fields = Record<string, string | number>;
const jointDofs = ['U1', 'U2', 'U3', 'R1', 'R2', 'R3'];
const releaseDofs = ['P', 'V2', 'V3', 'T', 'M2', 'M3'];
const forceFields = ['F1', 'F2', 'F3', 'M1', 'M2', 'M3'];
const gravity = 9.80665;
export const MAX_S2K_BYTES = 16 * 1024 * 1024;

function readTables(text: string) {
  const tables = new Map<string, Row[]>();
  let rows: Row[] | undefined;
  let continuation = '';
  for (const [index, physical] of text.replace(/^\uFEFF/, '').split(/\r\n|\n|\r/).entries()) {
    const trimmed = physical.trim();
    if (!trimmed || trimmed.startsWith('$')) continue;
    if (/\s_$/.test(trimmed)) {
      continuation += trimmed.slice(0, -1);
      continue;
    }
    const line = continuation + trimmed;
    continuation = '';
    if (/^END TABLE DATA$/i.test(line)) break;
    const header = /^TABLE:\s*"([^"]+)"$/i.exec(line);
    if (header) {
      const name = header[1].toUpperCase().replace(/\b0([1-9])\b/g, '$1');
      rows = tables.get(name) ?? [];
      tables.set(name, rows);
      continue;
    }
    if (!rows) continue; // SAP2000 adds a file information line before the first table.
    const row: Row = Object.create(null);
    const field = /\s*([A-Za-z]\w*)\s*=\s*(?:"((?:[^"]|"")*)"|([^\s"]+))(?=\s|$)/gy;
    let end = 0;
    for (let match = field.exec(line); match; match = field.exec(line)) {
      row[match[1].toUpperCase()] = match[2]?.replace(/""/g, '"') ?? match[3];
      end = field.lastIndex;
    }
    if (end !== line.length) throw new Error('Invalid S2K record at line ' + (index + 1) + '.');
    rows.push(row);
  }
  if (continuation) throw new Error('Incomplete S2K continuation line.');
  return tables;
}

function field(row: Row, key: string, fallback?: string) {
  const value = row[key.toUpperCase()]?.trim() ? row[key.toUpperCase()] : fallback;
  if (!value?.trim()) throw new Error('Missing S2K field ' + key + '.');
  return value;
}

function number(row: Row, key: string, fallback?: number) {
  const value = Number(field(row, key, fallback?.toString()));
  if (!Number.isFinite(value)) throw new Error('Invalid S2K number for ' + key + '.');
  return value;
}

function indexRows(rows: Row[], key: string) {
  const indexed = new Map<string, Row>();
  for (const row of rows) {
    const name = field(row, key);
    if (indexed.has(name)) throw new Error('Duplicate S2K ' + key + ' ' + name + '.');
    indexed.set(name, row);
  }
  return indexed;
}

function resolve<K extends string | number, T>(items: Map<K, T>, name: K, kind: string): T {
  const value = items.get(name);
  if (value === undefined) throw new Error('Unknown S2K ' + kind + ' ' + name + '.');
  return value;
}

function axesOffset(a: Node3D, b: Node3D) {
  const x = new Vector3(b.x - a.x, b.y - a.y, b.z - a.z);
  if (x.length() === 0) throw new Error('A frame has coincident endpoints.');
  x.normalize();
  const basis = [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)];
  const feaReference = Math.abs(x.y) >= 1 - 1e-12
    ? basis.reduce((best, v) => Math.abs(v.dot(x)) < Math.abs(best.dot(x)) ? v : best)
    : basis[1];
  const sapReference = Math.hypot(x.x, x.y) < 1e-3 ? basis[0] : basis[2];
  const project = (v: Vector3) => v.clone().addScaledVector(x, -v.dot(x)).normalize();
  const feaY = project(feaReference);
  const sapY = project(sapReference);
  return Math.atan2(x.dot(feaY.clone().cross(sapY)), feaY.dot(sapY)) * 180 / Math.PI;
}

const lengthUnits: Record<string, number> = { mm: 0.001, cm: 0.01, m: 1, in: 0.0254, ft: 0.3048 };
const forceUnits: Record<string, number> = {
  n: 0.001, kn: 1, mn: 1000, kgf: 0.00980665, tonf: 9.80665, lb: 0.0044482216152605, kip: 4.4482216152605,
};
const shellBehaviors = ['Shell-Thin', 'Shell-Thick', 'Membrane', 'Plate-Thin'] as const;

export function importS2k(text: string, idPrefix = 's2k') {
  const tables = readTables(text);
  const used = new Set<string>();
  const rows = (...names: string[]) => names.flatMap(name => {
    used.add(name);
    return tables.get(name) ?? [];
  });
  const control = rows('PROGRAM CONTROL')[0];
  if (control?.PROGRAMNAME?.toUpperCase() !== 'SAP2000') throw new Error('Expected a SAP2000 S2K model file.');
  const [forceUnit, lengthUnit] = field(control, 'CurrUnits').toLowerCase().split(',').map(s => s.trim());
  const force = forceUnits[forceUnit], length = lengthUnits[lengthUnit];
  if (!Number.isFinite(force) || !Number.isFinite(length)) throw new Error('Unsupported S2K force or length units.');
  const model = emptyModel();
  model.patterns = [];
  const library: PropertiesState = { materials: [], sections: [] };
  const warnings = new Set<string>();
  const joints = new Map<string, Node3D>();
  const createdAt = new Date().toISOString();
  for (const [name, row] of indexRows(rows('JOINT COORDINATES'), 'Joint')) {
    const global = ['GLOBALX', 'GLOBALY', 'GLOBALZ'].every(key => row[key] !== undefined);
    if (!global && (field(row, 'CoordSys', 'GLOBAL').toUpperCase() !== 'GLOBAL' ||
      field(row, 'CoordType', 'Cartesian').toLowerCase() !== 'cartesian')) {
      throw new Error('Joint ' + name + ' requires explicit global XYZ coordinates.');
    }
    const [x, y, z] = (global ? ['GlobalX', 'GlobalY', 'GlobalZ'] : ['XorR', 'Y', 'Z']).map(key => number(row, key, global ? undefined : 0) * length);
    const node = { id: joints.size + 1, x, y, z, restraints: [] };
    joints.set(name, node);
    model.nodes.push(node);
  }
  if (!joints.size) throw new Error('S2K file has no joint coordinates.');
  rows('COORDINATE SYSTEMS');
  const active = rows('ACTIVE DEGREES OF FREEDOM')[0];
  if (active && DOFS.some(d => active[d] === 'No')) warnings.add('Disabled global degrees of freedom');
  for (const row of rows('JOINT RESTRAINT ASSIGNMENTS')) {
    resolve(joints, field(row, 'Joint'), 'joint').restraints = DOFS.filter((_, i) => row[jointDofs[i]]?.toLowerCase() === 'yes');
  }

  const generalMaterials = indexRows(rows('MATERIAL PROPERTIES 1 - GENERAL'), 'Material');
  const materials = new Map<string, Material>();
  for (const [name, row] of indexRows(rows('MATERIAL PROPERTIES 2 - BASIC MECHANICAL PROPERTIES'), 'Material')) {
    const general = generalMaterials.get(name) ?? row;
    const symmetry = general.SYMTYPE ?? (general.DESIGNTYPE ? general.TYPE : undefined);
    if (symmetry && symmetry.toLowerCase() !== 'isotropic') {
      warnings.add('Non-isotropic materials');
      continue;
    }
    const designType = general.MATTYPE ?? general.DESIGNTYPE ?? general.TYPE;
    const material: Material = {
      id: idPrefix + '-material-' + (materials.size + 1), name,
      type: designType === 'Steel' || designType === 'Concrete' ? designType : 'Custom',
      youngsModulus: number(row, row.E1 === undefined ? 'E' : 'E1') * force / length ** 2 / 1000,
      poissonRatio: number(row, row.U12 === undefined ? 'U' : 'U12'),
      density: (row.UNITMASS === undefined ? number(row, 'UnitWeight', 0) / gravity : number(row, 'UnitMass')) * force * 1000 / length ** 3,
      source: 'user', createdAt,
    };
    materials.set(name, material);
    library.materials.push(material);
  }

  const frameProperties = indexRows(rows('FRAME SECTION PROPERTIES 1 - GENERAL'), 'SectionName');
  const frameAssignments = indexRows(rows('FRAME SECTION ASSIGNMENTS'), 'Frame');
  const frameAxes = indexRows(rows('FRAME LOCAL AXES ASSIGNMENTS 1 - TYPICAL'), 'Frame');
  const releases = indexRows(rows('FRAME RELEASE ASSIGNMENTS 1 - GENERAL'), 'Frame');
  const sections = new Map<string, Section>();
  const frames = new Map<string, number>();
  for (const [name, row] of indexRows(rows('CONNECTIVITY - FRAME', 'CONNECTIVITY - FRAME/CABLE'), 'Frame')) {
    if (row.ISCURVED?.toLowerCase() === 'yes') throw new Error('Curved frame ' + name + ' is unsupported.');
    const a = resolve(joints, field(row, 'JointI'), 'joint');
    const b = resolve(joints, field(row, 'JointJ'), 'joint');
    const assignment = frameAssignments.get(name);
    let sectionId = '';
    if (assignment) {
      const sectionName = field(assignment, 'AnalSect', assignment.SECTIONNAME);
      let section = sections.get(sectionName);
      if (!section) {
        const prop = resolve(frameProperties, sectionName, 'frame section');
        const material = resolve(materials, field(prop, 'Material'), 'isotropic material');
        if (number(prop, 'I23', 0) !== 0) warnings.add('Frame cross-section products of inertia');
        if (Object.keys(prop).some(key => key.endsWith('MOD') && number(prop, key, 1) !== 1)) warnings.add('Frame section property modifiers');
        const area = number(prop, 'Area') * (length * 1000) ** 2;
        const Ix = number(prop, 'I22') * (length * 1000) ** 4;
        const Iy = number(prop, 'I33') * (length * 1000) ** 4;
        section = {
          id: idPrefix + '-frame-section-' + (sections.size + 1), name: sectionName, type: 'Custom',
          materialId: material.id, area, Ix, Iy, dimensions: { area, Ix, Iy }, source: 'user', createdAt,
          torsion: { unit: 'mm4', J: number(prop, 'TorsConst') * (length * 1000) ** 4, source: 'SAP2000 S2K' },
        };
        const ay = number(prop, 'AS2', 0) * (length * 1000) ** 2;
        const az = number(prop, 'AS3', 0) * (length * 1000) ** 2;
        if (ay > 0 && az > 0) section.shear = { unit: 'mm2', Ay: ay, Az: az, basis: 'effective_includes_shear_correction', source: 'SAP2000 S2K' };
        sections.set(sectionName, section);
        library.sections.push(section);
      }
      sectionId = section.id;
      if (assignment.SECTIONTYPE === 'Nonprismatic' || assignment.SECTIONTYPE === 'Auto Select List') {
        warnings.add('Nonprismatic / auto-select frame sections (using analysis section)');
      }
    } else warnings.add('Frames with no section assignment');
    const axis = frameAxes.get(name) ?? {};
    if (assignment?.MATPROP && !/^(default|none)$/i.test(assignment.MATPROP)) warnings.add('Frame material overrides');
    if (axis.ADVANCEAXES?.toLowerCase() === 'yes') warnings.add('Advanced frame axes');
    const release = releases.get(name) ?? {};
    const end = (side: string) => DOFS.filter((_, i) => release[releaseDofs[i] + side]?.toLowerCase() === 'yes');
    const id = frames.size + 1;
    frames.set(name, id);
    model.frames.push({ id, nodes: [a.id, b.id], sectionId, rotation: number(axis, 'Angle', 0) + axesOffset(a, b),
      releasesI: end('I'), releasesJ: end('J'), formulation: sections.get(assignment?.ANALSECT ?? assignment?.SECTIONNAME ?? '')?.shear ? 'timoshenko' : 'euler_bernoulli' });
  }

  const areaProperties = indexRows(rows('AREA SECTION PROPERTIES'), 'Section');
  const areaAssignments = indexRows(rows('AREA SECTION ASSIGNMENTS'), 'Area');
  const shellSections = new Map<string, number>();
  const areas = new Map<string, number>();
  for (const [name, row] of indexRows(rows('CONNECTIVITY - AREA'), 'Area')) {
    const nodes = ['JOINT1', 'JOINT2', 'JOINT3', 'JOINT4'].filter(key => row[key]).map(key => resolve(joints, row[key], 'joint').id);
    if (number(row, 'NumJoints', nodes.length) !== nodes.length || nodes.length < 3) throw new Error('Unsupported connectivity for area ' + name + '.');
    const assignment = areaAssignments.get(name);
    let sectionId = '';
    if (assignment) {
      const sectionName = field(assignment, 'Section');
      let id = shellSections.get(sectionName);
      if (id === undefined) {
        const prop = resolve(areaProperties, sectionName, 'area section');
        const behavior = shellBehaviors.find(type => type.toLowerCase() === prop.TYPE?.toLowerCase());
        if (!behavior || field(prop, 'AreaType', 'Shell').toLowerCase() !== 'shell') throw new Error('Unsupported area section type for ' + name + '.');
        const thickness = number(prop, 'Thickness');
        if (Object.keys(prop).some(key => key.endsWith('MOD') && number(prop, key, 1) !== 1)) warnings.add('Area section property modifiers');
        if (number(prop, 'BendThick', thickness) !== thickness) warnings.add('Separate shell bending thickness');
        const materialId = resolve(materials, field(prop, 'Material'), 'isotropic material').id;
        id = shellSections.size + 1;
        shellSections.set(sectionName, id);
        model.shellSections.push({ id, name: sectionName, materialId, behavior, thickness: thickness * length });
      }
      if ([assignment.THICKOVER, assignment.OFFSETOVER].some(value => value && !/^(none|no)$/i.test(value))) warnings.add('Area thickness or offset overrides');
      sectionId = String(id);
    } else warnings.add('Areas with no shell section assignment');
    const id = model.shells.length + 1;
    areas.set(name, id);
    model.shells.push({ id, nodes, sectionId });
  }

  const patterns = new Map<string, number>();
  for (const row of rows('LOAD PATTERN DEFINITIONS', 'LOAD CASES 1 - GENERAL')) {
    const name = field(row, 'LoadPat', row.LOADCASE);
    if (patterns.has(name)) throw new Error('Duplicate load pattern ' + name + '.');
    const type = (row.DESIGNTYPE ?? row.TYPE ?? '').toLowerCase();
    const pattern: LoadPattern = { id: patterns.size + 1, name, selfWeight: number(row, 'SelfWtMult', 0),
      type: type === 'dead' ? 'Dead' : type === 'live' ? 'Live' : type === 'wind' ? 'Wind' : 'Other' };
    if (row.AUTOLOAD && !/^none$/i.test(row.AUTOLOAD)) warnings.add('Automatically generated SAP2000 loads');
    patterns.set(name, pattern.id);
    model.patterns.push(pattern);
  }
  if (model.patterns.some(p => p.selfWeight)) model.gravity = [0, 0, -gravity];
  const patternId = (row: Row) => resolve(patterns, field(row, 'LoadPat', row.LOADCASE), 'load pattern');
  for (const row of rows('JOINT LOADS - FORCE')) {
    if (field(row, 'CoordSys', 'GLOBAL').toUpperCase() !== 'GLOBAL') {
      warnings.add('Joint forces in local or named axes');
      continue;
    }
    const joint = resolve(joints, field(row, 'Joint'), 'joint');
    const [fx, fy, fz, mx, my, mz] = forceFields.map((key, i) => number(row, key, 0) * force * (i < 3 ? 1 : length));
    model.loads.push({ id: model.loads.length + 1, target: `node:${joint.id}`, patternId: patternId(row), values: [fx, fy, fz, mx, my, mz] });
  }
  for (const row of rows('FRAME LOADS - DISTRIBUTED')) {
    const direction = (row.DIR ?? '').toUpperCase();
    const component = ['X', 'Y', 'Z', 'GRAVITY'].indexOf(direction);
    const a = number(row, 'FOverLA', 0), b = number(row, 'FOverLB', 0);
    if (component < 0 || field(row, 'CoordSys', 'GLOBAL').toUpperCase() !== 'GLOBAL' ||
      (row.TYPE ?? 'Force') !== 'Force' || !/^reldist$/i.test(row.DISTTYPE ?? 'RelDist') ||
      number(row, 'RelDistA', 0) !== 0 || number(row, 'RelDistB', 1) !== 1 || a !== b) {
      warnings.add('Frame loads other than full-span uniform global forces');
      continue;
    }
    const values: Load3D['values'] = [0, 0, 0, 0, 0, 0];
    values[Math.min(component, 2)] = a * force / length * (component === 3 ? -1 : 1);
    const frame = resolve(frames, field(row, 'Frame'), 'frame');
    model.loads.push({ id: model.loads.length + 1, target: `frame:${frame}`, patternId: patternId(row), values });
  }

  for (const row of rows('AREA LOADS - UNIFORM')) {
    const direction = (row.DIR ?? '').toUpperCase();
    const coordinateSystem = field(row, 'CoordSys', 'GLOBAL').toUpperCase();
    const component = ['X', 'Y', 'Z', 'GRAVITY'].indexOf(direction);
    const area = resolve(areas, field(row, 'Area'), 'area');
    const value = number(row, 'UnifLoad') * force / length ** 2;
    const id = model.loads.length + 1;
    const target = `shell:${area}` as const;
    if (coordinateSystem === 'LOCAL' && direction === '3') {
      model.loads.push({ id, target, patternId: patternId(row), coordinateSystem: 'local', kind: 'normal_pressure', values: [-value, 0, 0, 0, 0, 0] });
    } else if (coordinateSystem === 'GLOBAL' && component >= 0) {
      const values: Load3D['values'] = [0, 0, 0, 0, 0, 0];
      values[Math.min(component, 2)] = component === 3 ? -value : value;
      model.loads.push({ id, target, patternId: patternId(row), values });
    } else warnings.add('Area loads in unsupported directions or coordinate systems');
  }

  const cases = new Map<string, { id: number; name: string; type: 'Linear Static'; patterns: { patternId: number; factor: number }[] }>();
  const definitions = indexRows(rows('LOAD CASE DEFINITIONS'), 'Case');
  for (const row of rows('CASE - STATIC 1 - LOAD ASSIGNMENTS')) {
    const name = field(row, 'Case');
    const definition = definitions.get(name);
    if (!/^(load pattern|load case)$/i.test(field(row, 'LoadType')) ||
      (definition && (!/^(linear static|linstatic)$/i.test(field(definition, 'Type')) || !/^(zero|none)$/i.test(definition.INITIALCOND ?? definition.INITCOND ?? 'Zero')))) {
      warnings.add('Nonstandard static load case ' + name);
      continue;
    }
    let loadCase = cases.get(name);
    if (!loadCase) {
      loadCase = { id: cases.size + 1, name, type: 'Linear Static', patterns: [] };
      cases.set(name, loadCase);
    }
    const id = resolve(patterns, field(row, 'LoadName'), 'load pattern');
    const factor = number(row, 'LoadSF', 1);
    const existing = loadCase.patterns.find(pattern => pattern.patternId === id);
    if (existing) existing.factor += factor;
    else loadCase.patterns.push({ patternId: id, factor });
  }
  model.loadCases = [...cases.values()].filter(loadCase => loadCase.patterns.some(pattern => pattern.factor !== 0));
  for (const name of definitions.keys()) if (!cases.has(name)) warnings.add('Load case ' + name);
  for (const [name, records] of tables) {
    if (records.length && !used.has(name) && !/^(PROGRAM |DATABASE |GRID |TABLES |PROJECT INFORMATION)|SUMMARY/.test(name)) warnings.add(name);
  }
  const project = parseProject(JSON.stringify({ model, library }));
  return { model: project.model, library: project.library ?? library, warnings: [...warnings] };
}


export function exportS2k(model: Model, library: PropertiesState) {
  if (!model.nodes.length) throw new Error('Add at least one node before exporting S2K.');
  const tables = new Map<string, Fields[]>();
  const add = (name: string, row: Fields) => {
    const records = tables.get(name) ?? [];
    records.push(row);
    tables.set(name, records);
  };
  const warnings = new Set<string>();
  const labels = new Set<string>();
  const label = (name: string, category: string) => {
    const base = name.trim().replace(/[^\x20-\x7e]|"/g, '_').slice(0, 28) || category;
    let value = base;
    for (let suffix = 2; labels.has(category + ':' + value.toLowerCase()); suffix++) value = base + '_' + suffix;
    labels.add(category + ':' + value.toLowerCase());
    if (value !== name) warnings.add('Some names were changed to unique SAP2000 text labels');
    return value;
  };
  add('PROGRAM CONTROL', { ProgramName: 'SAP2000', Version: '25.0.0', CurrUnits: 'KN, m, C' });
  add('ACTIVE DEGREES OF FREEDOM', Object.fromEntries(DOFS.map(dof => [dof, 'Yes'])));
  const nodes = new Map(model.nodes.map(node => [node.id, node]));
  for (const node of model.nodes) {
    add('JOINT COORDINATES', { Joint: node.id, CoordSys: 'GLOBAL', CoordType: 'Cartesian',
      XorR: node.x, Y: node.y, Z: node.z, SpecialJt: 'Yes' });
    if (node.restraints.length) add('JOINT RESTRAINT ASSIGNMENTS', { Joint: node.id,
      ...Object.fromEntries(jointDofs.map((key, i) => [key, node.restraints.includes(DOFS[i]) ? 'Yes' : 'No'])) });
  }
  const sections = new Map(library.sections.map(section => [section.id, section]));
  const materials = new Map(library.materials.map(material => [material.id, material]));
  const writtenMaterials = new Map<string, string>();
  const writeMaterial = (id: string) => {
    const material = resolve(materials, id, 'material');
    const existing = writtenMaterials.get(id);
    if (existing) return existing;
    const name = label(material.name, 'Material');
    writtenMaterials.set(id, name);
    add('MATERIAL PROPERTIES 01 - GENERAL', { Material: name, Type: 'Other', SymType: 'Isotropic', TempDepend: 'No' });
    add('MATERIAL PROPERTIES 02 - BASIC MECHANICAL PROPERTIES', { Material: name,
      UnitMass: material.density / 1000, UnitWeight: material.density * gravity / 1000,
      E1: material.youngsModulus * 1000, U12: material.poissonRatio, A1: 0,
      G12: material.youngsModulus * 1000 / (2 * (1 + material.poissonRatio)) });
    return name;
  };
  const writtenSections = new Map<string, string>();
  for (const frame of model.frames) {
    const [i, j] = frame.nodes;
    const a = resolve(nodes, i, 'joint'), b = resolve(nodes, j, 'joint');
    const angle = frame.rotation - axesOffset(a, b);
    add('CONNECTIVITY - FRAME', { Frame: frame.id, JointI: i, JointJ: j, IsCurved: 'No',
      Length: Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z) });
    if (Math.abs(angle) > 1e-10) add('FRAME LOCAL AXES ASSIGNMENTS 1 - TYPICAL', { Frame: frame.id, Angle: angle });
    if (frame.releasesI.length || frame.releasesJ.length) {
      const fields = DOFS.flatMap((dof, k) => [
        [releaseDofs[k] + 'I', frame.releasesI.includes(dof) ? 'Yes' : 'No'],
        [releaseDofs[k] + 'J', frame.releasesJ.includes(dof) ? 'Yes' : 'No'],
      ]);
      add('FRAME RELEASE ASSIGNMENTS 1 - GENERAL', { Frame: frame.id, ...Object.fromEntries(fields) });
    }
    if (frame.endGeometry || frame.stiffnessModifiers) warnings.add('Frame offsets and stiffness modifiers');
    if (!frame.sectionId) {
      warnings.add('Unassigned frame sections (SAP2000 may apply defaults)');
      continue;
    }
    const section = resolve(sections, frame.sectionId, 'frame section');
    if (!section.torsion) throw new Error('Frame section ' + section.name + ' needs a torsion constant J.');
    const shear = frame.formulation === 'timoshenko' ? section.shear : undefined;
    if (frame.formulation === 'timoshenko' && !shear) throw new Error('Frame section ' + section.name + ' needs effective shear areas.');
    const key = section.id + (shear ? ':shear' : ':no-shear');
    let name = writtenSections.get(key);
    if (!name) {
      name = label(section.name, 'Frame section');
      writtenSections.set(key, name);
      add('FRAME SECTION PROPERTIES 01 - GENERAL', { SectionName: name, Material: writeMaterial(section.materialId),
        Shape: 'General', Area: section.area * 1e-6, TorsConst: section.torsion.J * 1e-12,
        I22: section.Ix * 1e-12, I33: section.Iy * 1e-12,
        AS2: (shear?.Ay ?? 0) * 1e-6, AS3: (shear?.Az ?? 0) * 1e-6 });
    }
    add('FRAME SECTION ASSIGNMENTS', { Frame: frame.id, SectionType: 'General', AnalSect: name });
  }

  const shellSections = new Map(model.shellSections.map(section => [String(section.id), section]));
  const writtenShells = new Map<string, string>();
  for (const shell of model.shells) {
    if (shell.nodes.length < 3 || shell.nodes.length > 4 || shell.openings?.length) {
      throw new Error('Shell ' + shell.id + ' requires a triangle or quadrilateral boundary without openings.');
    }
    if (shell.stiffnessModifiers) warnings.add('Shell stiffness modifiers');
    add('CONNECTIVITY - AREA', { Area: shell.id, NumJoints: shell.nodes.length,
      ...Object.fromEntries(shell.nodes.map((node, i) => ['Joint' + (i + 1), node])) });
    if (!shell.sectionId) {
      warnings.add('Unassigned shell sections (SAP2000 may apply defaults)');
      continue;
    }
    const section = resolve(shellSections, shell.sectionId, 'shell section');
    let name = writtenShells.get(shell.sectionId);
    if (!name) {
      name = label(section.name, 'Shell section');
      writtenShells.set(shell.sectionId, name);
      add('AREA SECTION PROPERTIES', { Section: name, Material: writeMaterial(section.materialId), MatAngle: 0,
        AreaType: 'Shell', Type: section.behavior, Thickness: section.thickness, BendThick: section.thickness });
    }
    add('AREA SECTION ASSIGNMENTS', { Area: shell.id, Section: name });
  }

  const patterns = new Map<number, string>();
  const [gx, gy, gz] = model.gravity ?? [0, 0, 0];
  const sapWeight = gx === 0 && gy === 0 && gz < 0;
  for (const pattern of model.patterns) {
    if (pattern.selfWeight && !sapWeight) warnings.add('Self-weight without explicit downward global gravity');
    const name = label(pattern.name, 'Load pattern');
    patterns.set(pattern.id, name);
    add('LOAD PATTERN DEFINITIONS', { LoadPat: name, DesignType: pattern.type,
      SelfWtMult: sapWeight ? -gz / gravity * pattern.selfWeight : 0 });
  }
  for (const load of model.loads) {
    const [kind, id] = load.target.split(':');
    const LoadPat = resolve(patterns, load.patternId, 'load pattern');
    if (kind === 'node') {
      add('JOINT LOADS - FORCE', { Joint: id, LoadPat, CoordSys: 'GLOBAL',
        ...Object.fromEntries(forceFields.map((key, i) => [key, load.values[i]])) });
    } else if (kind === 'frame') {
      if (load.values.slice(3).some(Boolean)) warnings.add('Distributed frame moments');
      load.values.slice(0, 3).forEach((value, i) => {
        if (value) add('FRAME LOADS - DISTRIBUTED', { Frame: id, LoadPat, CoordSys: 'GLOBAL', Type: 'Force',
          Dir: 'XYZ'[i], DistType: 'RelDist', RelDistA: 0, RelDistB: 1, FOverLA: value, FOverLB: value });
      });
    } else {
      const shell = model.shells.find(item => item.id === Number(id));
      if (!shell) throw new Error('Unknown shell ' + id + '.');
      surfaceLoadVector(load, shell.nodes.map(node => resolve(nodes, node, 'joint'))).slice(0, 3).forEach((value, i) => {
        if (value) add('AREA LOADS - UNIFORM', { Area: id, LoadPat, CoordSys: 'GLOBAL', Dir: 'XYZ'[i], UnifLoad: value });
      });
    }
  }
  for (const loadCase of model.loadCases) {
    if (loadCase.type !== 'Linear Static') {
      warnings.add('Nonlinear or dynamic load cases');
      continue;
    }
    const name = label(loadCase.name, 'Load case');
    add('LOAD CASE DEFINITIONS', { Case: name, Type: 'LinStatic', InitialCond: 'Zero' });
    for (const pattern of loadCase.patterns) add('CASE - STATIC 1 - LOAD ASSIGNMENTS', { Case: name,
      LoadType: 'Load pattern', LoadName: resolve(patterns, pattern.patternId, 'load pattern'), LoadSF: pattern.factor });
  }
  if (model.constraints.length) warnings.add('Joint constraints');
  if (model.groups.length) warnings.add('Groups');
  if (model.combinations?.length) warnings.add('Load combinations');
  if (model.meshSettings || model.building) warnings.add('Mesh or building settings');
  if (model.massSources.length || model.functions.length || model.modalAnalysis || model.spectrumDefinitions?.length ||
    model.historyDefinitions?.length || model.unilateralAnalysis || model.materialStaticPath || model.directHistory || model.pDeltaAnalysis) {
    warnings.add('Advanced analysis settings and mass sources');
  }
  const encode = (value: string | number) => {
    if (typeof value === 'number') {
      if (!Number.isFinite(value)) throw new Error('S2K cannot store non-finite numbers.');
      return String(value);
    }
    if (/[\x00-\x1f]/.test(value)) throw new Error('S2K labels cannot contain control characters.');
    return /^[a-z0-9_.+-]+$/i.test(value) ? value : '"' + value.replace(/"/g, '""') + '"';
  };
  const blocks = [...tables].map(([name, records]) => 'TABLE: "' + name + '"\r\n' +
    records.map(row => '   ' + Object.entries(row).map(([key, value]) => key + '=' + encode(value)).join('   ')).join('\r\n'));
  return { text: blocks.join('\r\n\r\n') + '\r\n\r\nEND TABLE DATA\r\n', warnings: [...warnings] };
}
