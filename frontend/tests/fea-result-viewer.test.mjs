import { fitResultBounds2D } from '../src/features/fea/shared/resultFit.ts';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {buildResultScene,componentValue,probeAxes,resultColor,rowIdentity} from '../src/features/fea/shared/resultGeometry.ts';
import {loadResultView,probeControl,probeResult} from '../src/features/fea/shared/resultLoading.ts';
import {nativeEvidence} from './native-evidence.mjs';

const cases=JSON.parse(await readFile(nativeEvidence('R09','native-viewer-fixtures.json'),'utf8'));
const beam=cases.find(c=>c.kind==='beam2d'),shell=cases.find(c=>c.kind==='shell'),body=cases.find(c=>c.kind==='body');
const settings={mode:'deformation',caseId:'case:1',field:'nodal_translation',component:'vector',entity:'',scale:100,side:'top',ordinate:'y'};
function bits(value){const bytes=Buffer.alloc(8);bytes.writeDoubleLE(value);return bytes.toString('hex');}
function near(a,b){assert.ok(Math.abs(a-b)<=1e-12*Math.max(1,Math.abs(b)),`${a} != ${b}`);}
function paged(example,{pageSize=17,mutate=page=>page,metricsBytes}={}){
  const calls=[];
  const query=async(q,signal,observe)=>{
    signal.throwIfAborted();calls.push(q);
    const rows=example.rows.filter(r=>r.field===q.field&&(!q.case_ids?.length||q.case_ids.includes(r.case_id))&&
      (!q.entity_ids?.length||q.entity_ids.includes(r.entity_id))&&
      (!q.analysis_entity_ids?.length||q.analysis_entity_ids.includes(r.analysis_entity_id))&&
      (!q.mesh_cell_ids?.length||q.mesh_cell_ids.includes(r.mesh_cell_id))&&
      (!q.point_indices?.length||q.point_indices.includes(r.point_index))&&
      (q.station_min==null||r.station>=q.station_min)&&(q.station_max==null||r.station<=q.station_max));
    const offset=Number(q.cursor??0),values=rows.slice(offset,offset+pageSize);
    const page=mutate({...example.overview,rows:values,scanned_rows:values.length,next_cursor:offset+pageSize<rows.length?String(offset+pageSize):null});
    const bytes=metricsBytes??Buffer.byteLength(JSON.stringify(page));observe({receivedBytes:bytes,decodedBytes:bytes,decodeMs:.1,elapsedMs:1,cacheValidated:false});
    return page;
  };
  return {query,calls};
}

test('real native beam display scale changes coordinates, preserving every original float64 bit and null',()=>{
  const snapshot=JSON.stringify(beam.rows),view=buildResultScene(beam.model,beam.rows,{...settings,component:'UY'});
  const tip=view.markers.find(m=>m.row.entity_id==='node:2'&&m.row.field==='nodal_translation');
  const expected=-1000*3**3/(3*200e9*8.33e-6);near(tip.value,expected);
  near(tip.position[1],tip.origin[1]+100*expected);
  const zero=buildResultScene(beam.model,beam.rows,{...settings,component:'UY',scale:0});
  assert.deepEqual(zero.markers.find(m=>m.id===tip.id).position,tip.origin);
  const doubled=buildResultScene(beam.model,beam.rows,{...settings,component:'UY',scale:200});
  near(doubled.markers.find(m=>m.id===tip.id).position[1]-tip.origin[1],2*(tip.position[1]-tip.origin[1]));
  assert.equal(bits(tip.row.components[1]),bits(expected));assert.equal(tip.row.components[2],null);
  assert.equal(JSON.stringify(beam.rows),snapshot);
});
test('unavailable UZ is n/a rather than a manufactured zero and cases never blend',()=>{
  const missing=buildResultScene(beam.model,beam.rows,{...settings,component:'UZ'});
  assert.ok(missing.markers.length);assert.ok(missing.markers.every(m=>m.value===null));assert.equal(missing.range,null);
  const reverse=buildResultScene(beam.model,beam.rows,{...settings,caseId:'case:reverse',component:'UY'});
  assert.ok(reverse.markers.every(m=>m.row.case_id==='case:reverse'));
  const tip=reverse.markers.find(m=>m.row.entity_id==='node:2'&&m.row.field==='nodal_translation');
  near(tip.value,.5*1000*3**3/(3*200e9*8.33e-6));
});
test('actual connected elastic-face displacements use frozen local-to-global axes and FE mapping',()=>{
  const view=buildResultScene(body.model,body.rows,{...settings,component:'UZ'});
  const marker=view.markers.find(m=>m.row.field==='member_displacement'&&m.value!==null);
  assert.ok(marker.row.analysis_entity_id);assert.notEqual(marker.row.analysis_entity_id,marker.row.entity_id);
  const names=['dx','dy','dz'];let expected=0;
  for(let i=0;i<3;i++)expected+=componentValue(marker.row,names[i])*marker.row.local_axes[i][2];
  near(marker.position[2],marker.origin[2]+100*expected);
  const axes=probeAxes(view,marker.row);assert.equal(axes.length,3);assert.deepEqual(axes[0].points[0],marker.origin);
});
test('member diagrams retain raw sign, units and subsegment groups and use an explicit local ordinate',()=>{
  const view=buildResultScene(beam.model,beam.rows,{...settings,mode:'diagram',field:'member_moment',component:'Mz'});
  assert.equal(view.unit,'N*m');assert.ok(view.lines.length);
  for(const marker of view.markers){
    assert.equal(marker.row.case_id,'case:1');
    near(marker.position[1],marker.origin[1]+marker.value*view.displayFactor*marker.row.local_axes[1][1]);
  }
  const curve=view.lines.find(line=>!line.id.startsWith('ordinate:'));
  assert.ok(curve.id.includes('case:1')&&curve.id.includes('member_moment'));
  assert.notEqual(resultColor(-1,1),resultColor(1,1));
});
test('surface color samples preserve top/bottom, point coordinates and values without averaging materials',()=>{
  for(const side of ['top','bottom']){
    const view=buildResultScene(shell.model,shell.rows,{...settings,mode:'surface',field:'shell_surface_stress',component:'SXX',side});
    const wanted=shell.rows.filter(r=>r.field==='shell_surface_stress'&&r.case_id==='case:1'&&r.surface_side===side);
    assert.equal(view.markers.length,wanted.length);assert.equal(view.lines.length,0);assert.equal(view.unit,'Pa');
    for(const marker of view.markers){assert.equal(marker.row.surface_side,side);assert.deepEqual(marker.position,marker.row.coordinates);assert.equal(bits(marker.value),bits(componentValue(marker.row,'SXX')));}
  }
});
test('viewer bounds reject oversized results and invalid scale before rendering',()=>{
  assert.throws(()=>buildResultScene(beam.model,Array(4001).fill(beam.rows[0]),settings),/RESULT_VIEW_TOO_LARGE/);
  assert.throws(()=>buildResultScene(beam.model,beam.rows,{...settings,scale:Infinity}),/RESULT_SCALE_INVALID/);
});
test('bounded loader pages actual native data and reports measured decoding and response sizes',async()=>{
  const {query,calls}=paged(beam);
  const value=await loadResultView(query,beam.overview,settings,new AbortController().signal);
  assert.ok(value.metrics.pages>1&&value.metrics.decodedBytes>0&&value.metrics.decodeMs>0);
  assert.ok(calls.every(q=>q.limit===200&&q.case_ids[0]==='case:1'));
  assert.deepEqual(value.rows,beam.rows.filter(r=>['nodal_translation','member_displacement'].includes(r.field)&&r.case_id==='case:1'));
});
test('deformation source selection restricts nodal queries and keeps the selected member endpoints',async()=>{
  const node=await loadResultView(paged(beam).query,beam.overview,{...settings,entity:'node:2'},new AbortController().signal);
  assert.equal(node.rows.length,1);assert.equal(node.rows[0].entity_id,'node:2');
  const member=beam.model.elements.find(e=>e.kind==='frame2d');
  const selected=await loadResultView(paged(beam).query,beam.overview,{...settings,entity:member.id},new AbortController().signal,()=>{},member.node_ids);
  assert.ok(selected.rows.some(r=>r.field==='member_displacement'));
  assert.ok(selected.rows.filter(r=>r.field==='nodal_translation').every(r=>member.node_ids.includes(r.entity_id)));
});
test('stale binding, looping cursor, excessive bytes and duplicate pages fail closed',async()=>{
  for(const mutate of [page=>({...page,result_id:'different-result'}),page=>({...page,next_cursor:'stalled'})]){
    await assert.rejects(loadResultView(paged(beam,{pageSize:1,mutate}).query,beam.overview,settings,new AbortController().signal));
  }
  await assert.rejects(loadResultView(paged(beam,{metricsBytes:2097153}).query,beam.overview,settings,new AbortController().signal),/RESULT_VIEW_TOO_LARGE/);
});
test('cancelled native page completion cannot produce a loaded view',async()=>{
  const abort=new AbortController(),native=paged(beam);let release;
  const gate=new Promise(resolve=>{release=resolve;});
  const pending=loadResultView(async(...args)=>{const value=await native.query(...args);await gate;return value;},beam.overview,settings,abort.signal);
  await new Promise(resolve=>setTimeout(resolve,1));abort.abort();release();await assert.rejects(pending,{name:'AbortError'});
});
test('exact probes and extrema controls requery original native rows rather than drawing values',async()=>{
  const row=shell.rows.find(r=>r.field==='shell_surface_stress'&&r.surface_side==='bottom');
  const queried=paged(shell);
  const exact=await probeResult(queried.query,shell.overview,row,new AbortController().signal);
  assert.equal(rowIdentity(exact),rowIdentity(row));assert.deepEqual(exact.components.map(bits),row.components.map(bits));
  assert.deepEqual(queried.calls[0].point_indices,[row.point_index]);assert.deepEqual(queried.calls[0].analysis_entity_ids,[row.analysis_entity_id]);
  const control=beam.overview.summary.extrema.find(e=>e.field==='member_moment'&&e.component==='Mz');
  const native=await probeControl(paged(beam).query,beam.overview,control,control.minimum,new AbortController().signal);
  assert.equal(bits(componentValue(native,'Mz')),bits(control.minimum.value));
});


test('automatic deformation normalizes enormous and tiny native displacement copies without changing source float64 values',()=>{
  const reference=3; // Native cantilever spans 3 m along X.
  for(const multiplier of [1e-200,1,1e200]){
    const rows=structuredClone(beam.rows).map(row=>['nodal_translation','member_displacement'].includes(row.field)?{...row,components:row.components.map(value=>value===null?null:value*multiplier)}:row);
    const before=structuredClone(rows),scene=buildResultScene(beam.model,rows,{...settings,scaleMode:'auto'});
    const offsets=scene.markers.filter(marker=>marker.value!==null).map(marker=>Math.hypot(...marker.position.map((value,i)=>value-marker.origin[i])));
    near(Math.max(...offsets),reference*.12);
    assert.ok(scene.bounds.every(point=>point.every(Number.isFinite)));
    assert.deepEqual(rows,before);
    assert.equal(scene.deformationScale.mode,'auto');
    near(scene.deformationScale.referenceLength,reference);
    if(multiplier>1e100)assert.throws(()=>buildResultScene(beam.model,rows,{...settings,scaleMode:'manual',scale:1}),/RESULT_SCALE_INVALID/);
    else { const manual=buildResultScene(beam.model,rows,{...settings,scaleMode:'manual',scale:1}); const tip=manual.markers.find(marker=>marker.row.field==='nodal_translation'&&marker.row.entity_id==='node:2'); near(tip.position[1]-tip.origin[1],tip.row.components[1]); }
  }
});

test('automatic scale follows millimetre and kilometre geometries, selected components and cases',()=>{
  for(const unitFactor of [1e-6,1,1e6]){
    const model=structuredClone(beam.model);for(const node of model.nodes)node.coordinates=node.coordinates.map(n=>n*unitFactor);
    const rows=structuredClone(beam.rows);for(const row of rows)if(row.coordinates)row.coordinates=row.coordinates.map(n=>n*unitFactor);
    const scene=buildResultScene(model,rows,{...settings,scaleMode:'auto',component:'UY',caseId:'case:reverse'});
    near(scene.deformationScale.displayedMaximum,3*unitFactor*.12);
    assert.ok(scene.markers.every(marker=>marker.row.case_id==='case:reverse'));
    const points=scene.bounds.map(([x,y])=>({x,y})),box=fitResultBounds2D(points,16/9);
    assert.ok(box.width>0&&box.height>0);near(box.width/box.height,16/9);
    for(const point of points)assert.ok(point.x>=box.x&&point.x<=box.x+box.width&&point.y>=box.y&&point.y<=box.y+box.height);
  }
});

test('automatic scale uses local-to-global displacement vectors and handles zero or unavailable values explicitly',()=>{
  const spatial=buildResultScene(body.model,body.rows,{...settings,scaleMode:'auto'});
  const span=spatial.deformationScale.referenceLength;
  const largest=Math.max(...spatial.markers.filter(m=>m.value!==null).map(m=>Math.hypot(...m.position.map((v,i)=>v-m.origin[i]))));
  near(largest,span*.12);
  const rows=structuredClone(beam.rows).map(row=>({...row,components:row.components.map(value=>value===null?null:0)}));
  const zero=buildResultScene(beam.model,rows,{...settings,scaleMode:'auto'});
  assert.equal(zero.displayFactor,1);assert.deepEqual(zero.range,[0,0]);assert.ok(zero.markers.every(marker=>marker.position.every((n,i)=>n===marker.origin[i])));
  const missing=buildResultScene(beam.model,beam.rows,{...settings,scaleMode:'auto',component:'UZ'});
  assert.equal(missing.range,null);assert.ok(missing.markers.every(marker=>marker.value===null));
  assert.throws(()=>buildResultScene(beam.model,beam.rows,{...settings,scaleMode:'invalid'}),/RESULT_SCALE_INVALID/);
});
