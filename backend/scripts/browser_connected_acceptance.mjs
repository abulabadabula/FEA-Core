// Built UI -> authenticated PostgreSQL API -> isolated native worker. No response fakes.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFile,writeFile} from 'node:fs/promises';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.FEA_BROWSER_MODULE);
const origin=process.env.FEA_BROWSER_ORIGIN,kind=process.env.FEA_BROWSER_CONNECTED_KIND;
const token=process.env.FEA_BROWSER_TOKEN,component=process.env.FEA_BROWSER_COMPONENT;
const expected=Number(process.env.FEA_BROWSER_EXPECTED),field=process.env.FEA_BROWSER_FIELD,entity=process.env.FEA_BROWSER_ENTITY;
const receipt={status:'running',kind,external:[],pageErrors:[],requests:[]};
const browser=await chromium.launch({executablePath:process.env.FEA_BROWSER_EXECUTABLE,headless:true});
let page;
const record=()=>writeFile(process.env.FEA_BROWSER_RECEIPT,JSON.stringify(receipt,null,2));
try{
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  if(process.env.FEA_BROWSER_R08)await context.addInitScript(()=>{
    window.__resultWorkers=0;
    const NativeWorker=window.Worker;
    window.Worker=class extends NativeWorker{constructor(url,options){super(url,options);if(String(url).includes('binaryResults.worker'))window.__resultWorkers++;}};
  });
  await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==origin&&!['data:','blob:'].includes(u.protocol)){receipt.external.push(u.origin);return route.abort();}return route.continue();});
  page=await context.newPage();
  page.on('pageerror',e=>receipt.pageErrors.push(e.message));
  page.on('request',r=>{const u=new URL(r.url());if(u.pathname.startsWith('/api/'))receipt.requests.push(r.method()+' '+u.pathname);});
  const panel=page.getByRole('region',{name:'Analysis workflow'}),inspector=page.getByRole('region',{name:'Selected Object Properties'});
  const apply=()=>inspector.getByRole('button',{name:'Apply Properties',exact:true}).click();
  const frame=()=>page.getByRole('treeitem',{name:/^F1\b/}).click();
  const menu=async(name,item)=>{await page.getByRole('button',{name,exact:true}).click();await page.getByRole('menuitem',{name:item,exact:true}).click();};
  const open=()=>menu('Tools','Save & Analyze');
  const waitResponse=predicate=>{const promise=page.waitForResponse(predicate);promise.catch(()=>{});return promise;};
  const post=suffix=>waitResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname.endsWith(suffix));
  async function stored(response){const u=new URL(response.headers()['location'],origin);assert.equal(u.origin,origin);const r=await context.request.get(u.href,{headers:{Authorization:`Bearer ${token}`}});assert.equal(r.status(),200);return r.json();}
  async function login(){
    await page.getByLabel('Tenant ID',{exact:true}).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token',{exact:true}).fill(token);
    await page.getByRole('button',{name:'Connect',exact:true}).click();await page.waitForURL('**/projects');
    await page.getByRole('heading',{name:process.env.FEA_BROWSER_PROJECT_NAME,exact:true}).locator('..').getByRole('button',{name:'Open Project',exact:true}).click();
    await page.waitForURL('**/editor/'+process.env.FEA_BROWSER_PROJECT);
    await page.getByRole('button',{name:'3D FEA',exact:true}).click();await page.getByRole('button',{name:'Back to Start',exact:true}).waitFor();
    assert.equal(await page.getByLabel('3D FEA toolbar',{exact:true}).getByRole('button').count(),8);
  }
  const source=JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE,'utf8')),model=source.model;
  // Require actual explicit UI input for the connection reference and complete building definition.
  if(kind!=='building')delete model.constraints[0].referenceNodeId;
  const building=model.building;if(building)delete model.building;
  await page.goto(origin+'/login');await login();
  await page.locator('input[type=file]').setInputFiles({name:'r07-synthetic-connected.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(source))});
  if(kind!=='building'){
    const constraint=model.constraints[0];
    const original=JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE,'utf8')).model.constraints[0];
    await menu('Define','Joint Constraints');
    const dialog=page.getByRole('dialog');
    await dialog.getByLabel('Definition',{exact:true}).selectOption(String(constraint.id));
    await dialog.getByLabel('Constraint reference node',{exact:true}).selectOption(String(original.referenceNodeId));
    if(kind==='body')for(const dof of ['UX','UY','UZ','RX','RY','RZ'])await dialog.getByLabel('Constrained DOFs '+dof,{exact:true}).setChecked(original.dofs.includes(dof));
    await dialog.getByRole('button',{name:'Update Definition',exact:true}).click();
    await page.keyboard.press('Escape');receipt.explicitPhysicalReference=true;
  }else{
    await menu('Define','Building Static');
    const dialog=page.getByRole('dialog');await dialog.getByRole('button',{name:'Define building',exact:true}).click();
    await dialog.getByLabel('Building ID',{exact:true}).fill(building.id);
    await dialog.getByLabel('Base elevation (m)',{exact:true}).fill(String(building.base_elevation));
    for(const [i,s] of building.stories.entries()){
      const n=i+1;await dialog.getByRole('button',{name:'Add story',exact:true}).click();
      await dialog.getByLabel(`Story ${n} ID`,{exact:true}).fill(s.id);
      await dialog.getByLabel(`Story ${n} elevation (m)`,{exact:true}).fill(String(s.elevation));
      await dialog.getByLabel(`Story ${n} reference node`,{exact:true}).selectOption(s.reference_node_id);
      await dialog.getByLabel(`Story ${n} diaphragm`,{exact:true}).selectOption(s.diaphragm_id);
      for(const [j,axis] of ['X','Y'].entries())await dialog.getByLabel(`Story ${n} moment origin ${axis} (m)`,{exact:true}).fill(String(s.origin_xy[j]));
      for(const [j,p] of s.drift_pairs.entries()){
        const m=j+1;await dialog.getByRole('button',{name:`Add monitor to story ${n}`,exact:true}).click();
        await dialog.getByLabel(`Story ${n} monitor ${m} ID`,{exact:true}).fill(p.id);
        await dialog.getByLabel(`Story ${n} monitor ${m} top`,{exact:true}).selectOption(p.top_node_id);
        await dialog.getByLabel(`Story ${n} monitor ${m} bottom`,{exact:true}).selectOption(p.bottom_node_id);
      }
    }
    for(const [i,p] of building.piers.entries()){
      const n=i+1;await dialog.getByRole('button',{name:'Add pier',exact:true}).click();
      await dialog.getByLabel(`Pier ${n} ID`,{exact:true}).fill(p.id);
      await dialog.getByLabel(`Pier ${n} story`,{exact:true}).selectOption(p.story_id);
      for(const e of p.element_ids)await dialog.getByLabel(`Pier ${n} shell S${e.split(':')[1]}`,{exact:true}).check();
    }
    await dialog.getByRole('button',{name:'Apply building definition',exact:true}).click();await dialog.waitFor({state:'hidden'});
    await page.getByRole('button',{name:'Undo',exact:true}).click();
    await menu('Define','Building Static');await dialog.getByRole('button',{name:'Define building',exact:true}).waitFor();await page.keyboard.press('Escape');
    await page.getByRole('button',{name:'Redo',exact:true}).click();receipt.buildingExplicitInputUndoRedo=true;
  }
  await frame();
  if(kind==='body'){
    await inspector.getByLabel('Beam theory',{exact:true}).selectOption('timoshenko');
    const length=inspector.getByLabel('End I rigid length (m)',{exact:true});await length.fill('0.5');await apply();
    await page.getByRole('button',{name:'Undo',exact:true}).click();await frame();assert.equal(await length.inputValue(),'1');
    await page.getByRole('button',{name:'Redo',exact:true}).click();await frame();assert.equal(await length.inputValue(),'0.5');
    await length.fill('1');
    for(const axis of ['X','Y','Z'])await inspector.getByLabel(`End I offset ${axis} (m)`,{exact:true}).fill('0');
    await inspector.getByLabel('Effective stiffness basis',{exact:true}).fill(model.frames[0].stiffnessModifiers.basis);
    for(const factor of ['bending_y','bending_z','shear_y','shear_z'])await inspector.getByLabel('Stiffness '+factor,{exact:true}).fill(String(model.frames[0].stiffnessModifiers[factor]));
    await apply();receipt.endZoneModifierUndoRedo=true;
  }
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export JSON',exact:true}).click();
  const exported=JSON.parse(await readFile(await (await download).path(),'utf8'));
  if(building)assert.deepEqual(exported.model.building,building);
  else assert.equal(exported.model.constraints[0].referenceNodeId,JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE,'utf8')).model.constraints[0].referenceNodeId);
  receipt.sourceRoundtrip=true;
  await open();const saved=waitResponse(r=>r.request().method()==='POST'&&/\/branches\/[^/]+\/revisions$/.test(new URL(r.url()).pathname));
  await panel.getByRole('button',{name:'Save revision',exact:true}).click();const savedResponse=await saved;assert.equal(savedResponse.status(),201);
  const revision=await savedResponse.json();
  await panel.getByLabel('Analysis load case',{exact:true}).selectOption('case:1');
  if(building){
    for(const [i,n] of model.nodes.filter(n=>n.restraints.includes('UX')).entries()){
      await panel.getByRole('button',{name:'Add prescribed displacement',exact:true}).click();
      await panel.getByLabel(`Prescribed target ${i+1}`,{exact:true}).selectOption(`node:${n.id}/UX`);
      await panel.getByLabel(`Prescribed value ${i+1}`,{exact:true}).fill('0.002');
    }
    const row=model.nodes.filter(n=>n.restraints.includes('UX')).length+1;
    await panel.getByRole('button',{name:'Add prescribed displacement',exact:true}).click();
    await panel.getByLabel(`Prescribed target ${row}`,{exact:true}).selectOption('node:1/UZ');
    await panel.getByLabel(`Prescribed value ${row}`,{exact:true}).fill('-0.00001');
    receipt.verticalSettlementEntered=true;
  }
  const preview=post('/analysis-plans');await panel.getByRole('button',{name:'Review analysis plan',exact:true}).click();const response=await preview;assert.equal(response.status(),201);
  const plan=(await stored(response)).plan;assert.equal(plan.solver.engine,'native-connected-3d');assert.equal(plan.execution.settings.compiler.constraint_policy,'spatial_rigid_3d');
  if(building)assert.ok(plan.request.output_fields.includes('story_max_drift_ratio')&&plan.request.output_fields.includes('pier_moment'));
  await panel.getByText('Plan hash '+plan.plan_hash,{exact:true}).waitFor();
  receipt.planId=plan.plan_id;receipt.revisionId=plan.revision_id;receipt.requestedFields=plan.request.output_fields;receipt.prescribed=plan.execution.settings.compiler.prescribed_displacements;
  if(building)assert.ok(receipt.prescribed.some(p=>p.node_id==='node:1'&&p.dof==='UZ'&&p.value===-0.00001));
  const submission=post('/analysis-jobs');await panel.getByRole('button',{name:'Submit reviewed plan',exact:true}).click();const submitted=await submission;assert.equal(submitted.status(),202);receipt.jobId=(await stored(submitted)).job_id;
  await writeFile(process.env.FEA_BROWSER_START_WORKER,'go');
  await panel.getByRole('heading',{name:'Results · passed',exact:true}).waitFor({timeout:90000});
  async function slice(f,e,c){await panel.getByLabel('Result field',{exact:true}).selectOption(f);await panel.getByLabel('Result entity ID',{exact:true}).fill(e);await panel.getByLabel('Result component',{exact:true}).fill(c);await panel.getByLabel('Result case ID',{exact:true}).fill('case:1');const request=post('/queries');await panel.getByRole('button',{name:'Load result slice',exact:true}).click();assert.equal((await request).status(),200);return panel.getByRole('table',{name:'Frozen result slice',exact:true});}
  let table=await slice(field,entity,component);await table.getByText(new RegExp(component+':')).waitFor();
  const text=await table.innerText(),actual=Number(new RegExp(component+':\\s*([+\\-\\d.e]+)').exec(text)[1]);assert.ok(Math.abs(actual-expected)<=Math.abs(expected)*2e-6);receipt.displayValue=actual;
  let sampleField,sampleEntity,sampleComponent;
  if(building){
    table=await slice('story_max_drift_ratio','story2','DX');await table.getByText('Independent component extrema; not a simultaneous vector',{exact:false}).waitFor();assert.ok((await table.innerText()).includes('DX control:'));receipt.componentControlsVisible=true;
    sampleField='pier_force';sampleEntity='pierX_1';sampleComponent='FX';table=await slice(sampleField,sampleEntity,sampleComponent);await table.getByText(/pierX_1 · top/).waitFor();assert.ok((await table.innerText()).includes('pierX_1 · bottom'));receipt.pierInterfacesVisible=true;
  }else if(kind==='body'){
    sampleField='member_displacement';sampleEntity='frame:1';sampleComponent='';table=await slice(sampleField,sampleEntity,sampleComponent);await table.getByText('Station from elastic I face',{exact:false}).first().waitFor();receipt.elasticFaceVisible=true;
  }else{sampleField='constraint_force';sampleEntity=entity;sampleComponent='FX';table=await slice(sampleField,sampleEntity,sampleComponent);await table.getByRole('row').nth(1).waitFor();}
  const samples=await table.innerText();
  if(process.env.FEA_BROWSER_R08){
    await panel.getByLabel('Result rows per page',{exact:true}).selectOption('200');
    table=await slice('member_displacement','','');
    await page.waitForFunction(()=>window.__resultWorkers>0);
    await page.waitForFunction(()=>document.querySelector('[aria-label="Frozen result slice"] tbody')?.children.length>100);
    const first=await table.innerText();
    const cached=post('/queries');await panel.getByRole('button',{name:'Load result slice',exact:true}).click();
    const cachedResponse=await cached;assert.equal(cachedResponse.status(),304);
    await table.getByRole('row').nth(1).waitFor();assert.equal(await table.innerText(),first);
    receipt.binaryWorker=true;receipt.authorizedCacheStatus=304;
    receipt.binaryRows=await table.getByRole('row').count()-1;
    assert.ok(receipt.binaryRows>100);
    receipt.resultWorkerCount=await page.evaluate(()=>window.__resultWorkers);
  }
  await page.reload();await page.getByLabel('Access token',{exact:true}).waitFor();await login();await open();await panel.getByRole('heading',{name:'Results · passed',exact:true}).waitFor({timeout:90000});receipt.refreshRecovered=true;
  await frame();await inspector.getByLabel('Local-axis rotation (degrees)',{exact:true}).fill('5');await apply();await open();
  await panel.getByText('Current model differs. These results belong to the frozen revision.',{exact:true}).waitFor();receipt.editsKeepFrozenResult=true;
  table=await slice(sampleField,sampleEntity,sampleComponent);await table.getByRole('row').nth(1).waitFor();assert.equal(await table.innerText(),samples);receipt.frozenSamplesRetained=true;
  assert.deepEqual(receipt.external,[]);assert.deepEqual(receipt.pageErrors,[]);assert.equal(await page.evaluate(secret=>Object.values(localStorage).some(v=>v.includes(secret)),token),false);
  await table.getByRole('row').nth(1).scrollIntoViewIfNeeded();receipt.status='passed';await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT});await record();
}catch(error){receipt.status='failed';receipt.error=String(error?.stack??error).split(token).join('[redacted]');if(page){receipt.pageText=(await page.locator('body').innerText().catch(()=>'')).split(token).join('[redacted]').slice(0,18000);await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT}).catch(()=>{});}await record();throw error;}finally{await browser.close();}
