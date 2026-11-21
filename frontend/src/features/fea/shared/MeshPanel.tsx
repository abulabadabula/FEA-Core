import { useState } from 'react';
import type { MeshSettings, RectangularOpening } from '@/lib/backend/contracts';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import { editMeshDefinition, meshPreviewLines, type MeshEditable } from './meshDefinition';

export function MeshPanel<T extends MeshEditable>({model,onApply,onLocate,analysis:a}:{model:T;onApply:(next:T)=>void;onLocate:(id:string)=>void;analysis:FEAAnalysis}) {
  const regions=model.areas ?? model.shells ?? [];
  const [target,setTarget]=useState(String(model.meshSettings?.target_size_m ?? ''));
  const [seed,setSeed]=useState(String(model.meshSettings?.seed ?? 0));
  const [entity,setEntity]=useState(regions[0]?.id);
  const region=regions.find(r=>r.id===entity);
  const [rows,setRows]=useState<RectangularOpening[]>(()=>structuredClone(region?.openings ?? []));
  const [error,setError]=useState('');
  const [trace,setTrace]=useState('');
  function apply() {
    try {
      if(!target.trim() || !seed.trim()) throw new Error('Enter a mesh size and seed.');
      const settings:MeshSettings={generator:'generate',generator_version:'structured-cartesian/1',target_size_m:Number(target),seed:Number(seed),generation:{output_topology:'plane4'}};
      onApply(editMeshDefinition(model,settings,entity,rows));setError('');
    } catch(e){setError(e instanceof Error?e.message:'Invalid mesh definition.');}
  }
  const preview=a.meshPreview?.mesh;
  const allLines=preview?meshPreviewLines(preview):[];
  const lines=allLines.slice(0,2000);
  const project=(p:number[])=>a.revision?.canonical_model.dimension===2?[p[0],-p[1]]:[p[0]-.6*p[1],.3*p[0]+.3*p[1]-p[2]];
  const points=lines.flatMap(l=>[project(l.a),project(l.b)]);
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const minX=Math.min(0,...xs),minY=Math.min(0,...ys),span=Math.max(1e-9,Math.max(...xs)-minX,Math.max(...ys)-minY);
  const fit=(p:number[])=>{const q=project(p);return [(q[0]-minX)/span*180+10,(q[1]-minY)/span*180+10];};
  return <details className="space-y-2 rounded border p-2" open={!!model.meshSettings}>
    <summary>Cartesian FE mesh &amp; openings</summary>
    <p>Ordered XY/XZ/YZ rectangles and matching outer boundary beams. Four-node FE cells; arbitrary CAD, tilted faces and nonmatching ties are unsupported. Supports and MPCs stay on their explicit source nodes.</p>
    <label className="block">Maximum cell edge (m)<input aria-label="Mesh target size" value={target} onChange={e=>setTarget(e.target.value)} inputMode="decimal" className="w-full border rounded p-1 bg-background"/></label>
    <label className="block">Deterministic seed<input aria-label="Mesh seed" value={seed} onChange={e=>setSeed(e.target.value)} inputMode="numeric" className="w-full border rounded p-1 bg-background"/></label>
    <label className="block">Opening source region<select aria-label="Opening source region" value={entity ?? ''} onChange={e=>{const id=Number(e.target.value);setEntity(id);setRows(structuredClone(regions.find(r=>r.id===id)?.openings ?? []));}} className="w-full border rounded p-1 bg-background"><option value="" disabled>Select a region</option>{regions.map(r=><option key={r.id} value={r.id}>{model.areas?'Area':'Shell'} {r.id}</option>)}</select></label>
    <p>Opening distances are metres along ordered edge 0→1 (u) and 0→3 (v). Bounds must lie strictly inside the region. Loads on the removed area are removed with it; no new restraints are created.</p>
    {rows.map((row,index)=><fieldset key={index} className="rounded border p-1 space-y-1"><legend>Opening {index+1}</legend><label className="block">ID<input aria-label={`Opening ${index+1} ID`} value={row.id} onChange={e=>setRows(items=>items.map((r,i)=>i===index?{...r,id:e.target.value}:r))} className="w-full border bg-background"/></label>{(['u_min_m','u_max_m','v_min_m','v_max_m'] as const).map(key=><label key={key} className="block">{key.replace(/_/g,' ')}<input type="number" step="any" aria-label={`Opening ${index+1} ${key}`} value={Number.isFinite(row[key])?row[key]:''} onChange={e=>setRows(items=>items.map((r,i)=>i===index?{...r,[key]:e.target.value===''?NaN:Number(e.target.value)}:r))} className="w-full border bg-background"/></label>)}<Button size="sm" variant="outline" onClick={()=>setRows(items=>items.filter((_,i)=>i!==index))}>Remove opening {index+1}</Button></fieldset>)}
    <Button size="sm" variant="outline" disabled={!region||rows.length>=32} onClick={()=>setRows(items=>[...items,{id:`opening-${crypto.randomUUID()}`,u_min_m:0,u_max_m:0,v_min_m:0,v_max_m:0}])}>Add rectangular opening</Button>
    {error&&<p role="alert">{error}</p>}
    <Button size="sm" disabled={a.busy} onClick={apply}>Apply mesh definition</Button>
    <p>Apply is one model edit with Undo/Redo. Save the revision, preview, then explicitly approve the generated cells and member segments.</p>
    <Button size="sm" variant="outline" disabled={a.busy||a.dirty||!model.meshSettings||!a.revision} onClick={()=>model.meshSettings&&a.previewMesh(model.meshSettings)}>Preview FE mesh</Button>
    {a.meshPreview&&<div className="space-y-2" aria-label="Mesh review">
      <p>Quality: {a.meshPreview.quality.passed?'passed':'rejected'} · Stability is checked by analysis.</p>
      {(a.meshPreview.quality.issues??[]).map((issue,i)=><p key={i} role="alert">{issue.code} · {issue.entity_ids?.join(', ')} · {issue.message}</p>)}
      {preview&&<><p>{preview.nodes.length} FE nodes · {preview.elements.length} FE elements · {preview.generation?.member_spans?.length ?? 0} member segments · {(preview.quality.cells??[]).reduce((sum,c)=>sum+c.area_m2,0).toPrecision(10)} m²</p>
        <svg aria-label="Generated FE mesh preview" viewBox="0 0 200 200" className="w-full border bg-background">{lines.map(line=>{
          const p=fit(line.a),q=fit(line.b);
          return <g key={line.id}>
            <line x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} stroke="#2563eb" strokeWidth="0.6"/>
            <line role="button" tabIndex={0} aria-label={`Mesh edge ${line.id}`} data-analysis-ids={line.analysisIds.join(' ')} data-source-ids={line.sourceIds.join(' ')} x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} stroke="transparent" strokeWidth="4" onClick={()=>setTrace(line.sourceIds.join(', '))} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setTrace(line.sourceIds.join(', '));}}}/>
          </g>;
        })}</svg>
        {allLines.length>lines.length&&<p>Preview shows the first {lines.length} of {allLines.length} FE edges. The frozen artifact contains the complete mesh.</p>}
        {trace&&<div><p aria-label="Mesh source trace">Source objects: {trace}</p>{trace.split(', ').map(id=><Button key={id} size="sm" variant="outline" onClick={()=>onLocate(id)}>Inspect source {id}</Button>)}</div>}
        <details><summary>Source to FE mapping and segmentation</summary><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify({source_map:preview.source_map,member_spans:preview.generation?.member_spans,supports:preview.generation?.generated_model.supports,hash:preview.mesh_hash},null,2)}</pre></details>
        <Button size="sm" disabled={a.busy||a.dirty||!!a.publishedMesh} onClick={a.approveMesh}>Approve and freeze mesh</Button>
      </>}
      {a.publishedMesh&&<p aria-label="Approved mesh" className="break-all">Approved mesh {a.publishedMesh.mesh_hash}</p>}
    </div>}
  </details>;
}
