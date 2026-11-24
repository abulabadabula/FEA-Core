// Explicit local frontend -> Python importer contract check. No server, DB, solver or production env files.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { automaticSectionAnalysis } from '../src/core/section/automaticSectionAnalysis.ts';
import { calculateSectionProperties, getSectionDimensionFields } from '../src/core/section/sectionGeometry.ts';

const root = fileURLToPath(new URL('../..', import.meta.url));
const template = JSON.parse(readFileSync(path.join(root, 'backend/examples/clients/cantilever-fea3d.json'), 'utf8'));
const cases = [];
for (const type of ['Rectangular', 'Circular', 'Circular Tube', 'Square Tube', 'H-Section', 'PFC', 'L-Section']) {
  const d = Object.fromEntries(getSectionDimensionFields(type).map(f => [f.key, f.defaultValue]));
  const section = { ...template.library.sections[0], type, dimensions: d, ...calculateSectionProperties(type, d), ...automaticSectionAnalysis(type, d, 0.3) };
  for (const formulation of section.shear ? ['euler_bernoulli', 'timoshenko'] : ['euler_bernoulli']) {
    const doc = structuredClone(template);
    doc.library.sections = [section]; doc.model.frames[0].formulation = formulation;
    cases.push(doc);
  }
}
const python = process.platform === 'win32' ? path.join(root, 'backend/.venv/Scripts/python.exe') : path.join(root, 'backend/.venv/bin/python');
const code = `
import json, math, sys
from fea_backend.preprocessing.importers import import_document
count = 0
for doc in json.load(sys.stdin):
    source = doc['library']['sections'][0]
    imported = import_document(json.dumps(doc).encode(), 'frontend-fea3d-workspace-v1')
    if source['type'] == 'L-Section':
        assert imported.canonical_model is None
        assert any(i.code == 'SECTION_PRINCIPAL_AXES_REQUIRED' for i in imported.issues)
        continue
    assert imported.canonical_model is not None, imported.issues
    target = imported.canonical_model.sections[0]
    for field, key, factor in [('A','area',1e-6),('Iy','Ix',1e-12),('Iz','Iy',1e-12)]:
        assert math.isclose(getattr(target, field), source[key]*factor, rel_tol=1e-12)
    assert math.isclose(target.J, source['torsion']['J']*1e-12, rel_tol=1e-12)
    assert target.torsion_source.version == 'section-geometry/1'
    if 'shear' in source:
        for key in ['Ay','Az']:
            assert math.isclose(getattr(target, key), source['shear'][key]*1e-6, rel_tol=1e-12)
    count += 1
print(json.dumps({'accepted': count, 'angle_guard_retained': True}))
`;
const result = JSON.parse(execFileSync(python, ['-c', code], { cwd: path.join(root, 'backend'), input: JSON.stringify(cases), encoding: 'utf8' }));
assert.equal(result.accepted, 11); assert.equal(result.angle_guard_retained, true);
console.log('Local frontend -> backend importer passed: 11 EB/Timoshenko cases, SI units and provenance; angle principal-axis guard retained.');
