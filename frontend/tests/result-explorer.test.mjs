import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { indexResultFields, resolveResultSelection, resultModeForField } from '../src/features/fea/shared/resultExplorer.ts';
import { buildResultScene } from '../src/features/fea/shared/resultGeometry.ts';
import { nativeEvidence } from './native-evidence.mjs';
const examples = JSON.parse(await readFile(nativeEvidence('R09','native-viewer-fixtures.json'),'utf8'));

test('result tree indexes actual node/member/surface/support/connection fields without inventing data', () => {
  const body = examples.find(f => f.kind === 'body'), groups = indexResultFields(body.rows);
  assert.deepEqual(groups.map(g => g.id), ['nodes','members','surfaces','supports','connections']);
  assert.equal(groups.flatMap(g=>g.fields).length, new Set(body.rows.map(r=>r.field)).size);
  const beam = indexResultFields(examples.find(f=>f.kind==='beam2d').rows);
  assert.ok(!beam.some(g=>g.id==='surfaces'));
  assert.deepEqual(indexResultFields([]), []);
});
test('tree selection preserves valid fields and objects but cannot leak unavailable case objects', () => {
  const groups = indexResultFields(examples.find(f=>f.kind==='beam2d').rows);
  assert.deepEqual(resolveResultSelection(groups,{field:'member_force',component:'missing',entity:'foreign'}), {field:'member_force',component:groups.find(g=>g.id==='members').fields.find(f=>f.field==='member_force').components[0],entity:''});
  assert.equal(resolveResultSelection(groups,{field:'absent',component:'vector',entity:''}).field,'nodal_translation');
  assert.equal(resolveResultSelection([],{field:'absent',component:'',entity:''}),null);
});
test('support forces and rotations are raw positioned samples and never deform the source model', () => {
  const beam=examples.find(f=>f.kind==='beam2d');
  for(const field of ['support_force','support_moment','nodal_rotation']) {
    const row=beam.rows.find(r=>r.field===field);
    const settings={mode:resultModeForField(field),caseId:row.case_id,field,component:row.component_names[0],entity:row.entity_id,scale:100,scaleMode:'auto',side:'top',ordinate:'y'};
    const scene=buildResultScene(beam.model,beam.rows,settings);
    assert.equal(scene.settings.mode,'samples');assert.ok(scene.markers.length);
    assert.equal(scene.deformationScale,undefined);assert.equal(scene.lines.length,0);
    assert.ok(scene.markers.every(m=>m.row.field===field));
    for(const marker of scene.markers)assert.deepEqual(marker.position,marker.origin);
  }
  assert.equal(resultModeForField('nodal_translation'),'deformation');
  assert.equal(resultModeForField('member_axial_stress'),'diagram');
  assert.equal(resultModeForField('shell_surface_stress'),'surface');
});
