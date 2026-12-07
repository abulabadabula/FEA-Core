// Explicit local-only UI regression. Never load production env files or contact hosted APIs.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const root = fileURLToPath(new URL('..', import.meta.url));
const output = path.resolve(root, '../.operations/ui-project-cache');
await mkdir(output, { recursive: true });
const server = await createServer({
  root, envDir: false,
  define: {
    'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('cloud'),
    'import.meta.env.VITE_FEA_PROJECT_PROVIDER': JSON.stringify('api'),
    'import.meta.env.VITE_FEA_API_URL': JSON.stringify('http://127.0.0.1:1'),
    'import.meta.env.VITE_FEA_TENANT_ID': JSON.stringify('fixture-tenant'),
    'import.meta.env.VITE_SUPABASE_URL': 'undefined',
    'import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY': 'undefined',
  },
  server: { host: '127.0.0.1', port: 0, open: false },
  plugins: [{
    name: 'local-project-cache-fixture', enforce: 'pre',
    load(id) {
      if (id.replaceAll('\\', '/').endsWith('/src/lib/supabase.ts')) return 'export async function getSupabase() { return window.__supabaseMock; }';
    },
    configureServer(vite) {
      vite.middlewares.use(async (request, response, next) => {
        if (request.url !== '/projects') return next();
        const html = await vite.transformIndexHtml('/projects', '<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/project-list.tsx"></script></body></html>');
        response.setHeader('Content-Type', 'text/html'); response.end(html);
      });
    },
  }],
});
let browser;
const errors = [], blocked = [], checks = [];
try {
  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({ headless: true, ...(process.env.FEA_BROWSER_EXECUTABLE ? { executablePath: process.env.FEA_BROWSER_EXECUTABLE } : {}) });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin || url.pathname.startsWith('/api/')) { blocked.push(url.origin + url.pathname); return route.abort(); }
    return route.continue();
  });
  const page = await context.newPage(); page.setDefaultTimeout(15000);
  page.on('pageerror', error => { errors.push(error.message); console.error('Local UI error:', error.message); });
  const calls = () => page.evaluate(() => ({ ...window.__calls }));
  const resolve = async (error = false) => { await page.waitForFunction(() => window.__pending() > 0); await page.evaluate(value => window.__resolveList(value), error); };
  const back = async () => { await page.getByRole('button', { name: 'Open Project', exact: true }).first().click(); await page.getByRole('button', { name: 'Back to Projects', exact: true }).click(); };

  await page.goto(origin + '/projects', { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.getByText('Loading projects...', { exact: true }).waitFor();
  await resolve(); await page.getByRole('heading', { name: 'Alice model', exact: true }).waitFor();
  assert.equal((await calls()).lists, 1);
  await back();
  assert.equal(await page.getByRole('heading', { name: 'Alice model', exact: true }).count(), 1);
  assert.equal(await page.getByText('Loading projects...', { exact: true }).count(), 0);
  assert.equal((await calls()).lists, 1);
  checks.push('StrictMode initial load and fresh navigation share one GET; return renders cached cards immediately');

  await page.evaluate(() => window.__advance()); await back();
  await page.getByText('Updating projects…', { exact: true }).waitFor();
  assert.equal(await page.getByRole('heading', { name: 'Alice model', exact: true }).count(), 1);
  assert.equal(await page.getByText('Loading projects...', { exact: true }).count(), 0);
  await resolve(true); await page.getByRole('alert').waitFor();
  assert.equal((await calls()).lists, 2);
  await back(); assert.equal((await calls()).lists, 2);
  await page.getByRole('button', { name: 'Refresh projects', exact: true }).click();
  await resolve(); await page.getByRole('button', { name: 'Refresh projects', exact: true }).waitFor({ state: 'visible' });
  await page.waitForFunction(() => !document.querySelector('[role="alert"]') && !Array.from(document.querySelectorAll('button')).find(button => button.textContent.includes('Refresh projects')).disabled);
  assert.equal((await calls()).lists, 3);
  checks.push('expired lists remain visible during one refresh; offline retains cards without retry loops; explicit refresh recovers');

  await page.getByPlaceholder('e.g. Auckland Warehouse - PDF Markup').fill('Created fixture');
  await page.getByRole('button', { name: 'Create Project', exact: true }).click();
  await page.getByRole('heading', { name: 'Created fixture', exact: true }).waitFor();
  page.once('dialog', dialog => dialog.accept('Renamed fixture'));
  await page.getByRole('button', { name: 'Rename', exact: true }).first().click();
  await page.getByRole('heading', { name: 'Renamed fixture', exact: true }).waitFor();
  await back(); assert.equal(await page.getByRole('heading', { name: 'Renamed fixture', exact: true }).count(), 1);
  page.once('dialog', dialog => dialog.accept());
  await page.getByRole('button', { name: 'Delete', exact: true }).first().click();
  await page.getByRole('heading', { name: 'Renamed fixture', exact: true }).waitFor({ state: 'detached' });
  await back(); assert.equal(await page.getByRole('heading', { name: 'Renamed fixture', exact: true }).count(), 0);
  assert.deepEqual(await calls(), { lists: 3, writes: 3 });
  checks.push('confirmed create/rename/delete survive navigation without extra GETs');

  await page.evaluate(() => window.__emitAuth('alice'));
  assert.equal(await page.getByRole('heading', { name: 'Alice model', exact: true }).count(), 1);
  assert.equal((await calls()).lists, 3);
  await page.getByRole('button', { name: 'Refresh projects', exact: true }).click();
  await page.waitForFunction(() => window.__pending() > 0);
  await page.evaluate(() => window.__emitAuth('bob'));
  await page.getByText('bob@fixture.invalid', { exact: true }).waitFor();
  assert.equal(await page.getByRole('heading', { name: 'Alice model', exact: true }).count(), 0);
  await resolve(); // The old Alice request deliberately ignores abort in the fixture.
  assert.equal(await page.getByRole('heading', { name: 'Alice model', exact: true }).count(), 0);
  await resolve(); await page.getByRole('heading', { name: 'Bob model', exact: true }).waitFor();
  checks.push('same-user auth update preserves cache; switching identity ignores late responses and shows only new-account data');

  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await page.getByRole('button', { name: 'Fixture login', exact: true }).click();
  await page.getByText('Loading projects...', { exact: true }).waitFor();
  assert.equal(await page.getByRole('heading', { name: 'Bob model', exact: true }).count(), 0);
  await resolve(); await page.getByRole('heading', { name: 'Alice model', exact: true }).waitFor();
  assert.equal((await calls()).lists, 6);
  assert.deepEqual(await page.evaluate(() => [Object.keys(localStorage), Object.keys(sessionStorage)]), [[], []]);
  checks.push('sign-out/re-login requires a fresh list; no project metadata persisted in browser storage');
  const series = page.getByRole('group', { name: 'Toolbox series' });
  assert.equal(await series.getByRole('button').count(), 8);
  const timber = series.getByRole('button', { name: 'Timber', exact: true });
  await timber.click();
  assert.equal(await timber.getAttribute('aria-pressed'), 'true');
  assert.equal(await page.getByRole('link', { name: /Plywood shear wall/ }).getAttribute('href'), '/tools/plywood-shear-wall');
  await series.getByRole('button', { name: 'Concrete', exact: true }).click();
  const concrete = page.getByRole('link', { name: /Concrete beam \(NZS 3101\)/ });
  assert.equal(await concrete.getAttribute('href'), '/tools/concrete-beam');
  assert.equal(await page.getByRole('link', { name: /Concrete column \(NZS 3101\)/ }).getAttribute('href'), '/tools/concrete-column');
  await concrete.click();
  await page.getByRole('heading', { name: 'Concrete beam (NZS 3101)', exact: true }).waitFor();
  await page.getByRole('status').filter({ hasText: /Units: mm, MPa, kN/ }).waitFor();
  await page.getByRole('link', { name: 'Back to Projects', exact: true }).click();
  await series.getByRole('button', { name: 'Ground & foundations', exact: true }).click();
  const settlement = page.getByRole('link', { name: /Differential settlement/ });
  assert.equal(await settlement.getAttribute('href'), '/tools/differential-settlement');
  await settlement.click();
  await page.getByRole('heading', { name: 'Differential settlement', exact: true }).waitFor();
  await page.getByRole('heading', { name: /Settlement and differential settlement/ }).waitFor();
  await page.getByText('Maximum settlement (mm)', { exact: true }).first().waitFor();
  await page.getByRole('link', { name: 'Back to Projects', exact: true }).click();
  await series.getByRole('button', { name: 'Aluminium', exact: true }).click();
  await page.getByText('No tools are available in this series yet.').waitFor();
  assert.equal(await page.getByRole('link', { name: /Plywood shear wall/ }).count(), 0);
  assert.equal(await page.getByRole('button', { name: 'Print single report' }).isDisabled(), true);
  assert.equal(await page.getByRole('button', { name: 'Print selected cases' }).isDisabled(), true);
  assert.equal((await calls()).lists, 6);
  checks.push('Toolbox series filter existing links, report printing is disabled, and neither changes project requests');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('link', { name: 'Browse Toolbox' }).click();
  await page.waitForURL('**/projects#toolbox');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: path.join(output, 'project-list-mobile.png'), fullPage: true });
  await page.setViewportSize({ width: 1280, height: 900 });
  await series.getByRole('button', { name: 'Loads & building design' }).click();
  await page.evaluate(() => window.scrollTo(0, 0));
  checks.push('mobile Toolbox jump works without horizontal overflow');
  await page.screenshot({ path: path.join(output, 'project-list.png') });
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  await writeFile(path.join(output, 'receipt.json'), JSON.stringify({ localOnly: true, checks, errors, blocked, calls: await calls() }, null, 2));
  console.log(`PASS: ${checks.length} local project-cache browser groups; zero hosted requests`);
} finally { if (browser) await browser.close(); await server.close(); }
