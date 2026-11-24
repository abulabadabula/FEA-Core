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
  assert.equal(await dialog.getByText('Local checks passed. Analysis plan review is still required.', { exact: true }).count(), 1);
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
  await dialog.getByRole('heading', { name: 'Submit and follow progress', exact: true }).waitFor();
  await dialog.getByRole('button', { name: 'View results', exact: true }).last().click();
  await dialog.getByRole('heading', { name: 'Analysis results', exact: true }).waitFor();
  assert.equal(await dialog.getByRole('button', { name: 'Submit reviewed plan', exact: true }).count(), 0);
  await dialog.getByRole('button', { name: 'Show on model canvas', exact: true }).waitFor();
  assert.equal(await dialog.getByLabel('Frozen result geometry', { exact: true }).count(), 0);
  assert.ok((await dialog.getByLabel('Result memory status', { exact: true }).innerText()).includes('ready in memory'));
  await page.screenshot({ path: path.join(output, 'memory-visualization.png') });
  await dialog.getByLabel('Result view mode', { exact: true }).selectOption('diagram');
  await page.waitForFunction(() => document.querySelector('[aria-label="Result view status"]')?.textContent?.startsWith('ready'));
  assert.equal(await dialog.getByLabel('Result view field', { exact: true }).inputValue(), 'member_force');
  await dialog.getByLabel('Result view field', { exact: true }).selectOption('member_moment');
  await page.waitForFunction(() => document.querySelector('[aria-label="Result view status"]')?.textContent?.startsWith('ready'));
  assert.equal(await dialog.getByLabel('Result view field', { exact: true }).inputValue(), 'member_moment');
  await page.screenshot({ path: path.join(output, 'memory-moment.png') });
  await dialog.getByLabel('Result view mode', { exact: true }).selectOption('deformation');
  await dialog.getByLabel('Result view component', { exact: true }).selectOption('UY');
  await dialog.getByRole('button', { name: 'Data table', exact: true }).click();
  assert.equal(await dialog.getByRole('button', { name: 'Load result slice', exact: true }).count(), 0);
  await dialog.getByLabel('Result field', { exact: true }).selectOption('member_force');
  await dialog.getByLabel('Result entity', { exact: true }).selectOption('frame:1');
  await dialog.getByLabel('Result case', { exact: true }).selectOption('case:1');
  await dialog.getByRole('table', { name: 'Frozen result table' }).waitFor();
  assert.equal(await dialog.getByLabel('Result entity', { exact: true }).inputValue(), 'frame:1');
  await page.screenshot({ path: path.join(output, 'results-desktop.png') });
  await dialog.getByRole('button', { name: 'Probe result row 1', exact: true }).click();
  await dialog.getByRole('heading', { name: 'Exact result probe · float64', exact: true }).waitFor();
  checks.push('instant cached tables and exact-value inspection without per-field loading');
  await dialog.getByRole('button', { name: 'Export', exact: true }).click();
  await dialog.getByRole('button', { name: 'Clear tables', exact: true }).click();
  assert.ok(await dialog.getByRole('button', { name: 'Download selected tables', exact: true }).isDisabled());
  await dialog.getByRole('checkbox', { name: 'Export Joint displacements', exact: true }).check();
  await dialog.getByRole('checkbox', { name: 'Export Member forces', exact: true }).check();
  await page.screenshot({ path: path.join(output, 'memory-export.png') });
  const downloadPromise = page.waitForEvent('download');
  await dialog.getByRole('button', { name: 'Download selected tables', exact: true }).click();
  const download = await downloadPromise;
  const csvPath = path.join(output, 'selected-tables.csv'); await download.saveAs(csvPath);
  const csv = await (await import('node:fs/promises')).readFile(csvPath, 'utf8');
  assert.ok(csv.includes('nodal_translation')); assert.ok(csv.includes('member_force')); assert.ok(!csv.includes(',member_moment,'));
  await dialog.getByLabel('Export format', { exact: true }).selectOption('json');
  const jsonPromise = page.waitForEvent('download'); await dialog.getByRole('button', { name: 'Download selected tables', exact: true }).click();
  const jsonDownload = await jsonPromise, jsonPath = path.join(output, 'selected-tables.json'); await jsonDownload.saveAs(jsonPath);
  const exported = JSON.parse(await (await import('node:fs/promises')).readFile(jsonPath, 'utf8'));
  assert.ok(exported.rows.every(row => ['nodal_translation', 'member_force'].includes(row.field))); assert.ok(exported.provenance.raw_checksum);
  await dialog.getByRole('button', { name: 'Data table', exact: true }).click();
  assert.equal(await dialog.getByLabel('Result field', { exact: true }).inputValue(), 'member_force');
  assert.equal(await dialog.getByLabel('Result entity', { exact: true }).inputValue(), 'frame:1');
  await dialog.getByRole('button', { name: 'Export', exact: true }).click();
  assert.equal(await dialog.getByRole('checkbox', { name: 'Export Joint rotations', exact: true }).isChecked(), false);
  const calls = await page.evaluate(() => window.__calls);
  assert.equal(calls.submit, 1); assert.equal(calls.query.length, 0); assert.equal(calls.downloads, 1); assert.equal(calls.serverExports, 0); assert.equal(calls.cancelled, 0);
  checks.push('one verified download serves table changes, automatic graphs, probes and multi-table CSV/JSON exports');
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
  await page.getByRole('button', { name: 'Open results', exact: true }).click();
  await dialog.getByLabel('Result memory status', { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.__calls.downloads), 1);
  await page.evaluate(() => { window.__denyDownload = true; window.__changeIdentity('another-local-user'); });
  await dialog.getByRole('button', { name: 'Retry result download', exact: true }).waitFor();
  assert.equal(await dialog.getByRole('table', { name: 'Frozen result table' }).count(), 0);
  await page.evaluate(() => { window.__denyDownload = false; });
  await dialog.getByRole('button', { name: 'Retry result download', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[aria-label="Result memory status"]')?.textContent?.includes('ready in memory'));
  checks.push('memory survives dialog closure; identity changes hide old data and failed downloads retry explicitly');
  await page.goto(origin + '/__analysis-ui?module=memory-initial', { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'Open results', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[aria-label="Result memory status"]')?.textContent?.includes('ready in memory'));
  assert.equal(await page.evaluate(() => window.__calls.downloads), 1);
  checks.push('StrictMode effect replay coalesces an initially enabled cache into one download');
  await page.goto(origin + '/__analysis-ui?module=gravity-check', { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'Open checks', exact: true }).click();
  await dialog.getByLabel('Model check summary', { exact: true }).getByText(/GRAVITY_REQUIRED/).waitFor();
  assert.equal(await dialog.getByLabel('Gravity and mesh settings', { exact: true }).getAttribute('open'), '');
  await dialog.getByRole('button', { name: 'Save revision', exact: true }).click();
  await dialog.getByText('Input revision saved. Analysis readiness still requires plan review.', { exact: true }).waitFor();
  assert.ok(await dialog.getByRole('button', { name: 'Continue to load case', exact: true }).isDisabled());
  await dialog.getByRole('button', { name: '2. Case & plan', exact: true }).click();
  assert.ok(await dialog.getByRole('button', { name: 'Review analysis plan', exact: true }).isDisabled());
  assert.equal(await page.evaluate(() => window.__calls.review), 0);
  await dialog.getByRole('button', { name: 'Edit gravity settings', exact: true }).click();
  await dialog.getByLabel('Gravity X (m/s²)', { exact: true }).fill('0');
  await dialog.getByLabel('Gravity Y (m/s²)', { exact: true }).fill('-9.81');
  await dialog.getByRole('button', { name: 'Apply model gravity', exact: true }).click();
  assert.equal(await dialog.getByLabel('Model check summary', { exact: true }).getByText(/GRAVITY_REQUIRED/).count(), 0);
  assert.ok(await dialog.getByRole('button', { name: 'Continue to load case', exact: true }).isDisabled(), 'changed gravity must be saved again');
  await dialog.getByRole('button', { name: 'Save revision', exact: true }).click();
  await dialog.getByText('Input revision saved. Analysis readiness still requires plan review.', { exact: true }).waitFor();
  await dialog.getByRole('button', { name: 'Continue to load case', exact: true }).click();
  await dialog.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
  await dialog.getByRole('heading', { name: 'Submit and follow progress', exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.__calls.review), 1);
  assert.equal(await page.evaluate(() => window.__calls.submit), 0);
  checks.push('missing self-weight gravity appears in model checks, blocks review without requests, and requires a new save after correction');
  for (const dimension of ['2d', '3d', '3d-local']) {
    await page.goto(origin + '/__analysis-ui?module=' + dimension, { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Check model', exact: true }).click();
    await dialog.getByRole('heading', { name: 'Run analysis', exact: true }).waitFor();
    const module = dimension.startsWith('3d') ? '3d' : '2d';
    const left = module === '2d' ? page.getByLabel('2D modeling inputs', { exact: true }) : page.getByLabel('3D left panel', { exact: true });
    assert.equal(await left.locator('[aria-label="Analysis workflow"]').count(), 0);
    assert.equal(await page.getByLabel('Modeling tools', { exact: true }).getByRole('button', { includeHidden: true }).count(), 8);
    await page.screenshot({ path: path.join(output, dimension + '-compute.png') });
    await dialog.getByRole('button', { name: 'Inspect objects', exact: true }).first().click();
    assert.equal(await page.getByRole('dialog').count(), 0);
    assert.ok((await left.innerText()).includes('1'));
    await page.getByRole('button', { name: 'Analyze', exact: true }).click();
    await page.getByRole('menuitem', { name: 'View Results…', exact: true }).click();
    await page.getByLabel('Result directory', { exact: true }).waitFor();
    assert.equal(await page.getByRole('dialog').count(), 0);
    await page.getByRole('button', { name: 'Preprocessing', exact: true }).click();
    checks.push(`${dimension}: popup checks, left entity inspection, shared results menu, unified toolbar with eight modeling actions`);
  }
  for (const dimension of ['2d', '3d']) for (const amplitude of [1e-12, 1e12]) {
    await page.goto(origin + `/__analysis-ui?module=${dimension}-result&amplitude=${amplitude}`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Analyze', exact: true }).click();
    await page.getByRole('menuitem', { name: 'View Results…', exact: true }).click();
    await page.getByLabel('Result directory', { exact: true }).waitFor();
    assert.equal(await page.getByLabel('Deformation scale mode', { exact: true }).inputValue(), 'auto');
    assert.equal(await page.getByRole('dialog').count(), 0);
    const graph = page.getByLabel('Frozen result geometry', { exact: true });
    await graph.waitFor();
    assert.equal(await graph.getAttribute('data-scale-mode'), 'auto');
    const markers = graph.locator('[data-result-sample="true"]'); await markers.first().waitFor();
    const measured = await markers.evaluateAll(elements => {
      const available = elements.filter(e => e.getAttribute('data-value') !== 'n/a');
      const offsets = available.map(e => { const a=e.getAttribute('data-origin').split(',').map(Number),b=e.getAttribute('data-position').split(',').map(Number);return Math.hypot(...a.map((v,i)=>b[i]-v)); });
      const bounds = elements.map(e => {const b=e.getBoundingClientRect();return [b.x,b.y,b.width,b.height];});
      return { maximum: Math.max(...offsets), positionsFinite: elements.every(e => e.getAttribute('data-position').split(',').map(Number).every(Number.isFinite)), bounds };
    });
    assert.ok(measured.maximum>0&&measured.positionsFinite);
    const rootBounds = await (dimension==='2d'?page.getByLabel('2D finite element XY canvas',{exact:true}):graph).boundingBox();
    for(const [x,y,width,height] of measured.bounds) {assert.ok(width<=16&&height<=16);assert.ok(x>=rootBounds.x-8&&x+width<=rootBounds.x+rootBounds.width+8&&y>=rootBounds.y-8&&y+height<=rootBounds.y+rootBounds.height+8);}
    await page.screenshot({path:path.join(output,`${dimension}-auto-${amplitude}.png`)});
    assert.ok((await page.getByLabel('Canvas display scale',{exact:true}).innerText()).includes('Automatic'));
    // Existing memory is retained while adjusting only the drawing multiplier.
    await page.getByRole('button', { name: 'Analyze', exact: true }).click();
    await page.getByRole('menuitem', { name: 'View Results…', exact: true }).click();
    await page.getByRole('button', { name: 'True scale (1:1)', exact: true }).click();
    await page.getByLabel('Result display scale', { exact: true }).fill('0.01');
    await page.getByLabel('Deformation scale mode', { exact: true }).selectOption('auto');

    assert.equal(await page.evaluate(()=>window.__calls.downloads),1);
    checks.push(`${dimension}: ${amplitude} displacement multiplier fits the original canvas; popup has controls only; scaling reuses memory`);
  }
  await page.evaluate(() => localStorage.clear()); // Only this loopback fixture origin.
  await page.goto(origin + '/__analysis-ui?module=3d-cloud-static', { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'Analyze', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Run Analysis…', exact: true }).click();
  await page.getByRole('heading', { name: 'Run analysis', exact: true }).waitFor();
  await page.getByText('Runtime and free-tier limits', { exact: true }).click();
  await page.getByText('Free cloud: 2D/3D linear static', { exact: false }).waitFor();
  assert.ok((await page.getByText('3D: supported frames, plates/shells', { exact: false }).innerText()).includes('1000 source and meshed nodes'));
  assert.equal(await page.evaluate(() => window.__calls.submit), 0);
  checks.push('free 3D static availability and mesh/DOF/output limits are visible without submitting any job');
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  await writeFile(path.join(output, 'receipt.json'), JSON.stringify({ checks, errors, blocked, localOnly: true }, null, 2));
  console.log(JSON.stringify({ passed: checks.length, checks, output }));
} finally { await writeFile(path.join(output, 'latest-errors.json'), JSON.stringify({ errors, blocked }, null, 2)); await browser?.close(); await server.close(); }
