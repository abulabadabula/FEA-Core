import test from 'node:test';
import assert from 'node:assert/strict';
import { buildStaticPlan, engineKey, issueEntity } from '../src/lib/backend/staticPlan.ts';
import { FEAApi } from '../src/lib/backend/api.ts';

const capabilities = [{ engine: 'native-plane-2d', engine_version: '1', adapter_version: '2', verified_rules: [] }];
const base = { dimension: 2, nodes: [{ id: 'node:1' }], materials: [], sections: [], elements: [{ kind: 'surface', id: 'area:7', formulation: 'plane-stress' }], constraints: [] };
test('standalone membrane, thin plate and thin shell select the verified spatial connected policy without deleting surfaces', () => {
  for (const formulation of ['Membrane', 'Plate-Thin', 'Shell-Thin']) {
    const model = { ...base, dimension: 3, elements: [{ kind: 'surface', id: 'shell:1', formulation }] };
    const original = JSON.stringify(model);
    const request = buildStaticPlan(model, capabilities, 'case:1');
    assert.equal(request.settings.compiler.constraint_policy, 'spatial_rigid_3d');
    assert.equal(request.settings.compiler.shell_policy, 'planar_surface_cartesian');
    assert.equal(JSON.stringify(model), original);
    assert.ok(request.analysis.output_fields.includes('shell_surface_stress'));
  }
});
test('pure Area requests physical plane outputs without member or rotational fields', () => {
  const request = buildStaticPlan(base, capabilities, 'case:1');
  assert.deepEqual(request.analysis.output_fields, ['nodal_translation', 'support_force', 'plane_stress', 'plane_strain']);
  assert.equal(request.settings.compiler.shell_policy, 'reject');
  assert.deepEqual(request.solver.allowed_engines, ['native-plane-2d']);
});
test('shell, mixed and MPC requests have explicit policies and retain all objects', () => {
  const shell = { ...base, dimension: 3, elements: [{ kind: 'surface', id: 'shell:1', formulation: 'Shell-Thick' }], constraints: [{ kind: 'Equal', node_ids: ['node:1'], id: 'constraint:1' }] };
  const request = buildStaticPlan(shell, capabilities, 'case:1');
  assert.equal(request.settings.compiler.shell_policy, 'planar_surface_cartesian');
  assert.equal(request.settings.compiler.constraint_policy, 'spatial_rigid_3d');
  assert.ok(request.analysis.output_fields.includes('shell_bending_moment'));
  assert.ok(!request.analysis.output_fields.includes('member_force'));
  assert.equal(shell.elements.length, 1);
  const mixed = buildStaticPlan({ ...shell, elements: [...shell.elements, { kind: 'frame3d', formulation: 'timoshenko', id: 'frame:2' }] }, capabilities, 'case:1');
  assert.ok(mixed.analysis.output_fields.includes('member_force'));
});
test('explicit unavailable engine and absent native deployment never become auto', () => {
  assert.throws(() => buildStaticPlan(base, [], 'case:1'), /NO_DEPLOYED_NATIVE_ENGINE/);
  assert.throws(() => buildStaticPlan(base, capabilities, 'case:1', 'old@1/1'), /SELECTED_NATIVE_ENGINE_UNAVAILABLE/);
  const request = buildStaticPlan(base, capabilities, 'case:1', engineKey(capabilities[0]));
  assert.deepEqual(request.solver, { mode: 'explicit', engine: 'native-plane-2d', engine_version: '1', adapter_version: '2' });
});
test('issues locate canonical objects and unsaved source section assignments', () => {
  assert.equal(issueEntity({ pointer: '/elements/0' }, base), 'area:7');
  assert.equal(issueEntity({ pointer: '/constraints/0' }, { ...base, constraints: [{ id: 'constraint:1', node_ids: ['node:1'] }] }), 'node:1');
  const source = JSON.stringify({ library: { sections: [{ id: 's' }] }, model: { frames: [{ id: 8, sectionId: 's' }] } });
  assert.equal(issueEntity({ pointer: '/library/sections/0/torsion/J' }, undefined, source), 'frame:8');
  assert.equal(issueEntity({ pointer: '/analysis/output_fields' }, base), null);
});
test('HTTP errors retain bounded issue code pointer entities and server trace', async () => {
  const api = new FEAApi('http://localhost:8000', () => null);
  await assert.rejects(api.check(new Response(JSON.stringify({ code: 'PLAN_MODEL_INVALID', issues: [{ code: 'SECTION_MISSING', pointer: '/elements/0', entity_ids: ['area:7'], message: 'Choose a section' }] }), { status: 422, headers: { 'X-Request-ID': 'trace-r04' } })), error => {
    assert.equal(error.traceId, 'trace-r04');
    assert.deepEqual(error.issues[0], { code: 'SECTION_MISSING', pointer: '/elements/0', entity_ids: ['area:7'], message: 'Choose a section' });
    return true;
  });
});
