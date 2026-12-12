// Local WebGL and conversation regression. Only the loopback Agent API is reachable.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const alpha = '/editor/00000000-0000-4000-8000-000000000101';
const backendDirectory = fileURLToPath(new URL('../../backend/', import.meta.url));
const backendEnv = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^(FEA_|GEMINI_)/i.test(key)));
const backend = spawn(process.env.FEA_AGENT_TEST_PYTHON || 'python', [
  fileURLToPath(new URL('fixtures/structural-agent-backend.py', import.meta.url)),
], {
  cwd: backendDirectory,
  env: { ...backendEnv, PYTHONPATH: fileURLToPath(new URL('../../backend/src', import.meta.url)) },
  stdio: ['pipe', 'pipe', 'inherit'],
});
const exited = once(backend, 'exit');
let startupTimer;
const backendPort = new Promise((resolve, reject) => {
  startupTimer = setTimeout(() => reject(new Error('Local Agent API startup timed out')), 30000);
  backend.once('error', reject);
  exited.then(([code]) => reject(new Error(`Local Agent API exited (${code})`)), reject);
  createInterface({ input: backend.stdout }).on('line', line => {
    const port = /^AGENT_FIXTURE_PORT=(\d+)$/.exec(line)?.[1];
    if (port) resolve(Number(port));
  });
}).finally(() => clearTimeout(startupTimer));
let browser, server;
try {
server = await createServer({
  root: fileURLToPath(new URL('..', import.meta.url)),
  envDir: false,
  define: {
    'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('local'),
    'import.meta.env.VITE_FEA_API_URL': 'undefined',
    'import.meta.env.VITE_SUPABASE_URL': 'undefined',
  },
  server: { host: '127.0.0.1', port: 0, hmr: false,
    proxy: { '/api': `http://127.0.0.1:${await backendPort}` },
  },
  plugins: [{
    name: 'local-structural-agent-fixture',
    enforce: 'pre',
    load(id) {
      if (id.replaceAll('\\', '/').endsWith('/src/contexts/AuthContext.tsx')) {
        return `import { FEAApi } from '@/lib/backend/api';
        export function useAuth() {
          return { profile: 'local', user: { id: 'fixture-user' }, tenantId: 'fixture-tenant', api: fixtureApi };
        }
        const fixtureApi = new FEAApi(window.location.origin, () => 'fixture-token');
        fixtureApi.capabilities = async () => [];`;
      }
    },
    configureServer(vite) {
      vite.middlewares.use(async (request, response, next) => {
        if (request.url !== alpha) return next();
        const html = await vite.transformIndexHtml(request.url,
          '<html><body><div id="root"></div><script type="module" src="/tests/fixtures/structural-agent.tsx"></script></body></html>');
        response.setHeader('Content-Type', 'text/html');
        response.end(html);
      });
    },
  }],
});

  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({
    executablePath: process.env.FEA_BROWSER_EXECUTABLE || undefined,
    args: ['--enable-unsafe-swiftshader'],
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.setDefaultTimeout(20000);
  const errors = [], blocked = [];
  let loseResponse = false;
  page.on('pageerror', error => {
    errors.push(error.message);
    console.error(error.message);
  });
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin === origin && /^\/api\/v1\/projects\/[^/]+\/agent\/(?:sessions(?:\/|$)|egress$)/.test(url.pathname)) {
      if (loseResponse && url.pathname.endsWith('/turns') && route.request().method() === 'POST') {
        loseResponse = false;
        assert.equal((await route.fetch()).status(), 200);
        return route.abort();
      }
      return route.continue();
    }
    const checkHistory = /^\/api\/v1\/projects\/(00000000-0000-4000-8000-00000000010[12])\/tool-checks$/.exec(url.pathname);
    if (url.origin === origin && checkHistory && route.request().method() === 'GET') {
      return route.fulfill({ json: {
        project_id: checkHistory[1], project_name: checkHistory[1].endsWith('1') ? 'Alpha' : 'Beta',
        can_create: true, next_before: null, items: [],
      } });
    }
    if (url.origin === origin && !url.pathname.startsWith('/api/')) return route.continue();
    blocked.push(url.origin + url.pathname);
    return route.abort();
  });
  await page.goto(origin + alpha, { waitUntil: 'domcontentloaded', timeout: 60000 });
  const dock = page.getByRole('region', { name: 'Structural Agent' });
  const openAgent = async () => {
    assert.equal(await page.getByRole('button', { name: 'Tools', exact: true }).count(), 0);
    const trigger = page.getByRole('button', { name: 'Agent', exact: true });
    await trigger.waitFor();
    assert.equal(await trigger.count(), 1);
    await trigger.click();
  };
  await openAgent();
  await dock.getByText('Open a 2D or 3D FEA workspace', { exact: false }).waitFor();
  await dock.getByRole('button', { name: 'Collapse' }).click();
  await page.getByRole('button', { name: '3D FEA', exact: true }).click();
  const canvas = page.getByLabel('3D Structural Model View');
  await canvas.waitFor();
  await page.getByRole('navigation', { name: 'FEA menu bar' }).getByRole('button', { name: 'Agent', exact: true }).click();
  const readSelection = dock.getByRole('button', { name: 'Reference current selection' });
  await readSelection.click();
  await dock.getByText('Select a frame', { exact: false }).waitFor();
  const tree = page.getByRole('tree', { name: 'Structural Model' });
  const first = tree.getByRole('treeitem', { name: /^F1 ·/ });
  const second = tree.getByRole('treeitem', { name: /^F2 ·/ });
  const inspector = page.getByRole('region', { name: 'Selected Object Properties' });
  const expectFrame = id => inspector.getByText(`Frame F${id}`, { exact: true }).waitFor();
  const model = () => page.evaluate(path => localStorage.getItem('test-pdf:fea3d:' + path), alpha);
  const initial = await model();
  await first.click();
  await readSelection.click();
  const summary = dock.getByText('Endpoints N1 → N2 · Section 200x300 RC (sec-1)', { exact: true });
  await summary.waitFor();

  const pickCenter = async () => {
    const rect = await canvas.boundingBox();
    await page.mouse.click(rect.x + rect.width / 2, rect.y + rect.height / 2);
  };
  await pickCenter();
  await expectFrame(2);
  await summary.waitFor();
  const locateFirst = dock.getByRole('button', { name: 'Locate F1', exact: true });
  await inspector.getByRole('region', { name: 'Section', exact: true }).getByRole('button', { name: 'Change' }).click();
  await inspector.getByLabel('Assigned frame section').selectOption('sec-3');
  const pending = page.getByRole('dialog', { name: 'Unapplied object changes' });
  await locateFirst.click();
  await pending.getByRole('button', { name: 'Stay here' }).click();
  await dock.getByText('Location cancelled.', { exact: true }).waitFor();
  await expectFrame(2);
  await locateFirst.click();
  await pending.getByRole('button', { name: 'Discard and continue' }).click();
  await expectFrame(1);
  assert.equal(await first.getAttribute('aria-selected'), 'true');
  await dock.getByText('Located F1 in the 3D view.', { exact: true }).waitFor();
  await second.click();
  await pickCenter();
  await expectFrame(1);
  assert.equal(await model(), initial);
  console.log('3D tree reference retains its section through a canvas pick, and Locate restores the same frame at the canvas center.');

  const question = '这两根梁用的是什么截面？';
  const ask = async (prompt = question) => {
    await dock.getByLabel('Ask about the structure').fill(prompt);
    await dock.getByRole('button', { name: 'Send', exact: true }).click();
  };
  await second.click({ modifiers: ['Control'] });
  loseResponse = true;
  await ask();
  await dock.getByRole('button', { name: 'Recover last request' }).click();
  const conversation = dock.getByRole('list', { name: 'Conversation' });
  await conversation.getByText('F1 · N1 → N2 · 200x300 RC', { exact: true }).waitFor();
  await conversation.getByText('F2 · N3 → N4 · 90x90 RC', { exact: true }).waitFor();
  await conversation.getByRole('button', { name: 'Locate F2 from conversation' }).click();
  await expectFrame(2);
  await ask('what are their properties?');
  const spatialProperties = conversation.getByRole('listitem').filter({ hasText: 'First frame area:' }).first();
  await spatialProperties.getByText('0.06 m²', { exact: true }).waitFor();
  await spatialProperties.getByText('0.0081 m²', { exact: true }).waitFor();
  await dock.getByRole('button', { name: 'Collapse' }).click();
  await page.getByRole('button', { name: 'Back to Start', exact: true }).click();
  await page.getByRole('button', { name: '2D FEA', exact: true }).click();
  const svg = page.getByLabel('2D finite element XY canvas');
  await svg.waitFor();
  await tree.getByRole('treeitem', { name: 'F1', exact: true }).click();
  await tree.getByRole('treeitem', { name: 'F2', exact: true }).click({ modifiers: ['Control'] });
  await openAgent();
  await ask();
  await conversation.getByText('F1 · N1 → N2 · 200x300 RC', { exact: true }).nth(2).waitFor();
  await conversation.getByRole('button', { name: 'Locate F1 from conversation' }).last().click();
  await expectFrame(1);
  const viewBox = (await svg.getAttribute('viewBox')).split(' ').map(Number);
  assert.ok(Math.abs(viewBox[0] + viewBox[2] / 2 - (40 - 10 * 50)) < 1e-6);
  await ask('what are their properties?');
  const planarProperties = conversation.getByRole('listitem').filter({ hasText: 'First frame area:' }).nth(1);
  await planarProperties.getByText('0.00045 m⁴', { exact: true }).last().waitFor();
  assert.equal(await planarProperties.getByText('Iy', { exact: true }).count(), 0);
  console.log('2D and 3D read-only conversations passed through local FastAPI. Recovery reused the original turn after a lost response.');
  await ask('Calculate an 80 by 120 mm rectangular section');
  await conversation.getByRole('button', { name: 'Review section properties' }).click();
  const section = page.getByRole('dialog', { name: 'Section properties' });
  await section.getByLabel('Shape', { exact: true }).waitFor();
  assert.equal(await section.getByLabel('Shape', { exact: true }).inputValue(), 'rectangle');
  await section.getByText('9600', { exact: true }).first().waitFor();
  const checkToolbar = section.locator('.sx-toolbar').first();
  await checkToolbar.getByLabel('Target reference', { exact: true }).fill('Agent section');
  assert.equal(await checkToolbar.getByRole('button', { name: 'Run & save check' }).isEnabled(), true);
  await page.keyboard.press('Escape');
  console.log('The Agent calculator card opened the project check with the proposed section inputs.');

  await page.getByRole('button', { name: 'Back to Start', exact: true }).click();
  await locateFirst.click();
  await dock.getByText('The original workspace is no longer active.', { exact: true }).waitFor();
  await page.getByRole('button', { name: '3D FEA', exact: true }).click();
  await canvas.waitFor();
  await locateFirst.click();
  await dock.getByText('The referenced workspace or model has changed.', { exact: false }).waitFor();
  await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
  await openAgent();
  await dock.getByRole('button', { name: 'Recent conversations' }).click();
  await dock.getByLabel('Restore conversation').selectOption({ label: 'Conversation 1' });
  await conversation.getByText('F2 · N3 → N4 · 90x90 RC', { exact: true }).first().waitFor();
  assert.equal(await conversation.getByText(question, { exact: true }).count(), 2);
  await page.getByRole('button', { name: 'Back to Projects', exact: true }).click();
  await page.getByRole('link', { name: 'Open Beta', exact: true }).click();
  await openAgent();
  assert.equal(await locateFirst.count(), 0);
  await page.getByRole('button', { name: '3D FEA', exact: true }).click();
  await first.click();
  await readSelection.click();
  await dock.getByText('Endpoints N1 → N2 · Section 90x450 RC (sec-3)', { exact: true }).waitFor();
  assert.deepEqual({ errors, blocked }, { errors: [], blocked: [] });
  console.log('Workspace remount fences old references and project navigation clears the dock. No external requests.');
} finally {
  await browser?.close();
  await server?.close();
  backend.stdin.end();
  await exited;
}
