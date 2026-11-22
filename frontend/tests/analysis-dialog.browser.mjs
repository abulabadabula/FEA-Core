// Run explicitly and locally: FEA_BROWSER_MODULE points to installed Playwright.
// No production env files are loaded; browser network access is restricted to this local Vite server.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const root = fileURLToPath(new URL('..', import.meta.url));
const output = path.resolve(root, '../.operations/ui-analysis-dialog');
await mkdir(output, { recursive: true });
const server = await createServer({
  root, envDir: false,
  define: { 'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('local'), 'import.meta.env.VITE_FEA_API_URL': JSON.stringify('http://127.0.0.1:1'), 'import.meta.env.VITE_SUPABASE_URL': 'undefined' },
  server: { host: '127.0.0.1', port: 0, open: false },
  plugins: [{
    name: 'local-analysis-ui-fixtures', enforce: 'pre',
    load(id) {
      if (id.replaceAll('\\', '/').endsWith('/src/contexts/AuthContext.tsx')) return 'export function useAuth() { return window.__analysisTestAuth; }';
    },
    configureServer(vite) {
      vite.middlewares.use(async (request, response, next) => {
        if (!request.url?.startsWith('/__analysis-ui')) return next();
        const html = await vite.transformIndexHtml('/__analysis-ui', '<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/analysis-dialog.tsx"></script></body></html>');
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
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin || url.pathname.startsWith('/api/')) { blocked.push(url.origin + url.pathname); return route.abort(); }
    return route.continue();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('console', message => { if (message.type() === 'error') console.error(message.text().slice(0, 350)); });
  page.on('pageerror', error => { errors.push(error.message); console.error('UI error:', error.stack); });
  await page.goto(origin + '/__analysis-ui', { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'Open computation', exact: true }).click();
  let dialog = page.getByRole('dialog');
  await dialog.getByRole('heading', { name: 'Run analysis', exact: true }).waitFor();
  assert.equal(await dialog.getByText('Basic checks passed.', { exact: true }).count(), 1);
  assert.equal(await dialog.getByLabel('Result field', { exact: true }).count(), 0);
  await dialog.getByRole('button', { name: 'Save revision', exact: true }).click();
  await dialog.getByRole('button', { name: 'Continue to load case' }).click();
  await dialog.getByLabel('Analysis load case', { exact: true }).selectOption('case:1');
  await dialog.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
  await dialog.getByRole('heading', { name: 'Submit and follow progress' }).waitFor();
  await dialog.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
  await dialog.getByText('queued · waiting', { exact: true }).waitFor();
  await dialog.getByRole('button', { name: 'Close', exact: true }).last().click();
  assert.equal(await page.getByRole('dialog').count(), 0);
  await page.getByRole('button', { name: 'Open computation', exact: true }).click();
  await dialog.getByRole('heading', { name: 'Submit and follow progress' }).waitFor();
  assert.equal(await dialog.getByRole('button', { name: 'Submit reviewed plan', exact: true }).isDisabled(), true);
  await page.evaluate(() => window.__complete());
  await dialog.getByRole('heading', { name: 'Analysis results', exact: true }).waitFor();
  assert.equal(await dialog.getByRole('button', { name: 'Submit reviewed plan', exact: true }).count(), 0);
  await dialog.getByRole('button', { name: 'Display results', exact: true }).click();
  await dialog.getByRole('button', { name: 'Data table', exact: true }).click();
  await dialog.getByLabel('Result field', { exact: true }).selectOption('member_force');
  await dialog.getByLabel('Result entity ID', { exact: true }).fill('frame:1');
  await dialog.getByRole('button', { name: 'Load result slice', exact: true }).click();
  await dialog.getByRole('table', { name: 'Frozen result slice' }).waitFor();
  assert.equal(await dialog.getByLabel('Result entity ID', { exact: true }).inputValue(), 'frame:1');
  await page.screenshot({ path: path.join(output, 'results-desktop.png') });
  await dialog.getByRole('button', { name: 'Probe result row 1', exact: true }).click();
  await dialog.getByRole('heading', { name: 'Exact result probe · float64', exact: true }).waitFor();
  checks.push('table probing switches to the visible exact-value inspector');
  const calls = await page.evaluate(() => window.__calls);
  assert.equal(calls.submit, 1); assert.equal(calls.query.length, 1); assert.equal(calls.display, 1); assert.equal(calls.cancelled, 0);
  assert.equal(calls.query[0].filter.field, 'member_force'); assert.deepEqual(calls.query[0].filter.entity_ids, ['frame:1']);
  checks.push('check → save → case → review → one submission → feedback → selected result query');
  await dialog.getByRole('button', { name: 'Return to model canvas' }).click();
  await page.evaluate(() => window.__complete());
  assert.equal(await page.getByRole('dialog').count(), 0);
  checks.push('closing does not cancel/resubmit; completion never reopens a closed dialog');
  await page.getByRole('button', { name: 'Open checks', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => {
    const r = document.querySelector('[role="dialog"]')?.getBoundingClientRect();
    return r && r.x >= 0 && r.y >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
  });
  const bounds = await dialog.boundingBox();
  assert.ok(bounds.x >= 0 && bounds.y >= 0 && bounds.width <= 390 && bounds.y + bounds.height <= 844);
  await page.screenshot({ path: path.join(output, 'compute-mobile.png') });
  await page.keyboard.press('Escape');
  assert.equal(await page.getByRole('dialog').count(), 0);
  checks.push('small viewport bounds and Escape dismissal');
  await page.setViewportSize({ width: 1440, height: 1000 });
  for (const dimension of ['2d', '3d', '3d-local']) {
    await page.goto(origin + '/__analysis-ui?module=' + dimension, { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Check model', exact: true }).click();
    await dialog.getByRole('heading', { name: 'Run analysis', exact: true }).waitFor();
    const module = dimension.startsWith('3d') ? '3d' : '2d';
    const left = module === '2d' ? page.getByLabel('2D modeling inputs', { exact: true }) : page.getByLabel('3D left panel', { exact: true });
    assert.equal(await left.locator('[aria-label="Analysis workflow"]').count(), 0);
    assert.equal(await page.getByLabel(`${module.toUpperCase()} FEA toolbar`, { exact: true }).getByRole('button', { includeHidden: true }).count(), 8);
    await page.screenshot({ path: path.join(output, dimension + '-compute.png') });
    await dialog.getByRole('button', { name: 'Inspect objects', exact: true }).first().click();
    assert.equal(await page.getByRole('dialog').count(), 0);
    assert.ok((await left.innerText()).includes('1'));
    await page.getByRole('button', { name: 'Tools', exact: true }).click();
    await page.getByRole('menuitem', { name: 'View Results…', exact: true }).click();
    await dialog.getByRole('heading', { name: 'Analysis results', exact: true }).waitFor();
    await page.keyboard.press('Escape');
    checks.push(`${dimension}: popup checks, left entity inspection, shared results menu, eight-action toolbar`);
  }
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  await writeFile(path.join(output, 'receipt.json'), JSON.stringify({ checks, errors, blocked, localOnly: true }, null, 2));
  console.log(JSON.stringify({ passed: checks.length, checks, output }));
} finally { await writeFile(path.join(output, 'latest-errors.json'), JSON.stringify({ errors, blocked }, null, 2)); await browser?.close(); await server.close(); }
