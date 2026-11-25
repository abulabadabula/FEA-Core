// Actual workspace and hooks. All API/solver responses are local fixture data.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createServer} from 'vite';
const require=createRequire(import.meta.url),{chromium}=require(process.env.FEA_BROWSER_MODULE||'playwright');
const root=fileURLToPath(new URL('..',import.meta.url)),output=path.resolve(root,'../.operations/ui-save-current-model');await mkdir(output,{recursive:true});
const server=await createServer({root,envDir:false,define:{'import.meta.env.VITE_FEA_PROFILE':JSON.stringify('local'),'import.meta.env.VITE_FEA_API_URL':JSON.stringify('http://127.0.0.1:1'),'import.meta.env.VITE_SUPABASE_URL':'undefined'},server:{host:'127.0.0.1',port:0,open:false,hmr:false},plugins:[{name:'run-analysis-fixture',enforce:'pre',load(id){if(id.replaceAll('\\','/').endsWith('/src/contexts/AuthContext.tsx'))return 'export function useAuth(){return window.__analysisTestAuth;}';},configureServer(vite){vite.middlewares.use(async(req,res,next)=>{if(!req.url?.startsWith('/editor/'))return next();res.setHeader('Content-Type','text/html');res.end(await vite.transformIndexHtml('/editor/local','<html><body><div id="root"></div><script type="module" src="/tests/fixtures/run-analysis.tsx"></script></body></html>'));});}}]});
let browser,debugPage;const errors=[],blocked=[],checks=[];
try{
 await server.listen();const origin=`http://127.0.0.1:${server.httpServer.address().port}`;
 browser=await chromium.launch({headless:true,...(process.env.FEA_BROWSER_EXECUTABLE?{executablePath:process.env.FEA_BROWSER_EXECUTABLE}:{})});
 for(const dimension of [2,3]){
  const context=await browser.newContext({viewport:{width:1440,height:1000}});await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==origin||u.pathname.startsWith('/api/')){blocked.push(u.origin+u.pathname);return route.abort();}return route.continue();});
  const page=await context.newPage();debugPage=page;page.setDefaultTimeout(30000);page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin+`/editor/00000000-0000-4000-8000-000000000001?dimension=${dimension}&versions=1`,{waitUntil:'domcontentloaded',timeout:60000});
  const inspector=page.getByRole('region',{name:'Selected Object Properties',exact:true});
  async function edit(x,apply=true){await page.getByRole('treeitem',{name:'N2',exact:true}).click();await inspector.getByRole('region',{name:dimension===2?'Loads':'Geometry',exact:true}).getByRole('button',{name:'Edit',exact:true}).click();await inspector.getByLabel(dimension===2?'FY (kN)':'X (m)',{exact:true}).fill(String(x));if(apply)await inspector.getByRole('button',{name:'Apply Properties',exact:true}).click();}
  async function pendingEdit(x,member=false){if(dimension===3)return edit(x,false);await page.getByRole('treeitem',{name:member?'F1':'N2',exact:true}).click();await inspector.getByRole('button',{name:'Assign load',exact:true}).click();await page.getByLabel('Planar load component 2',{exact:true}).fill(String(x));}
  const inputValue=source=>{const value=JSON.parse(source);return dimension===2?value.loads[0].values[1]:value.model.nodes[1].x;};
  async function save(){await page.getByRole('button',{name:'File',exact:true}).click();await page.getByRole('menuitem',{name:'Save Model',exact:true}).click();}
  await edit(5);await save();await page.getByText('Model saved to server',{exact:true}).waitFor();
  await page.waitForFunction(()=>window.__runServer().saves===1);
  let state=await page.evaluate(()=>window.__runServer());const first=Object.keys(state.revisions)[0];assert.equal(inputValue(state.revisions[first].source_document),5);
  checks.push(`${dimension}D File Save visibly confirms the saved model input`);
  await save();await page.getByText('Model saved to server',{exact:true}).waitFor();assert.equal(await page.evaluate(()=>window.__runServer().snapshotRequests.length),1);
  checks.push(`${dimension}D unchanged input reuses its revision without another server write`);
  await pendingEdit(6);
  if(dimension===2){await page.getByLabel('Planar load component 2',{exact:true}).fill('');await save();await page.getByRole('button',{name:'Apply and continue',exact:true}).click();await page.getByText('Load components must be finite numbers.',{exact:true}).waitFor();assert.equal(await page.evaluate(()=>window.__runServer().saves),1);await page.getByLabel('Planar load component 2',{exact:true}).fill('6');checks.push('Invalid pending 2D loads block saving and retain the editable input');}
  await save();await page.getByRole('button',{name:'Apply and continue',exact:true}).click();await page.waitForFunction(()=>window.__runServer().saves===2);
  state=await page.evaluate(()=>window.__runServer());const second=Object.keys(state.revisions).at(-1);assert.notEqual(first,second);assert.equal(inputValue(state.revisions[second].source_document),6);
  checks.push(`${dimension}D applying pending edits and saving publishes a distinct revision with the new load/coordinate`);
  assert.equal(state.snapshotRequests.length,2);
  await page.reload({waitUntil:'domcontentloaded'});
  await pendingEdit(7,true);await page.getByRole('button',{name:'Analyze',exact:true}).click();await page.getByRole('menuitem',{name:'Run Analysis…',exact:true}).click();await page.getByRole('button',{name:'Apply and continue',exact:true}).click();await page.getByRole('button',{name:'Run Analysis',exact:true}).click();await page.getByRole('button',{name:'Choose result data',exact:true}).waitFor();
  state=await page.evaluate(()=>window.__runServer());assert.equal(state.saves,3);const latest=Object.keys(state.revisions).at(-1),plan=state.plans[state.requests[0].plan];assert.equal(plan.plan.revision_id,latest);assert.notEqual(latest,second);assert.equal(dimension===2?JSON.parse(state.revisions[latest].source_document).loads.find(l=>l.target==='frame:1').values[1]:inputValue(state.revisions[latest].source_document),7);
  checks.push(`${dimension}D Run Analysis saves the latest edit and submits only its new revision`);
  assert.equal(state.snapshotRequests.length,3);assert.equal(state.preparations,1);checks.push(`${dimension}D reloading needs no draft reference and one preparation saves the new member load/coordinate`);
  await page.getByRole('contentinfo').getByRole('button',{name:'Close',exact:true}).click();await page.getByRole('button',{name:'Unlock model',exact:true}).click();await page.getByRole('button',{name:'Unlock and delete results',exact:true}).click();await page.getByRole('button',{name:'Lock model',exact:true}).waitFor();
  await edit(8);await page.evaluate(()=>{window.__staleReadback=true;});await page.getByRole('button',{name:'Check model',exact:true}).click();await page.getByRole('button',{name:'Run Analysis',exact:true}).click();await page.getByRole('alert').first().waitFor();assert.equal(await page.evaluate(()=>window.__runServer().requests.length),1);
  checks.push(`${dimension}D an obsolete snapshot acknowledgement cannot submit a task`);
  await page.evaluate(()=>{window.__staleReadback=false;window.__stalePlan=true;});await page.getByRole('button',{name:'Run Analysis',exact:true}).click();
  await page.getByRole('alert').filter({hasText:'server plan does not match'}).first().waitFor();assert.equal(await page.evaluate(()=>window.__runServer().requests.length),1);
  checks.push(`${dimension}D an obsolete server plan cannot submit or show the previous job as a new success`);
  await page.getByRole('contentinfo').getByRole('button',{name:'Close',exact:true}).click();await edit(9);await page.evaluate(()=>{window.__denySave=true;});await save();await page.getByText('Model was not saved',{exact:true}).waitFor();
  const savesBeforeRetry=await page.evaluate(()=>window.__runServer().saves);assert.equal(await page.evaluate(()=>window.__runServer().requests.length),1);
  checks.push(`${dimension}D File Save visibly reports failure without starting analysis`);
  await page.evaluate(()=>{window.__denySave=false;});await save();await page.waitForFunction(before=>window.__runServer().saves===before+1,savesBeforeRetry);await page.getByText('Model saved to server',{exact:true}).waitFor();state=await page.evaluate(()=>window.__runServer());assert.equal(inputValue(state.revisions[Object.keys(state.revisions).at(-1)].source_document),9);
  checks.push(`${dimension}D manual retry saves the retained latest input`);
  await page.evaluate(()=>{const key=Object.keys(localStorage).find(k=>k.startsWith('run-analysis-server:'));const state=JSON.parse(localStorage.getItem(key));state.concurrentHead=true;state.otherSource='OTHER_DEVICE_INPUT';localStorage.setItem(key,JSON.stringify(state));});await edit(10);await save();await page.getByText(/The server model changed since it was last read/).waitFor();state=await page.evaluate(()=>window.__runServer());assert.equal(state.saves,savesBeforeRetry+1);assert.equal(state.otherSource,'OTHER_DEVICE_INPUT');assert.equal(state.requests.length,1);
  checks.push(`${dimension}D another device changing the server head stops saving without overwriting or submitting`);
  await context.close();
 }
 assert.deepEqual(errors,[]);assert.deepEqual(blocked,[]);await writeFile(path.join(output,'receipt.json'),JSON.stringify({passed:true,localOnly:true,checks,errors,blocked},null,2));console.log(JSON.stringify({passed:true,checks:checks.length,externalRequests:blocked.length}));
}catch(error){if(debugPage&&!debugPage.isClosed()){await writeFile(path.join(output,'failure.json'),JSON.stringify({errors,blocked,text:await debugPage.locator('body').innerText()},null,2));await debugPage.screenshot({path:path.join(output,'failure.png'),fullPage:true});}throw error;}finally{await browser?.close();await server.close();}
