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

  let job, overview;

  if (kind === 'mesh') {

    await open();

    await writeFile(process.env.FEA_BROWSER_START_WORKER, 'go');

    job = { job_id: process.env.FEA_BROWSER_SEEDED_JOB };

    const deadline = Date.now() + 180000;

    for (;;) {

      const check = await context.request.get(`${prefix}/analysis-jobs/${job.job_id}/modal-result`, { headers: authorized });

      if (check.status() === 200) break;

      assert.ok(Date.now() < deadline, 'Installed mesh Worker did not publish within existing deadline');

      await new Promise(resolve => setTimeout(resolve, 250));

    }

    await panel.getByRole('button', { name: 'Restore server jobs', exact: true }).click();

    await panel.getByRole('list', { name: 'Server jobs' }).getByRole('button', { name: `succeeded \u00b7 ${job.job_id}`, exact: true }).click();

    await panel.getByRole('heading', { name: 'Modal results \u00b7 passed', exact: true }).waitFor();

    receipt.jobId = job.job_id;

  } else {

  await page.locator('input[type=file]').setInputFiles({ name: 'modal-cantilever.json', mimeType: 'application/json', buffer: source });

  await open(); await panel.getByLabel('Analysis type', { exact: true }).selectOption('modal');

  assert.equal(await panel.getByLabel('Modal mass gravity', { exact: true }).inputValue(), '');

  assert.equal(await panel.getByRole('button', { name: 'Apply modal request', exact: true }).isEnabled(), false);

  if (['wall', 'shell'].includes(kind)) await panel.getByRole('checkbox', { name: 'Element self mass from explicit material density' }).check();

  else await panel.getByLabel('Concentrated modal masses', { exact: true }).fill(kind === 'tip' ? 'node:2, 1000' : document.model.nodes.filter(n => !n.restraints.length).map((n, i) => `node:${n.id}, ${100 * (i + 1)}`).join('\n'));

  await panel.getByLabel('Modal mode count', { exact: true }).fill(['floor', 'shell'].includes(kind) ? '6' : '3');

  await panel.getByRole('button', { name: 'Apply modal request', exact: true }).click();

  const applied = (await download()).model.modalAnalysis;

  const save = page.waitForResponse(r => r.request().method() === 'POST' && /\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));

  await panel.getByRole('button', { name: 'Save revision', exact: true }).click(); assert.equal((await save).status(), 201);

  const reviewed = post('/analysis-plans'); await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();

  const review = await reviewed; assert.equal(review.status(), 201, await review.text());

  const plan = (await review.json()).plan;

  assert.equal(plan.request.kind, 'modal'); assert.equal(plan.execution.modal.analysis.mass.element_self_mass, !!applied.mass.element_self_mass);

  receipt.planId = plan.plan_id; receipt.revisionId = plan.revision_id;

  const submission = post('/analysis-jobs'); await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();

  const response = await submission; assert.equal(response.status(), 202); job = await response.json(); receipt.jobId = job.job_id;

  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'go');

  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor({ timeout: 180000 });

  }

  const table = panel.getByRole('table', { name: 'Modal frequencies and participation', exact: true });

  const modal = await context.request.get(`${prefix}/analysis-jobs/${job.job_id}/modal-result`, { headers: authorized });

  assert.equal(modal.status(), 200); overview = await modal.json(); receipt.resultId = overview.result_id;

  receipt.frequencies = overview.provenance.summary.modes.map(m => m.frequency_hz);

  for (const f of receipt.frequencies) assert.ok((await table.innerText()).includes(f.toPrecision(12)));

  assert.equal(await panel.getByRole('table', { name: 'Frozen result slice', exact: true }).count(), 0);

  const controls = panel.getByRole('group', { name: 'Modal shape viewer controls' });

  const svg = page.getByLabel('Frozen modal geometry', { exact: true });

  const load = () => controls.getByRole('button', { name: 'Load normalized mode view', exact: true }).click();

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

  const packetResponse = await context.request.get(`${prefix}/results/${overview.result_id}/modal-geometry`, { headers: authorized });

  assert.equal(packetResponse.status(), 200); const packet = await packetResponse.json();

  assert.equal(await svg.getAttribute('data-geometry-hash'), packet.geometry_hash);

  assert.equal(await svg.getAttribute('data-mapping'), 'compiled');

  const nodes = packet.geometry.nodes;

  const span = Math.max(...[0, 1, 2].map(axis => Math.max(...nodes.map(n => n.coordinates[axis])) - Math.min(...nodes.map(n => n.coordinates[axis]))));

  const revisionResponse = await context.request.get(`${prefix}/revisions/${overview.revision_id}`, { headers: authorized });
  assert.equal(revisionResponse.status(), 200);
  const sourceNodeIds = new Set((await revisionResponse.json()).canonical_model.nodes.map(n => n.id));
  assert.ok(nodes.length > sourceNodeIds.size);

  receipt.compiled_mapping = true; receipt.geometryHash = packet.geometry_hash;

  receipt.compiledNodes = nodes; receipt.elements = packet.geometry.elements;

  receipt.rigidLinks = packet.geometry.rigid_links;

  if (kind === 'wall') {

    assert.deepEqual(nodes.filter(n => n.generated_for_member).map(n => n.coordinates), [[2, 0, 3], [4, 0, 3]]);

    assert.equal(packet.geometry.rigid_links.length, 2);

    assert.ok(packet.geometry.elements.some(e => e.node_ids.every(id => id.startsWith('rigidface:'))));

  } else {

    assert.ok(packet.mesh_hash); assert.ok(packet.geometry.elements.some(e => e.input_id !== e.source_id));

    receipt.generated_mesh_hash = packet.mesh_hash;

  }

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

  if (overview.provenance.summary.modes.length > 1) await controls.getByLabel('Modal view mode', { exact: true }).selectOption(overview.provenance.summary.modes[1].mode_id);

  else await controls.getByRole('button', { name: 'Hide modal shape view', exact: true }).click();

  await svg.waitFor({ state: 'hidden' }); await load(); await svg.waitFor();

  assert.equal(await svg.getAttribute('data-mode-id'), overview.provenance.summary.modes[1]?.mode_id ?? 'mode:1');

  await controls.getByLabel('Modal probe node', { exact: true }).selectOption(nodes.find(n => kind === 'wall' ? n.generated_for_member : !sourceNodeIds.has(n.node_id))?.node_id ?? nodes.at(-1).node_id);

  await controls.getByRole('button', { name: 'Read authorized modal probe', exact: true }).click();

  const exact = controls.getByRole('table', { name: 'Exact modal probe' }); await exact.waitFor();

  receipt.probeNode = await controls.getByLabel('Modal probe node', { exact: true }).inputValue();
  await page.waitForFunction(node => document.querySelector('[aria-label="Frozen modal geometry"] circle')?.getAttribute('data-node-id') === node, receipt.probeNode);
  const probedNode = nodes.find(n => n.node_id === receipt.probeNode);
  assert.equal(await marker.getAttribute('data-origin'), probedNode.coordinates.join(','));
  assert.equal(await marker.getAttribute('data-analysis-id'), probedNode.analysis_id);
  assert.equal(await marker.getAttribute('data-source-id'), probedNode.source_id);
  receipt.compiled_probe_pose = probedNode.coordinates;

  const sdk = await promisify(execFile)(process.env.FEA_TEST_RUNTIME_PYTHON, ['-I', fileURLToPath(new URL('./modal_view_sdk_probe.py', import.meta.url)), origin, process.env.FEA_BROWSER_PROJECT, overview.result_id, overview.provenance.summary.modes[1]?.mode_id ?? 'mode:1'], { env: process.env, timeout: 30000, maxBuffer: 2097152 });

  const raw = JSON.parse(sdk.stdout); assert.deepEqual(raw.geometry, packet); const exactText = await exact.innerText();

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

  await controls.getByLabel('Modal view mode', { exact: true }).selectOption(overview.provenance.summary.modes[1]?.mode_id ?? 'mode:1'); await load(); await svg.waitFor();

  await panel.getByRole('button', { name: 'Restore server jobs', exact: true }).click();

  await panel.getByRole('list', { name: 'Server jobs' }).getByRole('button', { name: `succeeded · ${job.job_id}`, exact: true }).click();

  await svg.waitFor({ state: 'hidden' });

  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor();

  await controls.getByLabel('Modal view mode', { exact: true }).selectOption(overview.provenance.summary.modes[1]?.mode_id ?? 'mode:1'); await load(); await svg.waitFor();

  receipt.reload_and_job_restore = true;

  const changed = JSON.parse(JSON.stringify(document));

  const changedNode = changed.model.nodes[0]; changedNode.x += 10;

  await page.locator('input[type=file]').setInputFiles({ name: 'edited-current-source.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(changed)) });

  await panel.getByText('Current model differs. These results belong to the frozen revision.', { exact: true }).waitFor();

  assert.equal(await svg.getAttribute('data-revision-id'), overview.revision_id);

  const markerNodeId = await marker.getAttribute('data-node-id');

  const frozenNode = nodes.find(n => n.node_id === markerNodeId);

  assert.equal(await marker.getAttribute('data-origin'), frozenNode.coordinates.join(','));

  receipt.frozen_geometry = true;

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

  await controls.getByRole('button', { name: 'Read authorized modal probe', exact: true }).click();

  await svg.waitFor({ state: 'hidden' }); await exact.waitFor({ state: 'hidden' });

  await controls.getByRole('alert').filter({ hasText: /RESOURCE_NOT_FOUND/ }).waitFor(); receipt.deleted_probe_clears_geometry = true;

  await panel.getByRole('button', { name: 'Reconnect events', exact: true }).click();

  await panel.getByRole('heading', { name: 'Modal results · passed', exact: true }).waitFor({ state: 'hidden' });

  assert.deepEqual(receipt.external, []); assert.deepEqual(receipt.pageErrors, []); receipt.status = 'passed';

} catch (error) { receipt.status = 'failed'; receipt.error = String(error); if (page) { receipt.text = (await page.locator('body').innerText()).slice(-14000); await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {}); } throw error; }

finally { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); await browser.close(); }

