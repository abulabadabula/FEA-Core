// Earthquake tab (E): NZS 1170.5 equivalent static method, seismic weight schedule,
// base shear, and seismic parts and components.

import { FieldGrid, NumCell, SelCell, f } from '../../sheetCells';
import { SpectrumChart } from './LoadDiagrams';
import { LINE_DEFS, LINE_GROUPS, type Basis } from './nzsCalc';
import { STRUCTURE_TYPES, SUBSOIL_CLASSES, Z_PRESETS } from './nzsTables';
import { DataTable, Panel, calcField, numField, type TabProps } from './ui';

const UNITS: Record<Basis, string> = {
  Area: 'm2 x kPa', 'Len x Ht': 'm x m x kPa', Length: 'm x kN/m', Number: 'no. x kN', 'Lump sum': 'kN',
};

export default function SeismicTab({ state, set, setComp, setLine, result }: TabProps) {
  const nf = (k: Parameters<typeof numField>[2], label: string, title?: string, ph?: string) =>
    numField(state, set, k, label, title, ph);
  const q = result?.seismic;
  const preset = Z_PRESETS.find((p) => String(p.z) === state.Z.trim())?.name ?? 'Custom';

  return (
    <>
      <div className="nl-top">
        <div className="sx-stack">
          <Panel
            title="1  Site and structure"
            note="Z quick pick sets Z for the listed towns only; confirm Z against NZS 1170.5 Table 3.3 (and B1/VM1 for Canterbury). Blank T1 uses T1 = 1.25 kt hn^0.75."
          >
            <FieldGrid
              fields={[
                { label: 'Subsoil class', cell: <SelCell value={state.subsoil} options={[...SUBSOIL_CLASSES]} onChange={(v) => set({ subsoil: v })} /> },
                nf('Z', 'Hazard factor Z'),
                {
                  label: 'Z quick pick',
                  cell: (
                    <SelCell
                      value={preset}
                      options={['Custom', ...Z_PRESETS.map((p) => p.name)]}
                      onChange={(v) => { const p = Z_PRESETS.find((x) => x.name === v); if (p) set({ Z: String(p.z) }); }}
                    />
                  ),
                },
                nf('dist', 'Distance to fault D (km)', '99 = beyond 20 km'),
                nf('mu', 'Ductility mu'),
                { label: 'Structure type', cell: <SelCell value={state.structure} options={STRUCTURE_TYPES.map((s) => s.name)} onChange={(v) => set({ structure: v })} /> },
                nf('t1Ov', 'T1 override (s)', 'Blank uses the approximate period', q ? f(q.t1Approx) : undefined),
                nf('wallHt', 'Wall height used (m)', 'For the weight schedule, blank = h', f(Number(state.h))),
              ]}
            />
          </Panel>
        </div>
        <Panel title="Design spectrum" aside="ULS">
          {q ? <SpectrumChart seismic={q} /> : <p className="sx-note sx-error">Fix the inputs to see the chart.</p>}
        </Panel>
      </div>

      {q && (
        <>
          <div className="bf-two">
            <Panel title="2  Site parameters">
              <FieldGrid
                fields={[
                  calcField('Ru (ULS)', f(q.ru)),
                  calcField('Rs (SLS1)', f(q.rs)),
                  calcField('Z.Ru', f(q.zRu), 'Capped at 0.7'),
                  calcField('Z.Rs', f(q.zRs)),
                  calcField('Ch(0)', f(q.ch0)),
                  calcField('kt', f(q.kt)),
                  calcField('T1 approx (s)', f(q.t1Approx)),
                  calcField('T1 adopted (s)', f(q.t1)),
                ]}
              />
            </Panel>
            <Panel title="3  Design coefficients Cd(T1)">
              <DataTable
                head={['Quantity', 'ULS', 'SLS1']}
                rows={[
                  ['Return period factor R', q.uls.R, q.sls?.R ?? null],
                  ['Spectral shape Ch(T1)', q.uls.ch, q.sls?.ch ?? null],
                  ['Near-fault N(T,D)', q.uls.n, q.sls?.n ?? null],
                  ['C(T1) = Ch.Z.R.N', q.uls.c, q.sls?.c ?? null],
                  ['Ductility mu', q.uls.mu, q.sls?.mu ?? null],
                  ['k_mu', q.uls.kmu, q.sls?.kmu ?? null],
                  ['Sp', q.uls.sp, q.sls?.sp ?? null],
                  ['Cd(T1) = C.Sp/k_mu', q.uls.cd, q.sls?.cd ?? null],
                  ['Minimum Cd', q.uls.cdMin, q.sls?.cdMin ?? null],
                  ['Design Cd', q.uls.cdDesign, q.sls?.cdDesign ?? null],
                ]}
              />
            </Panel>
          </div>

          <Panel
            className="bf-full"
            title="4  Seismic weight schedule"
            note="Blank cells use the default shown in grey (linked to roof area, G, wall weight or perimeter). Weight = quantity x height x unit weight x trib. factor when Incl. is Y."
          >
            <div className="sx-scroll">
              <table className="sx-table bf-table nl-wide-name nl-table-sel">
                <thead>
                  <tr>
                    <th className="sx-rownum">No.</th><th>Item</th><th>Group</th><th>Basis</th>
                    <th className="sx-num">Quantity</th><th className="sx-num">Height (m)</th>
                    <th className="sx-num">Unit weight</th><th className="sx-num">Trib.</th><th>Incl.</th>
                    <th className="sx-num">Weight (kN)</th><th>Units</th><th>Note</th>
                  </tr>
                </thead>
                <tbody>
                  {LINE_DEFS.map((d, i) => {
                    const l = state.lines[i];
                    const r = q.lines[i];
                    return (
                      <tr key={i}>
                        <td className="sx-rownum">{i + 1}</td>
                        <td className="bf-label">{d.name}</td>
                        <td className="bf-label">{d.group}</td>
                        <td className="bf-label">{d.basis}</td>
                        <NumCell value={l.qty} placeholder={f(r.qty)} onChange={(v) => setLine(i, { qty: v })} />
                        {d.basis === 'Len x Ht'
                          ? <NumCell value={l.height} placeholder={r.height === null ? '' : f(r.height)} onChange={(v) => setLine(i, { height: v })} />
                          : <td className="bf-label">-</td>}
                        {d.basis === 'Lump sum'
                          ? <td className="bf-label">-</td>
                          : <NumCell value={l.unit} placeholder={f(r.unit)} onChange={(v) => setLine(i, { unit: v })} />}
                        <NumCell value={l.trib} onChange={(v) => setLine(i, { trib: v })} />
                        <SelCell value={l.incl} options={['Y', 'N']} onChange={(v) => setLine(i, { incl: v as 'Y' | 'N' })} />
                        <td className="bf-calc">{f(r.weight)}</td>
                        <td className="bf-label">{UNITS[d.basis]}</td>
                        <td className="bf-label bf-note">{d.note}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <DataTable
              head={['Group', 'Weight (kN)', 'Share']}
              rows={[
                ...LINE_GROUPS.map((g) => {
                  const r = q.groups.find((x) => x.group === g);
                  return [g, r?.weight ?? 0, r ? `${(r.share * 100).toFixed(1)} %` : '-'];
                }),
                ['Total seismic weight Wt', q.wt, '100 %'],
              ]}
            />
            {q.scheduleCheck !== 'OK' && <p className="sx-note sx-error">{q.scheduleCheck}</p>}
          </Panel>

          <div className="bf-two">
            <Panel title="5  Base shear and drift">
              <DataTable
                head={['Quantity', 'ULS', 'SLS1', 'Unit']}
                rows={[
                  ['Base shear V = Cd.Wt', q.vUls, q.vSls, 'kN'],
                  ['Top force Ft = 0.08 V (T1 > 0.4 s)', q.ft, null, 'kN'],
                  ['Eccentricity 0.1b (perp. to L)', q.eccPerpL, null, 'm'],
                  ['Eccentricity 0.1b (perp. to B)', q.eccPerpB, null, 'm'],
                  ['Drift limit (2.5 % ULS, 1 % SLS)', q.driftUls, q.driftSls, 'mm'],
                ]}
              />
            </Panel>
            <Panel title="6  Earthquake or wind?">
              <DataTable
                head={['Quantity', 'kN']}
                rows={[['Earthquake V (ULS)', q.vUls], ['Wind F (ULS, governing case)', q.windForce]]}
              />
              <p className="sx-note">Governing lateral action: <b>{q.governing}</b>.</p>
            </Panel>
          </div>

          <Panel
            className="bf-full"
            title="7  Seismic parts and components (NZS 1170.5 Section 8)"
            note={`C(0) = Ch(0).Z.Ru = ${f(q.c0)}. CHi from the height of attachment, Ci(Tp) from the part period, Cph from the part ductility. Cp.Cph.Rp is capped at 3.6.`}
          >
            <div className="sx-scroll">
              <table className="sx-table bf-table nl-table-sel">
                <thead>
                  <tr>
                    <th>Part</th><th>Check</th><th className="sx-num">hi (m)</th><th className="sx-num">Tp (s)</th>
                    <th className="sx-num">mu_p</th><th className="sx-num">Rp</th>
                    <th className="sx-num">Wp (kN)</th><th className="sx-num">CHi</th><th className="sx-num">Ci(Tp)</th>
                    <th className="sx-num">Cph</th><th className="sx-num">Cp(Tp)</th><th className="sx-num">Cp.Cph.Rp</th>
                    <th className="sx-num">Fph (kN)</th><th className="sx-num">Pressure (kPa)</th>
                  </tr>
                </thead>
                <tbody>
                  {q.parts.map((p, i) => (
                    <tr key={i}>
                      <td className="bf-label">{p.name}</td>
                      <SelCell value={state.comps[i].seismic} options={['Y', 'N']} onChange={(v) => setComp(i, { seismic: v as 'Y' | 'N' })} />
                      <NumCell value={state.comps[i].hi} placeholder={f(p.hi)} onChange={(v) => setComp(i, { hi: v })} />
                      <NumCell value={state.comps[i].tp} onChange={(v) => setComp(i, { tp: v })} />
                      <NumCell value={state.comps[i].mup} onChange={(v) => setComp(i, { mup: v })} />
                      <NumCell value={state.comps[i].rp} onChange={(v) => setComp(i, { rp: v })} />
                      <td className="bf-calc">{f(p.wp)}</td>
                      <td className="bf-calc">{f(p.chi)}</td>
                      <td className="bf-calc">{f(p.ci)}</td>
                      <td className="bf-calc">{f(p.cph)}</td>
                      <td className="bf-calc">{f(p.cp)}</td>
                      <td className="bf-calc">{f(p.cpCphRp)}</td>
                      <td className="bf-calc">{f(p.fph)}</td>
                      <td className="bf-calc">{f(p.pressure)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </>
  );
}
