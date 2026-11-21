import { spectrumPeakColor, type SpectrumMap } from '@/lib/backend/spectrumMap';

export function SpectrumPeakLayer({ scene, points, probe, onProbe, oldResult }: {
  scene: SpectrumMap; points: { index: number; x: number; y: number }[];
  probe: string | null; onProbe?: (id: string) => void; oldResult: boolean;
}) {
  return <>
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-label="Frozen statistical peak geometry" data-job-id={scene.jobId} data-revision-id={scene.revisionId} data-geometry-hash={scene.geometryHash} data-deformed="false">
      {points.map(p => {
        const node = scene.nodes[p.index];
        return <button key={node.id} type="button" aria-label={`Probe statistical peak ${node.id} ${scene.component}`} disabled={!node.row} className="pointer-events-auto absolute h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-black" style={{ left: p.x, top: p.y, backgroundColor: spectrumPeakColor(node.row?.peak ?? null, scene.maximum), borderColor: probe === node.id ? '#000' : '#fff' }} data-node-id={node.id} data-analysis-id={node.analysisId} data-source-id={node.sourceId} data-origin={node.position.join(',')} data-peak={node.row?.peak} onClick={() => onProbe?.(node.id)} title={`${node.id} / ${scene.component}: ${node.row ? node.row.peak.toPrecision(17) + ' m' : 'unavailable'}`}/>;
      })}
    </div>
    <div aria-label="Statistical peak map legend" className="pointer-events-none absolute bottom-3 left-3 max-w-[90%] rounded border bg-white/95 p-2 text-[10px] text-slate-800">
      <p>Statistical peak map{oldResult ? ' / older revision' : ''} · {scene.component} · m</p>
      <p>Unsigned scalar peaks · non simultaneous components · undeformed frozen mesh</p>
      <p>Nodal samples only · no interpolation · gray = unavailable</p>
      <p>Blue 0 → orange {scene.maximum.toPrecision(17)} m</p>
      <p>{scene.settings.modal_combination} / {scene.settings.direction_combination} · minimum mass ratio {scene.settings.minimum_mass_ratio}</p>
      {scene.settings.excitations.map((e, i) => <p key={e.direction}>{e.direction}: mass ratio {scene.massRatios[i].toPrecision(17)} · scale {e.scale_m_s2} m/s² · damping {e.function.damping} · extrapolation {e.extrapolation}</p>)}
      {scene.warnings.map((warning, i) => <p key={i}>{warning}</p>)}
      <p className="break-all">Spectrum {scene.jobId} / revision {scene.revisionId}</p>
    </div>
  </>;
}
