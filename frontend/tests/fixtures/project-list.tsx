// Local UI fixture: fake identity and deferred in-memory API, never hosted services.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { Route, Switch, useLocation } from 'wouter';
import { Provider } from 'react-redux';
import { store } from '../../src/app/store';
import { EditorShell } from '../../src/components/editor/EditorShell';
import { AuthProvider, useAuth } from '../../src/contexts/AuthContext';
import Projects from '../../src/pages/Projects';
import ToolPage from '../../src/features/toolbox/ToolPage';
import { ProjectToolbox } from '../../src/features/toolbox/ProjectToolbox';
import { Toaster } from '../../src/components/ui/sonner';
import '../../src/index.css';

const realNow = Date.now;
let offset = 0;
Date.now = () => realNow() + offset;
window.__advance = () => { offset += 60_001; };
const callbacks = new Set();
const session = user => user ? { user: { id: user, email: `${user}@fixture.invalid` }, access_token: `fixture-${user}` } : null;
let current = session('alice');
window.__emitAuth = user => {
  current = session(user);
  callbacks.forEach(callback => callback(user ? 'SIGNED_IN' : 'SIGNED_OUT', current));
};
window.__supabaseMock = { auth: {
  onAuthStateChange: callback => { callbacks.add(callback); return { data: { subscription: { unsubscribe: () => callbacks.delete(callback) } } }; },
  getSession: async () => ({ data: { session: current } }),
  signOut: async () => { window.__emitAuth(null); return { error: null }; },
} };
const project = (id, name, user) => ({ project_id: id, name, created_by: user, created_at: '2026-11-23T00:00:00Z', tenant_id: 'fixture-tenant' });
const records = { alice: [project('one', 'Alice model', 'alice')], bob: [project('bob-one', 'Bob model', 'bob')] };
const pending = [];
const toolChecks = new Map();
window.__dropNextCheck = false;
window.__calls = { lists: 0, writes: 0 };
window.__pending = () => pending.length;
window.__resolveList = (error = false) => {
  const request = pending.shift();
  if (!request) throw new Error('No pending local list');
  request.resolve(error
    ? new Response(JSON.stringify({ code: 'FIXTURE_OFFLINE' }), { status: 503 })
    : new Response(JSON.stringify({ items: request.rows, next_offset: null }), { status: 200 }));
};
window.fetch = async (input, options = {}) => {
  const url = new URL(String(input));
  if (url.origin !== 'http://127.0.0.1:1' || !url.pathname.startsWith('/api/v1/projects')) throw new Error('Unexpected fixture fetch');
  const user = new Headers(options.headers).get('Authorization')?.replace('Bearer fixture-', '');
  const method = options.method || 'GET';
  const checkRoute = /^\/api\/v1\/projects\/([^/]+)\/tool-checks(?:\/(\d+))?$/.exec(url.pathname);
  if (checkRoute) {
    const [, id, number] = checkRoute;
    const project = records[user]?.find(item => item.project_id === id);
    if (!project) return Response.json({ code: 'RESOURCE_NOT_FOUND' }, { status: 404 });
    const history = toolChecks.get(id) ?? [];
    if (method === 'GET' && number) {
      const row = history.find(item => String(item.number) === number);
      return row ? Response.json(row) : Response.json({ code: 'RESOURCE_NOT_FOUND' }, { status: 404 });
    }
    if (method === 'GET') return Response.json({
      project_id: id, project_name: project.name, can_create: true, next_before: null,
      items: history.map(({ inputs, ...summary }) => summary),
    });
    const key = new Headers(options.headers).get('Idempotency-Key');
    const existing = history.find(item => item.key === key);
    if (existing) return Response.json(existing, { status: 201 });
    const row = {
      ...JSON.parse(String(options.body)), project_id: id, number: history.length + 1,
      created_by: user, created_at: project.created_at, key,
    };
    toolChecks.set(id, [row, ...history]);
    if (window.__dropNextCheck) {
      window.__dropNextCheck = false;
      throw new Error('Fixture lost the save response');
    }
    return Response.json(row, { status: 201 });
  }
  if (method === 'GET') {
    window.__calls.lists++;
    return new Promise(resolve => pending.push({ resolve, rows: structuredClone(records[user]) }));
  }
  window.__calls.writes++;
  const body = options.body ? JSON.parse(String(options.body)) : null;
  const id = url.pathname.split('/').at(-1);
  if (method === 'POST') {
    const added = project('created-' + window.__calls.writes, body.name, user);
    records[user].unshift(added);
    return new Response(JSON.stringify(added), { status: 201 });
  }
  if (method === 'DELETE') { records[user] = records[user].filter(item => item.project_id !== id); return new Response(null, { status: 204 }); }
  records[user] = records[user].map(item => item.project_id === id ? { ...item, name: body.name } : item);
  return new Response(JSON.stringify(records[user].find(item => item.project_id === id)), { status: 200 });
};

function Fixture() {
  const auth = useAuth();
  const [, navigate] = useLocation();
  if (auth.loading) return <p>Fixture session loading</p>;
  if (!auth.user) return <button onClick={() => { window.__emitAuth('alice'); navigate('/projects'); }}>Fixture login</button>;
  return <Switch>
    <Route path="/editor/:projectId/toolbox/tools/:toolId">{params => <ToolPage {...params} />}</Route>
    <Route path="/editor/:projectId/toolbox/checks/:checkNumber">{params => <ToolPage {...params} />}</Route>
    <Route path="/editor/:projectId/toolbox">{params => <ProjectToolbox {...params} />}</Route>
    <Route path="/editor/:projectId"><EditorShell /></Route>
    <Route><Projects /></Route>
  </Switch>;
}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><AuthProvider><Toaster/><Fixture/></AuthProvider></Provider></StrictMode>);
