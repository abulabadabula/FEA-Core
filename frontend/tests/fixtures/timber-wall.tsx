import { useState } from 'react';
import { ToolCheckControlsContext } from '../../src/features/toolbox/ToolCheckToolbar';
import { createRoot } from 'react-dom/client';
import '../../src/index.css';
import '../../src/styles/spreadsheet-ui/index.css';
import { Suspense } from 'react';
import { TOOLS } from '../../src/features/toolbox/toolRegistry';
import { ToolCheckContext } from '../../src/features/toolbox/useToolState';
import type { ToolInputs } from '../../src/features/toolbox/projectChecks';

const tool = TOOLS.find(item => item.id === (new URLSearchParams(location.search).get('tool') || 'timber-pole-wall'))!;

function LocalWall() {
  const [reference, setReference] = useState('Wall 01');
  const [inputs, publish] = useState<ToolInputs | null>(null);
  return <ToolCheckControlsContext.Provider value={{
    report: tool.id === 'timber-pole-wall' ? undefined : { id: tool.id, title: tool.title, ready: !!inputs },
    projectName: 'Local preview', kind: 'component', reference, targetReference: reference.trim(),
    canCreate: false, saving: false, canSave: false, setKind: () => {}, setReference, save: () => {}, feedback: null,
  }}>
    <ToolCheckContext.Provider value={{ publish }}>
      <Suspense fallback="Loading…"><div data-calculation="">
        <tool.component storageKey="local-wall-pdf-fixture" />
      </div></Suspense>
    </ToolCheckContext.Provider>
  </ToolCheckControlsContext.Provider>;
}

const nav = document.createElement('select');
for (const item of TOOLS) nav.add(new Option(item.title, item.id));
nav.value = tool.id;
nav.onchange = () => { location.search = '?tool=' + nav.value; };
document.querySelector('header')!.append(nav);
createRoot(document.getElementById('root')!).render(<LocalWall />);
