import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {buildResultScene} from '../../frontend/src/features/fea/shared/resultGeometry.ts';
const {model,rows}=JSON.parse(await readFile(process.argv[2],'utf8'));
const before=JSON.stringify({model,rows});
const scene=buildResultScene(model,rows,{mode:'diagram',caseId:'case:1',field:'member_force',component:'N',entity:'member',scale:100,side:'top',ordinate:'y'});
assert.equal(scene.markers.length,rows.length);
const boundary=scene.markers.filter(marker=>marker.row.station===.3);
assert.deepEqual([...new Set(boundary.map(marker=>marker.row.side))].sort(),['left','right']);
assert.equal(new Set(boundary.map(marker=>marker.row.subelement_id)).size,2);
assert.ok(scene.markers.every(marker=>marker.row.entity_id==='member'&&marker.row.analysis_entity_id!=='member'));
const groups=new Map();
for(const marker of scene.markers){
  const key=JSON.stringify([marker.row.analysis_entity_id,marker.row.subelement_id]);
  groups.set(key,(groups.get(key)??0)+1);
  assert.equal(marker.value,marker.row.components[0]);assert.ok(Math.abs(marker.value-12)<2e-8);
  marker.position.forEach((v,i)=>assert.ok(Math.abs(v-(marker.origin[i]+marker.row.local_axes[1][i]*marker.row.components[0]*scene.displayFactor))<1e-12));
}
assert.ok(groups.size>1);
assert.equal(scene.lines.filter(line=>!line.id.startsWith('ordinate:')).length,[...groups.values()].reduce((sum,count)=>sum+count-1,0));
assert.equal(JSON.stringify({model,rows}),before);
console.log(JSON.stringify({source_entity:'member',station:.3,station_sides:['left','right'],fe_subsegments:groups.size,
  samples:scene.markers.length,display_factor:scene.displayFactor,unit:scene.unit,independent_expected_force:12,
  max_abs_force_error:Math.max(...scene.markers.map(marker=>Math.abs(marker.value-12))),
  boundary_rows:boundary.map(marker=>({source:marker.row.entity_id,fe:marker.row.analysis_entity_id,
    subsegment:marker.row.subelement_id,side:marker.row.side,coordinates:marker.origin,display_position:marker.position}))}));
