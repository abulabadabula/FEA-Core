// Actual 2D/3D workspace + in-memory result API. Local-only, no credentials or hosted requests.
import { StrictMode, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Provider } from 'react-redux';
import { TooltipProvider } from '../../src/components/ui/tooltip';
import { store } from '../../src/app/store';
import { emptyModel } from '../../src/features/fea3d/model';
import { TwoWorkspace } from '../../src/features/fea2d/TwoWorkspace';
import { ThreeWorkspace } from '../../src/features/fea3d/ThreeWorkspace';
import { staticCaseData } from './static-case-data.mjs';
import fixtures from '../../../backend/examples/native-completion/R09/native-viewer-fixtures.json';
import '../../src/index.css';
const dimension = new URLSearchParams(location.search).get('dimension') === '3' ? 3 : 2;
const f = await staticCaseData(fixtures.find(value => value.kind === (dimension === 3 ? 'body' : 'beam2d')));
window.__caseCalls = f.calls; window.__caseFixture = f;
window.__analysisTestAuth = { profile: 'local', user: { id: 'case-fixture-owner' }, tenantId: 'local-case-tenant', api: f.api };
localStorage.setItem(`fea-analysis/1:case-fixture-owner:${f.project}:${dimension}`, JSON.stringify({version:1,binding:null,draft:null,revisionId:f.revision.metadata.revision_id,planId:null,submissionKey:null,jobId:f.records[0].job.job_id,sequence:0}));
if (dimension === 3) localStorage.setItem(`test-pdf:fea3d:${location.pathname}`, JSON.stringify({ model: emptyModel() }));
function Fixture() {
  const [, update] = useState(0);
  window.__caseIdentity = id => { window.__analysisTestAuth.user = { id }; update(v => v + 1); };
  return dimension === 3 ? <ThreeWorkspace/> : <TwoWorkspace/>;
}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><TooltipProvider><div className="flex h-screen flex-col"><Fixture/></div></TooltipProvider></Provider></StrictMode>);
