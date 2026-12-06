// Local UI fixture: fake identity and deferred in-memory API, never hosted services.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { useLocation } from 'wouter';
import { Provider } from 'react-redux';
import { store } from '../../src/app/store';
import { AppHeader } from '../../src/components/editor/AppHeader';
import { AuthProvider, useAuth } from '../../src/contexts/AuthContext';
import Projects from '../../src/pages/Projects';
import ToolPage from '../../src/features/toolbox/ToolPage';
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
  const [location, navigate] = useLocation();
  if (auth.loading) return <p>Fixture session loading</p>;
  if (!auth.user) return <button onClick={() => { window.__emitAuth('alice'); navigate('/projects'); }}>Fixture login</button>;
  if (location.startsWith('/editor/')) return <AppHeader/>;
  if (location.startsWith('/tools/')) return <ToolPage/>;
  return <Projects/>;
}
createRoot(document.getElementById('root')).render(<StrictMode><Provider store={store}><AuthProvider><Toaster/><Fixture/></AuthProvider></Provider></StrictMode>);
