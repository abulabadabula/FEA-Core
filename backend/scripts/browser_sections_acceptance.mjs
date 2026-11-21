// Real R03 UI → persisted revision → native Windows worker → float64 API/SDK results.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN;
const token = process.env.FEA_BROWSER_TOKEN;
const project = process.env.FEA_BROWSER_PROJECT;
const receipt = { status: 'in_progress', dimension: 3, external: [], pageErrors: [], observations: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, acceptDownloads: true });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin && !['data:', 'blob:'].includes(url.protocol)) { receipt.external.push(url.origin); return route.abort(); }
    return route.continue();
  });
  const page = await context.newPage();
  page.on('pageerror', error => receipt.pageErrors.push(error.name + ': ' + error.message));
  async function enter() {
    await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token', { exact: true }).fill(token);
    await page.getByRole('button', { name: 'Connect', exact: true }).click();
    await page.waitForURL('**/projects');
    await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
    await page.getByRole('button', { name: '3D FEA', exact: true }).click();
    await page.getByRole('button', { name: 'Back to Start', exact: true }).waitFor();
  }
  async function editSection() {
    await page.getByRole('tab', { name: 'Properties', exact: true }).click();
    const row = page.getByRole('button', { name: /R03 synthetic 200x300/ });
    if (!await row.isVisible()) await page.getByRole('button', { name: /^User-defined Sections/ }).click();
    await row.dblclick();
    const dialog = page.getByRole('dialog', { name: 'Edit Section Properties' });
    await dialog.waitFor(); return dialog;
  }
  async function analysis() {
    await page.getByRole('button', { name: 'Tools', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click();
    return page.getByRole('region', { name: 'Analysis workflow' });
  }
  async function exported() {
    const pending = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Export JSON', exact: true }).click();
    const download = await pending; return JSON.parse(await readFile(await download.path(), 'utf8'));
  }
  async function solve(theory) {
    const panel = await analysis();
    await panel.getByRole('button', { name: 'Save revision', exact: true }).click();
    await panel.getByText(/^Saved revision /).waitFor({ timeout: 30000 });
    await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
    await panel.getByText(/^Plan hash /).waitFor({ timeout: 30000 });
    const pending = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/analysis-jobs'));
    await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
    const response = await pending; assert.equal(response.status(), 202);
    const job = await response.json();
    await panel.getByText('Job ' + job.job_id, { exact: true }).waitFor();
    await writeFile(process.env.FEA_BROWSER_START_WORKER, 'start');
    try {
      await panel.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor({ timeout: 90000 });
    } catch (failure) {
      const status = await (await context.request.get(origin + `/api/v1/projects/${project}/analysis-jobs/${job.job_id}`, { headers: { Authorization: 'Bearer ' + token } })).json();
      throw new Error(JSON.stringify({ theory, job: status, panel: await panel.innerText(), error: String(failure) }));
    }
    await panel.getByLabel('Result entity ID', { exact: true }).fill('node:2');
    await panel.getByLabel('Result component', { exact: true }).fill('UY');
    await panel.getByRole('button', { name: 'Load result slice', exact: true }).click();
    const cell = panel.getByRole('table', { name: 'Frozen result slice' }).getByText(/^UY:/);
    await cell.waitFor({ timeout: 15000 });
    const actual = Number((await cell.innerText()).match(/UY: ([^ ]+) m/)[1]);
    const expected = -1000 * 0.6 ** 3 / (3 * 200e9 * 0.0002) - (theory === 'timoshenko' ? 1000 * 0.6 / ((200e9 / 2.6) * 0.01) : 0);
    assert.ok(Math.abs(actual / expected - 1) < 2e-6);
    const plan = await (await context.request.get(origin + `/api/v1/projects/${project}/analysis-plans/${job.plan_id}`, { headers: { Authorization: 'Bearer ' + token } })).json();
    assert.equal(plan.plan.solver.engine, theory === 'timoshenko' ? 'native-connected-3d' : 'native-3d');
    const headers = { Authorization: 'Bearer ' + token };
    const summary = await (await context.request.get(origin + `/api/v1/projects/${project}/analysis-jobs/${job.job_id}/result`, { headers })).json();
    const slice = await (await context.request.post(origin + `/api/v1/projects/${project}/results/${summary.result_id}/queries`, {
      headers, data: { field: 'nodal_translation', entity_ids: ['node:2'], components: ['UY'] },
    })).json();
    const float64UY = slice.rows[0].components[0];
    assert.ok(Math.abs(float64UY / expected - 1) < 2e-10);
    receipt.observations.push({ theory, actual, float64UY, expected, engine: plan.plan.solver.engine });
    Object.assign(receipt, { jobId: job.job_id, revisionId: job.revision_id, planId: job.plan_id, displayUY: actual, expectedUY: expected });
    await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2));
  }
  await page.goto(origin + '/login'); await enter();
  await page.getByLabel('Import 3D model JSON').setInputFiles(process.env.FEA_BROWSER_FIXTURE);
  let dialog = await editSection();
  await dialog.getByLabel('Torsion J (mm⁴)', { exact: true }).fill('100000000');
  await dialog.getByLabel('Torsion J source', { exact: true }).fill('R03 synthetic explicit torsion');
  await dialog.getByLabel('Effective Ay (mm²)', { exact: true }).fill('10000');
  await dialog.getByLabel('Effective Az (mm²)', { exact: true }).fill('12000');
  await dialog.getByLabel('Effective shear-area source', { exact: true }).fill('R03 synthetic effective areas including correction');
  await dialog.getByRole('button', { name: 'Save changes', exact: true }).click();
  await page.getByRole('button', { name: 'Undo', exact: true }).click();
  dialog = await editSection(); assert.equal(await dialog.getByLabel('Torsion J (mm⁴)', { exact: true }).inputValue(), '');
  await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
  await page.getByRole('button', { name: 'Redo', exact: true }).click();
  dialog = await editSection(); assert.equal(await dialog.getByLabel('Torsion J (mm⁴)', { exact: true }).inputValue(), '100000000');
  await dialog.getByRole('button', { name: 'Cancel', exact: true }).click(); receipt.libraryUndoRedo = true;
  const saved = await exported();
  const section = saved.library.sections.find(s => s.name === 'R03 synthetic 200x300');
  assert.equal(section.torsion.unit, 'mm4'); assert.equal(section.shear.basis, 'effective_includes_shear_correction');
  await solve('euler_bernoulli');
  await page.getByRole('tab', { name: 'Structure', exact: true }).click();
  await page.getByRole('treeitem', { name: /^F1/ }).click();
  await page.getByLabel('Beam theory', { exact: true }).selectOption('timoshenko');
  await page.getByRole('button', { name: 'Apply Properties', exact: true }).click();
  await page.getByRole('button', { name: 'Undo', exact: true }).click();
  await page.getByRole('treeitem', { name: /^F1/ }).click();
  assert.equal(await page.getByLabel('Beam theory', { exact: true }).inputValue(), 'euler_bernoulli');
  await page.getByRole('button', { name: 'Redo', exact: true }).click();
  await page.getByRole('treeitem', { name: /^F1/ }).click();
  assert.equal(await page.getByLabel('Beam theory', { exact: true }).inputValue(), 'timoshenko'); receipt.formulationUndoRedo = true;
  await solve('timoshenko');
  const final = await exported(); assert.equal(final.model.frames[0].formulation, 'timoshenko');
  assert.deepEqual(final.library.sections.find(s => s.id === section.id), section);
  await page.getByLabel('Import 3D model JSON').setInputFiles({ name: 'r03-roundtrip.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(final)) });
  const reimported = await exported();
  assert.deepEqual(reimported.library.sections.find(s => s.id === section.id), section);
  assert.equal(reimported.model.frames[0].formulation, 'timoshenko'); receipt.importExportRoundtrip = true;
  await page.reload(); await enter();
  const reloaded = await exported(); assert.equal(reloaded.model.frames[0].formulation, 'timoshenko');
  assert.deepEqual(reloaded.library.sections.find(s => s.id === section.id), section); receipt.reloadAndExport = true;
  await analysis(); await page.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor({ timeout: 30000 });
  assert.deepEqual(receipt.external, []); assert.deepEqual(receipt.pageErrors, []);
  receipt.browserVersion = browser.version();
  receipt.status = 'passed';
  await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2));
} finally { await browser.close(); }
