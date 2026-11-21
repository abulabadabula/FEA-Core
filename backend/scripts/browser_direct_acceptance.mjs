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
  const editor = panel.getByRole('group', { name: 'Project direct nonlinear history', exact: true });
  const definition = JSON.parse(await readFile(process.env.FEA_BROWSER_DEFINITION, 'utf8'));
  await editor.getByRole('textbox', { name: /^Direct history definition JSON/ }).fill(JSON.stringify(definition));
  await editor.getByRole('button', { name: 'Apply direct history to project', exact: true }).click();
  const savedProject = await download(); receipt.settings = savedProject.model.directHistory;
  await page.getByRole('button', { name: 'Undo', exact: true }).click(); assert.equal((await download()).model.directHistory, undefined);
  await page.getByRole('button', { name: 'Redo', exact: true }).click(); assert.deepEqual((await download()).model.directHistory, receipt.settings);
  await page.getByLabel('Import 3D model JSON', { exact: true }).setInputFiles({ name: 'roundtrip.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(savedProject)) });
  assert.deepEqual((await download()).model.directHistory, receipt.settings); receipt.undoRedoAndJson = true;
  await page.reload(); await login(); await open();
  assert.deepEqual((await download()).model.directHistory, receipt.settings); receipt.projectReload = true;
  await save();
  await panel.getByLabel('Analysis load case',{exact:true}).selectOption('case:1');
  const planning = post('/analysis-plans');
  await panel.getByRole('button', { name: 'Create EB source input scope', exact: true }).click();
  const planned = await planning; assert.equal(planned.status(), 201, await planned.text());
  const plan = (await planned.json()).plan;
  assert.deepEqual(plan.request.case_ids, ['case:1']);
  assert.equal(plan.execution.settings.compiler.constraint_policy, 'spatial_rigid_3d');
  await panel.getByRole('button', { name: 'Load saved direct definition', exact: true }).click();
  assert.deepEqual(JSON.parse(await panel.getByRole('textbox', { name: /^Direct history request JSON/ }).inputValue()).definition, receipt.settings);
  const reviewing = post('/direct-history-review'); await panel.getByRole('button', { name: 'Review direct history', exact: true }).click();
  const reviewed = await reviewing; assert.equal(reviewed.status(), 200, await reviewed.text());
  const review = await reviewed.json(); assert.ok(review.task && !review.issues.length);
  if (process.env.FEA_BROWSER_WORKFLOW==='success') {
    let persisted;
    const pattern='**/analysis-plans/*/direct-history-jobs';
    const lose=async route=>{const response=await route.fetch();assert.equal(response.status(),202);persisted=(await response.json()).job.job_id;await route.abort('failed');};
    await page.route(pattern,lose);
    await panel.getByRole('button',{name:'Submit reviewed direct history',exact:true}).click();
    await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent==='Recover original direct submission'&&!b.disabled));
    assert.ok(persisted);await page.unroute(pattern,lose);
    const wait=post('/direct-history-jobs');await panel.getByRole('button',{name:'Recover original direct submission',exact:true}).click();
    const response=await wait;assert.equal(response.status(),202,await response.text());
    receipt.jobId=(await response.json()).job.job_id;assert.equal(receipt.jobId,persisted);receipt.recoveredLostResponse=true;
  } else {
    const wait=post('/direct-history-jobs');await panel.getByRole('button',{name:'Submit reviewed direct history',exact:true}).click();
    const response=await wait;assert.equal(response.status(),202,await response.text());receipt.jobId=(await response.json()).job.job_id;
  }
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'run');
  let status;
  for (const until = Date.now() + 90000; Date.now() < until;) {
    const wait = page.waitForResponse(r => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith('/direct-history-jobs/' + receipt.jobId)); wait.catch(() => {});
    await panel.getByRole('button', { name: 'Refresh direct job', exact: true }).click();
    const response = await wait; assert.equal(response.status(), 200); status = await response.json();
    if (['succeeded', 'failed', 'cancelled'].includes(status.job.state)) break;
    await page.waitForTimeout(300);
  }
  const controls=panel.getByRole('group',{name:'Direct nonlinear history jobs',exact:true});
  if(process.env.FEA_BROWSER_WORKFLOW==='success') {
    assert.equal(status.job.state,'succeeded',JSON.stringify(status));
    assert.ok(status.output.index.blocks.length>1);receipt.blocks=status.output.index.blocks.length;
    const metadataWait=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname.endsWith('/metadata'));
    await controls.getByRole('button',{name:'Load direct timeline metadata',exact:true}).click();
    const mr=await metadataWait;assert.equal(mr.status(),200);receipt.metadata=await mr.json();
    const nodeIndex=receipt.metadata.dof_keys.findIndex(([n,d])=>n==='node:2'&&d==='UY');assert.ok(nodeIndex>=0);
    await controls.getByRole('combobox',{name:/^Source node \/ DOF/}).selectOption(String(nodeIndex));
    const load=async(label,route)=>{const wait=post('/'+route);await controls.getByRole('button',{name:label,exact:true}).click();const response=await wait;assert.equal(response.status(),200,await response.text());return response.json();};
    const first=await load('Load first time page','channel');assert.equal(first.rows.length,16);
    await controls.getByRole('img',{name:'Direct response versus actual stored time',exact:true}).waitFor();
    const second=await load('Next time page','channel');assert.equal(second.rows[0].step,48);
    receipt.channel=[...first.rows,...second.rows];
    receipt.peak=await load('Query exact internal-step extrema','peak');
    assert.ok(!receipt.channel.some(r=>r.step===receipt.peak.minimum_step));
    receipt.hinges=await load('Load hinges at cursor','hinges');assert.equal(receipt.hinges.rows.length,1);
    const firstMotion=await load('Load first structural time page','motion');
    receipt.motion=[...firstMotion.frames];
    for(let i=0;i<4;i++){const next=await load('Next structural time page','motion');receipt.motion.push(...next.frames);}
    assert.equal(receipt.motion.at(-1).sample_index,19);
    const overlay=page.getByRole('status').filter({hasText:'Direct nonlinear history / sampled relative displacement'});await overlay.waitFor();
    await controls.getByLabel('Displacement display scale',{exact:true}).fill('10');
    await page.getByRole('status').filter({hasText:'display scale 10'}).waitFor();
    await controls.getByRole('button',{name:'Play structural page (4 samples/s)',exact:true}).click();
    await page.getByRole('status').filter({hasText:'Internal step 57;'}).waitFor();
    await overlay.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/,'-timeline.png')});
    await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/,'-motion.png'),fullPage:true});
    await controls.getByRole('button',{name:'Hide structural history',exact:true}).click();await overlay.waitFor({state:'detached'});
    receipt.multiBlockTimeline=true;receipt.playbackAndScale=true;
  } else {
    assert.equal(status.job.state,'failed',JSON.stringify(status));assert.equal(status.output,null);
    const d=status.diagnostic.report.diagnostic;assert.equal(d.error_code,'NONLINEAR_NONCONVERGENCE');
    assert.equal(d.failed_step,1);assert.equal(d.last_committed_step,0);receipt.diagnostic=d;
    const table=controls.getByRole('table',{name:'Direct failed step iteration trace',exact:true});await table.waitFor();
    assert.equal(await table.locator('tbody tr').count(),2);
    assert.equal(await controls.getByRole('button',{name:'Load direct timeline metadata',exact:true}).count(),0);
    await table.scrollIntoViewIfNeeded();receipt.failureVisible=true;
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
