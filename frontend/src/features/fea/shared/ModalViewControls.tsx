import { useState } from 'react';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import { TAU } from './modalView';

export function ModalViewControls({ analysis: a }: { analysis: FEAAnalysis }) {
  const v = a.modalViewer, overview = a.modalOverview;
  const [chosen, setChosen] = useState({ result: '', mode: '', node: '' });
  if (!overview) return null;
  const mode = chosen.result === overview.result_id && overview.provenance.summary.modes.some(m => m.mode_id === chosen.mode) ? chosen.mode : overview.provenance.summary.modes[0].mode_id;
  const geometry = v.geometry, loading = ['loading', 'probing'].includes(v.status);
  const node = geometry?.nodes.some(n => n.id === chosen.node) ? chosen.node : geometry?.nodes.find(n => n.translation.some(x => x !== 0))?.id ?? geometry?.nodes[0]?.id ?? '';
  return <fieldset aria-label="Modal shape viewer controls" className="space-y-2 rounded border p-2">
    <legend>Normalized modal shape view</legend>
    <p>Nodal wireframe only: compiled FE edges and rigid links, without element interpolation. Frozen mesh/compiled mappings are read from the result. Missing XYZ translation channels remain unavailable.</p>
    <label className="block">Mode<select aria-label="Modal view mode" className="w-full rounded border bg-background p-1" value={mode} onChange={e => { v.hide(); setChosen({ result: overview.result_id, mode: e.target.value, node: '' }); }}>{overview.provenance.summary.modes.map(m => <option key={m.mode_id} value={m.mode_id}>{m.mode_id} / {m.frequency_hz.toPrecision(8)} Hz</option>)}</select></label>
    <Button size="sm" disabled={a.busy || loading} onClick={() => a.loadModalView(mode)}>Load normalized mode view</Button>
    {loading && <Button size="sm" variant="outline" onClick={v.cancel}>Cancel modal view loading</Button>}
    <p role="status">Modal view: {v.status}</p>
    {v.error && <p role="alert">{v.error}</p>}
    {geometry && <>
      <p>{geometry.modeId} / {geometry.frequency.toPrecision(12)} Hz. Scale, phase and playback are display controls, not physical displacement or response time.</p>
      <p>{geometry.mappingSource === 'compiled' ? 'Using authoritative compiled geometry and source/FE identities.' : 'Legacy result: source-node geometry only; no compiled/mesh mapping was stored.'}</p>
      {!!geometry.elements.length && <details><summary>Frozen FE to source mapping ({geometry.elements.length})</summary><ul className="break-all">{geometry.elements.slice(0, 20).map(e => <li key={e.analysisId}>{e.analysisId} / {e.inputId} / source {e.sourceId}</li>)}</ul></details>}
      <label className="block">Display amplitude (% of frozen model span)<input aria-label="Modal display amplitude" className="w-full rounded border bg-background p-1" type="number" min={0} max={100} value={v.settings.amplitude} onChange={e => v.configure({ amplitude: Number(e.target.value) })}/></label>
      <label className="block">Display phase (degrees)<input aria-label="Modal display phase" className="w-full" type="range" min={0} max={360} step={1} disabled={v.settings.playing} value={v.settings.phase / TAU * 360} onChange={e => v.configure({ phase: Number(e.target.value) / 360 * TAU })}/></label>
      <label className="block">Playback cycles/s (display only)<input aria-label="Modal playback rate" className="w-full rounded border bg-background p-1" type="number" min={.1} max={2} step={.1} value={v.settings.rate} onChange={e => v.configure({ rate: Number(e.target.value) })}/></label>
      <div className="flex flex-wrap gap-2"><Button size="sm" disabled={loading} onClick={() => v.configure({ playing: !v.settings.playing })}>{v.settings.playing ? 'Pause modal playback' : 'Play modal shape'}</Button><Button size="sm" variant="outline" onClick={v.hide}>Hide modal shape view</Button></div>
      <label className="block">Exact node<select aria-label="Modal probe node" className="w-full rounded border bg-background p-1" value={node} onChange={e => setChosen({ result: overview.result_id, mode, node: e.target.value })}>{geometry.nodes.map(n => <option key={n.id} value={n.id}>{n.id}{n.generatedForMember ? ` / rigid face for ${n.generatedForMember}` : ''}</option>)}</select></label>
      <Button size="sm" variant="outline" disabled={loading || !node} onClick={() => v.probeNode(node)}>Read authorized modal probe</Button>
      {v.probe && <><p className="break-all">{geometry.nodes.find(n => n.id === v.probe?.[0]?.node_id)?.analysisId} / input {geometry.nodes.find(n => n.id === v.probe?.[0]?.node_id)?.sourceId}</p><table aria-label="Exact modal probe" className="w-full text-left"><thead><tr><th>Node / DOF</th><th>Normalized float64 amplitude</th><th>Unit</th></tr></thead><tbody>{v.probe.map(row => <tr key={row.index}><td>{row.node_id} / {row.dof}</td><td>{row.amplitude.toPrecision(17)}</td><td>{row.unit}</td></tr>)}</tbody></table></>}
    </>}
  </fieldset>;
}
