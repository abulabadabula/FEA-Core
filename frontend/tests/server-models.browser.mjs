// Local UI only. All server models are in-memory fixtures; block every external request.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const root = fileURLToPath(new URL('..', import.meta.url)), output = path.resolve(root, '../.operations/ui-server-models');
await mkdir(output, { recursive: true });
const server = await createServer({ root, envDir: false,
  define: { 'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('local'), 'import.meta.env.VITE_FEA_API_URL': JSON.stringify('http://127.0.0.1:1'), 'import.meta.env.VITE_SUPABASE_URL': 'undefined' },
  server: { host: '127.0.0.1', port: 0, open: false, hmr: false },
  plugins: [{ name: 'server-model-fixture', enforce: 'pre', load(id) {
    if (id.replaceAll('\\', '/').endsWith('/src/contexts/AuthContext.tsx')) return 'export function useAuth(){return window.__analysisTestAuth;}';
  }, configureServer(vite) { vite.middlewares.use(async (req, res, next) => {
    if (!req.url?.startsWith('/projects') && !req.url?.startsWith('/editor/')) return next();
    res.setHeader('Content-Type', 'text/html'); res.end(await vite.transformIndexHtml('/projects', '<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/server-models.tsx"></script></body></html>'));
  }); } }],
});
let browser; const errors = [], blocked = [], checks = [];
const project = '00000000-0000-4000-8000-000000000001';
try {
  await server.listen(); const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({ headless: true, ...(process.env.FEA_BROWSER_EXECUTABLE ? { executablePath: process.env.FEA_BROWSER_EXECUTABLE } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin || url.pathname.startsWith('/api/')) { blocked.push(url.origin + url.pathname); return route.abort(); }
    return route.continue();
  });
  context.on('page', p => p.on('pageerror', e => errors.push(e.message)));
  const page = await context.newPage(); page.setDefaultTimeout(15000);
  await page.goto(origin + '/projects', { waitUntil: 'domcontentloaded', timeout: 60000 });
  const openProject = async name => { await page.getByRole('button', { name: `Open Project ${name}`, exact: true }).click(); await page.getByRole('button', { name: '2D FEA', exact: true }).waitFor(); };
  const selectModel = async dimension => {
    const modelId = `00000000-0000-4000-8000-${String(10 + dimension).padStart(12, '0')}`;
    await page.waitForFunction(id => document.querySelector('select[aria-label="Server model"]')?.value === id
      && !document.querySelector('select[aria-label="Server model"]').disabled
      && document.querySelector('select[aria-label="Saved model branch"]')?.selectedOptions[0]?.text.startsWith('main ·'), modelId);
  };
  const confirmLoad = async () => { await page.getByRole('button', { name: 'Load saved revision', exact: true }).click(); };
  const reopen = async () => { await page.getByRole('button', { name: 'File', exact: true }).click(); await page.getByRole('menuitem', { name: 'Open Server Model…', exact: true }).click(); await page.getByLabel('Server model', { exact: true }).waitFor(); };
  const key = dimension => `test-pdf:fea${dimension}d:/editor/${project}`;
  await openProject('A');
  assert.equal(await page.getByRole('button', { name: '3D FEA', exact: true }).isVisible(), true);
  assert.equal((await page.evaluate(() => window.__calls.reads)).length, 0);
  checks.push('project entry resets a stale 3D mode before any workspace mounts');
  await page.getByRole('button', { name: '2D FEA', exact: true }).click();
  await selectModel(2);
  assert.equal(await page.getByRole('button', { name: 'Load saved revision', exact: true }).isEnabled(), true);
  assert.equal(await page.evaluate(() => window.__calls.reads.filter(([name]) => name === 'revision').length), 0);
  const initial = await page.evaluate(k => localStorage.getItem(k), key(2));
  await confirmLoad(); await page.getByRole('dialog').waitFor({ state: 'hidden' });
  let source = JSON.parse(await page.evaluate(k => localStorage.getItem(k), key(2)));
  assert.equal(source.nodes[0].id, 17);
  assert.deepEqual(JSON.parse(await page.evaluate(k => localStorage.getItem(k + ':before-server-load'), key(2))).nodes, JSON.parse(initial).nodes);
  assert.equal((await page.evaluate(() => window.__calls.saves)).length, 0);
  assert.equal(await page.evaluate(() => window.__calls.submitted), 0);
  checks.push('fresh-device 2D read restores geometry only after confirmation and preserves the previous local draft');
  await page.getByRole('button',{name:'File',exact:true}).click();
  await page.getByRole('menuitem',{name:'Save Model',exact:true}).click();
  await page.waitForTimeout(200);
  assert.equal(await page.evaluate(()=>window.__calls.creates),0);
  assert.equal(await page.evaluate(()=>window.__calls.submitted),0);
  const bound=await page.evaluate(()=>JSON.parse(localStorage.getItem('fea-analysis/1:alice:00000000-0000-4000-8000-000000000001:2')).binding);
  assert.equal(bound.model.model_id.endsWith('12'),true);
  assert.equal(bound.etag,'"branch:00000000-0000-4000-8000-000000000022:3"');
  checks.push('Save Model preserves the loaded model, branch and ETag without submitting a solve');
  await page.getByRole('button', { name: 'Back to Projects', exact: true }).click();
  await openProject('B'); assert.equal(await page.getByRole('button', { name: '3D FEA', exact: true }).isVisible(), true);
  await page.getByRole('button', { name: 'Back to Projects', exact: true }).click(); await openProject('A');
  await page.getByRole('button', { name: '3D FEA', exact: true }).click(); await selectModel(3); await confirmLoad(); await page.getByRole('dialog').waitFor({ state: 'hidden' });
  source = JSON.parse(await page.evaluate(k => localStorage.getItem(k), key(3)));
  assert.equal(source.model.nodes[0].id, 29); assert.equal(source.library.materials[0].name, 'Server-only material');
  assert.equal(await page.evaluate(() => window.__store.getState().properties.materials[0].name), 'Server-only material');
  checks.push('switching projects returns to the launcher and 3D restores the complete saved property library');
  await reopen();
  const downloadEvent = page.waitForEvent('download'); await page.getByRole('button', { name: 'Download previous local draft', exact: true }).click();
  const download = await downloadEvent; assert.equal(download.suggestedFilename(), 'fea3d-before-server-load.json');
  checks.push('the bounded local backup is downloadable for Import JSON recovery');
  await selectModel(3); const before = await page.evaluate(k => localStorage.getItem(k), key(3));
  await page.evaluate(() => { window.__badHash = true; }); await confirmLoad(); await page.getByRole('alert').filter({ hasText: 'CHECKSUM_INVALID' }).waitFor();
  assert.equal(await page.evaluate(k => localStorage.getItem(k), key(3)), before);
  await page.getByRole('button', { name: 'Keep current local draft', exact: true }).click();
  await page.evaluate(() => { window.__badHash = false; window.__revisionDelay = 500; });
  await reopen(); await selectModel(3); await confirmLoad(); await page.evaluate(() => window.__navigate('/projects'));
  await page.getByRole('button', { name: 'Open Project A', exact: true }).waitFor(); await page.waitForTimeout(650);
  assert.equal(await page.evaluate(k => localStorage.getItem(k), key(3)), before);
  checks.push('checksum failures and late reads after navigation never replace local geometry');
  await page.evaluate(() => { window.__revisionDelay = 0; window.__listDelay = 500; });
  await openProject('A'); await page.getByRole('button', { name: '2D FEA', exact: true }).click();
  await page.evaluate(() => window.__identity('bob'));
  await page.getByRole('button', { name: '2D FEA', exact: true }).waitFor(); await page.getByRole('button', { name: '2D FEA', exact: true }).click();
  await page.getByText(/No 2D models on this page/).waitFor();
  assert.equal(await page.getByLabel('Server model', { exact: true }).locator('option').count(), 1);
  assert.equal(await page.evaluate(() => localStorage.getItem(`fea-analysis/1:bob:${location.pathname.split('/').at(-1)}:2`)), null);
  checks.push('identity switch resets module state and fences the old account model directory');
  await page.getByRole('button', { name: 'Keep current local draft', exact: true }).click();
  await page.evaluate(() => { window.__deny = true; window.__listDelay = 0; });
  await reopen(); await page.getByRole('alert').filter({ hasText: 'AUTH_INVALID' }).waitFor();
  const reads = (await page.evaluate(() => window.__calls.reads)).length; await page.waitForTimeout(250);
  assert.equal((await page.evaluate(() => window.__calls.reads)).length, reads);
  checks.push('denied reads show an error without automatic retries or server writes');
  await page.getByRole('button', { name: 'Keep current local draft', exact: true }).click();
  await page.evaluate(() => { window.__deny = false; window.__seedPendingBatch(); window.__identity('alice'); });
  await page.getByRole('button', { name: '3D FEA', exact: true }).click(); await selectModel(3);
  const retainedBackup = await page.evaluate(k => localStorage.getItem(k + ':before-server-load'), key(3));
  await confirmLoad(); await page.getByRole('alert').filter({ hasText: 'A saved analysis task still needs to finish or be cancelled' }).waitFor();
  assert.equal(await page.evaluate(k => localStorage.getItem(k + ':before-server-load'), key(3)), retainedBackup);
  assert.equal(await page.evaluate(k => localStorage.getItem(k), key(3)), before);
  assert.equal(await page.evaluate(() => window.__calls.submitted), 0);
  checks.push('an unresolved batch prevents workspace replacement without changing its journal or previous backup');
  await page.getByRole('button', { name: 'Keep current local draft', exact: true }).click();
  await page.evaluate(() => window.__identity('bob'));
  await page.getByRole('button', { name: '3D FEA', exact: true }).waitFor();
  const batchKey = await page.evaluate(() => {
    const key = window.__seedPendingBatch(true);
    window.__identity('alice');
    return key;
  });
  await page.getByRole('button', { name: '3D FEA', exact: true }).click();
  await selectModel(3); await confirmLoad();
  await page.getByRole('alert').filter({ hasText: 'A saved analysis task still needs to finish or be cancelled' }).waitFor();
  assert.equal(await page.evaluate(k => JSON.parse(localStorage.getItem(k)).entries[0].state, batchKey), 'queued');
  assert.equal(await page.evaluate(k => localStorage.getItem(k + ':before-server-load'), key(3)), retainedBackup);

  await page.getByRole('button', { name: 'Keep current local draft', exact: true }).click();
  await page.evaluate(() => {
    window.__savedRun.state = 'paused';
    window.__savedRun.jobs[0].state = 'succeeded';
    window.__savedRun.jobs[0].event_sequence = 4;
  });
  await reopen(); await selectModel(3); await confirmLoad();
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  assert.equal(await page.evaluate(k => localStorage.getItem(k), batchKey), null);
  assert.equal(JSON.parse(await page.evaluate(k => localStorage.getItem(k), key(3))).model.nodes[0].id, 29);
  assert.equal(await page.evaluate(() => window.__calls.reads.filter(([name]) => name === 'runStatus').length), 2);
  assert.equal(await page.evaluate(() => window.__calls.submitted), 0);
  checks.push('a saved cloud run is checked read-only and permits loading once the server confirms that no task is active');
  // This saved model has a stale local lock from its interrupted run.
  await page.evaluate(() => window.__identity('bob'));
  await page.getByRole('button', { name: '3D FEA', exact: true }).waitFor();
  const automaticRecovery = await page.evaluate(() => {
    const batch = window.__seedPendingBatch(true);
    const lock = batch.replace('fea-static-batch', 'fea-model-lock') + ':00000000-0000-4000-8000-000000000013';
    localStorage.setItem(lock, JSON.stringify({ version: 1, locked: true, manual: false }));
    window.__recoverRun = true;
    window.__foreignRecovery = true;
    window.__identity('alice');
    return { batch, lock };
  });
  await page.getByRole('button', { name: '3D FEA', exact: true }).click();
  await selectModel(3); await confirmLoad();
  await page.getByRole('alert').filter({ hasText: 'API_MODEL_BINDING_INVALID' }).waitFor();
  assert.ok(await page.evaluate(k => localStorage.getItem(k), automaticRecovery.batch));
  assert.ok(await page.evaluate(k => localStorage.getItem(k), automaticRecovery.lock));
  await page.evaluate(() => { window.__foreignRecovery = false; });
  await confirmLoad();
  await page.getByRole('dialog').waitFor({ state: 'hidden' });
  await page.getByRole('button', { name: 'Lock model', exact: true }).waitFor();
  assert.equal(await page.evaluate(k => localStorage.getItem(k), automaticRecovery.batch), null);
  assert.equal(await page.evaluate(k => localStorage.getItem(k), automaticRecovery.lock), null);
  assert.equal(await page.evaluate(() => window.__savedRun.jobs[0].state), 'cancelled');
  assert.equal(await page.evaluate(() => window.__calls.submitted), 0);
  assert.equal(await page.evaluate(() => window.__calls.reads.filter(([name]) => name === 'runStatus').length), 2);
  checks.push('model open uses a scoped recovery receipt to clear a queued run and automatic lock without resubmitting');
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  await page.screenshot({ path: path.join(output, 'server-model-dialog.png'), fullPage: true });
  await writeFile(path.join(output, 'receipt.json'), JSON.stringify({ localOnly: true, passed: true, checks, errors, blocked }, null, 2));
  console.log(JSON.stringify({ passed: true, checks: checks.length, externalRequests: blocked.length }));
} finally { await browser?.close(); await server.close(); }
