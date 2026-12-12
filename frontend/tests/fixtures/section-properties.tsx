// Local-only UI harness: no auth, API client, environment secrets or hosted requests.
import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider, useSelector } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import properties, { replacePropertyLibrary } from '../../src/app/store/slices/propertiesSlice';
import { SectionManagerDialog } from '../../src/components/editor/SectionManagerDialog';
import { MaterialManagerDialog } from '../../src/components/editor/MaterialManagerDialog';
import { uiSlice } from '../../src/app/store/slices/uiSlice';
import { PropertyEditorDialog } from '../../src/features/tree-view/PropertyEditorDialog';
import { parseProject } from '../../src/features/fea3d/projectStorage';
import { emptyModel } from '../../src/features/fea3d/model';
import '../../src/index.css';

const store = configureStore({ reducer: { properties, ui: uiSlice.reducer } });
window.__sectionStore = store;
window.__legacySection = () => {
  const library = structuredClone(store.getState().properties);
  library.sections.forEach(section => { delete section.torsion; delete section.shear; });
  store.dispatch(replacePropertyLibrary(parseProject(JSON.stringify({ model: emptyModel(), library })).library!));
};
function Fixture() {
  const [add, setAdd] = useState(false), [edit, setEdit] = useState(false), [material, setMaterial] = useState(false);
  const library = useSelector(state => state.properties);
  return <main className="p-4">
    <button onClick={() => setAdd(true)}>New section</button>
    <button onClick={() => setMaterial(true)}>New material</button>
    <button onClick={() => setEdit(true)}>Edit last section</button>
    <SectionManagerDialog open={add} onOpenChange={setAdd}/>
    <MaterialManagerDialog open={material} onOpenChange={setMaterial}/>
    <PropertyEditorDialog nodeType="section" data={library.sections.at(-1)} open={edit} onOpenChange={setEdit}/>
  </main>;
}
createRoot(document.getElementById('root')!).render(<StrictMode><Provider store={store}><Fixture/></Provider></StrictMode>);
