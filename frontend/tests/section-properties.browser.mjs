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
  server: { host: '127.0.0.1', port: 0, open: false, hmr: false },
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
  await dialog.getByRole('tab', { name: 'Custom' }).click();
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
  await page.getByRole('button', { name: 'New section', exact: true }).click();
  await dialog.getByLabel('Search catalog').fill('W12x26');
  await dialog.getByRole('heading', { name: 'W12X26', exact: true }).waitFor();
  await dialog.getByLabel('Section material').selectOption({ label: 'ASTM A992' });
  await dialog.getByRole('button', { name: 'Add Section to Model' }).click();
  const us = await read();
  assert.equal(us.catalog.region, 'US');
  assert.equal(us.Ix, 204 * 25.4 ** 4);
  assert.equal(us.type, 'Custom');
  await dialog.getByLabel('Standards region').selectOption('AU');
  await dialog.getByLabel('Search catalog').fill('100x50x4 RHS');
  await dialog.getByRole('heading', { name: '100x50x4 RHS', exact: true }).waitFor();
  await dialog.getByLabel('Section material').selectOption({ label: 'AS/NZS 1163 C450L0' });
  await dialog.getByRole('button', { name: 'Add Section to Model' }).click();
  const anz = await read();
  assert.equal(anz.catalog.region, 'ANZ');
  assert.ok(anz.Ix > anz.Iy && anz.torsion.J > 0);
  await dialog.getByLabel('Search catalog').fill('AU 90x35 MGP');
  await dialog.getByRole('heading', { name: 'AU 90x35 MGP', exact: true }).waitFor();
  await dialog.getByLabel('Section material').selectOption({ label: 'AU MGP10 pine' });
  assert.equal(await dialog.getByLabel('Section material').getByRole('option', { name: /SG8/ }).count(), 0);
  await dialog.getByRole('button', { name: 'Add Section to Model' }).click();
  assert.equal((await read()).catalog.region, 'AU');
  await dialog.getByLabel('Standards region').selectOption('NZ');
  await dialog.getByLabel('Search catalog').fill('100x50x4 RHS');
  await dialog.getByRole('heading', { name: '100x50x4 RHS', exact: true }).waitFor();
  assert.equal(await dialog.getByLabel('Section material').getByRole('option', { name: 'AS/NZS 1163 C450L0', exact: true }).count(), 1);
  await dialog.getByLabel('Search catalog').fill('AU 90x35 MGP');
  await dialog.getByText('No matching definitions.', { exact: true }).waitFor();
  await dialog.getByLabel('Search catalog').fill('NZ 90x45 dry dressed');
  await dialog.getByRole('heading', { name: 'NZ 90x45 dry dressed', exact: true }).waitFor();
  await dialog.getByLabel('Section material').selectOption({ label: 'NZ SG8 radiata pine' });
  assert.equal(await dialog.locator('optgroup[label="Add from catalog"]').getByRole('option', { name: /MGP/ }).count(), 0);
  await dialog.getByRole('button', { name: 'Add Section to Model' }).click();
  assert.equal((await read()).catalog.region, 'NZ');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'New material', exact: true }).click();
  assert.equal(await dialog.getByLabel('Standards region').inputValue(), 'NZ');
  await dialog.getByLabel('Material family').selectOption('Timber');
  await dialog.getByRole('heading', { name: 'NZ SG8 radiata pine', exact: true }).waitFor();
  assert.equal(await dialog.getByRole('button', { name: /MGP/ }).count(), 0);
  await dialog.getByLabel('Standards region').selectOption('AU');
  await dialog.getByLabel('Material family').selectOption('Timber');
  await dialog.getByRole('heading', { name: 'AU MGP10 pine', exact: true }).waitFor();
  assert.equal(await dialog.getByRole('button', { name: /SG8/ }).count(), 0);
  await dialog.getByLabel('Standards region').selectOption('NZ');
  await dialog.getByLabel('Material family').selectOption('Glass');
  await dialog.getByRole('button', { name: 'Fully tempered float glass', exact: false }).click();
  await dialog.getByRole('button', { name: 'Add Material to Model' }).click();
  assert.deepEqual(await page.evaluate(() => {
    const { youngsModulus, density, catalog } = window.__sectionStore.getState().properties.materials.at(-1);
    return [youngsModulus, density, catalog.region];
  }), [72000, 2500, 'NZ']);
  await dialog.getByRole('button', { name: 'In Model', exact: true }).waitFor();
  await page.screenshot({ path: path.join(output, 'regional-material.png') });
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  console.log('Local property UI passed: three countries, split timber grades and sizes, shared steel, region preference, glass import and legacy custom sections. No hosted requests.');
} catch (error) {
  if (errors.length) console.error('Browser errors', errors);
  if (blocked.length) console.error('Blocked requests', blocked);
  throw error;
} finally { await browser?.close(); await server.close(); }
