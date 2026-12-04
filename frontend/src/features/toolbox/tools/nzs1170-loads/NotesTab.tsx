// Notes tab: basis, assumptions and limits of the tool.

import { STATUS_NOTE } from './nzsTables';
import { Panel } from './ui';

export default function NotesTab() {
  return (
    <>
      <Panel className="bf-full" title="1  Basis">
        <p className="nl-text">
          Ported from the NZS1170 Load Methodology workbook: AS/NZS 1170.0 (APoE and combinations),
          AS/NZS 1170.2 (wind), AS/NZS 1170.3 (snow) and NZS 1170.5 (equivalent static earthquake, parts and
          components). The calculation was checked against the workbook cell by cell for the example and
          three altered scenarios (region, altitude, importance level, soil, hill effect, snow region,
          period override and not-sealed building).
        </p>
        <p className="nl-text">{STATUS_NOTE}</p>
      </Panel>
      <Panel className="bf-full" title="2  Assumptions">
        <p className="nl-text"><b>Blank = default.</b> A blank yellow cell uses the value the workbook links to (shown in grey); type a number to override it.</p>
        <p className="nl-text"><b>Roof zones.</b> As in the workbook, the roof envelope uses all zones of both wind cases, including zones marked not applicable. This is conservative.</p>
        <p className="nl-text"><b>Wind edition.</b> The workbook follows the 2011 edition of AS/NZS 1170.2 with NZ amendments; confirm against the 2021 edition where the project requires it.</p>
        <p className="nl-text"><b>Snow.</b> kp is tabulated only for 1/150 (ULS) and 1/25 (SLS1); other return periods need a manual sg.</p>
      </Panel>
      <Panel className="bf-full" title="3  Not included">
        <p className="nl-text">Roof edge elements, parapets, hoardings, canopies, free-standing walls and the workbook's VBA diagrams are not ported. Use the standard directly for these.</p>
        <p className="nl-text">This tool supports design but does not replace the licensed standards or engineering judgement.</p>
      </Panel>
    </>
  );
}
