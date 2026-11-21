// Real frontend/API/PG/native child. One response is deliberately lost after server commit.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN, dimension = Number(process.env.FEA_BROWSER_DIMENSION);
const project = process.env.FEA_BROWSER_PROJECT, token = process.env.FEA_BROWSER_TOKEN;
const root = `${origin}/api/v1/projects/${project}`;
const receipt = { status: 'running', dimension, external: [], pageErrors: [], requests: [], resumedAfter: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
receipt.browserVersion = browser.version();
let page;
async function record() { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); }
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin && !['data:', 'blob:'].includes(url.protocol)) { receipt.external.push(url.origin); return route.abort(); }
    return route.continue();
  });
  page = await context.newPage();
  page.on('pageerror', e => receipt.pageErrors.push(e.message));
  const keys = [];
  page.on('request', r => {
    const u = new URL(r.url());
    if (u.pathname.startsWith('/api/')) receipt.requests.push(r.method() + ' ' + u.pathname);
    if (u.pathname.endsWith('/events')) receipt.resumedAfter.push(r.headers()['last-event-id']);
    if (r.method() === 'POST' && u.pathname.endsWith('/analysis-jobs')) keys.push(r.headers()['idempotency-key']);
  });
  function waitResponse(predicate) { const p = page.waitForResponse(predicate); p.catch(() => {}); return p; }
  const post = suffix => waitResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith(suffix));
  async function createdResource(response) {
    const location = response.headers()['location']; assert.ok(location);
    const url = new URL(location, origin); assert.equal(url.origin, origin);
    const stored = await context.request.get(url.href, { headers: { Authorization: `Bearer ${token}` } });
    assert.equal(stored.status(), 200); return stored.json();
  }
  const connect = async () => {
    await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token', { exact: true }).fill(token);
    await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
  };
  const enter = async () => {
    await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
    await page.waitForURL('**/editor/' + project);
    await page.getByRole('button', { name: `${dimension}D FEA`, exact: true }).click();
    await page.getByRole('button', { name: 'Back to Start', exact: true }).waitFor();
    assert.equal(await page.getByLabel(`${dimension}D FEA toolbar`, { exact: true }).getByRole('button').count(), 8);
  };
  const open = async () => { await page.getByRole('button', { name: 'Tools', exact: true }).click(); await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click(); };
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  const selectFrame = () => page.getByRole('treeitem', { name: /^F1/ }).click();
  const importModel = value => page.locator('input[type=file]').setInputFiles({ name: 'r05-synthetic-beam.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(value)) });
  const exportModel = async () => { const p = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export JSON', exact: true }).click(); return JSON.parse(await readFile(await (await p).path(), 'utf8')); };
  const save = async () => {
    const p = waitResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
    await panel.getByRole('button', { name: 'Save revision', exact: true }).click(); const r = await p; assert.equal(r.status(), 201);
  };
  const review = async () => { const p = post('/analysis-plans'); await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click(); const r = await p; assert.equal(r.status(), 201); const value = (await createdResource(r)).plan; await panel.getByText('Plan hash ' + value.plan_hash, { exact: true }).waitFor(); return value; };
  await page.goto(origin + '/login'); await connect(); await enter();
  const source = JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE, 'utf8'));
  const model = dimension === 2 ? source : source.model;
  delete model.gravity; if (dimension === 2) delete model.frames[0].massDensity;
  await importModel(source); await selectFrame();
  if (dimension === 2) {
    const density = page.getByLabel('Mass density (kg/m³)', { exact: true }); await density.fill('7850');
    await page.getByLabel('End J local RZ release', { exact: true }).check();
    await page.getByRole('button', { name: 'Apply Properties', exact: true }).click();
    await page.getByRole('button', { name: 'Undo', exact: true }).click(); await selectFrame();
    assert.equal(await density.inputValue(), ''); assert.equal(await page.getByLabel('End J local RZ release').isChecked(), false);
    await page.getByRole('button', { name: 'Redo', exact: true }).click(); await selectFrame();
    assert.equal(await density.inputValue(), '7850'); assert.equal(await page.getByLabel('End J local RZ release').isChecked(), true);
    await page.getByLabel('End J local RZ release').uncheck(); await page.getByRole('button', { name: 'Apply Properties', exact: true }).click();
    receipt.releaseDensityUndoRedo = true;
  } else {
    await page.getByLabel('Local-axis rotation (degrees)', { exact: true }).fill('90');
    await page.getByRole('button', { name: 'Apply Properties', exact: true }).click(); receipt.rollDegrees = 90;
  }
  await open();
  for (const axis of dimension === 2 ? ['X','Y'] : ['X','Y','Z']) await panel.getByLabel(`Gravity ${axis} (m/s²)`, { exact: true }).fill(axis === (dimension === 2 ? 'Y' : 'Z') ? '-9.80665' : '0');
  await panel.getByRole('button', { name: 'Apply model gravity', exact: true }).click();
  const gravityLabel = `Gravity ${dimension === 2 ? 'Y' : 'Z'} (m/s²)`;
  await page.getByRole('button', { name: 'Undo', exact: true }).click();
  await page.waitForFunction(label => [...document.querySelectorAll('input')].some(input => input.getAttribute('aria-label') === label && input.value === ''), gravityLabel);
  await page.getByRole('button', { name: 'Redo', exact: true }).click();
  await page.waitForFunction(label => [...document.querySelectorAll('input')].some(input => input.getAttribute('aria-label') === label && input.value === '-9.80665'), gravityLabel);
  receipt.gravityUndoRedo = true;
  const frozenSource = await exportModel();
  assert.deepEqual((dimension === 2 ? frozenSource : frozenSource.model).gravity, dimension === 2 ? [0,-9.80665,0] : [0,0,-9.80665]);
  receipt.gravityRoundtrip = true;
  await save();
  await panel.getByLabel('Analysis load case', { exact: true }).selectOption('combination:1');
  const engine = panel.getByLabel('Analysis native engine', { exact: true });
  await engine.selectOption({ label: await engine.locator('option').filter({ hasText: new RegExp(`^native-${dimension}d@`) }).innerText() });
  await panel.getByRole('button', { name: 'Add prescribed displacement', exact: true }).click();
  await panel.getByLabel('Prescribed target 1', { exact: true }).selectOption('node:1/UY');
  await panel.getByLabel('Prescribed value 1', { exact: true }).fill('0.002');
  const plan = await review();
  assert.equal(plan.solver.engine, `native-${dimension}d`);
  assert.ok(plan.request.case_ids.includes('combination:1')); receipt.reviewedCaseIds = plan.request.case_ids;
  assert.deepEqual(plan.execution.settings.compiler.prescribed_displacements, [{ node_id: 'node:1', dof: 'UY', value: 0.002 }]);
  await panel.getByLabel('Prescribed value 1', { exact: true }).fill('0.003');
  assert.equal(await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).isDisabled(), true);
  await panel.getByLabel('Prescribed value 1', { exact: true }).fill('0.002'); receipt.parametersRequireReview = true;
  let lost = false;
  await page.route('**/analysis-jobs', async route => {
    if (route.request().method() !== 'POST' || lost) return route.continue();
    lost = true; const response = await route.fetch(); assert.equal(response.status(), 202);
    receipt.committedBeforeLostResponse = (await response.json()).job_id; await record();
    return route.abort('connectionfailed');
  });
  await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
  const retry = panel.getByRole('button', { name: 'Retry same submission', exact: true }); await retry.waitFor();
  const submitted = post('/analysis-jobs'); await retry.click(); const response = await submitted;
  assert.equal(response.status(), 202); const job = await createdResource(response);
  assert.equal(job.job_id, receipt.committedBeforeLostResponse); assert.ok(keys[0] && keys[0] === keys[1]);
  receipt.idempotentRetrySameJob = true; receipt.jobId = job.job_id; receipt.revisionId = job.revision_id; receipt.planId = job.plan_id;
  await page.waitForFunction(() => Object.keys(localStorage).some(key => key.startsWith('fea-analysis/1:') && JSON.parse(localStorage.getItem(key)).sequence > 0));
  await page.reload(); await page.getByLabel('Access token', { exact: true }).waitFor(); await connect(); await enter();
  if (dimension === 3) await page.route('**/events', route => route.abort('connectionfailed'));
  await open(); await panel.getByText('Job ' + job.job_id, { exact: true }).waitFor();
  await panel.getByLabel('Prescribed value 1', { exact: true }).waitFor();
  await panel.getByText('Plan hash ' + plan.plan_hash, { exact: true }).waitFor();
  await page.waitForFunction(() => document.querySelector('select[aria-label="Analysis load case"]')?.value === 'combination:1');
  assert.equal(await panel.getByLabel('Prescribed value 1').inputValue(), '0.002');
  assert.equal(await panel.getByLabel('Analysis load case').inputValue(), 'combination:1'); receipt.refreshRestoredFrozenParameters = true;
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'start');
  await panel.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor({ timeout: 90000 });
  async function resultValue() {
    await panel.getByLabel('Result entity ID', { exact: true }).fill('node:2'); await panel.getByLabel('Result component', { exact: true }).fill('UY');
    await panel.getByRole('button', { name: 'Load result slice', exact: true }).click();
    const row = panel.getByRole('table', { name: 'Frozen result slice' }).getByRole('row').filter({ hasText: 'combination:1' });
    await row.waitFor(); const text = await row.innerText(); return { row, value: Number(text.match(/UY: ([^ ]+) m/)[1]) };
  }
  let result = await resultValue();
  const inertia = dimension === 2 ? 8e-6 : 4e-6;
  receipt.expectedUY = 0.002 + 0.4 * (-1000 * 3**3 / (3 * 200e9 * inertia)) + 0.6 * (-500 * 3**4 / (8 * 200e9 * inertia));
  receipt.displayUY = result.value; assert.ok(Math.abs(result.value / receipt.expectedUY - 1) < 2e-6); await record();
  const edited = structuredClone(frozenSource); (dimension === 2 ? edited : edited.model).nodes[1].x = 4;
  await importModel(edited); await open();
  await panel.getByText('Current model differs. These results belong to the frozen revision.', { exact: true }).waitFor();
  assert.equal((await resultValue()).value, receipt.displayUY); receipt.editedModelRetainedFrozenResult = true;
  await save();
  await panel.getByText('Frozen revision ' + receipt.revisionId, { exact: true }).waitFor();
  await panel.getByLabel('Analysis load case').selectOption('case:2'); await review();
  const second = post('/analysis-jobs'); await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
  const queued = await second; assert.equal(queued.status(), 202); const queuedJob = await createdResource(queued);
  await panel.getByText('Job ' + queuedJob.job_id, { exact: true }).waitFor();
  const stopping = post(`/analysis-jobs/${queuedJob.job_id}/cancel`);
  await panel.getByRole('button', { name: 'Cancel job', exact: true }).click(); assert.equal((await stopping).status(), 200);
  const cancelled = await context.request.get(`${root}/analysis-jobs/${queuedJob.job_id}`, { headers: { Authorization: `Bearer ${token}` } });
  assert.equal((await cancelled.json()).state, 'cancelled');
  assert.equal((await context.request.get(`${root}/analysis-jobs/${queuedJob.job_id}/result`, { headers: { Authorization: `Bearer ${token}` } })).status(), 404);
  receipt.queuedCancellationWithoutResult = true;
  await panel.getByRole('button', { name: 'Restore server jobs', exact: true }).click();
  await panel.getByRole('list', { name: 'Server jobs' }).getByRole('button').filter({ hasText: job.job_id }).click();
  await panel.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor();
  result = await resultValue(); assert.equal(result.value, receipt.displayUY); receipt.historyRestoredOriginalResult = true;
  assert.equal(await page.evaluate(secret => Object.values(localStorage).some(value => value.includes(secret)), token), false);
  if (dimension === 2) assert.ok(receipt.resumedAfter.some(value => Number(value) > 0));
  else assert.ok(receipt.requests.some(path => path.endsWith('/event-history')));
  assert.deepEqual(receipt.external, []); assert.deepEqual(receipt.pageErrors, []);
  await result.row.scrollIntoViewIfNeeded(); receipt.status = 'passed';
  console.log(JSON.stringify({ dimension, jobId: receipt.jobId, status: receipt.status, displayUY: receipt.displayUY }));
} catch (error) {
  receipt.status = 'failed'; receipt.error = String(error).replaceAll(token, '<redacted>'); receipt.errorStack = String(error.stack ?? '').replaceAll(token, '<redacted>'); console.error(receipt.error); process.exitCode = 1;
} finally {
  if (page) await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {});
  await record(); await browser.close();
}
