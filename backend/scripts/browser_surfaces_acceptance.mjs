// Real built workspace -> authenticated API -> PG -> isolated native child; no API fakes.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile,writeFile } from 'node:fs/promises';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.FEA_BROWSER_MODULE);
const origin=process.env.FEA_BROWSER_ORIGIN,kind=process.env.FEA_BROWSER_SURFACE_KIND;
const dimension=Number(process.env.FEA_BROWSER_DIMENSION),token=process.env.FEA_BROWSER_TOKEN;
const component=process.env.FEA_BROWSER_COMPONENT,expected=Number(process.env.FEA_BROWSER_EXPECTED);
const receipt={status:'running',kind,dimension,external:[],pageErrors:[],requests:[]};
const browser=await chromium.launch({executablePath:process.env.FEA_BROWSER_EXECUTABLE,headless:true});
let page;
const record=()=>writeFile(process.env.FEA_BROWSER_RECEIPT,JSON.stringify(receipt,null,2));
try {
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  await context.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.origin!==origin&&!['data:','blob:'].includes(url.protocol)){receipt.external.push(url.origin);return route.abort();}
    return route.continue();
  });
  page=await context.newPage();
  page.on('pageerror',e=>receipt.pageErrors.push(e.message));
  page.on('request',r=>{const u=new URL(r.url());if(u.pathname.startsWith('/api/'))receipt.requests.push(r.method()+' '+u.pathname);});
  function waitResponse(predicate){const promise=page.waitForResponse(predicate);promise.catch(()=>{});return promise;}
  const post=suffix=>waitResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith(suffix));
  async function stored(response){
    const url=new URL(response.headers()['location'],origin);assert.equal(url.origin,origin);
    const value=await context.request.get(url.href,{headers:{Authorization:`Bearer ${token}`}});
    assert.equal(value.status(),200);return value.json();
  }
  async function login(){
    await page.getByLabel('Tenant ID',{exact:true}).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token',{exact:true}).fill(token);
    await page.getByRole('button',{name:'Connect',exact:true}).click();await page.waitForURL('**/projects');
    await page.getByRole('heading',{name:process.env.FEA_BROWSER_PROJECT_NAME,exact:true}).locator('..').getByRole('button',{name:'Open Project',exact:true}).click();
    await page.waitForURL('**/editor/'+process.env.FEA_BROWSER_PROJECT);
    await page.getByRole('button',{name:`${dimension}D FEA`,exact:true}).click();
    await page.getByRole('button',{name:'Back to Start',exact:true}).waitFor();
    assert.equal(await page.getByLabel(`${dimension}D FEA toolbar`,{exact:true}).getByRole('button').count(),8);
  }
  const panel=page.getByRole('region',{name:'Analysis workflow'});
  const inspector=page.getByRole('region',{name:'Selected Object Properties'});
  const apply=()=>inspector.getByRole('button',{name:'Apply Properties',exact:true}).click();
  const selectSurface=()=>page.getByRole('treeitem',{name:dimension===2?/^A1/:/^S1/}).click();
  async function open(){await page.getByRole('button',{name:'Tools',exact:true}).click();await page.getByRole('menuitem',{name:'Save & Analyze',exact:true}).click();}
  await page.goto(origin+'/login');await login();
  const source=JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE,'utf8'));
  const model=dimension===2?source:source.model;
  if(dimension===3)for(const load of model.loads.filter(l=>l.target==='shell:1')){
    load.kind='surface_traction';load.coordinateSystem='global';load.values=[0,0,0,0,0,0];
  }
  await page.locator('input[type=file]').setInputFiles({name:'r06-synthetic-surface.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(source))});
  await selectSurface();
  const thickness=page.getByLabel(dimension===2?'Thickness (m)':'Surface thickness (m)',{exact:true});
  await thickness.fill('0.2');await apply();
  await page.getByRole('button',{name:'Undo',exact:true}).click();await selectSurface();assert.equal(await thickness.inputValue(),'0.1');
  await page.getByRole('button',{name:'Redo',exact:true}).click();await selectSurface();assert.equal(await thickness.inputValue(),'0.2');
  await thickness.fill('0.1');await apply();receipt.thicknessUndoRedo=true;
  if(dimension===3){
    await inspector.getByLabel('Surface material',{exact:true}).selectOption(model.shellSections[0].materialId);
    assert.ok((await inspector.getByLabel('Ordered surface axes').innerText()).includes('Ordered normal: (0, 0, 1)'));
    await inspector.getByLabel('Surface behavior',{exact:true}).selectOption(model.shellSections[0].behavior);
    const membrane=kind==='membrane';
    await inspector.getByLabel('Surface load type',{exact:true}).selectOption(membrane?'surface_traction':'normal_pressure');
    if(membrane){await inspector.getByLabel('Surface load axes',{exact:true}).selectOption('local');await inspector.getByLabel('qx (kN/m²)',{exact:true}).fill('0.001');}
    else await inspector.getByLabel('Pressure (kN/m²)',{exact:true}).fill(kind==='mixed'?'0':'0.001');
    await apply();receipt.surfaceLoadEntered=true;
  }else{
    await inspector.getByLabel('Area behavior',{exact:true}).selectOption(kind);
    await inspector.getByLabel('Poisson ratio',{exact:true}).fill('0.25');await apply();
    assert.ok((await inspector.innerText()).includes('kN/m³'));receipt.planeBodyUnits=true;
  }
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export JSON',exact:true}).click();
  const exported=JSON.parse(await readFile(await (await download).path(),'utf8'));
  if(dimension===3){
    const load=exported.model.loads.find(l=>l.target==='shell:1');
    assert.equal(load.coordinateSystem,'local');assert.equal(load.kind,kind==='membrane'?'surface_traction':'normal_pressure');
  }else assert.equal(exported.areas[0].behavior,kind);
  receipt.sourceRoundtrip=true;
  await open();
  const saved=waitResponse(r=>r.request().method()==='POST'&&/\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
  await panel.getByRole('button',{name:'Save revision',exact:true}).click();assert.equal((await saved).status(),201);
  await panel.getByLabel('Analysis load case',{exact:true}).selectOption('case:1');
  const preview=post('/analysis-plans');await panel.getByRole('button',{name:'Review analysis plan',exact:true}).click();
  const response=await preview;assert.equal(response.status(),201);
  const plan=(await stored(response)).plan;
  assert.equal(plan.solver.engine,dimension===2?'native-plane-2d':'native-shell-3d');
  assert.equal(plan.execution.settings.compiler.shell_policy??'reject',dimension===2?'reject':'planar_surface_cartesian');
  assert.equal(plan.request.output_fields.includes('shell_membrane_force'),dimension===3&&kind!=='plate-thin');
  assert.equal(plan.request.output_fields.includes('shell_bending_moment'),dimension===3&&kind!=='membrane');
  await panel.getByText('Plan hash '+plan.plan_hash,{exact:true}).waitFor();
  receipt.planId=plan.plan_id;receipt.revisionId=plan.revision_id;receipt.requestedFields=plan.request.output_fields;
  const submission=post('/analysis-jobs');await panel.getByRole('button',{name:'Submit reviewed plan',exact:true}).click();
  const submitted=await submission;assert.equal(submitted.status(),202);receipt.jobId=(await stored(submitted)).job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER,'go');
  await panel.getByRole('heading',{name:'Results · passed',exact:true}).waitFor({timeout:90000});
  await panel.getByLabel('Result entity ID',{exact:true}).fill('node:2');
  await panel.getByLabel('Result component',{exact:true}).fill(component);
  await panel.getByLabel('Result case ID',{exact:true}).fill('case:1');
  await panel.getByRole('button',{name:'Load result slice',exact:true}).click();
  let table=panel.getByRole('table',{name:'Frozen result slice',exact:true});
  await table.getByText(new RegExp(component+':')).waitFor();
  const text=await table.innerText();const actual=Number(new RegExp(component+':\\s*([+\\-\\d.e]+)').exec(text)[1]);
  assert.ok(Math.abs(actual-expected)<=Math.abs(expected)*2e-6);receipt.displayValue=actual;
  const field=dimension===2?'plane_stress':'shell_surface_stress';
  await panel.getByLabel('Result field',{exact:true}).selectOption(field);
  await panel.getByLabel('Result entity ID',{exact:true}).fill(dimension===2?'area:1':'shell:1');
  await panel.getByLabel('Result component',{exact:true}).fill('SXX');
  await panel.getByRole('button',{name:'Load result slice',exact:true}).click();
  table=panel.getByRole('table',{name:'Frozen result slice',exact:true});await table.getByText('Point 0',{exact:false}).first().waitFor();
  const sampleText=await table.innerText();
  assert.ok(sampleText.includes('Natural')&&sampleText.includes('Pa'));
  if(dimension===3){assert.ok(sampleText.includes('Surface top')&&sampleText.includes('Surface bottom'));await table.getByText('Frozen local axes',{exact:true}).first().click();assert.ok((await table.innerText()).includes('normal (0, 0, 1)'));}
  receipt.samplingVisible=true;
  await page.reload();await page.getByLabel('Access token',{exact:true}).waitFor();await login();await open();
  await panel.getByRole('heading',{name:'Results · passed',exact:true}).waitFor({timeout:90000});receipt.refreshRecovered=true;
  await selectSurface();await thickness.fill('0.2');await apply();await open();
  await panel.getByText('Current model differs. These results belong to the frozen revision.',{exact:true}).waitFor();receipt.editsKeepFrozenResult=true;
  await panel.getByLabel('Result field',{exact:true}).selectOption(field);
  await panel.getByLabel('Result entity ID',{exact:true}).fill(dimension===2?'area:1':'shell:1');
  await panel.getByLabel('Result component',{exact:true}).fill('SXX');
  await panel.getByLabel('Result case ID',{exact:true}).fill('case:1');
  await panel.getByRole('button',{name:'Load result slice',exact:true}).click();
  table=panel.getByRole('table',{name:'Frozen result slice',exact:true});await table.getByText('Point 0',{exact:false}).first().waitFor();
  assert.equal(await table.innerText(),sampleText);receipt.frozenSamplesRetained=true;
  if(dimension===3)await table.getByText('Frozen local axes',{exact:true}).first().click();
  assert.equal(await page.getByRole('button',{name:'Back to Start',exact:true}).count(),1);
  assert.deepEqual(receipt.pageErrors,[]);assert.deepEqual(receipt.external,[]);
  assert.equal(await page.evaluate(secret=>Object.values(localStorage).some(v=>v.includes(secret)),token),false);
  await table.getByRole('row').nth(1).scrollIntoViewIfNeeded();
  receipt.status='passed';await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT});await record();
}catch(error){
  receipt.status='failed';receipt.error=String(error?.stack??error).split(token).join('[redacted]');
  if(page){receipt.pageText=(await page.locator('body').innerText().catch(()=>'' )).split(token).join('[redacted]').slice(0,18000);await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT}).catch(()=>{});}
  await record();throw error;
}finally{await browser.close();}
