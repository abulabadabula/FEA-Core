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
  assert.equal(status.job.state, 'succeeded', JSON.stringify(status));
  assert.equal(status.output.measurements.isolation, 'windows-job-object/1');
  const totals=editor.getByRole('list', {name:'Layer thickness totals',exact:true});
  assert.ok((await totals.innerText()).includes('shell:1'));
  await controls.getByLabel('Committed step (zero based)', {exact:true}).fill('4');
  const load=async label => {
    const wait=post('/layers');await controls.getByRole('button',{name:label,exact:true}).click();
    const response=await wait;assert.equal(response.status(),200,await response.text());return response.json();
  };
  const first=await load('Load J2 layer states');
  assert.equal(first.step,4);assert.equal(first.element_id,'shell:1');assert.equal(first.rows.length,50);assert.equal(first.next_offset,50);
  const table=controls.getByRole('table',{name:'J2 shell layer states',exact:true});await table.waitFor();
  assert.equal(await table.locator('tbody tr').count(),50);
  for (const row of first.rows) {
    const rendered=await table.innerText();assert.ok(rendered.includes(row.stress.map(v=>v.toPrecision(17)).join(' / ')));
    assert.ok(rendered.includes(row.equivalent_plastic_strain.toPrecision(17)));
  }
  const second=await load('Next layer state page');
  assert.equal(second.step,4);assert.equal(second.rows.length,22);assert.equal(second.next_offset,null);
  await table.locator('tbody tr').nth(22).waitFor({state:'detached'});
  assert.equal(await table.locator('tbody tr').count(),22);
  receipt.layers=[...first.rows,...second.rows];assert.equal(new Set(receipt.layers.map(r=>r.id)).size,72);
  await controls.getByText('Full strain and plastic state values',{exact:true}).click();
  const detail=controls.locator('details').filter({has:page.getByText('Full strain and plastic state values',{exact:true})});
  assert.deepEqual(JSON.parse(await detail.locator('pre').innerText()),second.rows);
  await table.scrollIntoViewIfNeeded();await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/,'-layers.png'),fullPage:true});
  await controls.getByLabel('Committed step (zero based)', {exact:true}).fill('0');
  await table.waitFor({state:'detached'});
  assert.equal(await table.count(),0);
  const elastic=await load('Load J2 layer states');assert.equal(elastic.step,0);
  assert.ok(elastic.rows.every(r=>r.equivalent_plastic_strain===0));
  receipt.exactLayerPages=true;receipt.stepIsolation=true;
  const after = await download(); assert.deepEqual(after.model, savedProject.model); assert.deepEqual(after.library, savedProject.library);
  receipt.originalModelPreserved = true;
  await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  assert.deepEqual(receipt.pageErrors, []); assert.deepEqual(receipt.external, []); receipt.status = 'passed';
} catch (error) {
  receipt.status = 'failed'; receipt.error = String(error.stack ?? error).replaceAll(token, '[REDACTED]');
  if (page) { await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {}); await writeFile(process.env.FEA_BROWSER_RECEIPT.replace(/\.json$/, '.txt'), await page.locator('body').innerText()).catch(() => {}); }
  process.exitCode = 1;
} finally { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); await browser.close(); }
