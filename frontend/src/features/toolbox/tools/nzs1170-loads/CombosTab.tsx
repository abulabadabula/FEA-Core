// Combinations tab: AS/NZS 1170.0 combination factors and the roof and wall panel cases
// that bring wind, snow, gravity and earthquake together.

import { f } from '../../sheetCells';
import { DataTable, Panel, type TabProps } from './ui';

export default function CombosTab({ state, result }: TabProps) {
  if (!result) return <p className="sx-note sx-error">Fix the inputs to see the combinations.</p>;
  const c = result.combos;
  const psiRows = [
    [`Floor: ${state.occupancy}`, c.psiFloor.psiS, c.psiFloor.psiL, c.psiFloor.psiC, c.psiFloor.psiE],
    [`Roof: ${state.roofUse}`, c.psiRoof.psiS, c.psiRoof.psiL, c.psiRoof.psiC, c.psiRoof.psiE],
  ];
  const p = c.panel;

  return (
    <>
      <Panel className="bf-full" title="1  Combination factors (AS/NZS 1170.0 Table 4.1)">
        <DataTable head={['Use', 'psi_s', 'psi_l', 'psi_c', 'psi_E']} rows={psiRows} />
      </Panel>

      <div className="bf-two">
        <Panel title="2  Roof vertical actions" aside={`G = ${f(Number(state.G))}, Q = ${f(Number(state.Q))} kPa`}>
          <DataTable
            head={['Combination', 'kPa']}
            rows={[
              ...c.roof.map((r) => [r.label, r.value]),
              ['Governing downward', c.roofDown],
              ['Uplift 0.9G + Wu (roof zones)', c.roofUplift],
              ['Uplift 0.9G + Wu (governing roof component)', c.roofUpliftFixing],
            ]}
          />
          <p className="sx-note">Negative is uplift. The concentrated roof action of 1.1 kN is checked separately.</p>
        </Panel>
        <Panel title="3  Wall panel out-of-plane demand" aside={p.name}>
          <DataTable
            head={['Source', 'kPa']}
            rows={[
              ['Wind outward ULS (magnitude)', p.wind],
              ['Wind inward ULS (magnitude)', p.windIn],
              ['Earthquake (part, Cl 8)', p.eq],
              ['Governing', p.governing],
            ]}
          />
          <p className={`sx-note ${p.by === 'EARTHQUAKE' ? '' : ''}`}>Governed by {p.by}. Uses the first row of the component register.</p>
        </Panel>
      </div>

      <Panel className="bf-full" title="4  Load combinations (AS/NZS 1170.0 Cl 4.2)">
        <DataTable
          head={['Limit state', 'Combination']}
          rows={[
            ['ULS', '1.35G'],
            ['ULS', '1.2G + 1.5Q'],
            ['ULS', '1.2G + Wu + psi_c.Q'],
            ['ULS', '0.9G + Wu (uplift, minimum dead load)'],
            ['ULS', '1.2G + Su + psi_c.Q'],
            ['ULS', 'G + Eu + psi_E.Q'],
            ['SLS', 'G + psi_s.Q (long term) and G + psi_l.Q (short term)'],
            ['SLS', 'G + Ws; G + Ss; G + Es'],
          ]}
        />
      </Panel>
    </>
  );
}
