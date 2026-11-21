import test from 'node:test';
import assert from 'node:assert/strict';
import { materialPathPoints } from '../src/lib/backend/materialPath.ts';

function page() {
  return { definition:{settings:{control:'load'}},monitor_node:'node:j',monitor_dof:'UY',rows:[
    {target:0.5,load_factor:0,control_displacement:null,monitor_displacement:-0.0012345678901234567,base_wrench_global_origin:[0,0,50,0,0,0]},
    {target:400,load_factor:400,control_displacement:null,monitor_displacement:0.00555,base_wrench_global_origin:[0,-400,100,0,0,-1200]},
  ] };
}
test('explicit source monitor supplies one full-precision abscissa for preload and load-control rows',()=>{
  const input=page(),before=structuredClone(input),scene=materialPathPoints(input);
  assert.equal(scene.basis,'monitor_displacement');assert.match(scene.label,/node:j\/UY/);
  assert.deepEqual(scene.points,[[-0.0012345678901234567,0,0,50],[0.00555,0,-400,100]]);
  assert.deepEqual(input,before);
});
test('unmonitored pages use actual main load factor or control displacement without mixing targets',()=>{
  const input=page();input.monitor_node=input.monitor_dof=null;
  assert.deepEqual(materialPathPoints(input).points.map(p=>p[0]),[0,400]);
  input.definition.settings.control='displacement';
  input.rows.forEach((r,i)=>r.control_displacement=i*0.01);
  assert.deepEqual(materialPathPoints(input).points.map(p=>p[0]),[0,0.01]);
  assert.equal(materialPathPoints(input).basis,'control_displacement');
});
test('missing monitored values, partial monitor identity and nonfinite values are refused',()=>{
  for(const change of [p=>p.monitor_dof=null,p=>p.monitor_node='',p=>p.monitor_dof='RZ',
    p=>p.rows[0].monitor_displacement=null,p=>p.rows[1].monitor_displacement=Infinity,
    p=>p.rows[0].base_wrench_global_origin[1]=NaN,p=>p.rows[0].base_wrench_global_origin.pop(),
    p=>p.rows=Array(101).fill(p.rows[0])]){
    const input=page();change(input);assert.throws(()=>materialPathPoints(input),/MATERIAL_STATIC_PATH_VALUES_INVALID/);
  }
});
