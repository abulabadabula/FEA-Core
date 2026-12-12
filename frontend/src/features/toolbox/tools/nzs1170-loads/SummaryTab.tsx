// Summary tab: the headline design actions from every load case, plus the model validity checks.

import { f } from '../../sheetCells';
import { useToolCheckControls } from '../../ToolCheckToolbar';
import { DataTable, Panel, okClass, type TabProps } from './ui';

export default function SummaryTab({ result, state }: TabProps) {
  const check = useToolCheckControls();
  const checkTitle = check ? check.targetReference || check.projectName : state.project;
  if (!result) return <p className="sx-note sx-error">Fix the inputs to see the summary.</p>;
  const { criteria: c, wind: w, snow: s, seismic: q, gravity: g, combos: k } = result;

  return (
    <>
      <div className="bf-two">
        <Panel title="1  Design criteria" aside={checkTitle}>
          <DataTable
            head={['Item', 'Value']}
            rows={[
              ['Importance level / life', `IL${state.il}, ${c.lifeCategory}`],
              ['Wind ULS / SLS', `${c.windUlsText} / ${c.windSlsText}`],
              ['Snow ULS', c.snowText],
              ['Earthquake', c.eqText],
              ['Building h, L x B', `${f(Number(state.h))} m, ${f(Number(state.L))} x ${f(Number(state.B))} m`],
            ]}
          />
        </Panel>
        <Panel title="2  Gravity">
          <DataTable
            head={['Quantity', 'Value', 'Unit']}
            rows={[
              ['Roof dead load G', Number(state.G), 'kPa'],
              ['Roof imposed load Q', Number(state.Q), 'kPa'],
              ['Wall panel weight', g.wallWeight, 'kPa'],
              ['Governing downward roof action', k.roofDown, 'kPa'],
              ['Uplift 0.9G + Wu', k.roofUplift, 'kPa'],
            ]}
          />
        </Panel>
      </div>

      <div className="bf-two">
        <Panel title="3  Wind (AS/NZS 1170.2)">
          <DataTable
            head={['Quantity', 'ULS', 'SLS', 'Unit']}
            rows={[
              ['Regional speed VR', w.vrUls, w.vrSls, 'm/s'],
              ['Design speed Vdes,theta', w.vdesUls, w.vdesSls, 'm/s'],
              ['Dynamic pressure q', w.qUls, w.qSls, 'kPa'],
              ['Net lateral force (governing case)', w.forceUls, w.forceSls, 'kN'],
              ['Roof suction (envelope)', w.roofSuction, null, 'kPa'],
              ['Roof pressure (envelope)', w.roofPressure, null, 'kPa'],
              ['Cladding external (outward / inward)', w.cladOut, w.cladIn, 'kPa'],
            ]}
          />
        </Panel>
        <Panel title="4  Snow and earthquake">
          <DataTable
            head={['Quantity', 'ULS', 'SLS', 'Unit']}
            rows={[
              ['Roof snow load s', s.sUls, s.sSls, 'kPa'],
              ['Design coefficient Cd(T1)', q.uls.cdDesign, q.sls?.cdDesign ?? null, '-'],
              ['Seismic weight Wt', q.wt, null, 'kN'],
              ['Base shear V', q.vUls, q.vSls, 'kN'],
              ['Fundamental period T1', q.t1, null, 's'],
              ['Governing lateral action', q.governing, null, ''],
            ]}
          />
        </Panel>
      </div>

      <Panel className="bf-full" title="5  Model checks">
        <div className="sx-scroll">
          <table className="sx-table bf-table">
            <thead><tr><th>Check</th><th>Result</th><th>Comment</th></tr></thead>
            <tbody>
              {result.checks.map((r, i) => (
                <tr key={i}>
                  <td className="bf-label">{r.text}</td>
                  <td className={`bf-label ${okClass(r.ok)}`}>{r.result}</td>
                  <td className="bf-label bf-note">{r.comment}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}
