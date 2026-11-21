// Built UI -> real loopback API/PostgreSQL -> Worker and native OS child; no mocked API data.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const { chromium } = createRequire(import.meta.url)(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN, token = process.env.FEA_BROWSER_TOKEN;
const receipt = { status: 'running', pageErrors: [], external: [], requests: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
receipt.browserVersion = browser.version();
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1600, height: 1100 }, acceptDownloads: true });
  await context.route('**/*', route => { const u = new URL(route.request().url()); if (u.origin !== origin && !['data:', 'blob:'].includes(u.protocol)) { receipt.external.push(u.origin); return route.abort(); } return route.continue(); });
  page = await context.newPage(); page.setDefaultTimeout(20000);
  page.on('pageerror', e => receipt.pageErrors.push(e.message));
  page.on('request', r => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) receipt.requests.push(r.method() + ' ' + u.pathname); });
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  const viewport = page.getByTestId('three-viewport');
  const post = suffix => { const p = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith(suffix)); p.catch(() => {}); return p; };
  const login = async () => {
    await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token', { exact: true }).fill(token);
    await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
    await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
    await page.getByRole('button', { name: '3D FEA', exact: true }).click();
    await page.getByLabel('3D FEA toolbar', { exact: true }).waitFor();
  };
  const open = async () => { await page.getByRole('button', { name: 'Tools', exact: true }).click(); await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click(); };
  const download = async () => { const waiting = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export JSON', exact: true }).click(); return JSON.parse(await readFile(await (await waiting).path(), 'utf8')); };
  const screenshot = async name => { await viewport.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, `-${name}.png`) }); };
  await page.goto(origin + '/login'); await login();
  assert.equal(await page.getByLabel('3D FEA toolbar', { exact: true }).getByRole('button').count(), 8);
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'pdelta-synthetic.json', mimeType: 'application/json', buffer: await readFile(process.env.FEA_BROWSER_FIXTURE) });
  await open();
  const editor = panel.getByRole('group', { name: 'Project P-Delta settings', exact: true });
  await editor.getByRole('checkbox', { name: 'case:1', exact: true }).check();
  await editor.getByRole('checkbox', { name: 'combination:1', exact: true }).check();
  await editor.getByLabel('Load steps', { exact: true }).fill('4');
  await editor.getByRole('button', { name: 'Apply project P-Delta settings', exact: true }).click();
  const savedProject = await download(), settings = savedProject.model.pDeltaAnalysis;
  assert.deepEqual(settings.case_ids, ['case:1', 'combination:1']);
  await page.getByRole('button', { name: 'Undo', exact: true }).click();
  assert.equal((await download()).model.pDeltaAnalysis, undefined);
  await page.getByRole('button', { name: 'Redo', exact: true }).click();
  assert.deepEqual((await download()).model.pDeltaAnalysis, settings);
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'roundtrip.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(savedProject)) });
  assert.deepEqual((await download()).model.pDeltaAnalysis, settings);
  receipt.undoRedoAndJson = true;
  await page.reload(); await login(); await open();
  assert.deepEqual((await download()).model.pDeltaAnalysis, settings); receipt.projectReload = true;
  const saving = page.waitForResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
  saving.catch(() => {}); await panel.getByRole('button', { name: 'Save revision', exact: true }).click();
  const saved = await saving; assert.equal(saved.status(), 201, await saved.text());
  receipt.revisionId = (await saved.json()).revision.revision_id;
  const scopeResponse = post('/analysis-plans');
  await panel.getByRole('button', { name: 'Create input scope for saved P-Delta cases', exact: true }).click();
  const scope = await scopeResponse; assert.equal(scope.status(), 201, await scope.text());
  const plan = (await scope.json()).plan;
  assert.deepEqual(plan.request.case_ids, settings.case_ids);
  assert.equal(plan.execution.settings.compiler.constraint_policy, 'spatial_rigid_3d'); receipt.multiCaseScope = true;
  await panel.getByRole('button', { name: 'Load saved P-Delta settings', exact: true }).click();
  assert.deepEqual(JSON.parse(await panel.getByLabel('P-Delta request JSON', { exact: true }).inputValue()).settings, settings);
  const reviewing = post('/pdelta-review');
  await panel.getByRole('button', { name: 'Review EB second-order parameters', exact: true }).click();
  const reviewed = await reviewing; assert.equal(reviewed.status(), 200, await reviewed.text());
  const review = await reviewed.json();
  if (process.env.FEA_BROWSER_WORKFLOW === 'unsupported') {
    assert.equal(review.task, null); assert.equal(review.review_hash, null);
    const issue = review.issues.find(i => i.code === 'PDELTA_ELEMENT_UNSUPPORTED');
    assert.ok(issue); assert.equal(issue.pointer, '/elements/0'); assert.deepEqual(issue.entity_ids, ['frame:1']);
    assert.equal(await panel.getByRole('button', { name: 'Submit reviewed EB second-order task', exact: true }).isDisabled(), true);
    await panel.getByRole('button', { name: 'Inspect unsupported element', exact: true }).click();
    const inspector = page.getByLabel('3D left panel', { exact: true }).getByRole('region', { name: 'Selected Object Properties', exact: true });
    await inspector.getByRole('heading', { name: 'Frame F1', exact: true }).waitFor();
    assert.equal(await inspector.getByLabel('Beam theory', { exact: true }).inputValue(), 'timoshenko');
    const after = await download(); assert.deepEqual(after.model, savedProject.model);
    assert.deepEqual(after.library, savedProject.library);
    assert.ok(!receipt.requests.some(r => r.startsWith('POST ') && r.endsWith('/pdelta-jobs')));
    await inspector.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
    receipt.unsupportedLocated = true; receipt.originalModelPreserved = true; receipt.issue = issue;
  } else {
  assert.ok(review.task && !review.issues.length);
  const submitting = post('/pdelta-jobs');
  await panel.getByRole('button', { name: 'Submit reviewed EB second-order task', exact: true }).click();
  const submitted = await submitting; assert.equal(submitted.status(), 202, await submitted.text());
  receipt.jobId = (await submitted.json()).job.job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'run');
  let status;
  for (const until = Date.now() + 90000; Date.now() < until;) {
    const waiting = page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/pdelta-jobs/' + receipt.jobId));
    waiting.catch(() => {}); await panel.getByRole('button', { name: 'Refresh P-Delta job', exact: true }).click();
    const response = await waiting; assert.equal(response.status(), 200); status = await response.json();
    if (['succeeded', 'failed', 'cancelled'].includes(status.job.state)) break;
    await page.waitForTimeout(300);
  }
  if (process.env.FEA_BROWSER_WORKFLOW === 'instability') {
    assert.equal(status.job.state, 'failed', JSON.stringify(status));
    assert.equal(status.job.error_code, 'ADVANCED_INSTABILITY');
    assert.equal(status.output, null);
    const d = status.diagnostic.report.diagnostic;
    assert.equal(d.error_code, 'ADVANCED_INSTABILITY');
    assert.equal(d.case_id, 'case:1');
    assert.equal(d.last_converged_step, d.failed_step - 1);
    assert.equal(d.failed_matrix_metrics, 'unavailable');
    await panel.getByText(`Failed P-Delta step ${d.failed_step} · ${d.case_id}`, { exact: true }).waitFor();
    await panel.getByText(/Stability check refused at iteration/).waitFor();
    const table = panel.getByRole('table', { name: 'P-Delta failed step iterations', exact: true });
    assert.equal(await table.locator('tbody tr').count(), d.iterations.length);
    for (let i = 0; i < d.iterations.length; i++) {
      const text = await table.locator('tbody tr').nth(i).innerText();
      assert.ok(text.includes(d.iterations[i].residual_relative.toPrecision(17)));
    }
    assert.equal(await panel.getByRole('button', { name: 'Show frozen P-Delta deformation', exact: true }).count(), 0);
    await table.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
    receipt.diagnostic = d; receipt.failureDisplay = true;
  } else {
  assert.equal(status.job.state, 'succeeded', JSON.stringify(status));
  receipt.childIsolation = status.output.measurements.isolation;
  assert.equal(receipt.childIsolation, 'windows-job-object/1');
  assert.ok(status.output.geometry.nodes.length > 2 && status.output.members.length === 1);
  const deformationResponse = post('/deformation');
  await panel.getByRole('button', { name: 'Show frozen P-Delta deformation', exact: true }).click();
  const deformation = await deformationResponse; assert.equal(deformation.status(), 200);
  const shape = await deformation.json();
  const tip = shape.geometry.nodes.findIndex(n => n.source_id === 'node:2');
  receipt.tipUX = shape.translations[tip][0];
  await viewport.getByText('P-Delta / EB initial-force deformation', { exact: false }).waitFor();
  await panel.getByLabel('P-Delta deformation display scale', { exact: true }).fill('100');
  await viewport.getByText(/Display scale 100\./).waitFor();
  await screenshot('deformation'); receipt.frozenDeformation = true;
  const memberResponse = post('/member');
  await panel.getByRole('button', { name: 'Show exact member end actions', exact: true }).click();
  const memberResult = await memberResponse; assert.equal(memberResult.status(), 200);
  const member = await memberResult.json(); receipt.axialI = member.rows[0].value;
  const table = panel.getByRole('table', { name: 'P-Delta member end actions', exact: true });
  await table.waitFor(); assert.equal(await table.locator('tbody tr').count(), 12);
  const rawTable = await table.locator('tbody tr').allTextContents();
  assert.ok(rawTable[0].includes(member.rows[0].value.toPrecision(17)));
  await panel.getByLabel('P-Delta member component', { exact: true }).selectOption('MZ');
  await panel.getByLabel('P-Delta member ordinate', { exact: true }).selectOption('z');
  await panel.getByLabel('P-Delta member display scale', { exact: true }).fill('2');
  await viewport.getByText(/MZ \(N\*m\); positive ordinate local z/).waitFor();
  assert.deepEqual(await table.locator('tbody tr').allTextContents(), rawTable);
  await screenshot('member'); receipt.memberViewAndScale = true;
  await panel.getByLabel('P-Delta result case', { exact: true }).selectOption('combination:1');
  assert.equal(await viewport.getByText(/P-Delta \/ signed local generalized end actions/).count(), 0);
  const comboResponse = post('/member');
  await panel.getByRole('button', { name: 'Show exact member end actions', exact: true }).click();
  const combo = await comboResponse; assert.equal(combo.status(), 200);
  receipt.comboAxialI = (await combo.json()).rows[0].value;
  await viewport.getByText(/case combination:1/).waitFor(); receipt.caseSwitchClearsView = true;
  await editor.getByLabel('Load steps', { exact: true }).fill('5');
  await editor.getByRole('button', { name: 'Apply project P-Delta settings', exact: true }).click();
  assert.equal(await viewport.getByText(/P-Delta \/ signed local generalized end actions/).count(), 0);
  receipt.editClearsView = true;
  }
  }
  assert.equal(receipt.external.length, 0); assert.deepEqual(receipt.pageErrors, []);
  receipt.status = 'passed';
} catch (error) {
  receipt.status = 'failed'; receipt.error = String(error.stack ?? error).replaceAll(token, '[REDACTED]');
  if (page) { await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {}); await writeFile(process.env.FEA_BROWSER_RECEIPT.replace(/\.json$/, '.txt'), await page.locator('body').innerText()).catch(() => {}); }
  process.exitCode = 1;
} finally {
  await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2));
  await browser.close();
}
