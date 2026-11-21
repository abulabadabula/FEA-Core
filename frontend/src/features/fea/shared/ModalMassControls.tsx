import { useState } from 'react';
import { Button } from '@/components/ui/button';
import type { FEAAnalysis } from './useFEAAnalysis';
import type { CanonicalModel, MassContribution, ModalInput, ModalViewGeometry } from '@/lib/backend/contracts';

export function MassTraceTable({ rows, model }: { rows: (MassContribution & { original_source_id?: string | null })[]; model?: CanonicalModel }) {
  return <div className="max-h-64 overflow-auto"><table aria-label="Frozen mass contributions" className="min-w-[40rem] text-left"><thead><tr><th>Origin</th><th>Source</th><th>Target / original source</th><th>Mass kg</th><th>Distribution</th><th>Frozen material / density kg/m3</th></tr></thead><tbody>{rows.map((r, i) => {
    const element = r.origin === 'density' ? model?.elements.find(e => e.id === (r.original_source_id ?? r.source_id)) : undefined;
    const section = element ? model?.sections.find(s => s.id === element.section_id) : undefined;
    const material = section ? model?.materials.find(m => m.id === section.material_id) : undefined;
    return <tr key={i} className="border-t"><td>{r.origin}</td><td>{r.source_id}</td><td>{r.target_id} / {r.original_source_id ?? 'no FE parent mapping'}</td><td>{r.mass_kg.toPrecision(17)}</td><td>{r.distribution}</td><td>{material ? `${material.id} / ${material.mass_density ?? 'not stored'}` : 'n/a'}</td></tr>;
  })}</tbody></table></div>;
}
export function PlanMassTrace({ rows, model, geometry }: { rows: MassContribution[]; model?: CanonicalModel; geometry?: ModalViewGeometry | null }) {
  const [offset, setOffset] = useState(0);
  const parents = new Map(geometry?.elements.map(e => [e.input_id, e.source_id]) ?? []);
  return <details><summary>Review frozen mass contributions ({rows.length})</summary><p>Physical mass trace in kg. Directional represented, accessible and captured masses are reported separately after analysis.</p><MassTraceTable model={model} rows={rows.slice(offset, offset + 50).map(r => ({ ...r, original_source_id: parents.get(r.target_id) ?? parents.get(r.source_id) }))}/><p>{offset + 1}–{Math.min(offset + 50, rows.length)} of {rows.length}</p><Button size="sm" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous planned mass contributions</Button><Button size="sm" disabled={offset + 50 >= rows.length} onClick={() => setOffset(offset + 50)}>Next planned mass contributions</Button></details>;
}
export function ModalMassControls({ analysis: a, input }: { analysis: FEAAnalysis; input?: ModalInput }) {
  const m = a.modalMass, c = m.context, page = m.page, loading = m.status === 'loading';
  return <fieldset aria-label="Frozen modal mass and reference" className="space-y-2 rounded border p-2"><legend>Frozen mass trace and modal reference</legend>
    <p>Read the selected result's frozen mass sources and parameters. An older result remains available for inspection; verification for the current revision requires matching parameters.</p>
    <div className="flex flex-wrap gap-2"><Button size="sm" disabled={loading || a.busy} onClick={m.read}>Read frozen modal context</Button>{loading && <Button size="sm" variant="outline" onClick={m.cancel}>Cancel modal mass read</Button>}</div>
    <p role="status">Modal mass read: {m.status}</p>{m.error && <p role="alert">{m.error}</p>}
    {c && !c.mass && <p>Legacy result: no frozen mass trace or dependency hashes were stored. They cannot be reconstructed by this read.</p>}
    {c?.mass && <>
      <p>Frozen sources: density {c.provenance.summary.mass_definition.element_self_mass ? 'enabled' : 'disabled'}; nodal {c.provenance.summary.mass_definition.nodal?.length ?? 0}; load patterns {c.provenance.summary.mass_definition.load_patterns?.map(p => `${p.pattern_id} / factor ${p.factor}`).join(', ') || 'none'}.</p>
      {!!c.provenance.summary.mass_definition.load_patterns?.length && <p>Global projection {c.provenance.summary.mass_definition.projection?.join(', ')} / gravity {c.provenance.summary.mass_definition.gravity_m_s2} m/s2</p>}

      <p className="break-all">Frozen mass hash {c.mass.mass_hash}</p><p className="break-all">Modal dependency hash {c.mass.dependency_hash}</p>
      <p>Coverage: {c.mass.coverage ? `${c.mass.coverage.status} / ${c.mass.coverage.policy.insufficient} / minimum ${c.mass.coverage.policy.minimum_ratio}` : 'no criterion configured'}</p>
      {c.mass.coverage?.status === 'insufficient' && <p role="status" className="text-amber-800">Coverage warning: at least one selected direction is insufficient or unavailable.</p>}
      {c.mass.coverage && <ul>{c.mass.coverage.directions.map(d => <li key={d.direction}>{d.direction}: {d.status} / {d.accessible_ratio == null ? 'unavailable' : d.accessible_ratio.toPrecision(17)}</li>)}</ul>}
      <p>Trace records {c.mass.contribution_count}</p><Button size="sm" variant="outline" disabled={loading} onClick={() => m.pageAt(0)}>Read mass contributions</Button>
      <Button size="sm" variant="outline" disabled={loading || a.busy || a.dirty || a.oldResult || !input || !a.revision} onClick={() => m.verify(a.revision, input, a.dirty)}>Verify modal reference for current revision</Button>
      {m.verified && input && !a.dirty && !a.oldResult && <div aria-label="Verified frozen modal reference" className="break-all"><p>Authorized frozen reference: {c.result_id}</p><p>Revision {c.revision_id} / Plan {c.plan_id} / Attempt {c.attempt_id}</p><p>Compiled {c.provenance.compiled_hash} / Mesh {c.provenance.mesh?.mesh_hash ?? 'none'} / Implementation {c.provenance.implementation_hash}</p><p>Identity and parameters verified by a fresh read. Coverage warnings remain part of the reference. Spectrum/time-history execution is a separate workflow.</p></div>}
    </>}
    {page && <><MassTraceTable rows={page.rows} model={a.jobRevision?.metadata.revision_id === page.context.revision_id && a.jobRevision.metadata.content_hash === page.context.provenance.revision_hash ? a.jobRevision.canonical_model : undefined}/><p>Showing {page.rows[0]?.index ?? 0}–{page.rows[page.rows.length - 1]?.index ?? 0} of {page.context.mass?.contribution_count}</p><Button size="sm" disabled={loading || !page.rows[0]?.index} onClick={() => m.pageAt(Math.max(0, page.rows[0].index - 100))}>Previous mass contributions</Button><Button size="sm" disabled={loading || page.next_offset == null} onClick={() => m.pageAt(page.next_offset!)}>Next mass contributions</Button></>}
  </fieldset>;
}
