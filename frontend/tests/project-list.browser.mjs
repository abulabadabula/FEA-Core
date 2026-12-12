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
        if (request.url !== '/projects' && !request.url.startsWith('/editor/')) return next();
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
  assert.equal(await page.getByRole('group', { name: 'Toolbox series' }).count(), 0);
  assert.equal(await page.getByRole('button', { name: 'Print single report' }).isDisabled(), true);
  await page.getByRole('button', { name: 'Open Project', exact: true }).first().click();
  const workspace = page.getByRole('region', { name: 'Workspace', exact: true });
  const tools = page.getByRole('complementary', { name: 'Project tools and check history' });
  await tools.getByRole('heading', { name: 'Project Toolbox' }).waitFor();
  await tools.getByRole('heading', { name: 'Check history' }).waitFor();
  await workspace.getByRole('button', { name: '2D FEA', exact: true }).waitFor();
  await workspace.getByRole('button', { name: '3D FEA', exact: true }).waitFor();
  const left = await workspace.boundingBox(), right = await tools.boundingBox();
  assert.ok(left.x + left.width <= right.x && Math.abs(left.y - right.y) < 2);
  const upload = workspace.getByRole('button', { name: 'Upload PDF' });
  await upload.focus();
  await Promise.all([page.waitForEvent('filechooser'), upload.press('Enter')]);
  checks.push('Project entry shows PDF and both FEA modes on the left, with tools and history on the right');
  const catalogue = tools.getByRole('region', { name: 'Project Toolbox' });
  const series = catalogue.getByRole('group', { name: 'Toolbox series' });
  assert.equal(await page.getByRole('button', { name: 'Agent', exact: true }).count(), 1);
  assert.equal(await page.getByRole('button', { name: 'Tools', exact: true }).count(), 0);
  const seismic = await catalogue.getByRole('link', { name: /Seismic load distribution/ }).boundingBox();
  const loads = await catalogue.getByRole('link', { name: /NZS 1170 loads/ }).boundingBox();
  assert.ok(seismic.x + seismic.width <= loads.x && Math.abs(seismic.y - loads.y) < 2);

  const search = catalogue.getByRole('searchbox', { name: 'Search all tools' });
  await search.fill('biaxial footing');
  await catalogue.getByRole('link', { name: /Pad footing/ }).waitFor();
  assert.equal(await catalogue.getByRole('link', { name: /NZS 1170 loads/ }).count(), 0);
  await search.fill('no tools should match this phrase');
  await catalogue.getByText('No tools match your search.').waitFor();
  await search.fill('a');
  const pages = catalogue.getByRole('navigation', { name: 'Tool pages' });
  await pages.getByRole('button', { name: 'Next tools' }).waitFor();
  assert.equal(await catalogue.getByRole('link').count(), 12);
  await page.screenshot({ path: path.join(output, 'toolbox-search-desktop.png') });
  await pages.getByRole('button', { name: 'Next tools' }).click();
  assert.ok((await catalogue.getByRole('link').count()) < 12);
  assert.equal(await pages.getByRole('button', { name: 'Next tools' }).isDisabled(), true);
  await pages.getByRole('button', { name: 'Previous tools' }).click();
  assert.equal(await catalogue.getByRole('link').count(), 12);
  await catalogue.getByRole('button', { name: 'Clear search' }).click();
  assert.equal(await search.inputValue(), '');
  await catalogue.getByRole('link', { name: /NZS 1170 loads/ }).waitFor();
  checks.push('Toolbox grid, cross-category search, empty results, and forward/back pagination');
  await series.getByRole('button', { name: 'Timber', exact: true }).click();
  assert.equal(await page.getByRole('link', { name: /Plywood shear wall/ }).getAttribute('href'),
    '/editor/one/toolbox/tools/plywood-shear-wall');
  await series.getByRole('button', { name: 'Concrete', exact: true }).click();
  await page.getByRole('link', { name: /Concrete beam \(NZS 3101\)/ }).click();
  await page.getByRole('heading', { name: 'Concrete beam (NZS 3101)', exact: true }).waitFor();
  await page.getByRole('status').filter({ hasText: /Units: mm, MPa, kN/ }).waitFor();
  await page.getByRole('link', { name: 'Back to Project' }).click();
  await series.getByRole('button', { name: 'Ground & foundations', exact: true }).click();
  await page.getByRole('link', { name: /Differential settlement/ }).click();
  await page.getByText('Maximum settlement (mm)', { exact: true }).first().waitFor();
  await page.getByRole('link', { name: 'Back to Project' }).click();
  await series.getByRole('button', { name: 'Structural analysis & sections', exact: true }).click();
  await page.getByRole('link', { name: /Section properties/ }).click();

  const run = page.getByRole('button', { name: 'Run & save check' });
  await page.getByLabel('Shape', { exact: true }).selectOption('rectangle');
  await page.getByRole('textbox', { name: 'Target reference' }).fill('B-12');
  await page.evaluate(() => { window.__dropNextCheck = true; });
  await run.click();
  await page.getByRole('alert').waitFor();
  await run.click();
  await page.getByRole('link', { name: 'CHK-0001', exact: true }).waitFor();
  await page.getByLabel('Check target').selectOption('substructure');
  await page.getByRole('textbox', { name: 'Target reference' }).fill('North frame');
  await run.click();
  await page.getByRole('link', { name: 'CHK-0002', exact: true }).waitFor();
  await page.getByRole('link', { name: 'Back to Project' }).click();
  await page.getByRole('link', { name: /CHK-0001.*B-12/ }).click();
  await page.getByText('Inputs from CHK-0001').waitFor();
  assert.equal(await page.getByLabel('Shape', { exact: true }).inputValue(), 'rectangle');
  assert.equal(await page.getByRole('textbox', { name: 'Target reference' }).inputValue(), 'B-12');
  await page.getByRole('link', { name: 'Back to Project' }).click();
  await tools.getByRole('link', { name: /CHK-0002.*North frame/ }).waitFor();
  assert.equal((await calls()).lists, 6);
  checks.push('Project tools save isolated numbered snapshots and recover a lost response without duplicating a check');
  await page.screenshot({ path: path.join(output, 'project-workspace-desktop.png') });

  await page.setViewportSize({ width: 390, height: 844 });
  const mobileWorkspace = await workspace.boundingBox(), mobileTools = await tools.boundingBox();
  assert.ok(mobileWorkspace.y + mobileWorkspace.height <= mobileTools.y);
  assert.equal(await page.getByRole('main').evaluate(node => node.scrollWidth <= node.clientWidth), true);
  await tools.getByRole('heading', { name: 'Check history' }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(output, 'project-toolbox-mobile.png'), fullPage: true });
  checks.push('Project workspace and Toolbox stack and scroll on mobile');
  await page.setViewportSize({ width: 1280, height: 900 });
  const toolHrefs = new Set();
  for (const category of await series.getByRole('button').all()) {
    await category.click();
    for (const link of await catalogue.getByRole('link').all()) toolHrefs.add(await link.getAttribute('href'));
  }
  assert.equal(toolHrefs.size, 16);
  for (const href of toolHrefs) {
    await page.goto(origin + href, { waitUntil: 'domcontentloaded' });
    const toolbar = page.locator('.sx-toolbar').first();
    const kind = toolbar.getByLabel('Check target', { exact: true });
    const reference = toolbar.getByRole('textbox', { name: 'Target reference', exact: true });
    const save = toolbar.getByRole('button', { name: 'Run & save check', exact: true });
    const copy = toolbar.getByRole('button', { name: /^Copy (results|to spreadsheet)$/ });
    await save.waitFor();
    assert.equal(await page.getByLabel('Check target', { exact: true }).count(), 1, href);
    assert.equal(await page.getByLabel('Target reference', { exact: true }).count(), 1, href);
    assert.equal(await page.getByText('Results below are a live preview.', { exact: false }).count(), 0, href);
    assert.equal(await kind.getAttribute('class'), 'sx-select', href);
    assert.match(await reference.getAttribute('class'), /sx-select/, href);
    const [kindBox, referenceBox, saveBox, copyBox] = await Promise.all(
      [kind, reference, save, copy].map(control => control.boundingBox())
    );
    assert.equal(kindBox.height, referenceBox.height, href);
    assert.equal(saveBox.height, copyBox.height, href);
    assert.ok(saveBox.x + saveBox.width <= copyBox.x && Math.abs(saveBox.y - copyBox.y) < 2, href);
    for (const label of ['Project', 'Connection ref', 'Beam ref', 'Column ref', 'Wall ref']) {
      assert.equal(await toolbar.getByLabel(label, { exact: true }).count(), 0, href);
    }

    if (href.endsWith('/timber-screw-connection')) {
      assert.ok(referenceBox.x + referenceBox.width < saveBox.x);
      assert.equal(await save.isDisabled(), true);
      await reference.fill('C-27');
      await page.getByRole('heading', { name: /Plan of the lap splice.*C-27/ }).waitFor();
      await save.click();
      const check = page.getByRole('link', { name: 'CHK-0001', exact: true });
      await check.waitFor();
      await toolbar.screenshot({ path: path.join(output, 'timber-screw-check-toolbar.png') });
      await check.click();
      await page.getByText('Inputs from CHK-0001', { exact: true }).waitFor();
      assert.equal(await page.getByLabel('Target reference', { exact: true }).inputValue(), 'C-27');
      await page.setViewportSize({ width: 390, height: 844 });
      assert.equal(await toolbar.evaluate(node => node.scrollWidth <= node.clientWidth), true);
      await page.setViewportSize({ width: 1280, height: 900 });
    }
  }
  checks.push('All 16 tool pages share the integrated check controls, with Timber screw drawing reference, save, history restore and mobile layout verified');
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  await writeFile(path.join(output, 'receipt.json'), JSON.stringify({ localOnly: true, checks, errors, blocked, calls: await calls() }, null, 2));
  console.log(`PASS: ${checks.length} local project-cache browser groups; zero hosted requests`);
} finally { if (browser) await browser.close(); await server.close(); }
