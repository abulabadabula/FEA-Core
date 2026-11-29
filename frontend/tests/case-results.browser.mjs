// All requests are local fixtures. Never use a hosted API, solver or production credentials.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';
const require = createRequire(import.meta.url), { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const root = fileURLToPath(new URL('..', import.meta.url)), output = path.resolve(root, '../.operations/ui-case-results');
await mkdir(output, { recursive: true });
const server = await createServer({ root, envDir: false,
  define: { 'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('local'), 'import.meta.env.VITE_FEA_API_URL': JSON.stringify('http://127.0.0.1:1'), 'import.meta.env.VITE_SUPABASE_URL': 'undefined' },
  server: { host: '127.0.0.1', port: 0, open: false, hmr: false }, plugins: [{ name: 'case-results-fixture', enforce: 'pre', load(id) {
    if (id.replaceAll('\\', '/').endsWith('/src/contexts/AuthContext.tsx')) return 'export function useAuth(){return window.__analysisTestAuth;}';
  }, configureServer(vite) { vite.middlewares.use(async (req, res, next) => {
    if (!req.url?.startsWith('/editor/')) return next();
    res.setHeader('Content-Type', 'text/html'); res.end(await vite.transformIndexHtml('/editor/local', '<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/case-results.tsx"></script></body></html>'));
  }); } }],
});
let browser, debugPage; const errors = [], blocked = [], checks = [];
try {
  await server.listen(); const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({ headless: true, ...(process.env.FEA_BROWSER_EXECUTABLE ? { executablePath: process.env.FEA_BROWSER_EXECUTABLE } : {}) });
  for (const dimension of [2, 3]) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || url.pathname.startsWith('/api/')) { blocked.push(url.origin + url.pathname); return route.abort(); }
      return route.continue();
    });
    const page = await context.newPage(); debugPage = page; page.setDefaultTimeout(30000); page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + `/editor/00000000-0000-4000-8000-000000000001?dimension=${dimension}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.getByRole('button', { name: 'Postprocessing', exact: true }).click();
    const runTab = page.getByRole('tab', { name: 'Run information', exact: true });
    const outputTab = page.getByRole('tab', { name: 'Result Output', exact: true });
    const reportTab = page.getByRole('tab', { name: 'Report', exact: true });
    const calculator = page.getByRole('combobox', { name: 'Calculated case', exact: true });
    assert.equal(await runTab.getAttribute('aria-selected'), 'true');
    await outputTab.click();
    await page.getByText('All completed static cases loaded · 3 cases', { exact: true }).waitFor();
    const tree=page.getByRole('tree',{name:'Analysis results',exact:true});
    const left=page.getByRole('complementary',{name:'Result details',exact:true});
    const right=page.getByRole('complementary',{name:'Result directory',exact:true});
    for(const category of ['Joint output','Member output','Supports'])await tree.getByRole('treeitem',{name:category,exact:true}).waitFor();
    if(dimension===3)await tree.getByRole('treeitem',{name:'Areas / shells',exact:true}).waitFor();
    await tree.getByRole('treeitem',{name:'Member forces',exact:true}).click();
    await left.getByRole('heading',{name:'Member forces',exact:true}).waitFor();
    await tree.getByRole('treeitem',{name:'Member 1 · Member forces',exact:true}).click();
    await page.locator('[data-result-sample][data-field="member_force"][data-entity="frame:1"]').first().waitFor();
    assert.equal(await left.getByRole('article').count()>0,true);
    assert.equal(await right.getByRole('article').count(),0,'the tree must not contain result value cards');
    const fields = new Set(await left.getByRole('article').getByRole('heading').allTextContents());
    for (let i = 0; fields.size === 1 && i < 10; i++) {
      await left.getByRole('button', { name: 'Next samples', exact: true }).click();
      for (const name of await left.getByRole('article').getByRole('heading').allTextContents()) fields.add(name);
    }
    assert.ok(fields.has('Member forces') && fields.size > 1, 'the entity inspector includes its other fields');
    await reportTab.click();
    const report = page.getByRole('tree', { name: 'Report directory' });
    await report.getByRole('treeitem', { name: 'Reports', exact: true }).click();
    await page.getByRole('complementary', { name: 'Report details' }).getByText('Generated reports will appear here.').waitFor();
    assert.equal(await left.count(), 0);
    await outputTab.click();
    await left.getByText(/Member 1/).first().waitFor();
    assert.equal(await page.getByLabel('Result field',{exact:true}).count(),0,'no competing table selector in the left panel');
    checks.push(`${dimension}D tree selects result category/object, left panel shows values, original canvas shows matching samples`);
    const before=await page.evaluate(()=>structuredClone(window.__caseCalls));
    assert.equal(before.downloads.length,3);assert.equal(new Set(before.downloads).size,3);
    for(const number of [2,3,1,2]){
      await calculator.selectOption({ label: `case:${number} · Static` });
      await page.locator(`[data-result-sample][data-field="member_force"][data-entity="frame:1"][data-case="case:${number}"]`).first().waitFor();
      await left.getByRole('article').first().getByText(new RegExp(`case:${number}`)).waitFor();
      assert.equal(await page.locator('[data-result-sample]').evaluateAll(nodes=>nodes.every(node=>node.dataset.entity==='frame:1')),true);
    }
    assert.deepEqual(await page.evaluate(()=>window.__caseCalls),before,'case/tree/canvas changes must remain in memory');
    checks.push(`${dimension}D keeps the selected member result across case switches without network calls`);
    await tree.getByRole('treeitem',{name:'Joint rotations',exact:true}).click();
    await page.locator('[data-result-mode="samples"][data-result-field="nodal_rotation"]').waitFor();
    await left.getByRole('heading',{name:'Joint rotations',exact:true}).waitFor();
    await tree.getByRole('treeitem',{name:'Support reactions — forces',exact:true}).click();
    await page.locator('[data-result-mode="samples"][data-result-field="support_force"]').waitFor();
    await left.getByRole('heading',{name:'Support reactions — forces',exact:true}).waitFor();
    checks.push(`${dimension}D support forces and node rotations use scalar samples, not displacement shapes`);
    if(dimension===3){
      await tree.getByRole('treeitem',{name:'Shell surface stresses',exact:true}).click();
      await page.locator('[data-result-mode="surface"][data-result-field="shell_surface_stress"]').waitFor();
      await left.getByRole('heading',{name:'Shell surface stresses',exact:true}).waitFor();
      await right.getByText('Canvas display settings',{exact:true}).click();
      await right.getByLabel('Result surface side',{exact:true}).selectOption('bottom');
      await page.waitForFunction(()=>Array.from(document.querySelectorAll('[data-result-sample]')).length>0&&Array.from(document.querySelectorAll('[data-result-sample]')).every(node=>node.dataset.surface==='bottom'));
      assert.equal(await left.getByRole('article').filter({hasText:'top'}).count(),0);
      checks.push('3D surface side filters both left values and canvas samples');
    }
    await tree.getByRole('treeitem',{name:'Joint displacements',exact:true}).click();
    await tree.getByRole('treeitem',{name:'Components · Joint displacements',exact:true}).click();
    await tree.getByRole('treeitem',{name:'UY — global Y displacement · Joint displacements',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('[aria-label="Frozen view legend"]')?.textContent?.includes('UY — global Y displacement'));
    assert.equal(await page.locator('[data-result-mode="deformation"]').getAttribute('data-scale-mode'),'auto');
    assert.deepEqual(await page.evaluate(()=>window.__caseCalls),before);
    checks.push(`${dimension}D component selection and deformation scaling update the canvas from memory`);
    await page.screenshot({path:path.join(output,`${dimension}d-result-explorer.png`),fullPage:true});
    await tree.getByRole('treeitem',{name:'Export result tables',exact:true}).click();
    await left.getByRole('heading',{name:'Export results',exact:true}).waitFor();
    const download=page.waitForEvent('download');await left.getByRole('button',{name:'Download selected tables',exact:true}).click();
    assert.match((await download).suggestedFilename(),/\.csv$/);
    assert.deepEqual(await page.evaluate(()=>window.__caseCalls),before);
    checks.push(`${dimension}D export remains a browser download inside the left panel`);
    await page.getByRole('button', { name: 'Preprocessing', exact: true }).click();
    await page.getByRole('button', { name: 'Postprocessing', exact: true }).click();
    await outputTab.click();
    await page.getByText('All completed static cases loaded · 3 cases', { exact: true }).waitFor();
    assert.deepEqual(await page.evaluate(() => window.__caseCalls), before, 'reopening postprocessing must retain the same result set');
    checks.push(`${dimension}D retains the result set across preprocessing/postprocessing`);
    await page.screenshot({ path: path.join(output, `${dimension}d-cached-cases.png`), fullPage: true });
    await page.evaluate(() => window.__caseIdentity('another-local-owner'));
    await page.waitForFunction(() => !document.querySelector('[aria-label="Analysis results"]'));
    assert.equal(await page.locator('[data-result-id]').count(), 0);
    checks.push(`${dimension}D clears visible cached cases on identity change`);
    await context.close();
  }
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  await writeFile(path.join(output, 'receipt.json'), JSON.stringify({ passed: true, localOnly: true, checks, errors, blocked }, null, 2));
  console.log(JSON.stringify({ passed: true, checks: checks.length, externalRequests: blocked.length }));
} catch (failure) {
  if (debugPage && !debugPage.isClosed()) {
    await writeFile(path.join(output, 'failure.json'), JSON.stringify({ errors, blocked, state: await debugPage.evaluate(() => ({ calls: window.__caseCalls, text: document.body.innerText.slice(-7000) })) }, null, 2));
    await debugPage.screenshot({ path: path.join(output, 'failure.png'), fullPage: true });
  }
  throw failure;
} finally { await browser?.close(); await server.close(); }
