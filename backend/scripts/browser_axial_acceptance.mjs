// Built UI -> actual loopback API/PG/Worker/native child; no API response mocks.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const { chromium } = createRequire(import.meta.url)(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN, token = process.env.FEA_BROWSER_TOKEN;
const receipt = { status: 'running', pageErrors: [], external: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
receipt.browserVersion = browser.version();
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1600, height: 1100 }, acceptDownloads: true });
  await context.route('**/*', route => { const u = new URL(route.request().url());
    if (u.origin !== origin && !['data:', 'blob:'].includes(u.protocol)) { receipt.external.push(u.origin); return route.abort(); }
    return route.continue(); });
  page = await context.newPage(); page.setDefaultTimeout(20000);
  page.on('pageerror', error => receipt.pageErrors.push(error.message));
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  const post = suffix => { const wait = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith(suffix)); wait.catch(() => {}); return wait; };
  const login = async () => {
    await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token', { exact: true }).fill(token);
    await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
    await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
    await page.getByRole('button', { name: '3D FEA', exact: true }).click();
    await page.getByLabel('3D FEA toolbar', { exact: true }).waitFor();
  };
  const open = async () => { await page.getByRole('button', { name: 'Tools', exact: true }).click(); await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click(); };
  const download = async () => { const wait = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export JSON', exact: true }).click(); return JSON.parse(await readFile(await (await wait).path(), 'utf8')); };
  const save = async () => {
    const wait = page.waitForResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname)); wait.catch(() => {});
    await panel.getByRole('button', { name: 'Save revision', exact: true }).click();
    const response = await wait; assert.equal(response.status(), 201, await response.text());
    receipt.revisionId = (await response.json()).revision.revision_id;
  };
  await page.goto(origin + '/login'); await login();
  assert.equal(await page.getByLabel('3D FEA toolbar', { exact: true }).getByRole('button').count(), 8);
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'axial.json', mimeType: 'application/json', buffer: await readFile(process.env.FEA_BROWSER_FIXTURE) });
  await open(); await save();
  const editor = panel.getByRole('group', { name: 'Project axial-only one-way definition', exact: true });
  await editor.getByRole('button', { name: 'Create complete axial assignment template', exact: true }).click();
  await editor.getByLabel('Axial source member', { exact: true }).selectOption('frame:1');
  await editor.getByLabel('Axial member behavior', { exact: true }).selectOption('tension_only');
  if (process.env.FEA_BROWSER_WORKFLOW === 'success') {
    await editor.getByLabel('Axial source member', { exact: true }).selectOption('frame:2');
    await editor.getByLabel('Axial member behavior', { exact: true }).selectOption('compression_only');
  }
  const definition = JSON.parse(await editor.getByLabel('Axial-only analysis JSON', { exact: true }).inputValue());
  definition.case_ids = ['case:1', 'combination:1'];
  await editor.getByLabel('Axial-only analysis JSON', { exact: true }).fill(JSON.stringify(definition));
  await editor.getByRole('button', { name: 'Apply axial-only definition', exact: true }).click();
  const savedProject = await download(); receipt.settings = savedProject.model.unilateralAnalysis;
  await page.getByRole('button', { name: 'Undo', exact: true }).click(); assert.equal((await download()).model.unilateralAnalysis, undefined);
  await page.getByRole('button', { name: 'Redo', exact: true }).click(); assert.deepEqual((await download()).model.unilateralAnalysis, receipt.settings);
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'roundtrip.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(savedProject)) });
  assert.deepEqual((await download()).model.unilateralAnalysis, receipt.settings); receipt.undoRedoAndJson = true;
  await page.reload(); await login(); await open();
  assert.deepEqual((await download()).model.unilateralAnalysis, receipt.settings); receipt.projectReload = true;
  await save();
  const planning = post('/analysis-plans');
  await panel.getByRole('button', { name: 'Create input scope for saved axial cases', exact: true }).click();
  const planned = await planning; assert.equal(planned.status(), 201, await planned.text());
  const plan = (await planned.json()).plan;
  assert.deepEqual(plan.request.case_ids, receipt.settings.case_ids);
  assert.equal(plan.execution.settings.compiler.constraint_policy, 'spatial_rigid_3d');
  await panel.getByRole('button', { name: 'Load saved axial-only definition', exact: true }).click();
  assert.deepEqual(JSON.parse(await panel.getByLabel('Axial-only request JSON', { exact: true }).inputValue()).settings, receipt.settings);
  const reviewing = post('/axial-review'); await panel.getByRole('button', { name: 'Review axial-only scope and behaviors', exact: true }).click();
  const reviewed = await reviewing; assert.equal(reviewed.status(), 200, await reviewed.text());
  const review = await reviewed.json(); assert.ok(review.task && !review.issues.length);
  const submitting = post('/axial-jobs'); await panel.getByRole('button', { name: 'Submit reviewed axial-only task', exact: true }).click();
  const submitted = await submitting; assert.equal(submitted.status(), 202, await submitted.text());
  receipt.jobId = (await submitted.json()).job.job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'run');
  let status;
  for (const until = Date.now() + 90000; Date.now() < until;) {
    const wait = page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/axial-jobs/' + receipt.jobId)); wait.catch(() => {});
    await panel.getByRole('button', { name: 'Refresh axial job', exact: true }).click();
    const response = await wait; assert.equal(response.status(), 200); status = await response.json();
    if (['succeeded', 'failed', 'cancelled'].includes(status.job.state)) break;
    await page.waitForTimeout(300);
  }
  if (process.env.FEA_BROWSER_WORKFLOW === 'success') {
    assert.equal(status.job.state, 'succeeded', JSON.stringify(status));
    assert.equal(status.output.measurements.isolation, 'windows-job-object/1');
    const load = async (label, route) => { const wait = post('/' + route); await panel.getByRole('button', { name: label, exact: true }).click(); const response = await wait; assert.equal(response.status(), 200); return response.json(); };
    const states = await load('Load member states', 'states');
    assert.deepEqual(states.rows.map(r => r.active), [false, true]); receipt.axialForce = states.rows[1].axial_force_n;
    const table = panel.getByRole('table', { name: 'Axial member states', exact: true }); await table.waitFor();
    assert.ok((await table.innerText()).includes(receipt.axialForce.toPrecision(17)));
    const dofs = await load('Load source DOFs', 'dofs'); receipt.tipUX = dofs.rows.find(r => r.node_id === 'node:2' && r.dof === 'UX').displacement;
    const transitions = await load('Load state transitions', 'transitions'); assert.equal(transitions.rows.length, 2);
    await panel.getByLabel('Independent axial case', { exact: true }).selectOption('combination:1');
    assert.equal(await table.count(), 0);
    const reversed = await load('Load member states', 'states'); assert.deepEqual(reversed.rows.map(r => r.active), [true, false]);
    const reverseDofs = await load('Load source DOFs', 'dofs'); receipt.reverseTipUX = reverseDofs.rows.find(r => r.node_id === 'node:2' && r.dof === 'UX').displacement;
    await panel.getByRole('table', { name: 'Axial member states', exact: true }).scrollIntoViewIfNeeded();
  } else {
    assert.equal(status.job.state, 'failed', JSON.stringify(status)); assert.equal(status.output, null);
    const d = status.diagnostic.report.diagnostic; assert.equal(d.error_code, 'UNILATERAL_MECHANISM');
    assert.equal(d.failed_iteration, 1); receipt.diagnostic = d;
    await panel.getByText('Failed axial case case:1 · iteration 1', { exact: true }).waitFor();
    assert.equal(await panel.getByRole('button', { name: 'Load member states', exact: true }).count(), 0);
    await panel.getByRole('button', { name: 'Inspect frame:1', exact: true }).first().click();
    await page.getByRole('region', { name: 'Selected Object Properties', exact: true }).getByRole('heading', { name: 'Frame F1', exact: true }).waitFor();
    receipt.sourceInspected = true;
  }
  const after = await download(); assert.deepEqual(after.model, savedProject.model); assert.deepEqual(after.library, savedProject.library);
  receipt.originalModelPreserved = true;
  await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  assert.deepEqual(receipt.pageErrors, []); assert.deepEqual(receipt.external, []); receipt.status = 'passed';
} catch (error) {
  receipt.status = 'failed'; receipt.error = String(error.stack ?? error).replaceAll(token, '[REDACTED]');
  if (page) { await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {}); await writeFile(process.env.FEA_BROWSER_RECEIPT.replace(/\.json$/, '.txt'), await page.locator('body').innerText()).catch(() => {}); }
  process.exitCode = 1;
} finally { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); await browser.close(); }
