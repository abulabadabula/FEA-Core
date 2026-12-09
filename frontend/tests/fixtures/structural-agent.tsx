import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { Link, Route } from 'wouter';
import { store } from '../../src/app/store';
import { EditorShell } from '../../src/components/editor/EditorShell';
import { emptyModel } from '../../src/features/fea3d/model';
import '../../src/index.css';

const nodes = [-12, -8, -2, 2, 12].map((x, index) => ({
  id: index + 1, x, y: 0, z: 0, restraints: [],
}));
const makeFrame = (id: number, endpoints: [number, number], sectionId: string) => ({
  id, nodes: endpoints, sectionId, rotation: 0, releasesI: [], releasesJ: [],
});
const library = store.getState().properties;
const alpha = '00000000-0000-4000-8000-000000000101';
const beta = '00000000-0000-4000-8000-000000000102';
for (const project of [alpha, beta]) {
  const model = {
    ...emptyModel(), nodes,
    frames: [
      makeFrame(1, [1, 2], project === alpha ? 'sec-1' : 'sec-3'),
      makeFrame(2, [3, 4], 'sec-2'),
    ],
  };
  localStorage.setItem(`test-pdf:fea3d:/editor/${project}`, JSON.stringify({ model, library }));
  localStorage.setItem(`test-pdf:fea2d:/editor/${project}`, JSON.stringify({
    version: 1, areas: [],
    nodes: nodes.map(({ id, x, y }) => ({ id, x, y, restraints: { ux: false, uy: false, rz: false } })),
    frames: model.frames.map(frame => ({
      id: frame.id, nodes: frame.nodes, E: 30e6, A: 0.06, I: 0.00045,
      sectionSource: { id: frame.sectionId, name: library.sections.find(item => item.id === frame.sectionId)!.name },
    })),
  }));
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Provider store={store}>
      <Route path="/projects"><Link href={`/editor/${beta}`}>Open Beta</Link></Route>
      <Route path="/editor/:projectId"><EditorShell /></Route>
    </Provider>
  </StrictMode>,
);
