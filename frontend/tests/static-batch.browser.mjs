// Local-only batch UI regression. Mock plans/jobs, no computation or external API requests.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.FEA_BROWSER_MODULE||'playwright');
const dimension = process.env.FEA_BATCH_DIMENSION === '2' ? 2 : 3;
const root=fileURLToPath(new URL('..',import.meta.url)),output=path.resolve(root,dimension===2?'../.operations/ui-static-batch-2d':'../.operations/ui-static-batch');
await mkdir(output,{recursive:true});
const server=await createServer({root,envDir:false,
  define:{'import.meta.env.VITE_FEA_PROFILE':JSON.stringify('local'),'import.meta.env.VITE_FEA_API_URL':JSON.stringify('http://127.0.0.1:1'),'import.meta.env.VITE_SUPABASE_URL':'undefined'},
  server:{host:'127.0.0.1',port:0,open:false,hmr:false},
  plugins:[{name:'batch-ui-fixture',enforce:'pre',load(id){if(id.replaceAll('\\','/').endsWith('/src/contexts/AuthContext.tsx'))return 'export function useAuth(){return window.__analysisTestAuth;}';},configureServer(vite){vite.middlewares.use(async(req,res,next)=>{
    if(!req.url?.startsWith('/__batch-ui'))return next();
    res.setHeader('Content-Type','text/html');res.end(await vite.transformIndexHtml('/__batch-ui','<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/analysis-dialog.tsx"></script></body></html>'));
  });}}],
});
let browser;const errors=[],blocked=[];
try{
  await server.listen();const origin=`http://127.0.0.1:${server.httpServer.address().port}`;
  browser=await chromium.launch({headless:true,...(process.env.FEA_BROWSER_EXECUTABLE?{executablePath:process.env.FEA_BROWSER_EXECUTABLE}:{})});
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  await context.route('**/*',route=>{const url=new URL(route.request().url());if(url.origin!==origin||url.pathname.startsWith('/api/')){blocked.push(url.origin+url.pathname);return route.abort();}return route.continue();});
  context.on('page',page=>page.on('pageerror',e=>errors.push(e.message)));
  const page=await context.newPage();page.setDefaultTimeout(15000);await page.clock.install();
  await page.goto(origin+`/__batch-ui?module=batch&dimension=${dimension}`,{waitUntil:'domcontentloaded',timeout:60000});
  await page.getByRole('button',{name:'Open computation',exact:true}).click();
  const dialog=page.getByRole('dialog');
  await dialog.getByLabel('Submit cases sequentially',{exact:true}).check();
  for(const id of [2,3,4,5])await dialog.getByLabel(`Batch case case:${id}`,{exact:true}).check();
  assert.ok(await dialog.getByLabel('Batch case case:6',{exact:true}).isDisabled());
  for(const id of [4,5])await dialog.getByLabel(`Batch case case:${id}`,{exact:true}).uncheck();
  await page.evaluate(()=>window.__batchSnapshot().review(['case:1','case:2','case:3'],'',[]));
  await page.waitForFunction(()=>window.__batchSnapshot().batch?.status==='reviewed');
  assert.equal(await page.evaluate(()=>window.__batchServer().submitted.length),0);
  await dialog.getByRole('button',{name:'Start sequential batch (3 jobs)',exact:true}).click();
  await page.waitForFunction(()=>window.__batchServer().submitted.length===1);
  await page.clock.fastForward(20001);await page.waitForFunction(()=>window.__batchServer().submitted.length===2);
  await page.clock.fastForward(20001);await page.waitForFunction(()=>window.__batchSnapshot().batch?.status==='completed');
  const first=await page.evaluate(()=>window.__batchServer());
  assert.equal(first.submitted.length,3);assert.equal(Object.keys(first.jobs).length,3);
  for(let i=1;i<3;i++)assert.ok(first.submitted[i].time-first.submitted[i-1].time>=20000);
  await dialog.getByRole('button',{name:'View case result',exact:true}).first().click();
  assert.equal((await page.evaluate(()=>window.__selectedBatchResult)).id,first.jobs[first.submitted[0].key].job_id);
  await page.screenshot({path:path.join(output,'completed-batch.png')});
  await dialog.getByRole('button',{name:'Clear batch list',exact:true}).click();
  for(const id of [2,3])await dialog.getByLabel(`Batch case case:${id}`,{exact:true}).uncheck();
  await page.evaluate(()=>{window.__holdBatchReview=true;});
  await page.evaluate(()=>{void window.__batchSnapshot().review(['case:1'],'',[]);});
  await page.waitForFunction(()=>typeof window.__releaseBatchReview==='function');
  const other=await context.newPage();await other.goto(origin+`/__batch-ui?module=batch&dimension=${dimension}`,{waitUntil:'domcontentloaded',timeout:60000});
  await other.getByRole('button',{name:'Open computation',exact:true}).click();
  const otherDialog=other.getByRole('dialog');
  await otherDialog.getByLabel('Submit cases sequentially',{exact:true}).check();
  await other.evaluate(()=>window.__batchSnapshot().review(['case:1'],'',[]));
  await other.getByText('Another tab is handling this batch. Use that tab, or wait until it pauses.',{exact:true}).waitFor();
  assert.equal(await other.evaluate(()=>window.__calls.batchReviews??0),0);
  await page.evaluate(()=>{window.__releaseBatchReview();window.__holdBatchReview=false;});
  await dialog.getByRole('button',{name:'Start sequential batch (1 job)',exact:true}).waitFor();
  await page.evaluate(()=>{window.__loseBatchReply=true;});
  await dialog.getByRole('button',{name:'Start sequential batch (1 job)',exact:true}).click();
  await page.waitForFunction(()=>window.__batchSnapshot().batch?.entries[0].state==='uncertain');
  assert.ok(await dialog.getByRole('button',{name:'Clear batch list',exact:true}).isDisabled());
  const lost=await page.evaluate(()=>window.__batchServer().submitted.at(-1));
  await page.reload({waitUntil:'domcontentloaded'});
  assert.equal(await page.evaluate(()=>window.__batchServer().submitted.length),4,'reload must not auto-submit');
  await page.getByRole('button',{name:'Open computation',exact:true}).click();
  await dialog.getByRole('button',{name:'Resume saved batch',exact:true}).click();
  await page.clock.fastForward(20001);
  await page.waitForFunction(()=>window.__batchSnapshot().batch?.status==='completed');
  const recovered=await page.evaluate(()=>window.__batchServer());
  assert.equal(recovered.submitted.length,5);assert.equal(Object.keys(recovered.jobs).length,4);
  assert.equal(recovered.submitted.at(-1).key,lost.key);assert.equal(recovered.submitted.at(-1).planId,lost.planId);
  await other.evaluate(()=>window.__batchSnapshot().review(['case:1'],'',[]));
  await other.getByText('The saved batch changed in another tab. Its list has been refreshed. Check it before continuing.',{exact:true}).waitFor();
  assert.equal(await other.evaluate(()=>window.__calls.batchReviews??0),0,'stale tab must not replace another reviewed batch');
  await page.evaluate(()=>window.__changeIdentity('other-local-user'));
  await page.waitForFunction(()=>window.__batchSnapshot().batch===null);
  assert.equal(await page.evaluate(()=>window.__batchServer().submitted.length),5,'identity switch must not submit or expose the old batch');
  assert.deepEqual(errors,[]);assert.deepEqual(blocked,[]);
  await writeFile(path.join(output,'summary.json'),JSON.stringify({passed:true,checks:['bounded case multiselect','review does not submit','serial independent jobs with 20 second spacing','case result selection','cross-tab lock and stale journal fence','lost acknowledgement and reload reuse the same key','no automatic resume','identity isolation','no external requests'],errors,blocked},null,2));
  console.log('Local batch UI passed: multiselect, serial submissions, result selection, cross-tab lock and idempotent manual recovery; no hosted requests.');
}finally{await browser?.close();await server.close();}
