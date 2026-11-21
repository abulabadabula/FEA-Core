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
  await open();
  await panel.getByLabel('Analysis type',{exact:true}).selectOption('modal');
  await panel.getByLabel('Concentrated modal masses',{exact:true}).fill('node:2, 1000');
  await panel.getByLabel('Modal mode count',{exact:true}).fill('3');
  await panel.getByRole('button',{name:'Apply modal request',exact:true}).click();
  const definition=JSON.parse(await readFile(process.env.FEA_BROWSER_DEFINITION,'utf8'));
  const editor=panel.getByRole('group',{name:'Project history definitions',exact:true});
  await editor.getByLabel('Project history JSON',{exact:true}).fill(JSON.stringify(definition));
  await editor.getByRole('button',{name:'Apply project history',exact:true}).click();
  const savedProject=await download();receipt.settings=savedProject.model.historyDefinitions[0];
  await page.getByRole('button',{name:'Undo',exact:true}).click();assert.equal((await download()).model.historyDefinitions,undefined);
  await page.getByRole('button',{name:'Redo',exact:true}).click();assert.deepEqual((await download()).model.historyDefinitions,[receipt.settings]);
  await page.getByLabel('Import 3D model JSON',{exact:true}).setInputFiles({name:'roundtrip.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(savedProject))});
  await page.reload();await login();await open();
  assert.deepEqual((await download()).model.historyDefinitions,[receipt.settings]);receipt.undoJsonReload=true;
  await panel.getByLabel('Analysis type',{exact:true}).selectOption('modal');await save();
  const planning=post('/analysis-plans');await panel.getByRole('button',{name:'Review analysis plan',exact:true}).click();
  const planned=await planning;assert.equal(planned.status(),201,await planned.text());
  const submit=post('/analysis-jobs');await panel.getByRole('button',{name:'Submit reviewed plan',exact:true}).click();
  const sr=await submit;assert.equal(sr.status(),202);receipt.parentJobId=(await sr.json()).job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER,'modal');
  await panel.getByRole('heading',{name:'Modal results \u00b7 passed',exact:true}).waitFor({timeout:90000});
  const history=panel.getByRole('region',{name:'Linear modal time history',exact:true});
  await history.getByLabel('Result project history definition',{exact:true}).selectOption(receipt.settings.id);
  await history.getByRole('button',{name:'Load project history into request',exact:true}).click();
  await history.getByRole('img',{name:'UY base acceleration record preview',exact:true}).waitFor();
  const reviewing=post('/history-review');await history.getByRole('button',{name:'Review history and modal dependency',exact:true}).click();
  const reviewed=await reviewing;assert.equal(reviewed.status(),200,await reviewed.text());receipt.review=await reviewed.json();
  const admitting=post('/history-jobs');await history.getByRole('button',{name:'Submit reviewed history',exact:true}).click();
  const admitted=await admitting;assert.equal(admitted.status(),202,await admitted.text());receipt.jobId=(await admitted.json()).job.job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER,'history');
  let status;
  for(const until=Date.now()+90000;Date.now()<until;){
    const waiting=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname.endsWith('/history-jobs/'+receipt.jobId));
    await history.getByRole('button',{name:'Refresh history job',exact:true}).click();
    const response=await waiting;assert.equal(response.status(),200);status=await response.json();
    if(['succeeded','failed','cancelled'].includes(status.job.state))break;
    await page.waitForTimeout(300);
  }
  assert.equal(status.job.state,'succeeded',JSON.stringify(status));receipt.blocks=status.output.index.blocks.length;
  const meta=page.waitForResponse(r=>r.request().method()==='GET'&&new URL(r.url()).pathname.endsWith('/metadata'));
  let wait=post('/samples');await history.getByRole('button',{name:'Load signed time samples',exact:true}).click();
  let response=await wait;assert.equal(response.status(),200,await response.text());await response.json();
  receipt.metadata=await (await meta).json();
  const channel=receipt.metadata.channels.findIndex(c=>c.entity_id==='node:2'&&c.field==='nodal_displacement'&&c.component==='UY');assert.ok(channel>=0);
  await history.getByLabel('History entity index',{exact:true}).fill(String(channel));
  await history.getByLabel('History first integration index',{exact:true}).fill('381');
  wait=post('/samples');await history.getByRole('button',{name:'Load signed time samples',exact:true}).click();
  response=await wait;assert.equal(response.status(),200);receipt.boundary=await response.json();
  assert.equal(receipt.boundary.chunk.samples[0].time_index,381);assert.equal(receipt.boundary.chunk.samples.at(-1).time_index,570);
  const table=history.getByRole('table',{name:'History signed samples',exact:true});await table.waitFor();
  for(const sample of receipt.boundary.chunk.samples){assert.ok((await table.innerText()).includes(sample.values[0].toPrecision(17)));}
  await history.getByRole('img',{name:'Signed history block curve',exact:true}).screenshot({path:process.env.FEA_BROWSER_SCREENSHOT.replace(/\.png$/,'-curve.png')});
  wait=post('/samples');await history.getByRole('button',{name:'Play stored blocks',exact:true}).click();
  response=await wait;assert.equal(response.status(),200);receipt.played=await response.json();
  assert.equal(receipt.played.chunk.samples[0].time_index,573);
  await history.getByRole('button',{name:'Pause stored blocks',exact:true}).click();receipt.playback=true;
  await table.locator('thead').scrollIntoViewIfNeeded();
  const after = await download(); assert.deepEqual(after.model, savedProject.model); assert.deepEqual(after.library, savedProject.library);
  receipt.originalModelPreserved = true;
  await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  assert.deepEqual(receipt.pageErrors, []); assert.deepEqual(receipt.external, []); receipt.status = 'passed';
} catch (error) {
  receipt.status = 'failed'; receipt.error = String(error.stack ?? error).replaceAll(token, '[REDACTED]');
  if (page) { await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {}); await writeFile(process.env.FEA_BROWSER_RECEIPT.replace(/\.json$/, '.txt'), await page.locator('body').innerText()).catch(() => {}); }
  process.exitCode = 1;
} finally { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); await browser.close(); }
