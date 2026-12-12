// Site & criteria tab: project, building geometry and design criteria (AS/NZS 1170.0 Table 3.3).

import { FieldGrid, SelCell } from '../../sheetCells';
import { f } from '../../sheetCells';
import { BuildingSketch } from './LoadDiagrams';
import { OCCUPANCY_OPTIONS, ROOF_USE_OPTIONS } from './nzsTables';
import { useToolCheckControls } from '../../ToolCheckToolbar';
import { Panel, TextCell, calcField, numField, type TabProps } from './ui';

const ROOF_TYPES = ['Flat', 'Monopitch', 'Gable', 'Hip', 'Other'];

export default function SiteTab({ state, set, input, result }: TabProps) {
  const check = useToolCheckControls();
  const nf = (k: Parameters<typeof numField>[2], label: string, title?: string, ph?: string) =>
    numField(state, set, k, label, title, ph);
  const crit = result?.criteria;
  const hn = result ? result.hn : input.h;

  return (
    <div className="nl-top">
      <div className="sx-stack">
        <Panel title="1  Project and site">
          {!check && (
            <div className="sx-scroll">
              <table className="sx-table bf-table bf-fixed">
                <colgroup><col style={{ width: '30%' }} /><col style={{ width: '70%' }} /></colgroup>
                <tbody>
                  <tr>
                    <td className="bf-label">Project</td>
                    <TextCell value={state.project} onChange={(v) => set({ project: v })} />
                  </tr>
                </tbody>
              </table>
            </div>
          )}
          <FieldGrid fields={[nf('altitude', 'Site altitude E (m)', 'Used for snow and the wind altitude factor')]} />
        </Panel>

        <Panel
          title="2  Building geometry"
          note="Rectangular plan, roof pitch under 10 degrees for the wind tables. hn (blank = h) is the height of the highest seismic weight."
        >
          <FieldGrid
            fields={[
              nf('h', 'Roof height h (m)', 'Average roof height above ground'),
              nf('hn', 'Seismic height hn (m)', 'Blank uses h', f(hn)),
              nf('L', 'Length L (m)'),
              nf('B', 'Breadth B (m)'),
              nf('pitch', 'Roof pitch (deg)'),
              { label: 'Roof type', cell: <SelCell value={state.roofType} options={ROOF_TYPES} onChange={(v) => set({ roofType: v })} /> },
              nf('storeys', 'Storeys', 'For information'),
            ]}
          />
        </Panel>

        <Panel
          title="3  Design criteria"
          note="Annual probability of exceedance from AS/NZS 1170.0 Table 3.3. IL4 with a 100 year life needs a special study."
        >
          <FieldGrid
            fields={[
              nf('il', 'Importance level (1-4)'),
              nf('life', 'Design working life (years)'),
              { label: 'Floor occupancy', cell: <SelCell value={state.occupancy} options={OCCUPANCY_OPTIONS} onChange={(v) => set({ occupancy: v })} /> },
              { label: 'Roof use', cell: <SelCell value={state.roofUse} options={ROOF_USE_OPTIONS} onChange={(v) => set({ roofUse: v })} /> },
              calcField('Life category', crit?.lifeCategory ?? '-'),
              calcField('Wind ULS', crit?.windUlsText ?? '-'),
              calcField('Wind SLS1', crit?.windSlsText ?? '-', 'n/a for importance level 1'),
              calcField('Snow ULS', crit?.snowText ?? '-'),
              calcField('Earthquake ULS', crit?.eqText ?? '-'),
            ]}
          />
        </Panel>
      </div>

      <Panel title="Building" aside={`${f(input.L)} x ${f(input.B)} x ${f(input.h)} m`}>
        <BuildingSketch L={input.L} B={input.B} h={input.h} pitch={input.pitch} hn={hn} />
      </Panel>
    </div>
  );
}
