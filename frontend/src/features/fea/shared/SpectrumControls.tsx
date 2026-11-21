import { useState } from 'react';
import type { SpectrumComponent } from '@/lib/backend/spectrumMap';
import { SpectrumCSVControls } from './SpectrumCSVControls';
import { Button } from '@/components/ui/button';
import type { ModalInput, SpectrumSettings } from '@/lib/backend/contracts';
import { parseSpectrum } from '@/lib/backend/spectrumView';
import { emptySpectrumDraft, readSpectrumDraft, saveSpectrumDraft, type SpectrumDraft } from '@/lib/backend/spectrumSession';
import { canonical } from './modalView';
import type { FEAAnalysis } from './useFEAAnalysis';

export function SpectrumCurve({ settings }: { settings: SpectrumSettings }) {
  return <div>{settings.excitations.map(e => {
    const points = e.function.points, xmax = points[points.length - 1][0] || 1, ymax = Math.max(...points.map(p => p[1])) || 1;
    return <figure key={e.direction}><figcaption>{e.direction}: period (s) / dimensionless pseudo acceleration; damping {e.function.damping}, scale {e.scale_m_s2} m/s²</figcaption>
      <svg viewBox="0 0 320 160" role="img" aria-label={`${e.direction} spectrum curve`} className="w-full"><path d="M25 10V140H310" fill="none" stroke="currentColor"/><polyline points={points.map(([x, y]) => `${25 + x / xmax * 280},${140 - y / ymax * 120}`).join(' ')} fill="none" stroke="#2563eb" strokeWidth="2"/><text x="25" y="156" fontSize="10">0</text><text x="250" y="156" fontSize="10">{xmax} s</text><text x="28" y="12" fontSize="10">{ymax}</text></svg>
    </figure>;
  })}</div>;
}

function ScopedSpectrumControls({ analysis: a, input, definitions = [] }: { analysis: FEAAnalysis; input?: ModalInput; definitions?: SpectrumSettings[] }) {
  const s = a.spectrum;
  const [definitionId, setDefinitionId] = useState('');
  const saved = definitions.find(s => s.id === definitionId) ?? definitions[0];
  const [initial] = useState(() => {
    try { return { draft: readSpectrumDraft(localStorage, s.scope), error: '' }; }
    catch { return { draft: emptySpectrumDraft(), error: 'SPECTRUM_DRAFT_STORAGE_UNAVAILABLE' }; }
  });
  const [draft, setDraft] = useState(initial.draft), [localError, setLocalError] = useState(initial.error);
  const { text, wall, memory, jobId } = draft;
  function editDraft(patch: Partial<SpectrumDraft>) {
    const next = { ...draft, ...patch }; setDraft(next);
    try { saveSpectrumDraft(localStorage, s.scope, next); setLocalError(''); }
    catch { setLocalError('SPECTRUM_DRAFT_STORAGE_UNAVAILABLE'); }
  }
  let settings: SpectrumSettings | null = null, diagnostic = '';
  try { if (text) settings = parseSpectrum(text); } catch (error) { diagnostic = error instanceof Error ? error.message : 'SPECTRUM_INPUT_INVALID'; }
  const reviewed = !!settings && !!input && !!s.query && !!s.review && canonical(s.review.settings) === canonical(settings) && canonical(s.query.modal.input) === canonical(input) && !a.dirty && !a.oldResult;
  const [mapComponent, setMapComponent] = useState<SpectrumComponent>('UY');
  const disabled = s.busy || a.busy, page = s.page, job = s.status?.job;
  function change(value: string) { s.invalidate(); editDraft({ text: value }); }
  async function importFile(file?: File) {
    if (!file) return;
    try { if (file.size > 1048576) throw new Error('SPECTRUM_INPUT_TOO_LARGE'); const value = await file.text(); parseSpectrum(value); change(value); }
    catch (error) { setLocalError(error instanceof Error ? error.message : 'SPECTRUM_IMPORT_FAILED'); }
  }
  function download() {
    if (!settings) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(settings, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a'); link.href = url; link.download = `${settings.id}.spectrum.json`; link.click(); URL.revokeObjectURL(url);
  }
  return <fieldset aria-label="Response spectrum workflow" className="min-w-0 space-y-2 rounded border p-2"><legend>Response spectrum · selected modal result</legend>
    <p className="break-all">Parent {a.modalOverview?.result_id}. Select a saved modal job in analysis history to change the parent. Submission requires the current saved revision, mass, mesh and implementation.</p>
    <p>Edit or import SpectrumSettings JSON: id, excitations (direction UX/UY/UZ, function with id, kind response_spectrum, damping ratio and points [period seconds, dimensionless pseudo acceleration], scale_m_s2 and extrapolation reject/constant), modal_combination SRSS/CQC, direction_combination SRSS/ABS, minimum_mass_ratio and insufficient_mass reject/warn. Enter project parameters explicitly.</p>
    <p>Draft inputs are saved in this browser for this account, project and modal parent. Reviews must be checked again after reload. Pending requests retain their original parameters until recovered.</p>
    <p>Acceleration = ordinate × scale_m_s2, applied once. Linear interpolation in period. Constant extrapolation must be explicitly selected.</p>
    {!!definitions.length && <><label className="block">Project spectrum to load<select aria-label="Project spectrum to load" className="w-full rounded border bg-background" value={saved?.id ?? ''} onChange={e => setDefinitionId(e.target.value)}>{definitions.map(s => <option key={s.id} value={s.id}>{s.id}</option>)}</select></label><Button size="sm" variant="outline" disabled={disabled || !saved} onClick={() => change(JSON.stringify(saved, null, 2))}>Load project spectrum into request</Button></>}
    <label className="block">Spectrum settings JSON<textarea aria-label="Spectrum settings JSON" className="h-48 w-full rounded border bg-background p-1 font-mono" value={text} maxLength={1048576} onChange={e => change(e.target.value)}/></label>
    <label className="block">Import spectrum JSON<input aria-label="Import spectrum JSON" type="file" accept=".json,application/json" onChange={e => { void importFile(e.target.files?.[0]); e.target.value = ''; }}/></label>
    <Button size="sm" variant="outline" disabled={!settings} onClick={download}>Save spectrum settings JSON</Button>
    {(diagnostic || localError || s.error) && <p role="alert">{diagnostic || localError || s.error}</p>}
    {settings && <SpectrumCurve settings={settings}/>}
    <Button size="sm" disabled={disabled || !settings || !input || !a.revision || a.dirty || a.oldResult} onClick={() => s.reviewInput(text, input, a.dirty)}>Review spectrum dependency</Button>
    {s.review && <div aria-label="Spectrum dependency review" className="break-all"><p>Revision {s.review.context.revision_id} / Modal plan {s.review.context.plan_id}</p><p>Raw checksum {s.review.raw_checksum} / Review {s.review.review_hash}</p><p>Compiled {s.review.context.provenance.compiled_hash} / Mesh {s.review.context.provenance.mesh?.mesh_hash ?? 'none'} / Implementation {s.review.context.provenance.implementation_hash}</p>{s.review.warnings.map((w, i) => <p role="status" key={i}>{w}</p>)}</div>}
    <label className="block">Spectrum wall budget (seconds, 1–120)<input aria-label="Spectrum wall budget" className="w-full rounded border bg-background" type="number" value={wall} min={1} max={120} onChange={e => editDraft({ wall: e.target.value })}/></label>
    <label className="block">Spectrum memory budget (MiB, 32–2048)<input aria-label="Spectrum memory budget" className="w-full rounded border bg-background" type="number" value={memory} min={32} max={2048} onChange={e => editDraft({ memory: e.target.value })}/></label>
    <Button size="sm" disabled={disabled || !reviewed || !wall || !memory || !!job || (!!s.pending && !s.pending.jobId && !s.pending.rejected)} onClick={() => s.submit(Number(wall), Number(memory))}>Submit reviewed spectrum</Button>
    {s.pending && !s.pending.jobId && !s.pending.rejected && <Button size="sm" disabled={disabled} onClick={s.recover}>Recover pending spectrum submission</Button>}
    <label className="block">Saved spectrum job ID<input aria-label="Saved spectrum job ID" className="w-full rounded border bg-background" value={jobId} onChange={e => editDraft({ jobId: e.target.value })}/></label>
    <Button size="sm" variant="outline" disabled={disabled || !(jobId || job || s.pending?.jobId)} onClick={() => s.refresh(jobId || job?.job_id || s.pending!.jobId!)}>Refresh spectrum status</Button>
    <p role="status">{s.busy ? 'Spectrum request in progress' : job ? `Spectrum ${job.state} / ${job.phase ?? ''}` : 'Review a spectrum or reopen a saved spectrum job.'}</p>
    {job && <><p className="break-all">Spectrum job {job.job_id} · {job.error_code}</p>{!['succeeded', 'failed', 'cancelled'].includes(job.state) && <Button size="sm" variant="outline" disabled={disabled} onClick={s.cancelJob}>Cancel spectrum job</Button>}<Button size="sm" disabled={disabled || job.state !== 'succeeded'} onClick={() => s.peaks(0)}>Read statistical peak table</Button><Button size="sm" variant="outline" disabled={disabled || job.state !== 'succeeded'} onClick={s.download}>Download spectrum JSON</Button></>}
    {s.status?.job.state === 'succeeded' && s.status.output && <SpectrumCSVControls source={s.status}/>}
    {job?.state === 'succeeded' && <section aria-label="Statistical peak map controls" className="space-y-2 rounded border p-2">
      <label className="block">Peak map component<select aria-label="Peak map component" className="w-full rounded border bg-background" disabled={disabled} value={mapComponent} onChange={event => { s.hideMap(); setMapComponent(event.target.value as SpectrumComponent); }}><option>UX</option><option>UY</option><option>UZ</option></select></label>
      <p>Unsigned nodal translation peaks on the frozen undeformed mesh. Nodal samples only; no interpolation. Components are non simultaneous.</p>
      <Button size="sm" disabled={disabled} onClick={() => { a.modalViewer.hide(); a.viewer.hide(); void s.loadMap(mapComponent); }}>Load statistical peak map</Button>
      <Button size="sm" variant="outline" disabled={!s.map && !s.busy} onClick={s.hideMap}>Hide statistical peak map</Button>
      {s.map && <p>Map {s.map.component} · 0 to {s.map.maximum.toPrecision(17)} m · {s.map.nodes.filter(n => n.row).length} mapped nodes</p>}
      {s.mapProbe && <p aria-label="Statistical peak probe">{s.mapProbe.channel.entity_id} / {s.mapProbe.channel.component}: {s.mapProbe.peak.toPrecision(17)} {s.mapProbe.channel.unit}{s.mapProbe.directional_peaks.map((v, i) => ` · ${s.status!.source.query.settings.excitations[i].direction} ${v.toPrecision(17)}`)}</p>}
    </section>}
    {page && <><p>Unsigned statistical scalar peaks. Components are non simultaneous; these values do not define an equilibrium vector or a deformed shape. Drift uses modal differences before combination.</p><p>Modal {page.settings.modal_combination} / Directions {page.settings.direction_combination}; minimum mass ratio {page.settings.minimum_mass_ratio} / {page.settings.insufficient_mass}</p><p className="break-all">Artifact {page.artifact_checksum}</p>{page.settings.excitations.map((e, i) => <p key={e.direction}>{e.direction}: mass ratio {page.direction_mass_ratios[i].toPrecision(17)}, damping {e.function.damping}, scale {e.scale_m_s2} m/s², extrapolation {e.extrapolation}</p>)}{page.warnings.map((w, i) => <p role="status" key={i}>{w}</p>)}<div className="w-full min-w-0 overflow-x-auto"><table aria-label="Spectrum statistical peaks" className="min-w-[40rem] text-left"><thead><tr><th>Source / compiled ID</th><th>Field / component</th><th>Combined peak</th><th>Unit</th>{page.settings.excitations.map(e => <th key={e.direction}>{e.direction} peak</th>)}</tr></thead><tbody>{page.rows.map(r => <tr key={r.index}><td>{r.channel.entity_id} / {r.channel.analysis_entity_id ?? 'unavailable'}</td><td>{r.channel.field} / {r.channel.component}</td><td>{r.peak.toPrecision(17)}</td><td>{r.channel.unit}</td>{r.directional_peaks.map((v, i) => <td key={i}>{v.toPrecision(17)}</td>)}</tr>)}</tbody></table></div>{page.next_offset !== null && <Button size="sm" variant="outline" disabled={disabled} onClick={() => s.peaks(page.next_offset!)}>Next spectrum peak page</Button>}</>}
  </fieldset>;
}

export function SpectrumControls(props: { analysis: FEAAnalysis; input?: ModalInput; definitions?: SpectrumSettings[] }) {
  return <ScopedSpectrumControls key={props.analysis.spectrum.scope} {...props}/>;
}
