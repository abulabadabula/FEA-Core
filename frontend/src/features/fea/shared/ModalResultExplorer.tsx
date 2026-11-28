import { RunResultLinks } from './RunResultLinks';
import { AnalysisTimings } from './AnalysisTimings';
import { CaseResultsControls } from './CaseResultsControls';
import { useState } from 'react';
import { createPortal } from 'react-dom';
import { TreeRow } from '@/components/structure/StructureTree';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import { resultEntityLabel } from './resultLabels';
import { TAU } from './modalView';

export function ModalResultExplorer({analysis:a,targets}:{analysis:FEAAnalysis;targets:{left:HTMLElement|null;right:HTMLElement|null;onSelect?:()=>void}}){
  const [selected,setSelected]=useState(''),[node,setNode]=useState(''),[limit,setLimit]=useState(50);
  const overview=a.modalOverview, v=a.modalViewer;
  if(!overview)return null;
  const summary=overview.provenance.summary,mode=summary.modes.find(m=>m.mode_id===selected);
  const geometry=v.geometry?.modeId===selected?v.geometry:null;
  const activeNode=v.probe?.[0]?.node_id??node;
  const probe=v.probe;
  const pickMode=(id:string)=>{setSelected(id);setNode('');setLimit(50);targets.onSelect?.();void a.loadModalView(id);};
  const left=<aside aria-label="Modal result details" className="space-y-3 p-3 text-xs">
    <h3 className="text-sm font-semibold">{mode?`Modal shape · ${mode.mode_id}`:'Modal overview'}</h3>
    <p>{summary.case_id} · {overview.quality}</p>
    <AnalysisTimings analysis={a}/>
    <p className="rounded border p-2">Normalized shapes are not physical displacements. Translations have unit 1 and rotations 1/m. Display amplitude does not change result values.</p>
    {a.oldResult&&<p role="status">Historical result: the canvas uses its frozen model.</p>}
    {a.error&&<p role="alert">{a.error}</p>}{v.error&&<p role="alert">{v.error}</p>}
    {mode?<>
      <dl className="grid grid-cols-2 gap-2 rounded border p-2"><div><dt>Frequency</dt><dd>{mode.frequency_hz.toPrecision(10)} Hz</dd></div><div><dt>Period</dt><dd>{mode.period_s.toPrecision(10)} s</dd></div></dl>
      <h4 className="font-semibold">Participation / effective mass</h4>
      {['X','Y','Z'].map((axis,i)=><p key={axis}>{axis}: Γ {mode.participation_xyz[i]?.toPrecision(8)??'n/a'} · {mode.effective_mass_xyz_kg[i]?.toPrecision(8)??'n/a'} kg</p>)}
      <p role="status">Modal view: {v.status}</p>
      {geometry&&<><p>Select a node in the right tree or the canvas for exact amplitudes.</p><p>{geometry.nodes.length} nodes · {geometry.mappingSource==='compiled'?'Frozen compiled geometry':'Legacy source geometry'}</p></>}
      {probe&&<section aria-label="Exact modal probe" className="space-y-2 rounded border p-2"><h4>{resultEntityLabel(activeNode)}</h4>{probe.map(row=><p key={row.index} className="break-all font-mono">{row.dof}: {row.amplitude.toPrecision(17)} {row.unit}</p>)}</section>}
    </>:<>
      <p>{summary.modes.length} modes · {summary.physical_dofs} physical DOFs · {summary.reduced_dofs} reduced DOFs</p>
      <p>Select a mode in the result tree to view its values and normalized shape.</p>
      <ul className="space-y-2">{summary.modes.map(m=><li key={m.mode_id}>{m.mode_id}: {m.frequency_hz.toPrecision(8)} Hz · {m.period_s.toPrecision(8)} s</li>)}</ul>
      <details><summary>Mass coverage</summary>{summary.direction_mass.map(m=><p key={m.direction}>{m.direction}: {m.captured_mass_kg?.toPrecision(8)??'n/a'} kg · accessible ratio {m.accessible_ratio?.toPrecision(8)??'n/a'}</p>)}</details>
    </>}
    <details><summary>Result verification and source</summary><p>Revision {overview.revision_id}</p><p>{summary.settings.method??'reciprocal_symmetric_dense/1'}</p>{overview.provenance.quality.metrics.map((metric,i)=><p key={i}>{metric.name}: {metric.error.toPrecision(6)} ≤ {metric.limit.toPrecision(6)}</p>)}</details>
    <Button size="sm" variant="outline" onClick={a.openTasks}>View task status</Button>
  </aside>;
  const right=<aside aria-label="Result directory" className="space-y-3 p-3 text-xs"><h3 className="text-sm font-semibold">Modal result explorer</h3>
    <RunResultLinks analysis={a}/><CaseResultsControls analysis={a} showSelector={false}/><div role="tree" aria-label="Modal results">
      <TreeRow label="Overview" selected={!selected} onClick={()=>{setSelected('');v.hide();targets.onSelect?.();}}/>
      <TreeRow label="Load case" expanded={true} onClick={()=>{setSelected('');v.hide();targets.onSelect?.();}}/>
      <div role="group"><TreeRow depth={1} label={summary.case_id} selected={true} onClick={()=>{setSelected('');v.hide();targets.onSelect?.();}}/></div>
      <TreeRow label="Modes" expanded={true} count={summary.modes.length} onClick={()=>{}}/>
      <div role="group">{summary.modes.map(m=><TreeRow key={m.mode_id} depth={1} label={m.mode_id} detail={`${m.frequency_hz.toPrecision(6)} Hz`} selected={selected===m.mode_id} onClick={()=>pickMode(m.mode_id)}/>)}</div>
      {geometry&&<><TreeRow label="Nodes" expanded={true} count={geometry.nodes.length} onClick={()=>{}}/><div role="group">{geometry.nodes.slice(0,limit).map(n=><TreeRow key={n.id} depth={1} label={resultEntityLabel(n.id)} selected={activeNode===n.id} onClick={()=>{setNode(n.id);targets.onSelect?.();void v.probeNode(n.id);}}/>)}</div>{geometry.nodes.length>limit&&<Button size="sm" variant="outline" onClick={()=>setLimit(n=>n+50)}>Show 50 more nodes</Button>}</>}
    </div>
    {geometry&&<section aria-label="Modal display settings" className="space-y-2 rounded border p-2"><h4>Canvas display</h4>
      <label className="block">Amplitude (% of model span)<input aria-label="Modal display amplitude" className="w-full rounded border p-1" type="number" min={0} max={100} value={v.settings.amplitude} onChange={e=>v.configure({amplitude:Number(e.target.value)})}/></label>
      <label className="block">Phase<input aria-label="Modal display phase" className="w-full" type="range" min={0} max={360} step={1} disabled={v.settings.playing} value={v.settings.phase/TAU*360} onChange={e=>v.configure({phase:Number(e.target.value)/360*TAU})}/></label>
      <Button size="sm" onClick={()=>v.configure({playing:!v.settings.playing})}>{v.settings.playing?'Pause modal playback':'Play modal shape'}</Button>
      <p>Loaded modes and node probes reuse a bounded session memory cache. No result data is stored persistently.</p>
    </section>}
  </aside>;
  return <>{targets.left&&createPortal(left,targets.left)}{targets.right&&createPortal(right,targets.right)}</>;
}
