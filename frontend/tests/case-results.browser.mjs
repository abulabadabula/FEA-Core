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
    await page.getByText('All completed static cases loaded · 3 cases', { exact: true }).waitFor();
    const selector = page.getByLabel('Cached result load case', { exact: true });
    assert.equal(await selector.locator('option').count(), 4);
    const before = await page.evaluate(() => structuredClone(window.__caseCalls));
    assert.equal(before.downloads.length, 3); assert.equal(new Set(before.downloads).size, 3);
    for (const number of [2, 3, 1, 2]) {
      const value = await selector.locator('option').filter({ hasText: `case:${number}` }).getAttribute('value');
      await selector.selectOption(value);
      await page.getByText(new RegExp(`Deflected shape.*case:${number}$`)).waitFor();
      await page.getByRole('button', { name: 'Data table', exact: true }).click();
      await page.getByRole('table').getByRole('cell', { name: `case:${number}`, exact: true }).first().waitFor();
      await page.getByRole('button', { name: 'Model visualization', exact: true }).click();
    }
    assert.deepEqual(await page.evaluate(() => window.__caseCalls), before, 'switching case/graph/table must not re-read jobs, metadata or artifacts');
    checks.push(`${dimension}D loads all three cases once and switches cases, tables and canvas without network calls`);
    await page.getByRole('button', { name: 'Preprocessing', exact: true }).click();
    await page.getByRole('button', { name: 'Postprocessing', exact: true }).click();
    await page.getByText('All completed static cases loaded · 3 cases', { exact: true }).waitFor();
    assert.deepEqual(await page.evaluate(() => window.__caseCalls), before, 'reopening postprocessing must retain the same result set');
    checks.push(`${dimension}D retains the result set across preprocessing/postprocessing`);
    await page.screenshot({ path: path.join(output, `${dimension}d-cached-cases.png`), fullPage: true });
    await page.evaluate(() => window.__caseIdentity('another-local-owner'));
    await page.waitForFunction(() => !document.querySelector('[aria-label="Cached result load case"]'));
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
