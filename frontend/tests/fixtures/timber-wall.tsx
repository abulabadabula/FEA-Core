import { useState } from 'react';
import { ToolCheckControlsContext } from '../../src/features/toolbox/ToolCheckToolbar';
import { createRoot } from 'react-dom/client';
import '../../src/index.css';
import '../../src/styles/spreadsheet-ui/index.css';
import TimberPoleWallTool from '../../src/features/toolbox/tools/timber-pole-wall/TimberPoleWallTool';

function LocalWall() {
  const [reference, setReference] = useState('Wall 01');
  return <ToolCheckControlsContext.Provider value={{
    projectName: 'Local preview', kind: 'component', reference, targetReference: reference.trim(),
    canCreate: false, saving: false, canSave: false, setKind: () => {}, setReference, save: () => {}, feedback: null,
  }}>
    <TimberPoleWallTool storageKey="local-wall-pdf-fixture" />
  </ToolCheckControlsContext.Provider>;
}

createRoot(document.getElementById('root')!).render(<LocalWall />);
