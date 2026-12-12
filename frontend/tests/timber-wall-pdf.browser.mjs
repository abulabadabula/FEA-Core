// Local-only regression. Serve the isolated tool with no auth, environment files or API calls.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { build, preview } from 'vite';
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs';

const require = createRequire(import.meta.url);
const root = fileURLToPath(new URL('..', import.meta.url));
const out = fileURLToPath(new URL('../../.operations/wall-pdf/', import.meta.url));
await mkdir(out, {recursive:true});
const trial = process.argv.includes('--preview');
const outDir = out + (trial ? 'trial' : 'test');
await build({ root, envDir: false, logLevel: 'warn', build: {
  outDir, emptyOutDir: false, rollupOptions: { input: root + 'tests/fixtures/timber-wall.html' },
} });
const server = await preview({
  root, configFile: false, envDir: false, build: { outDir },
  preview: { host: '127.0.0.1', port: trial ? 4187 : 0, strictPort: true },
});
const origin = 'http://127.0.0.1:' + server.httpServer.address().port;
const url = origin + '/tests/fixtures/timber-wall.html';
if (trial) {
  console.log(url);
} else {
  try { await verify(); } finally { await server.close(); }
}

async function verify() {
  const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
  let browser;
  try {
    browser = await chromium.launch({ headless: true, executablePath: process.env.FEA_BROWSER_EXECUTABLE });
    const page = await browser.newPage({ viewport: { width: 1360, height: 920 } });
    const blocked = [], errors = [], assets = [];
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || url.pathname.startsWith('/api/')) {
        blocked.push(url.pathname);
        return route.abort();
      }
      assets.push(url.pathname);
      return route.continue();
    });
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', msg => { if (msg.type() === 'error') console.error(msg.text()); });
    await page.goto(url);
    const button = page.getByRole('button', { name: 'Export PDF' });
    await button.waitFor({timeout: 10000});
    assert.ok(!assets.some(path => path.endsWith('.wasm')));
    async function exportFile(name) {
      const download = page.waitForEvent('download', {timeout: 15000});
      await button.click();
      const file = await download;
      await file.saveAs(out + name);
      const pdf = await readFile(out + name);
      assert.equal(pdf.subarray(0, 5).toString(), '%PDF-');
      assert.ok(pdf.length > 20000);
      console.log(file.suggestedFilename(), pdf.length);
      const doc = await getDocument({data: new Uint8Array(pdf), useSystemFonts: true}).promise;
      if (!page.url().includes('?tool=')) assert.equal(doc.numPages, 6);
      const pages = [];
      for (let i = 1; i <= doc.numPages; i++) {
        const content = await (await doc.getPage(i)).getTextContent();
        pages.push(content.items.map(x => x.str).join(' ').replace(/\s+/g, ' '));
      }
      console.log('Pages', doc.numPages);
      await doc.destroy();
      return pages;
    }
    const pages = await exportFile('default.pdf');
    assert.match(pages[0], /Local preview · Wall 01/);
    assert.match(pages[0], /Ø350 mm/);
    assert.match(pages[0], /0\.84318/);
    assert.match(pages[2], /52\.274.*38\.811/);
    assert.match(pages[3], /0\.552/);
    assert.match(pages[4], /0 of 15/);
    assert.match(pages[5], /ALL OK/);
    const spacing = page.locator('input.sx-cell').first();
    await spacing.fill('0');
    assert.ok(await button.isDisabled());
    await spacing.fill('2.4');
    await page.getByLabel('Target reference', {exact: true}).fill('挡土墙验算 · Trial 02');
    await page.getByLabel('Job no.').fill('#[demo] $1');
    await page.locator('select').filter({hasText:'Square post'}).selectOption('Square post');
    await page.locator('select').filter({hasText:'Continuous'}).selectOption('Continuous (2+ spans)');
    const review = await exportFile('review.pdf');
    assert.ok(review[0].includes('#[demo] $1'));
    assert.match(review[0], /No rail option passes/);
    assert.match(review[3], /Continuous.*NG/);
    assert.match(review[5], /Square post.*NOTE/);
    await page.getByRole('button', { name: 'Reset' }).click();
    const row = label => page.locator('tr').filter({has: page.getByText(label, {exact: true})});
    await row('Founding soil type').locator('select').selectOption('Cohesionless');
    await row('Water table behind wall present?').locator('select').selectOption('Yes');
    await row('Water height behind wall').locator('input').fill('0.2');
    await row('Service pipe bridge → round rails?').locator('select').selectOption('Yes');
    const water = await exportFile('water.pdf');
    assert.match(water[0], /REVIEW/);
    assert.match(water[1], /Water height \(m\) 0\.5 0/);
    assert.match(water[3], /Round rails use/);
    assert.match(water[5], /cohesionless founding CHECK/);
    assert.ok(assets.some(path => path.endsWith('.wasm')));
    const tools = await page.locator('header option').evaluateAll(nodes => nodes.map(n => n.value));
    for (const id of tools.filter(id => id !== 'timber-pole-wall')) {
      console.log('Testing', id);
      await page.goto(url + '?tool=' + id);
      await button.waitFor({ timeout: 5000 });
      const report = await exportFile(id + '.pdf');
      assert.match(report[0], /Local preview/);
      assert.ok(report.join('').length > 300);
      if (id === 'nzs1170-loads') assert.match(report.join(' '), /Wind.*Earthquake.*Combinations/);
    }
    assert.deepEqual(blocked, []);
    assert.deepEqual(errors, []);
  } finally {
    await browser?.close();
  }
}
