import type { ResultField } from '@/lib/backend/contracts';

const vector = (values: readonly number[]) => `(${values.map(v=>Number(v.toPrecision(7))).join(', ')})`;
export function ResultSampling({row}: {row: ResultField}) {
  return <>
    {row.analysis_entity_id&&<><br/>FE entity {row.analysis_entity_id}</>}
    {row.mesh_cell_id&&<><br/>Mesh cell {row.mesh_cell_id}</>}
    {row.subelement_id&&<><br/>Subsegment {row.subelement_id} · {row.side}</>}
    {row.station_reference&&<><br/>Station from elastic I face</>}
    {row.generated_for_member&&<><br/>Elastic face of {row.generated_for_member} · original reference {row.rigid_reference_node_id}</>}
    {row.building_location&&<><br/>Building {row.building_location.building_id} · story {row.building_location.story_id}<br/>{row.building_location.definition_id} · {row.building_location.interface}<br/>Elevation {row.building_location.elevation} m · height {row.building_location.story_height} m<br/>{row.building_location.basis}{row.building_location.monitor_pair_id&&<><br/>Monitor {row.building_location.monitor_pair_id} · {row.building_location.top_node_id} − {row.building_location.bottom_node_id}</>}</>}
    {row.co_occurring_vector===false&&<><br/>Independent component extrema; not a simultaneous vector</>}
    {row.building_controls?.map(control=><div key={control.component}>{control.component} control: {control.location.monitor_pair_id} · {vector(control.coordinates)} m</div>)}
    {row.point_index!=null&&<><br/>Point {row.point_index}</>}
    {row.surface_side&&<><br/>Surface {row.surface_side}</>}
    {row.formulation&&<><br/>{row.topology} · {row.formulation}</>}
    {row.coordinates&&<><br/>XYZ {vector(row.coordinates)} m</>}
    {row.natural_coordinates&&<><br/>Natural {vector(row.natural_coordinates)}</>}
    {row.local_axes&&<details><summary>Frozen local axes</summary><p>Probe axes: red x, green y, blue z/normal.</p>{row.local_axes.map((axis,i)=><div key={i}>{['x','y',row.topology?.startsWith('shell')?'normal':'z'][i]} {vector(axis)}</div>)}</details>}
  </>;
}
