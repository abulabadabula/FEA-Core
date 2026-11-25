import test from 'node:test';
import assert from 'node:assert/strict';
import { freeModalIssue } from '../src/lib/backend/freeModal.ts';
test('free modal admits dense six-mode boundary and refuses larger or sparse settings',()=>{
 const input={case_id:'modal:1',mass:{nodal:[{node_id:'node:2',mass_kg:1000}]},settings:{modes:6,max_reduced_dofs:600}};
 assert.equal(freeModalIssue(input),'');
 for(const change of [{modes:7},{max_reduced_dofs:601},{method:'reciprocal_sparse_coordinate/1'},{verification:'sparse_inertia/1'}])assert.notEqual(freeModalIssue({...input,settings:{...input.settings,...change}}),'');
 assert.equal(freeModalIssue({...input,settings:{...input.settings,method:'reciprocal_symmetric_dense/1',verification:'dense_spectral/1'}}),'');
});
