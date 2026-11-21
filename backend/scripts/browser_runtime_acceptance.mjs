import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';
const require=createRequire(import.meta.url),{chromium}=require(process.env.FEA_BROWSER_MODULE);
const origin=process.env.FEA_BROWSER_ORIGIN,project=process.env.FEA_BROWSER_PROJECT;
const receipt={status:'running',external:[],pageErrors:[],checks:[]};
const browser=await chromium.launch({executablePath:process.env.FEA_BROWSER_EXECUTABLE,headless:true});
let page;
async function control(value){
  await writeFile(process.env.FEA_BROWSER_CONTROL,value);
  const until=Date.now()+45000;
  while(Date.now()<until){try{if((await readFile(process.env.FEA_BROWSER_ACK,'utf8'))===value)return;}catch{}await new Promise(resolve=>setTimeout(resolve,50));}
  throw new Error('Actual CLI service transition exceeded 45 seconds: '+value);
}
try{
  const context=await browser.newContext({viewport:{width:1500,height:1050}});context.setDefaultTimeout(30000);
  await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin!==origin&&!['blob:','data:'].includes(u.protocol)){receipt.external.push(u.origin);return route.abort();}return route.continue();});
  page=await context.newPage();page.on('pageerror',error=>receipt.pageErrors.push(error.message));
  await page.goto(origin+'/login');
  let card=page.getByRole('region',{name:'Backend runtime'});
  assert.equal(await card.getByLabel('Backend API origin',{exact:true}).innerText(),origin);
  await card.getByRole('button',{name:'Check backend runtime',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="Backend runtime status"]')?.textContent.startsWith('not ready'));
  assert.ok((await card.getByLabel('Backend runtime checks',{exact:true}).innerText()).includes('worker: unavailable'));
  receipt.checks.push('actual 503 worker/scheduler issue before connection');
  await control('start');
  await card.getByRole('button',{name:'Check backend runtime',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="Backend runtime status"]')?.textContent.startsWith('ready'));
  receipt.checks.push('actual installed CLI services satisfy readiness');
  await page.getByLabel('Tenant ID',{exact:true}).fill(process.env.FEA_BROWSER_TENANT);
  await page.getByLabel('Access token',{exact:true}).fill(process.env.FEA_BROWSER_TOKEN);
  await page.getByRole('button',{name:'Connect',exact:true}).click();await page.waitForURL('**/projects');
  await page.getByRole('heading',{name:process.env.FEA_BROWSER_PROJECT_NAME,exact:true}).locator('..').getByRole('button',{name:'Open Project',exact:true}).click();
  await page.waitForURL('**/editor/'+project);await page.getByRole('button',{name:'2D FEA',exact:true}).click();
  const toolbar=page.getByLabel('2D FEA toolbar',{exact:true});await toolbar.waitFor();assert.equal(await toolbar.getByRole('button').count(),8);
  await page.getByRole('button',{name:'Tools',exact:true}).click();await page.getByRole('menuitem',{name:'Save & Analyze',exact:true}).click();
  card=page.getByRole('region',{name:'Backend runtime'});
  await page.getByText(/Observed project engines:.*native-2d/).waitFor();
  await card.getByRole('button',{name:'Check backend runtime',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="Backend runtime status"]')?.textContent.startsWith('ready'));
  await control('stop-worker');
  await card.getByRole('button',{name:'Check backend runtime',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="Backend runtime status"]')?.textContent.startsWith('not ready'));
  const checks=await card.getByLabel('Backend runtime checks',{exact:true}).innerText();
  assert.ok(checks.includes('worker: unavailable')&&checks.includes('scheduler: ok'));
  await card.scrollIntoViewIfNeeded();await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT});
  receipt.checks.push('real Worker stop is visible while scheduler remains healthy');
  receipt.checks.push('public API origin and authenticated verified engines shown in existing layout');
  assert.deepEqual(receipt.external,[]);assert.deepEqual(receipt.pageErrors,[]);receipt.status='passed';
}catch(error){receipt.error=String(error);if(page){receipt.pageText=(await page.locator('body').innerText()).slice(-15000);await page.screenshot({path:process.env.FEA_BROWSER_SCREENSHOT}).catch(()=>{});}throw error;}
finally{await writeFile(process.env.FEA_BROWSER_RECEIPT,JSON.stringify(receipt,null,2));await browser.close();}
