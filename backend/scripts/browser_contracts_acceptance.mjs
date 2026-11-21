// Actual browser/API/PostgreSQL/native isolated job. No intercepted API responses.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN;
const project = process.env.FEA_BROWSER_PROJECT;
const token = process.env.FEA_BROWSER_TOKEN;
const receipt = { status: 'running', external: [], pageErrors: [], requests: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
receipt.browserVersion = browser.version();
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin && !['data:', 'blob:'].includes(url.protocol)) { receipt.external.push(url.origin); return route.abort(); }
    return route.continue();
  });
  page = await context.newPage();
  function waitResponse(predicate) { const promise = page.waitForResponse(predicate); promise.catch(() => {}); return promise; }
  page.on('pageerror', e => receipt.pageErrors.push(e.message));
  page.on('request', r => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) receipt.requests.push(r.method() + ' ' + u.pathname); });
  await page.goto(origin + '/login');
  await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
  await page.getByLabel('Access token', { exact: true }).fill(token);
  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  await page.waitForURL('**/projects');
  await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
  await page.waitForURL('**/editor/' + project);
  await page.getByRole('button', { name: '2D FEA', exact: true }).click();
  await page.getByRole('button', { name: 'Back to Start', exact: true }).waitFor();
  assert.equal(await page.getByLabel('2D FEA toolbar', { exact: true }).getByRole('button').count(), 8);
  const source = JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE, 'utf8'));
  const importModel = async value => page.locator('input[type=file]').setInputFiles({ name: 'synthetic-area.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(value)) });
  const open = async () => { await page.getByRole('button', { name: 'Tools', exact: true }).click(); await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click(); };
  await importModel(source); await open();
  await page.getByRole('treeitem', { name: /^A1/ }).waitFor();
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  const save = async () => {
    const response = waitResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
    await panel.getByRole('button', { name: 'Save revision', exact: true }).click();
    assert.equal((await response).status(), 201);
    await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).waitFor();
  };
  await save();
  await panel.getByLabel('Analysis native engine').selectOption({ label: await panel.getByLabel('Analysis native engine').locator('option').filter({ hasText: /^native-2d@/ }).innerText() });
  const rejected = waitResponse(r => r.request().method() === 'POST' && r.url().endsWith('/analysis-plans'));
  await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
  const failure = await rejected;
  assert.equal(failure.status(), 422);
  receipt.rejection = await failure.json();
  assert.equal(receipt.rejection.code, 'SOLVER_CAPABILITY_UNSUPPORTED');
  assert.equal(receipt.rejection.trace_id, failure.headers()['x-request-id']);
  assert.ok(receipt.rejection.issues.some(i => i.pointer === '/elements/0' && i.entity_ids.includes('area:1')));
  await panel.getByRole('button', { name: 'Inspect issue', exact: true }).first().click();
  await page.getByText('Area A1', { exact: true }).waitFor();
  assert.equal(await panel.count(), 0);
  receipt.locatedLeftArea = true;
  await open();
  await panel.getByLabel('Analysis native engine').selectOption('');
  const review = async () => {
    const response = waitResponse(r => r.request().method() === 'POST' && r.url().endsWith('/analysis-plans'));
    await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
    const r = await response; assert.equal(r.status(), 201); return (await r.json()).plan;
  };
  let plan = await review();
  assert.equal(plan.solver.engine, 'native-plane-2d');
  assert.deepEqual(plan.request.output_fields, ['nodal_translation', 'plane_strain', 'plane_stress', 'support_force']);
  // Changing the explicit engine invalidates the local review without mutating its plan.
  await panel.getByLabel('Analysis native engine').selectOption({ label: await panel.getByLabel('Analysis native engine').locator('option').filter({ hasText: /^native-2d@/ }).innerText() });
  assert.equal(await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).isDisabled(), true);
  receipt.engineChangeRequiresReview = true;
  await panel.getByLabel('Analysis native engine').selectOption('');
  const changed = structuredClone(source); changed.nodes[1].y = 1.1;
  await importModel(changed); await open();
  assert.equal(await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).isDisabled(), true);
  assert.equal(await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).isDisabled(), true);
  receipt.editsRequireSaveReview = true;
  await importModel(source); await open(); await save(); plan = await review();
  const submitted = waitResponse(r => r.request().method() === 'POST' && r.url().endsWith('/analysis-jobs'));
  await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
  const response = await submitted; assert.equal(response.status(), 202);
  const job = await response.json();
  receipt.jobId = job.job_id; receipt.revisionId = job.revision_id; receipt.planId = job.plan_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'start');
  await panel.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor({ timeout: 90000 });
  await panel.getByLabel('Result entity ID', { exact: true }).fill('node:2');
  await panel.getByLabel('Result component', { exact: true }).fill('UY');
  await panel.getByRole('button', { name: 'Load result slice', exact: true }).click();
  const text = panel.getByRole('table', { name: 'Frozen result slice' }).getByText(/^UY:/);
  await text.waitFor(); receipt.displayUY = Number((await text.innerText()).match(/UY: ([^ ]+) m/)[1]);
  receipt.expectedUY = 120 / (0.1 * 200e9);
  assert.ok(Math.abs(receipt.displayUY / receipt.expectedUY - 1) < 2e-6);
  await text.scrollIntoViewIfNeeded();
  assert.deepEqual(receipt.external, []); assert.deepEqual(receipt.pageErrors, []);
  receipt.status = 'passed';
  console.log(JSON.stringify({ status: 'passed', jobId: receipt.jobId, displayUY: receipt.displayUY }));
} catch (error) {
  receipt.status = 'failed'; receipt.error = String(error).replaceAll(token, '<redacted>');
  console.error(receipt.error); process.exitCode = 1;
} finally {
  if (page) await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {});
  await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2));
  await browser.close();
}
