import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {cartesianOpeningLoops,sourceAreaPath,editMeshDefinition,meshPreviewLines,validateMeshDefinition} from '../src/features/fea/shared/meshDefinition.ts';
import {parseModel2D} from '../src/features/fea2d/model.ts';
import {normalizeModel,shellGeometry} from '../src/features/fea3d/model.ts';
import {nativeEvidence} from './native-evidence.mjs';

for(const kind of ['plane-stress','shell-thick','mixed']) {
  const fixture=JSON.parse(await readFile(nativeEvidence('R10',`mesh-${kind}.json`),'utf8'));
  test(`${kind} opening/settings source roundtrip and atomic history edit preserve engineering references`,()=>{
    const planar=kind==='plane-stress',model=planar?fixture.document:fixture.document.model;
    const parse=planar?m=>parseModel2D(JSON.stringify(m)):normalizeModel;
    assert.deepEqual(parse(model),model);
    const original=JSON.stringify(model),region=(model.areas??model.shells)[0];
    const future=editMeshDefinition(model,{...model.meshSettings,target_size_m:.125,seed:21},region.id,[{id:'new-window',u_min_m:.1,u_max_m:.2,v_min_m:.2,v_max_m:.4}]);
    assert.equal(JSON.stringify(model),original);
    assert.equal(future.meshSettings.target_size_m,.125);
    for(const key of ['nodes','frames','loads','constraints','groups','building','gravity'])assert.deepEqual(future[key],model[key]);
    const history=[structuredClone(model)],redo=[structuredClone(future)];
    assert.deepEqual(parse(history[0]),model);assert.deepEqual(parse(redo[0]),future);
    assert.deepEqual(parse(JSON.parse(JSON.stringify(future))),future);
    const invalid=structuredClone(model);(invalid.areas??invalid.shells)[0].openings[0].u_max_m=NaN;
    assert.throws(()=>parse(invalid));
    assert.throws(()=>editMeshDefinition(model,{...model.meshSettings,target_size_m:0},region.id,[]));
    assert.throws(()=>editMeshDefinition(model,model.meshSettings,-123,[]));
  });
  test(`${kind} preview is made from real FE edges with exact source/analysis mapping and a true void`,()=>{
    const mesh=fixture.mesh,lines=meshPreviewLines(mesh),lookup=new Map(mesh.nodes.map(n=>[n.analysis_id,n.coordinates]));
    assert.equal(lines.length,mesh.edges.length);
    assert.ok(lines.length>4);
    for(const line of lines){
      assert.ok(line.analysisIds.every(id=>mesh.elements.some(e=>e.analysis_id===id)));
      assert.ok(line.sourceIds.every(id=>fixture.model.elements.some(e=>e.id===id)));
      const edge=mesh.edges.find(e=>e.edge_id===line.id);
      assert.deepEqual(line.a,lookup.get(edge.node_ids[0]));assert.deepEqual(line.b,lookup.get(edge.node_ids[1]));
      assert.ok(!line.analysisIds.some(id=>id.startsWith('render:')));
    }
    assert.ok(Math.abs(mesh.quality.cells.reduce((a,c)=>a+c.area_m2,0)-.84)<1e-12);
    assert.equal(mesh.generation.generated_model.supports.length,fixture.model.supports.length);
    assert.ok(mesh.generation.generated_model.elements.every(e=>!e.openings?.length));
  });
}

test('legacy geometry without mesh definitions is still valid; unsupported profiles and invalid bounds fail',()=>{
  validateMeshDefinition({});
  assert.throws(()=>validateMeshDefinition({meshSettings:{generator:'generate',generator_version:'arbitrary-cad/1',target_size_m:1}}));
  assert.throws(()=>validateMeshDefinition({areas:[{id:1,openings:[{id:'a',u_min_m:1,u_max_m:0,v_min_m:0,v_max_m:1}]}]}));
});

test('source cutout rendering preserves SI loops and display triangles are separate from the FE preview',()=>{
  const points=[[0,0,0],[1,0,0],[1,1,0],[0,1,0]],hole={id:'window',u_min_m:.2,u_max_m:.6,v_min_m:.3,v_max_m:.7};
  assert.deepEqual(cartesianOpeningLoops(points,[hole]),[[[.2,.3,0],[.6,.3,0],[.6,.7,0],[.2,.7,0]]]);
  const path=sourceAreaPath(points,[hole],p=>({x:p[0]*50,y:600-p[1]*50}));
  assert.equal(path.valid,true);assert.equal((path.path.match(/M/g)??[]).length,2);
  assert.equal(sourceAreaPath(points,[{...hole,u_max_m:2}],p=>({x:p[0],y:p[1]})).valid,false);
  const nodes=points.map(([x,y,z],id)=>({id,x,y,z,restraints:[]}));
  const display=shellGeometry(nodes,[hole]);assert.equal(display.points.length,8);
  const area=display.triangles.reduce((sum,[i,j,k])=>sum+display.points[j].clone().sub(display.points[i]).cross(display.points[k].clone().sub(display.points[i])).length()/2,0);
  assert.ok(Math.abs(area-.84)<1e-12);assert.equal(nodes.length,4);
});
