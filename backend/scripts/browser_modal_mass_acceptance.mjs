// Real built UI and authenticated PostgreSQL API; numerical execution is an installed child.
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const { chromium } = createRequire(import.meta.url)(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN, token = process.env.FEA_BROWSER_TOKEN;
const kind = process.env.FEA_BROWSER_MODAL_KIND;
const receipt = { kind, status: 'running', pageErrors: [], external: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.route('**/*', route => { const u = new URL(route.request().url()); if (u.origin !== origin && !['data:', 'blob:'].includes(u.protocol)) { receipt.external.push(u.origin); return route.abort(); } return route.continue(); });
  page = await context.newPage(); page.on('pageerror', e => receipt.pageErrors.push(e.message));
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  const menu = async (name, item) => { await page.getByRole('button', { name, exact: true }).click(); await page.getByRole('menuitem', { name: item, exact: true }).click(); };
  const open = () => menu('Tools', 'Save & Analyze');
  const post = suffix => { const p = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith(suffix)); p.catch(() => {}); return p; };
  const download = async () => { const waiting = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export JSON', exact: true }).click(); return JSON.parse(await readFile(await (await waiting).path(), 'utf8')); };
  const authorized = { Authorization: `Bearer ${token}` };
  const prefix = `${origin}/api/v1/projects/${process.env.FEA_BROWSER_PROJECT}`;
  await page.goto(origin + '/login');
  await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
  await page.getByLabel('Access token', { exact: true }).fill(token);
  await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
  await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
  await page.getByRole('button', { name: '3D FEA', exact: true }).click();
  await page.getByLabel('3D FEA toolbar', { exact: true }).waitFor();
  assert.equal(await page.getByLabel('3D FEA toolbar', { exact: true }).getByRole('button').count(), 8);
  const source = await readFile(process.env.FEA_BROWSER_FIXTURE), document = JSON.parse(source);
  await page.locator('input[type=file]').setInputFiles({ name: 'modal-cantilever.json', mimeType: 'application/json', buffer: source });
  await menu('Define', 'Modal mass and modes');
  assert.equal(await panel.getByLabel('Analysis type', { exact: true }).inputValue(), 'modal');
  const method = process.env.FEA_BROWSER_MODAL_METHOD;
  const verification = process.env.FEA_BROWSER_MODAL_VERIFICATION;
  const verifier = panel.getByLabel('Modal verification and version', { exact: true });
  const sdkProbe = method && !process.env.FEA_BROWSER_INSTALLED_SDK ? './modal_method_sdk_probe.py' : './modal_mass_sdk_probe.py';
  if (method) {
    await panel.getByLabel('Modal method and version', { exact: true }).selectOption(method);
    if (verification) await verifier.selectOption(verification);
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-method-select.png'), fullPage: true });
  }
  await panel.getByRole('checkbox', { name: 'Element self mass from explicit material density' }).check();
  await panel.getByLabel('Concentrated modal masses', { exact: true }).fill('node:2, 1000');
  await panel.getByLabel('Modal mode count', { exact: true }).fill('3');
  await panel.getByText('Load-derived mass', { exact: true }).click();
  await panel.getByLabel('Modal mass load patterns', { exact: true }).fill('pattern:5, 1');
  await panel.getByLabel('Modal mass projection', { exact: true }).fill('0, 0, -1');
  assert.equal(await panel.getByRole('button', { name: 'Apply modal request', exact: true }).isEnabled(), false);
  await panel.getByLabel('Modal mass gravity', { exact: true }).fill('9.81');
  await panel.getByText('Modal mass coverage criterion', { exact: true }).click();
  await panel.getByRole('checkbox', { name: 'Require an explicit accessible mass criterion' }).check();
  assert.equal(await panel.getByRole('button', { name: 'Apply modal request', exact: true }).isEnabled(), false);
  await panel.getByLabel('Modal coverage directions', { exact: true }).fill('UX, UY, UZ');
  await panel.getByLabel('Modal minimum mass ratio', { exact: true }).fill('0.9');
  await panel.getByLabel('Modal insufficient mass action', { exact: true }).selectOption('warn');
  const apply = () => panel.getByRole('button', { name: 'Apply modal request', exact: true }).click();
  async function rejected(code) {
    await apply();
    const saved = page.waitForResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
    await panel.getByRole('button', { name: 'Save revision', exact: true }).click(); assert.equal((await saved).status(), 201);
    const waiting = post('/analysis-plans'); await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
    const response = await waiting; assert.equal(response.status(), 422); assert.ok((await response.text()).includes(code));
  }
  await rejected('MASS_DOUBLE_SELF_WEIGHT'); receipt.duplicate_mass_rejected = true;
  await panel.getByLabel('Modal mass load patterns', { exact: true }).fill('pattern:2, 1');
  await panel.getByLabel('Modal mass projection', { exact: true }).fill('0, 1, 0');
  await rejected('MASS_NEGATIVE_PROJECTION'); receipt.negative_projection_rejected = true;
  await panel.getByLabel('Modal mass projection', { exact: true }).fill('0, -1, 0'); await apply();
  await menu('Edit', 'Undo'); assert.deepEqual((await download()).model.modalAnalysis.mass.projection, [0, 1, 0]);
  await menu('Edit', 'Redo'); assert.deepEqual((await download()).model.modalAnalysis.mass.projection, [0, -1, 0]);
  receipt.mass_policy_history = true;
  if (method) {
    const selector = panel.getByLabel('Modal method and version', { exact: true });
    await selector.selectOption('reciprocal_symmetric_dense/1');
    if (verification) {
      assert.equal(await panel.getByRole('button', { name: 'Apply modal request', exact: true }).isEnabled(), false);
      await verifier.selectOption('dense_spectral/1');
    }
    await apply();
    assert.equal((await download()).model.modalAnalysis.settings.method, 'reciprocal_symmetric_dense/1');
    await menu('Edit', 'Undo'); assert.equal((await download()).model.modalAnalysis.settings.method, method);
    if (verification) assert.equal((await download()).model.modalAnalysis.settings.verification, verification);
    await menu('Edit', 'Redo'); assert.equal((await download()).model.modalAnalysis.settings.method, 'reciprocal_symmetric_dense/1');
    await selector.selectOption(method);
    if (verification) {
      assert.equal((await download()).model.modalAnalysis.settings.verification, 'dense_spectral/1');
      await verifier.selectOption(verification);
      receipt.verification_history = true;
    }
    await apply();
    receipt.method_history = true;
  }
  const applied = (await download()).model.modalAnalysis;
  const save = page.waitForResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
  await panel.getByRole('button', { name: 'Save revision', exact: true }).click(); assert.equal((await save).status(), 201);
  const reviewed = post('/analysis-plans'); await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
  const review = await reviewed; assert.equal(review.status(), 201, await review.text());
  const plan = (await review.json()).plan;
  if (method) {
    assert.equal(plan.execution.modal.analysis.settings.method, method);
    assert.ok((await panel.getByLabel('Frozen modal method', { exact: true }).innerText()).includes(method));
    await panel.getByLabel('Frozen modal method', { exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-method-plan.png'), fullPage: true });
    await panel.getByLabel('Modal method and version', { exact: true }).selectOption('reciprocal_symmetric_dense/1');
    assert.equal(await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).isEnabled(), false);
    await panel.getByLabel('Modal method and version', { exact: true }).selectOption(method);
    receipt.method_invalidates_plan = true;
    receipt.frozen_method = method;
  }
  if (verification) {
    assert.equal(plan.execution.modal.reference_version, verification);
    assert.ok((await panel.getByLabel('Frozen modal verification', { exact: true }).innerText()).includes(verification));
    await verifier.selectOption('dense_spectral/1');
    assert.equal(await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).isEnabled(), false);
    await verifier.selectOption(verification);
    receipt.verification_invalidates_plan = true;
    receipt.frozen_verification = verification;
  }
  assert.equal(plan.request.kind, 'modal'); assert.equal(plan.execution.modal.analysis.mass.element_self_mass, !!applied.mass.element_self_mass);
  receipt.planId = plan.plan_id; receipt.revisionId = plan.revision_id;
  assert.deepEqual(plan.execution.modal.analysis.coverage, { directions: ['UX', 'UY', 'UZ'], minimum_ratio: .9, insufficient: 'warn' });
  await panel.getByText(/^Review frozen mass contributions/).click();
  const plannedTrace = panel.getByRole('table', { name: 'Frozen mass contributions', exact: true });
  for (const r of plan.execution.modal.mass_contributions) assert.ok((await plannedTrace.innerText()).includes(r.mass_kg.toPrecision(17)));

  const submission = post('/analysis-jobs'); await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
  const response = await submission; assert.equal(response.status(), 202); const job = await response.json(); receipt.jobId = job.job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'go');
  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor({ timeout: 180000 });
  const table = panel.getByRole('table', { name: 'Modal frequencies and participation', exact: true });
  const modal = await context.request.get(`${prefix}/analysis-jobs/${job.job_id}/modal-result`, { headers: authorized });
  assert.equal(modal.status(), 200); const overview = await modal.json(); receipt.resultId = overview.result_id;
  receipt.frequencies = overview.provenance.summary.modes.map(m => m.frequency_hz);
  if (method) {
    assert.equal(overview.provenance.summary.settings.method, method);
    assert.ok((await panel.getByLabel('Frozen result modal method', { exact: true }).innerText()).includes(method));
    await panel.getByLabel('Frozen result modal method', { exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-method-result.png'), fullPage: true });
  }
  if (verification) {
    assert.equal(overview.provenance.summary.settings.verification, verification);
    assert.equal(overview.provenance.quality.reference_version, verification);
    assert.ok(overview.provenance.quality.sparse_reference.factorizations > 0);
    assert.ok((await panel.getByLabel('Frozen result modal verification', { exact: true }).innerText()).includes(verification));
    await panel.getByText('Sparse verification diagnostics', { exact: true }).click();
    await panel.getByLabel('Frozen result modal verification', { exact: true }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-verification-result.png'), fullPage: true });
    receipt.sparse_reference = overview.provenance.quality.sparse_reference;
    const diagnostics = overview.provenance.summary.solver_diagnostics;
    assert.equal(diagnostics.version, plan.execution.modal.solver_diagnostics_version);
    assert.equal(diagnostics.inverse_applications, diagnostics.arpack_inverse_applications + diagnostics.refinement_inverse_applications);
    const solverDetails = panel.getByLabel('Selected sparse solver diagnostics', { exact: true });
    await solverDetails.getByText('Sparse solver diagnostics', { exact: true }).click();
    const solverText = await solverDetails.innerText();
    assert.ok(solverText.includes(diagnostics.version));
    assert.ok(solverText.includes(`${diagnostics.inverse_applications} total`));
    assert.ok(solverText.includes('not iteration counts'));
    await solverDetails.scrollIntoViewIfNeeded();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-solver-diagnostics.png'), fullPage: true });
    const rangeTable = solverDetails.getByRole('table', { name: 'Sparse mass range diagnostics', exact: true });
    for (let i = 0; i < 3; i++) {
      const cells = rangeTable.getByRole('row').nth(i + 1).getByRole('cell');
      assert.equal(await cells.nth(0).innerText(), ['UX', 'UY', 'UZ'][i]);
      assert.equal(await cells.nth(1).innerText(), String(diagnostics.range_iterations_xyz[i]));
      assert.equal(await cells.nth(2).innerText(), diagnostics.range_residuals_xyz[i].toPrecision(6));
      assert.equal(await cells.nth(3).innerText(), diagnostics.range_condition_estimates_xyz[i].toPrecision(6));
    }
    await rangeTable.scrollIntoViewIfNeeded();
    await rangeTable.evaluate(table => { table.parentElement.scrollLeft = table.parentElement.scrollWidth; });
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/, '-solver-range.png'), fullPage: true });
    receipt.solver_diagnostics = diagnostics;
    receipt.solver_diagnostics_match_frozen_version = true;

  }
  for (const f of receipt.frequencies) assert.ok((await table.innerText()).includes(f.toPrecision(12)));
  assert.equal(await panel.getByRole('table', { name: 'Frozen result slice', exact: true }).count(), 0);

  const mass = panel.getByRole('group', { name: 'Frozen modal mass and reference' });
  const readMass = () => mass.getByRole('button', { name: 'Read frozen modal context', exact: true }).click();
  const verify = () => mass.getByRole('button', { name: 'Verify modal reference for current revision', exact: true }).click();
  await readMass(); await mass.getByText('Coverage: met / warn / minimum 0.9', { exact: true }).waitFor();
  await mass.getByRole('button', { name: 'Read mass contributions', exact: true }).click();
  const traceTable = mass.getByRole('table', { name: 'Frozen mass contributions', exact: true }); await traceTable.waitFor();
  const massRead = await promisify(execFile)(process.env.FEA_TEST_RUNTIME_PYTHON, ['-I', fileURLToPath(new URL(sdkProbe, import.meta.url)), origin, process.env.FEA_BROWSER_PROJECT, overview.result_id, 'mode:1'], { env: process.env, timeout: 30000, maxBuffer: 2097152 });
  const massRaw = JSON.parse(massRead.stdout);
  assert.equal(massRaw.context.mass.mass_hash, plan.execution.modal.mass_hash);
  assert.deepEqual(new Set(massRaw.contributions.map(r => r.origin)), new Set(['density', 'nodal', 'load']));
  for (const r of massRaw.contributions) assert.ok((await traceTable.innerText()).includes(r.mass_kg.toPrecision(17)));
  receipt.mass_trace_sdk = true; receipt.massContext = massRaw.context; receipt.massContributions = massRaw.contributions;
  await verify(); await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor(); receipt.reference_verified = true;
  await panel.getByLabel('Modal mode count', { exact: true }).fill('2');
  await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor({ state: 'hidden' });
  assert.equal(await mass.getByRole('button', { name: 'Verify modal reference for current revision', exact: true }).isEnabled(), false);
  await panel.getByLabel('Modal mode count', { exact: true }).fill('3');
  assert.equal(await mass.getByLabel('Verified frozen modal reference', { exact: true }).count(), 0);
  await verify(); await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor(); receipt.draft_invalidates_reference = true;
  if (method) {
    const selector = panel.getByLabel('Modal method and version', { exact: true });
    await selector.selectOption('reciprocal_symmetric_dense/1');
    await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await mass.getByRole('button', { name: 'Verify modal reference for current revision', exact: true }).isEnabled(), false);
    await selector.selectOption(method); await verify();
    await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor();
    receipt.method_invalidates_reference = true;
  }

  if (verification) {
    await verifier.selectOption('dense_spectral/1');
    await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await mass.getByRole('button', { name: 'Verify modal reference for current revision', exact: true }).isEnabled(), false);
    await verifier.selectOption(verification); await verify();
    await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor();
    receipt.verification_invalidates_reference = true;
  }
  const controls = panel.getByRole('group', { name: 'Modal shape viewer controls' });
  const svg = page.getByLabel('Frozen modal geometry', { exact: true });
  const load = () => controls.getByRole('button', { name: 'Load normalized mode view', exact: true }).click();
  if (kind === 'wall') {
    await load(); await controls.getByRole('alert').filter({ hasText: 'MODAL_VIEW_COMPILED_GEOMETRY_UNAVAILABLE' }).waitFor();
    assert.equal(await svg.count(), 0); receipt.unsupported_geometry_closed = true;
    await panel.getByRole('button', { name: 'Load modal shape mode:1', exact: true }).click();
    const rawTable = panel.getByRole('table', { name: 'Modal shape amplitudes', exact: true }); await rawTable.waitFor();
    const sdk = await promisify(execFile)(process.env.FEA_TEST_RUNTIME_PYTHON, ['-I', fileURLToPath(new URL(sdkProbe, import.meta.url)), origin, process.env.FEA_BROWSER_PROJECT, overview.result_id, 'mode:1'], { env: process.env, timeout: 30000, maxBuffer: 2097152 });
    const raw = JSON.parse(sdk.stdout), text = await rawTable.innerText();
    assert.ok(raw.rows.some(row => row.node_id.startsWith('rigidface:')));
    for (const row of raw.rows) assert.ok(text.includes(row.amplitude.toPrecision(17)));
    receipt.sdk_exact_probe = true; receipt.sdkPackage = raw.package; receipt.compiledNodeIds = [...new Set(raw.rows.map(row => row.node_id))];
    await load(); await controls.getByRole('alert').filter({ hasText: 'MODAL_VIEW_COMPILED_GEOMETRY_UNAVAILABLE' }).waitFor();
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  } else {
  await load(); await svg.waitFor({ timeout: 30000 });
  assert.equal(await svg.getAttribute('data-result-id'), overview.result_id);
  assert.equal(await svg.getAttribute('data-revision-id'), overview.revision_id);
  assert.equal(await page.getByLabel('Frozen result geometry', { exact: true }).count(), 0);
  await controls.getByLabel('Modal display amplitude', { exact: true }).fill('20');
  await controls.getByLabel('Modal display phase', { exact: true }).fill('90');
  await page.waitForFunction(() => document.querySelector('[aria-label="Frozen modal geometry"] circle')?.getAttribute('data-position'));
  const marker = svg.locator('circle');
  const positive = (await marker.getAttribute('data-position')).split(',').map(Number);
  const originPoint = (await marker.getAttribute('data-origin')).split(',').map(Number);
  const translation = (await marker.getAttribute('data-translation')).split(',').map(Number);
  const nodes = document.model.nodes;
  const span = Math.max(...['x', 'y', 'z'].map(axis => Math.max(...nodes.map(n => n[axis])) - Math.min(...nodes.map(n => n[axis]))));
  for (let i = 0; i < 3; i++) assert.ok(Math.abs(positive[i] - originPoint[i] - span * .2 * translation[i]) < 1e-10);
  await controls.getByLabel('Modal display phase', { exact: true }).fill('270');
  await page.waitForFunction(() => Math.abs(Number(document.querySelector('[aria-label="Frozen modal geometry"]')?.getAttribute('data-phase')) - 1.5 * Math.PI) < 1e-8);
  const negative = (await marker.getAttribute('data-position')).split(',').map(Number);
  for (let i = 0; i < 3; i++) assert.ok(Math.abs(positive[i] + negative[i] - 2 * originPoint[i]) < 1e-10);
  receipt.display_pose = { origin: originPoint, translation, span, positive, negative };
  await controls.getByRole('button', { name: 'Play modal shape', exact: true }).click();
  const firstPhase = await svg.getAttribute('data-phase');
  await page.waitForFunction(before => document.querySelector('[aria-label="Frozen modal geometry"]')?.getAttribute('data-phase') !== before, firstPhase);
  await controls.getByRole('button', { name: 'Pause modal playback', exact: true }).click();
  receipt.playback = true;
  await controls.getByLabel('Modal view mode', { exact: true }).selectOption('mode:2');
  await svg.waitFor({ state: 'hidden' }); await load(); await svg.waitFor();
  assert.equal(await svg.getAttribute('data-mode-id'), 'mode:2');
  await controls.getByRole('button', { name: 'Read authorized modal probe', exact: true }).click();
  const exact = controls.getByRole('table', { name: 'Exact modal probe' }); await exact.waitFor();
  receipt.probeNode = await controls.getByLabel('Modal probe node', { exact: true }).inputValue();
  const sdk = await promisify(execFile)(process.env.FEA_TEST_RUNTIME_PYTHON, ['-I', fileURLToPath(new URL(sdkProbe, import.meta.url)), origin, process.env.FEA_BROWSER_PROJECT, overview.result_id, 'mode:2'], { env: process.env, timeout: 30000, maxBuffer: 2097152 });
  const raw = JSON.parse(sdk.stdout), exactText = await exact.innerText();
  const nodeRows = raw.rows.filter(row => row.node_id === receipt.probeNode);
  assert.ok(nodeRows.length >= 3);
  for (const row of nodeRows) assert.ok(exactText.includes(row.amplitude.toPrecision(17)));
  receipt.sdk_exact_probe = true; receipt.probeRows = nodeRows; receipt.sdkPackage = raw.package;
  await controls.getByRole('button', { name: 'Play modal shape', exact: true }).click();
  await panel.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByLabel('Normalized modal view legend', { exact: true }).getByText(/Paused/).waitFor();
  await open(); receipt.panel_close_pauses = true;
  await page.reload();
  await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
  await page.getByLabel('Access token', { exact: true }).fill(token);
  await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
  await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
  await page.getByRole('button', { name: '3D FEA', exact: true }).click(); await page.getByLabel('3D FEA toolbar', { exact: true }).waitFor(); await open();
  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor({ timeout: 30000 });
  assert.equal(await svg.count(), 0); assert.equal(await exact.count(), 0);
  await controls.getByLabel('Modal view mode', { exact: true }).selectOption('mode:2'); await load(); await svg.waitFor();
  await panel.getByRole('button', { name: 'Restore server jobs', exact: true }).click();
  await panel.getByRole('list', { name: 'Server jobs' }).getByRole('button', { name: `succeeded · ${job.job_id}`, exact: true }).click();
  await svg.waitFor({ state: 'hidden' });
  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor();
  await controls.getByLabel('Modal view mode', { exact: true }).selectOption('mode:2'); await load(); await svg.waitFor();
  receipt.reload_and_job_restore = true;
  await readMass(); await verify(); await mass.getByLabel('Verified frozen modal reference', { exact: true }).waitFor();
  const changed = JSON.parse(JSON.stringify(document));
  const changedNode = changed.model.nodes.find(n => `node:${n.id}` === receipt.probeNode); changedNode.x += 10;
  await page.locator('input[type=file]').setInputFiles({ name: 'edited-current-source.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(changed)) });
  await panel.getByText('Current model differs. These results belong to the frozen revision.', { exact: true }).waitFor();
  assert.equal(await svg.getAttribute('data-revision-id'), overview.revision_id);
  const markerNodeId = await marker.getAttribute('data-node-id');
  const frozenNode = nodes.find(n => `node:${n.id}` === markerNodeId);
  assert.equal(await marker.getAttribute('data-origin'), [frozenNode.x, frozenNode.y, frozenNode.z].join(','));
  receipt.frozen_geometry = true;
  assert.equal(await mass.getByLabel('Verified frozen modal reference', { exact: true }).count(), 0);
  await readMass(); await mass.getByText(/Frozen mass hash/).waitFor();
  assert.equal(await mass.getByRole('button', { name: 'Verify modal reference for current revision', exact: true }).isEnabled(), false);
  receipt.changed_revision_cannot_verify = true;
  let releaseMass; const massGate = new Promise(resolve => releaseMass = resolve);
  await page.route('**/modal-context', async route => { await massGate; await route.continue().catch(() => {}); });
  await readMass(); await mass.getByRole('button', { name: 'Cancel modal mass read', exact: true }).click();
  await mass.getByText('Modal mass read: cancelled', { exact: true }).waitFor(); releaseMass(); await page.unroute('**/modal-context');
  assert.equal(await mass.getByLabel('Verified frozen modal reference', { exact: true }).count(), 0); receipt.mass_cancelled = true;

  let release;
  const gate = new Promise(resolve => release = resolve);
  await page.route('**/modal-shapes', async route => { await gate; await route.continue().catch(() => {}); });
  await load(); await controls.getByRole('button', { name: 'Cancel modal view loading', exact: true }).waitFor();
  await controls.getByRole('button', { name: 'Cancel modal view loading', exact: true }).click();
  await svg.waitFor({ state: 'hidden' }); release(); await page.unroute('**/modal-shapes');
  await controls.getByText('Modal view: cancelled', { exact: true }).waitFor(); receipt.cancelled_read = true;
  await load(); await svg.waitFor();
  await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  const deleted = await context.request.delete(`${prefix}/results/${overview.result_id}`, { headers: authorized }); assert.equal(deleted.status(), 204);
  await readMass(); await svg.waitFor({ state: 'hidden' }); await exact.waitFor({ state: 'hidden' });
  await mass.getByRole('alert').filter({ hasText: /RESOURCE_NOT_FOUND/ }).waitFor(); receipt.deleted_probe_clears_geometry = true;
  await panel.getByRole('button', { name: 'Reconnect events', exact: true }).click();
  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor({ state: 'hidden' });
  }
  assert.deepEqual(receipt.external, []); assert.deepEqual(receipt.pageErrors, []); receipt.status = 'passed';
} catch (error) { receipt.status = 'failed'; receipt.error = String(error); if (page) { receipt.text = (await page.locator('body').innerText()).slice(-14000); await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {}); } throw error; }
finally { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); await browser.close(); }
