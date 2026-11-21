import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFile,writeFile,access} from 'node:fs/promises';
const require=createRequire(import.meta.url),{chromium}=require(process.env.FEA_BROWSER_MODULE);
const origin=process.env.FEA_BROWSER_ORIGIN,token=process.env.FEA_BROWSER_TOKEN,project=process.env.FEA_BROWSER_PROJECT;
const fixture=JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE,'utf8'));
const receipt={status:'running',kind:fixture.kind,external:[],pageErrors:[],requests:[],probes:[],measurements:[]};
const browser=await chromium.launch({executablePath:process.env.FEA_BROWSER_EXECUTABLE,headless:true});
let page,held=null,holdNext=false,heldCreated=null,workerCount=0;
const record=()=>writeFile(process.env.FEA_BROWSER_RECEIPT,JSON.stringify(receipt,null,2));
const bits=value=>{const b=Buffer.alloc(8);b.writeDoubleLE(value);return b.toString('hex');};
const near=(a,b)=>assert.ok(Math.abs(a-b)<=1e-11*Math.max(1,Math.abs(b)),`${a} != ${b}`);
try{
  const context=await browser.newContext({viewport:{width:1500,height:1050}});
  await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==origin&&!['data:','blob:'].includes(u.protocol)){receipt.external.push(u.origin);return route.abort();}return route.continue();});
  // Delay a genuine authorized response to exercise cancellation. No response bytes or FE results are fabricated.
  await context.route('**/results/*/queries',async route=>{
    if(!holdNext)return route.continue();holdNext=false;
    let release,ready;const gate=new Promise(resolve=>{release=resolve;}),received=new Promise(resolve=>{ready=resolve;});
    held={release,received};
    heldCreated?.(held);heldCreated=null;
    try{const response=await route.fetch();ready();await gate;await route.fulfill({response});}catch{ready();}
  });
  page=await context.newPage();page.on('worker',worker=>{if(worker.url().includes('binaryResults.worker'))workerCount++;});
  page.on('pageerror',e=>receipt.pageErrors.push(e.message));
  page.on('request',r=>{const u=new URL(r.url());if(u.pathname.startsWith('/api/'))receipt.requests.push(r.method()+' '+u.pathname);});
  const panel=page.getByRole('region',{name:'Analysis workflow'}),viewer=page.getByRole('region',{name:'Static result viewer'});
  const geometry=page.locator('[aria-label="Frozen result geometry"]');
  const queryCount=()=>receipt.requests.filter(r=>r.endsWith('/queries')).length;
  async function waitStatus(status){await page.waitForFunction(value=>document.querySelector('[aria-label="Result view status"]')?.textContent.startsWith(value),status);}
  async function exportModel(){const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export JSON',exact:true}).click();return JSON.parse(await readFile(await(await download).path(),'utf8'));}
  async function display(mode,field,component,caseId){
    await viewer.getByLabel('Result view mode',{exact:true}).selectOption(mode);
    if(field)await viewer.getByLabel('Result view field',{exact:true}).selectOption(field);
    if(component)await viewer.getByLabel('Result view component',{exact:true}).selectOption(component);
    if(caseId)await viewer.getByLabel('Result view case',{exact:true}).selectOption(caseId);
    await viewer.getByRole('button',{name:'Display results',exact:true}).click();await waitStatus('ready');
    await geometry.waitFor();
    const metrics=JSON.parse(await viewer.getByLabel('Result view status',{exact:true}).getAttribute('data-metrics'));
    assert.ok(metrics.rows<=4000&&metrics.pages<=32&&metrics.decodedBytes<=2097152);
    receipt.measurements.push({mode,field,component,...metrics});
  }
  function marker(row){
    let selector=`[data-result-sample="true"][data-entity="${row.entity_id}"][data-field="${row.field}"][data-case="${row.case_id}"]`;
    if(row.surface_side)selector+=`[data-surface="${row.surface_side}"]`;
    if(row.point_index!=null)selector+=`[data-point="${row.point_index}"]`;
    if(row.station!=null)selector+=`[data-station="${row.station}"]`;
    if(row.side)selector+=`[data-side="${row.side}"]`;
    if(row.subelement_id)selector+=`[data-subsegment="${row.subelement_id}"]`;
    if(row.analysis_entity_id)selector+=`[data-analysis-entity="${row.analysis_entity_id}"]`;
    return geometry.locator(selector).first();
  }
  async function inspect(row,component){
    const dot=marker(row);await dot.waitFor();
    const raw=Number(await dot.getAttribute('data-value')),index=row.component_names.indexOf(component);
    if(index>=0&&row.components[index]!==null)assert.equal(bits(raw),bits(row.components[index]));
    const actualOrigin=(await dot.getAttribute('data-origin')).split(',').map(Number);
    assert.deepEqual(actualOrigin,row.coordinates);
    await dot.focus();await dot.press('Enter');await waitStatus('ready');
    const probe=viewer.getByRole('region',{name:'Exact result probe'});await probe.waitFor();
    for(const [i,name] of row.component_names.entries()){
      const text=await probe.locator(`[data-component="${name}"] output`).innerText();
      if(row.components[i]===null||row.availability[i]===false)assert.equal(text,'n/a');
      else assert.equal(bits(Number(text)),bits(row.components[i]));
    }
    receipt.probes.push({field:row.field,entity:row.entity_id,case:row.case_id,component,
      sdk:row.components[index],probeBits:index>=0&&row.components[index]!==null?bits(row.components[index]):null,
      coordinates:row.coordinates,analysisEntity:row.analysis_entity_id,point:row.point_index,surface:row.surface_side});
    return dot;
  }
  async function selectJob(job){
    await panel.getByRole('button',{name:`succeeded · ${job.job_id}`,exact:true}).click();
    await panel.getByRole('heading',{name:'Results · passed',exact:true}).waitFor({timeout:90000});
    await viewer.getByText(`Frozen SI geometry · passed · ${job.overview.result_id}`,{exact:true}).waitFor();
  }
  function nodal(job,caseId){
    const component=fixture.kind==='beam2d'?'UY':'UX',index=['UX','UY','UZ'].indexOf(component);
    const values=job.fields.nodal_translation.filter(r=>r.case_id===caseId&&r.components[index]!==null);
    const row=values.reduce((a,b)=>Math.abs(a.components[index])>=Math.abs(b.components[index])?a:b);
    return {component,row,index};
  }
  await page.goto(origin+'/login');
  await page.getByLabel('Tenant ID',{exact:true}).fill(process.env.FEA_BROWSER_TENANT);await page.getByLabel('Access token',{exact:true}).fill(token);
  await page.getByRole('button',{name:'Connect',exact:true}).click();await page.waitForURL('**/projects');
  await page.getByRole('heading',{name:process.env.FEA_BROWSER_PROJECT_NAME,exact:true}).locator('..').getByRole('button',{name:'Open Project',exact:true}).click();
  await page.waitForURL('**/editor/'+project);await page.getByRole('button',{name:fixture.model.dimension+'D FEA',exact:true}).click();
  await page.getByLabel(fixture.model.dimension+'D FEA toolbar',{exact:true}).waitFor();
  assert.equal(await page.getByLabel(fixture.model.dimension+'D FEA toolbar',{exact:true}).getByRole('button').count(),8);
  const before=await exportModel();
  await page.getByRole('button',{name:'Tools',exact:true}).click();await page.getByRole('menuitem',{name:'Save & Analyze',exact:true}).click();
  await panel.getByRole('button',{name:'Restore server jobs',exact:true}).click();
  const first=fixture.jobs[0],second=fixture.jobs[1];await selectJob(first);
  await viewer.getByText('Viewing the frozen revision, including its original coordinates.',{exact:true}).waitFor();
  const caseId=first.overview.summary.case_ids[0],selected=nodal(first,caseId);
  await display('deformation','nodal_translation',selected.component,caseId);
  assert.equal(await geometry.getAttribute('data-result-id'),first.overview.result_id);
  let dot=await inspect(selected.row,selected.component);
  let position=(await dot.getAttribute('data-position')).split(',').map(Number);
  selected.row.coordinates.forEach((v,i)=>near(position[i],v+(i===selected.index?100*selected.row.components[selected.index]:0)));
  if(fixture.model.dimension===2){near(Number(await dot.getAttribute('cx')),40+50*position[0]);near(Number(await dot.getAttribute('cy')),600-50*position[1]);}
  const requests=queryCount();await viewer.getByLabel('Result display scale',{exact:true}).fill('200');
  await page.waitForFunction(({entity,field,axis,wanted})=>{
    const dot=document.querySelector(`[data-result-sample][data-entity="${entity}"][data-field="${field}"]`);
    return dot&&Math.abs(Number(dot.dataset.position.split(',')[axis])-wanted)<1e-12;
  },{entity:selected.row.entity_id,field:selected.row.field,axis:selected.index,wanted:selected.row.coordinates[selected.index]+200*selected.row.components[selected.index]});
  assert.equal(queryCount(),requests);await inspect(selected.row,selected.component);receipt.scaleChangesDrawingOnly=true;
  await viewer.getByLabel('Result view entity',{exact:true}).fill(selected.row.entity_id);
  await viewer.getByRole('button',{name:'Display results',exact:true}).click();await waitStatus('ready');
  assert.equal(await geometry.locator('[data-result-sample]').count(),1);
  assert.equal(await geometry.locator('[data-result-sample]').getAttribute('data-entity'),selected.row.entity_id);
  await inspect(selected.row,selected.component);receipt.entityScopeRespected=true;
  await viewer.getByLabel('Result view entity',{exact:true}).fill('');
  await display('deformation','nodal_translation',selected.component,caseId);
  if(fixture.kind==='beam2d'){
    await display('deformation','nodal_translation','UZ',caseId);
    assert.ok((await geometry.locator('[data-result-sample]').count())>0);
    assert.deepEqual(await geometry.locator('[data-result-sample]').evaluateAll(dots=>[...new Set(dots.map(d=>d.dataset.value))]),['n/a']);
    receipt.nullChannelsRetained=true;
  }
  if(first.fields.member_moment){
    const values=first.fields.member_moment.filter(row=>row.case_id===caseId);
    let chosen;
    for(const row of values)for(const [i,component] of row.component_names.entries())if(row.components[i]!==null&&(!chosen||Math.abs(row.components[i])>Math.abs(chosen.row.components[chosen.index])))chosen={row,component,index:i};
    await display('diagram','member_moment',chosen.component,caseId);dot=await inspect(chosen.row,chosen.component);
    const xs=[0,1,2].map(axis=>fixture.model.nodes.map(n=>n.coordinates[axis]));
    const span=Math.max(1,...xs.map(values=>Math.max(...values)-Math.min(...values)));
    const maximum=Math.max(...values.map(r=>Math.abs(r.components[r.component_names.indexOf(chosen.component)]??0)));
    const scale=Number(await viewer.getByLabel('Result display scale',{exact:true}).inputValue()),factor=maximum?span*.15/maximum*(scale/100):0;
    position=(await dot.getAttribute('data-position')).split(',').map(Number);
    chosen.row.coordinates.forEach((v,i)=>near(position[i],v+chosen.row.local_axes[1][i]*chosen.row.components[chosen.index]*factor));
    receipt.signedLocalDiagram=true;
  }
  const surfaceField=first.fields.shell_surface_stress?'shell_surface_stress':first.fields.plane_stress?'plane_stress':null;
  if(surfaceField){
    const samples=first.fields[surfaceField].filter(r=>r.case_id===caseId);
    const top=samples.find(r=>!r.surface_side||r.surface_side==='top');
    await display('surface',surfaceField,'SXX',caseId);await inspect(top,'SXX');
    if(surfaceField==='shell_surface_stress'){
      await viewer.getByLabel('Result surface side',{exact:true}).selectOption('bottom');assert.equal(await geometry.count(),0);
      await viewer.getByRole('button',{name:'Display results',exact:true}).click();await waitStatus('ready');
      const bottom=samples.find(r=>r.entity_id===top.entity_id&&r.point_index===top.point_index&&r.surface_side==='bottom');
      await inspect(bottom,'SXX');receipt.topBottomMatchSDK=true;
    }
    receipt.unsmoothedSurfaceSamples=true;
  }
  await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT});
  if(first.overview.summary.case_ids.length>1){
    const otherCase=first.overview.summary.case_ids[1],other=nodal(first,otherCase);
    await display('deformation','nodal_translation',other.component,otherCase);await inspect(other.row,other.component);
    assert.deepEqual(await geometry.locator('[data-result-sample]').evaluateAll(nodes=>[...new Set(nodes.map(n=>n.dataset.case))]),[otherCase]);receipt.caseSwitchClearsOldData=true;
    await panel.getByRole('button',{name:'Load result slice',exact:true}).click();
    await panel.getByRole('button',{name:'Probe result row 1',exact:true}).click();await waitStatus('ready');
    assert.equal(await geometry.count(),0);receipt.tableProbeCaseIsolation=true;
  }
  // A genuine pending response must not reappear after cancel or a job switch.
  let heldPending=new Promise(resolve=>{heldCreated=resolve;});holdNext=true;
  await viewer.getByRole('button',{name:'Display results',exact:true}).click();
  await (await heldPending).received;
  await viewer.getByRole('button',{name:'Cancel result loading',exact:true}).click();await waitStatus('cancelled');
  assert.equal(await geometry.count(),0);held?.release();held=null;receipt.cancelClearsPendingView=true;
  await display('deformation','nodal_translation',selected.component,caseId);
  heldPending=new Promise(resolve=>{heldCreated=resolve;});holdNext=true;
  await viewer.getByRole('button',{name:'Display results',exact:true}).click();
  await (await heldPending).received;
  await selectJob(second);assert.equal(await geometry.count(),0);held?.release();held=null;
  const secondCase=second.overview.summary.case_ids[0],next=nodal(second,secondCase);
  await display('deformation','nodal_translation',next.component,secondCase);await inspect(next.row,next.component);
  assert.equal(await geometry.getAttribute('data-result-id'),second.overview.result_id);receipt.oldJobCannotOverwriteNew=true;
  const after=await exportModel();assert.deepEqual(after,before);receipt.modelUnchanged=true;
  const deletion=await context.request.delete(`${origin}/api/v1/projects/${project}/results/${second.overview.result_id}`,{headers:{Authorization:`Bearer ${token}`}});assert.equal(deletion.status(),204);
  await viewer.getByRole('button',{name:'Display results',exact:true}).click();await waitStatus('error');
  await viewer.getByText(/RESOURCE_NOT_FOUND/).waitFor();assert.equal(await geometry.count(),0);receipt.deletedResultHidden=true;
  await selectJob(first);await display('deformation','nodal_translation',selected.component,caseId);
  await writeFile(process.env.FEA_BROWSER_REVOKE,'go');
  const until=Date.now()+5000;while(Date.now()<until){try{await access(process.env.FEA_BROWSER_REVOKED);break;}catch{await new Promise(resolve=>setTimeout(resolve,20));}}
  await access(process.env.FEA_BROWSER_REVOKED);
  dot=marker(selected.row);await dot.focus();await dot.press('Enter');await waitStatus('error');
  await viewer.getByText(/AUTH_INVALID/).waitFor();assert.equal(await geometry.count(),0);assert.equal(await viewer.getByRole('region',{name:'Exact result probe'}).count(),0);receipt.revokedProbeClearsView=true;
  assert.deepEqual(receipt.external,[]);assert.deepEqual(receipt.pageErrors,[]);
  assert.equal(await page.evaluate(value=>Object.values(localStorage).some(s=>s.includes(value)),token),false);
  receipt.resultWorkers=workerCount;if(fixture.kind==='building')assert.ok(workerCount>0);
  receipt.status='passed';await record();
}catch(error){
  receipt.status='failed';receipt.error=String(error?.stack??error).split(token).join('[redacted]');
  if(page){receipt.pageText=(await page.locator('body').innerText().catch(()=>'')).split(token).join('[redacted]').slice(0,18000);await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT}).catch(()=>{});}
  await record();throw error;
}finally{held?.release();await browser.close();}
