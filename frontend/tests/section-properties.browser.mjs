// Explicit local-only browser regression. Does not read production env or call hosted services.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const root = fileURLToPath(new URL('..', import.meta.url));
const output = path.resolve(root, '../.operations/section-properties');
await mkdir(output, { recursive: true });
const server = await createServer({
  root, envDir: false,
  define: { 'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('local'), 'import.meta.env.VITE_FEA_API_URL': 'undefined', 'import.meta.env.VITE_SUPABASE_URL': 'undefined' },
  server: { host: '127.0.0.1', port: 0, open: false },
  plugins: [{ name: 'local-section-fixture', configureServer(vite) {
    vite.middlewares.use(async (request, response, next) => {
      if (request.url !== '/__section-ui') return next();
      const html = await vite.transformIndexHtml('/__section-ui', '<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/section-properties.tsx"></script></body></html>');
      response.setHeader('Content-Type', 'text/html'); response.end(html);
    });
  } }],
});
let browser;
const errors = [], blocked = [];
try {
  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({ headless: true, ...(process.env.FEA_BROWSER_EXECUTABLE ? { executablePath: process.env.FEA_BROWSER_EXECUTABLE } : {}) });
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin || url.pathname.startsWith('/api/')) { blocked.push(url.origin + url.pathname); return route.abort(); }
    return route.continue();
  });
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + '/__section-ui', { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: 'New section', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Section property preview').waitFor();
  assert.match(await dialog.getByLabel('Section property preview').innerText(), /automatic/);
  await dialog.locator('input').first().fill('Auto rectangle');
  await dialog.getByLabel('Width (mm)', { exact: true }).fill('100');
  await dialog.getByLabel('Height (mm)', { exact: true }).fill('200');
  await dialog.getByRole('button', { name: 'Add Section', exact: true }).click();
  const read = () => page.evaluate(() => window.__sectionStore.getState().properties.sections.at(-1));
  const first = await read();
  assert.equal(first.area, 20000); assert.equal(first.shear.Ay, 20000 * 5 / 6);
  assert.equal(first.torsion.version, 'section-geometry/1');
  await page.screenshot({ path: path.join(output, 'automatic-create.png') });
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Edit last section', exact: true }).click();
  await dialog.getByLabel('Width (mm)', { exact: true }).fill('200');
  await dialog.getByLabel('Height (mm)', { exact: true }).fill('400');
  await dialog.getByRole('button', { name: 'Save changes', exact: true }).click();
  const edited = await read();
  assert.equal(edited.torsion.J, first.torsion.J * 16);
  assert.equal(edited.shear.Ay, first.shear.Ay * 4);
  await page.getByRole('button', { name: 'Edit last section', exact: true }).click();
  await dialog.locator('summary').click();
  await dialog.getByLabel('Torsion J (mm⁴)', { exact: true }).fill('123456');
  await dialog.getByRole('button', { name: 'Save changes', exact: true }).click();
  await dialog.getByText('Torsion J requires a positive finite value in mm⁴ and a nonempty source.', { exact: true }).waitFor();
  await dialog.getByLabel('Torsion J source', { exact: true }).fill('Verified fixture catalog');
  await dialog.getByRole('button', { name: 'Save changes', exact: true }).click();
  assert.equal((await read()).torsion.J, 123456);
  await page.getByRole('button', { name: 'Edit last section', exact: true }).click();
  await dialog.locator('input').first().fill('Renamed rectangle');
  await dialog.getByRole('button', { name: 'Save changes', exact: true }).click();
  assert.equal((await read()).torsion.source, 'Verified fixture catalog');
  await page.getByRole('button', { name: 'Edit last section', exact: true }).click();
  await dialog.locator('summary').click();
  await dialog.getByRole('button', { name: 'Restore automatic values', exact: true }).click();
  await dialog.getByRole('button', { name: 'Save changes', exact: true }).click();
  assert.equal((await read()).torsion.J, edited.torsion.J);
  await page.evaluate(() => window.__legacySection());
  const library = await page.evaluate(() => window.__sectionStore.getState().properties);
  assert.ok(library.sections.every(section => section.torsion?.J > 0));
  await writeFile(path.join(output, 'library.json'), JSON.stringify(library, null, 2));
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  console.log('Local section UI passed: automatic create/edit, provenance validation, supplied-value preservation, restore automatic and legacy library migration; no hosted requests.');
} finally { await browser?.close(); await server.close(); }
