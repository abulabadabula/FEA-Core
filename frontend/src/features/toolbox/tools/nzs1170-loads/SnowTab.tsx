// Snow tab (S): ground snow load and roof snow load, AS/NZS 1170.3 as modified by B1/VM1.

import { FieldGrid, SelCell, f } from '../../sheetCells';
import { SNOW_REGION_OPTIONS } from './nzsTables';
import { DataTable, Panel, calcField, numField, type TabProps } from './ui';

export default function SnowTab({ state, set, input, result }: TabProps) {
  const nf = (k: Parameters<typeof numField>[2], label: string, title?: string, ph?: string) =>
    numField(state, set, k, label, title, ph);
  const s = result?.snow;

  return (
    <>
      <div className="nl-top">
        <Panel
          title="1  Snow inputs"
          note="Ground snow sg for N1-N3 comes from the altitude equation. For N4 and N5, or to override, enter sg. kp is tabulated only for 1/150 (ULS) and 1/25 (SLS1)."
        >
          <FieldGrid
            fields={[
              { label: 'Snow region', cell: <SelCell value={state.snowRegion} options={SNOW_REGION_OPTIONS} onChange={(v) => set({ snowRegion: v })} /> },
              nf('ce', 'Exposure Ce'),
              nf('sgUlsOv', 'sg ULS override (kPa)', 'Blank uses the equation'),
              nf('sgSlsOv', 'sg SLS override (kPa)', 'Blank uses the equation'),
              nf('muOv', 'Shape factor override', 'Blank uses the slope', s ? f(s.mu) : undefined),
              calcField('Altitude E (m)', f(input.altitude)),
              calcField('Roof slope (deg)', f(input.pitch)),
              calcField('Applicability', s?.applicability ?? '-'),
            ]}
          />
        </Panel>
        <Panel title="2  Roof snow load" aside="s = mu . Ce . sg">
          <DataTable
            head={['Quantity', 'ULS', 'SLS']}
            rows={s ? [
              ['kp', s.kpUls, s.kpSls],
              ['Ground snow sg (kPa)', s.sgUls, s.sgSls],
              ['Shape factor mu', s.mu, s.mu],
              ['Exposure Ce', s.ce, s.ce],
              ['Roof snow load s (kPa)', s.sUls, s.sSls],
            ] : []}
          />
          {s && (
            <p className="sx-note">
              {s.loadCases}. Concentrated snow action {f(s.concentrated)} kN is not combined with the distributed snow load.
            </p>
          )}
        </Panel>
      </div>

      {s && (
        <Panel className="bf-full" title="3  Snow line loads on roof members">
          <DataTable
            head={['Roof component', 'Spacing (m)', 's ULS (kPa)', 'Line load ULS (kN/m)', 'Line load SLS (kN/m)']}
            rows={s.lineLoads.map((l) => [l.name, l.spacing, l.areaUls, l.lineUls, l.lineSls])}
          />
          <p className="sx-note">Spacing is set in the Gravity tab register; blank spacing is taken as 1 m.</p>
        </Panel>
      )}
    </>
  );
}
