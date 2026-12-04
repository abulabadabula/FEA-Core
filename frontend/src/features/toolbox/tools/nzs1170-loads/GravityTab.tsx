// Gravity tab: dead (G) and imposed (Q) actions, wall panel weight and the register of
// building components shared by the wind, snow and seismic-parts checks.

import { FieldGrid, NumCell, SelCell, f } from '../../sheetCells';
import { Panel, TextCell, calcField, numField, DataTable, type TabProps } from './ui';

export default function GravityTab({ state, set, setComp, result }: TabProps) {
  const nf = (k: Parameters<typeof numField>[2], label: string, title?: string, ph?: string) =>
    numField(state, set, k, label, title, ph);
  const g = result?.gravity;

  return (
    <>
      <div className="nl-top">
        <Panel title="1  Roof and wall loads" note="Roof Q = 0.25 kPa for other roofs (AS/NZS 1170.1 Table 3.3), with a separate 1.1 kN concentrated action. Wall self-weight w = t x density.">
          <FieldGrid
            fields={[
              nf('G', 'Roof dead load G (kPa)', 'Cladding, purlins, services'),
              nf('Q', 'Roof imposed Q (kPa)'),
              nf('rhoC', 'Concrete density (kN/m3)'),
              nf('tPanel', 'Panel thickness (mm)'),
              nf('hPanel', 'Panel height (m)'),
              nf('lPanel', 'Panel length (m)'),
              calcField('Wall weight w (kPa)', f(g?.wallWeight)),
              calcField('Panel area (m2)', f(g?.panelArea)),
              calcField('Roof plan area (m2)', f(g?.roofArea)),
              calcField('Perimeter (m)', f(g?.perimeter)),
            ]}
          />
        </Panel>
        <Panel title="Loads on the roof" aside="unfactored">
          <DataTable
            head={['Action', 'kPa', 'kN']}
            rows={[
              ['Dead G', Number(state.G) || 0, g ? (Number(state.G) || 0) * g.roofArea : null],
              ['Imposed Q', Number(state.Q) || 0, g ? (Number(state.Q) || 0) * g.roofArea : null],
              ['Concentrated Q', null, 1.1],
            ]}
          />
        </Panel>
      </div>

      <Panel
        className="bf-full"
        title="2  Building components register"
        note="Blank area or weight uses the default shown in grey (wall panel area and wall weight on rows 1-2). Spacing gives line loads for members such as girts and purlins. Wind, snow and earthquake tabs add their own inputs for these rows."
      >
        <div className="sx-scroll">
          <table className="sx-table bf-table nl-wide-name nl-table-sel">
            <thead>
              <tr>
                <th className="sx-rownum">No.</th><th>Component</th><th>Surface</th>
                <th className="sx-num">Trib. area A (m2)</th><th className="sx-num">Weight w (kPa)</th>
                <th className="sx-num">Spacing (m)</th><th className="sx-num">W = A.w (kN)</th>
                <th className="sx-num">G line (kN/m)</th><th className="sx-num">Q line (kN/m)</th>
              </tr>
            </thead>
            <tbody>
              {state.comps.map((c, i) => {
                const r = g?.rows[i];
                return (
                  <tr key={i}>
                    <td className="sx-rownum">{i + 1}</td>
                    <TextCell value={c.name} onChange={(v) => setComp(i, { name: v })} />
                    <SelCell value={c.surface} options={['Wall', 'Roof']} onChange={(v) => setComp(i, { surface: v as 'Wall' | 'Roof' })} />
                    <NumCell value={c.area} placeholder={r ? f(r.area) : ''} onChange={(v) => setComp(i, { area: v })} />
                    <NumCell value={c.weight} placeholder={r ? f(r.weightKpa) : ''} onChange={(v) => setComp(i, { weight: v })} />
                    <NumCell value={c.spacing} onChange={(v) => setComp(i, { spacing: v })} />
                    <td className="bf-calc">{f(r?.weight)}</td>
                    <td className="bf-calc">{f(r?.lineG)}</td>
                    <td className="bf-calc">{f(r?.lineQ)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}
