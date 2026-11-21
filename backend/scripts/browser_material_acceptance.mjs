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
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'hinge.json', mimeType: 'application/json', buffer: await readFile(process.env.FEA_BROWSER_FIXTURE) });
  await open(); await save();
  const editor = panel.getByRole('group', { name: 'Project material static path definition', exact: true });
  const definition = JSON.parse(await readFile(process.env.FEA_BROWSER_DEFINITION, 'utf8'));
  await editor.getByLabel('Project hinge static path JSON', { exact: true }).fill(JSON.stringify(definition));
  await editor.getByRole('button', { name: 'Apply material path to project', exact: true }).click();
  const savedProject = await download(); receipt.settings = savedProject.model.materialStaticPath;
  await page.getByRole('button', { name: 'Undo', exact: true }).click(); assert.equal((await download()).model.materialStaticPath, undefined);
  await page.getByRole('button', { name: 'Redo', exact: true }).click(); assert.deepEqual((await download()).model.materialStaticPath, receipt.settings);
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'roundtrip.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(savedProject)) });
  assert.deepEqual((await download()).model.materialStaticPath, receipt.settings); receipt.undoRedoAndJson = true;
  await page.reload(); await login(); await open();
  assert.deepEqual((await download()).model.materialStaticPath, receipt.settings); receipt.projectReload = true;
  await save();
  const planning = post('/analysis-plans');
  await panel.getByRole('button', { name: 'Create main and preload input scope', exact: true }).click();
  const planned = await planning; assert.equal(planned.status(), 201, await planned.text());
  const plan = (await planned.json()).plan;
  assert.deepEqual(plan.request.case_ids, [receipt.settings.settings.case_id, ...(receipt.settings.settings.preload_case_id ? [receipt.settings.settings.preload_case_id] : [])]);
  assert.equal(plan.execution.settings.compiler.constraint_policy, 'spatial_rigid_3d');
  await panel.getByRole('button', { name: 'Load saved hinge path', exact: true }).click();
  assert.deepEqual(JSON.parse(await panel.getByRole('textbox', { name: /^Material static request JSON/ }).inputValue()).definition, receipt.settings);
  const reviewing = post('/material-static-review'); await panel.getByRole('button', { name: 'Review material static task', exact: true }).click();
  const reviewed = await reviewing; assert.equal(reviewed.status(), 200, await reviewed.text());
  const review = await reviewed.json(); assert.ok(review.task && !review.issues.length);
  const submitting = post('/material-static-jobs'); await panel.getByRole('button', { name: 'Submit reviewed material path', exact: true }).click();
  const submitted = await submitting; assert.equal(submitted.status(), 202, await submitted.text());
  receipt.jobId = (await submitted.json()).job.job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'run');
  let status;
  for (const until = Date.now() + 90000; Date.now() < until;) {
    const wait = page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/material-static-jobs/' + receipt.jobId)); wait.catch(() => {});
    await panel.getByRole('button', { name: 'Refresh material job', exact: true }).click();
    const response = await wait; assert.equal(response.status(), 200); status = await response.json();
    if (['succeeded', 'failed', 'cancelled'].includes(status.job.state)) break;
    await page.waitForTimeout(300);
  }
  const controls = panel.getByRole('group', { name: 'Material static path jobs', exact: true });
  const refresh = async () => {
    const wait = page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/material-static-jobs/' + receipt.jobId));
    await controls.getByRole('button', { name: 'Refresh material job', exact: true }).click();
    const r = await wait; assert.equal(r.status(), 200); return r.json();
  };
  if (process.env.FEA_BROWSER_WORKFLOW !== 'failure') {
    assert.equal(status.job.state, 'succeeded', JSON.stringify(status));
    assert.equal(status.output.measurements.isolation, 'windows-job-object/1');
    const load = async (label, route) => { const wait = post('/' + route); await controls.getByRole('button', { name: label, exact: true }).click(); const response = await wait; assert.equal(response.status(), 200, await response.text()); return response.json(); };
    await controls.getByRole('combobox', { name: /^Base force axis/ }).selectOption('1');
    const path = await load('Load path curve and values', 'path');
    const label = receipt.settings.settings.control === 'displacement' ? 'Control displacement (m)' : 'Main load factor';
    await controls.getByRole('img', { name: 'Stored material path page: signed base force versus ' + label, exact: true }).waitFor();
    await controls.getByLabel('Plot monitored displacement', { exact: true }).check();
    await controls.getByLabel('Material path monitor node', { exact: true }).fill('node:2');
    await controls.getByLabel('Material path monitor DOF', { exact: true }).selectOption('UY');
    const monitored = await load('Load path curve and values', 'path');
    assert.equal(monitored.monitor_node, 'node:2'); assert.equal(monitored.monitor_dof, 'UY');
    assert.deepEqual(monitored.rows.map(r => r.load_factor), path.rows.map(r => r.load_factor));
    receipt.path = monitored;
    const svg = controls.getByRole('img', { name: 'Stored material path page: signed base force versus Monitored displacement (m): node:2/UY', exact: true });
    await svg.waitFor();
    const coordinates = (await svg.locator('polyline').getAttribute('points')).split(' ').map(p => p.split(',').map(Number));
    const xs = monitored.rows.map(r => r.monitor_displacement), ys = monitored.rows.map(r => r.base_wrench_global_origin[1]);
    const xmin = Math.min(...xs), ymin = Math.min(...ys), dx = Math.max(...xs) - xmin || 1, dy = Math.max(...ys) - ymin || 1;
    assert.equal(coordinates.length, monitored.rows.length);
    coordinates.forEach(([x,y], i) => { assert.ok(Math.abs(x-(20+280*(xs[i]-xmin)/dx)) < 1e-10); assert.ok(Math.abs(y-(150-130*(ys[i]-ymin)/dy)) < 1e-10); });
    const table = controls.getByRole('table').first(); await table.waitFor();
    const values = await table.innerText();
    for (const row of monitored.rows) for (const value of [row.load_factor,row.monitor_displacement,row.base_wrench_global_origin[1],row.residual]) assert.ok(values.includes(value.toPrecision(17)));
    await svg.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-curve.png') });
    const step = monitored.rows.at(-1).step;
    await controls.getByLabel('Committed step (zero based)', { exact: true }).fill(String(step));
    receipt.hinges = await load('Load hinges', 'hinges');
    receipt.dofs = await load('Load dofs', 'dofs');
    receipt.iterations = await load('Load iterations', 'iterations');
    assert.equal(receipt.hinges.rows.length, 1); assert.ok(receipt.iterations.rows.length > 0);
    const hingeTable = controls.getByRole('table').last(); await hingeTable.waitFor();
    assert.ok((await hingeTable.innerText()).includes(receipt.hinges.rows[0].moment.toPrecision(17)));
    await hingeTable.scrollIntoViewIfNeeded(); receipt.curveAndExactValues = true;
  } else {
    assert.equal(status.job.state, 'failed', JSON.stringify(status)); assert.equal(status.output, null);
    const d = status.diagnostic.report.diagnostic; assert.equal(d.error_code, 'NONLINEAR_NONCONVERGENCE');
    assert.equal(d.failed_iteration, 1); receipt.diagnostic = d;
    await controls.getByText('Failed material step 0 \u00b7 path \u00b7 case:1', { exact: true }).waitFor();
    const table = controls.getByRole('table', { name: 'Failed material step iterations', exact: true });
    assert.equal(await table.locator('tbody tr').count(), 2);
    for (const row of d.iterations) assert.ok((await table.innerText()).includes(row.residual.toPrecision(17)));
    assert.equal(await controls.getByRole('button', { name: 'Load path curve and values', exact: true }).count(), 0);
    await table.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-failure.png'), fullPage: true });
    const inspect = controls.getByRole('button', { name: 'Inspect hinge:RZ / frame:1 / I / RZ', exact: true });
    assert.ok(await inspect.isEnabled()); await inspect.click();
    await page.getByRole('region', { name: 'Selected Object Properties', exact: true }).getByRole('heading', { name: 'Frame F1', exact: true }).waitFor();
    receipt.sourceInspected = true;
    await open();
    const altered = structuredClone(receipt.settings); altered.settings.targets[0] += 1;
    await editor.getByLabel('Project hinge static path JSON', { exact: true }).fill(JSON.stringify(altered));
    await editor.getByRole('button', { name: 'Apply material path to project', exact: true }).click();
    await controls.getByLabel('Material job ID', { exact: true }).fill(receipt.jobId); await refresh();
    assert.ok(await inspect.isDisabled());
    await page.getByRole('button', { name: 'Undo', exact: true }).click();
    await controls.getByLabel('Material job ID', { exact: true }).fill(receipt.jobId); await refresh();
    assert.ok(await inspect.isEnabled()); receipt.safeSourceInspection = true;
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
