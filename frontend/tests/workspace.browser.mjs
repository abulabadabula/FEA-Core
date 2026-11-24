// Run explicitly and locally: FEA_BROWSER_MODULE points to installed Playwright.
// No production env files are loaded; browser network access is restricted to this local Vite server.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createServer } from 'vite';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE || 'playwright');
const root = fileURLToPath(new URL('..', import.meta.url));
const output = path.resolve(root, '../.operations/ui-workspace');
await mkdir(output, { recursive: true });
const server = await createServer({
  root, envDir: false,
  define: { 'import.meta.env.VITE_FEA_PROFILE': JSON.stringify('local'), 'import.meta.env.VITE_FEA_API_URL': JSON.stringify('http://127.0.0.1:1'), 'import.meta.env.VITE_SUPABASE_URL': 'undefined' },
  server: { host: '127.0.0.1', port: 0, open: false, hmr: false },
  plugins: [{
    name: 'local-analysis-ui-fixtures', enforce: 'pre',
    load(id) {
      if (id.replaceAll('\\', '/').endsWith('/src/contexts/AuthContext.tsx')) return 'export function useAuth() { return window.__analysisTestAuth; }';
    },
    configureServer(vite) {
      vite.middlewares.use(async (request, response, next) => {
        if (!request.url?.startsWith('/__analysis-ui')) return next();
        const html = await vite.transformIndexHtml('/__analysis-ui', '<html><head></head><body><div id="root"></div><script type="module" src="/tests/fixtures/analysis-dialog.tsx"></script></body></html>');
        response.setHeader('Content-Type', 'text/html'); response.end(html);
      });
    },
  }],
});
async function verifyObjectActions(inspector) {
  assert.equal(await inspector.getByRole('button',{name:'Delete selected',exact:true}).count(),1);
  const footer=inspector.getByRole('group',{name:'Object actions',exact:true});
  assert.ok((await footer.getByRole('button',{name:'Delete selected',exact:true}).getAttribute('class')).includes('bg-destructive'));
  assert.equal(await inspector.evaluate(element=>element.lastElementChild.getAttribute('aria-label')),'Object actions');
  for (const category of ['Geometry','Constraints','Material','Section','Loads']) {
    assert.equal(await inspector.getByRole('region',{name:category,exact:true}).getByRole('button',{name:'Delete selected',exact:true}).count(),0);
  }
  for (const category of ['Material','Section']) {
    assert.equal(await inspector.getByRole('region',{name:category,exact:true}).locator('summary').count(),0);
  }
  assert.ok(await inspector.getByRole('region',{name:'Material',exact:true}).getByText(/^E /).isVisible());
}

async function verifyTypeDropdowns(inspector) {
  for (const category of ['Material','Section']) {
    const label=category==='Material'?'Assigned material':'Assigned section';
    const group=inspector.getByRole('region',{name:category,exact:true});
    await group.getByRole('button',{name:'Change',exact:true}).click();
    assert.equal(await group.getByRole('button',{name:'Delete selected',exact:true}).count(),0);
    assert.equal(await inspector.getByRole('button',{name:'Delete selected',exact:true}).count(),1);
    const dropdown=inspector.getByLabel(label,{exact:true});
    const choices=await dropdown.locator('option').evaluateAll(options=>options.filter(option=>option.value&&!option.disabled).map(option=>({value:option.value,label:option.textContent})));
    assert.ok(choices.length>=2);
    await dropdown.selectOption(choices[0].value);
    assert.equal(await dropdown.inputValue(),choices[0].value);
    assert.equal(await dropdown.evaluate(select=>select.selectedOptions[0].textContent),choices[0].label);
    await inspector.getByRole('button',{name:'Apply Properties',exact:true}).click();
    await group.getByRole('button',{name:'Change',exact:true}).click();
    assert.equal(await dropdown.inputValue(),choices[0].value);
    await dropdown.selectOption(choices[1].value);
    assert.equal(await dropdown.evaluate(select=>select.selectedOptions[0].textContent),choices[1].label);
    await inspector.getByRole('button',{name:'Cancel / return to summary',exact:true}).click();
    await group.getByRole('button',{name:'Change',exact:true}).click();
    assert.equal(await dropdown.inputValue(),choices[0].value);
    await inspector.getByRole('button',{name:'Cancel / return to summary',exact:true}).click();
  }
}

async function verifyUnifiedToolbar(page, dimension) {
  const toolbar = page.getByRole('toolbar', { name: `${dimension.toUpperCase()} FEA toolbar`, exact: true });
  assert.equal(await toolbar.count(), 1);
  assert.equal(await toolbar.getByRole('group', { name: 'Modeling tools', exact: true }).getByRole('button').count(), 8);
  assert.equal(await toolbar.getByRole('group', { name: 'Workspace views', exact: true }).count(), 1);
  assert.equal(await page.getByRole('group', { name: 'Workspace views', exact: true }).count(), 1);
  assert.equal(await toolbar.getByRole('button', { name: 'Preprocessing', exact: true }).getAttribute('aria-pressed'), 'true');
  assert.equal(await toolbar.getByRole('button', { name: 'Postprocessing', exact: true }).getAttribute('aria-pressed'), 'false');
  assert.doesNotMatch(await toolbar.innerText(), /\p{Script=Han}/u);
  const verifyRow = async () => {
    const ys = await toolbar.locator('button, select').evaluateAll(elements => elements.map(element => element.getBoundingClientRect().top));
    assert.ok(Math.max(...ys) - Math.min(...ys) < 2, 'all toolbar controls must share one row');
  };
  await verifyRow();
  const pattern = toolbar.getByLabel('Displayed load pattern', { exact: true });
  const first = await pattern.locator('option').nth(1).getAttribute('value');
  await pattern.selectOption(first);
  assert.equal(await pattern.inputValue(), first);
  await pattern.selectOption('');
  await toolbar.screenshot({ path: path.join(output, `${dimension}-unified-toolbar.png`) });
  await page.setViewportSize({ width: 390, height: 844 });
  await verifyRow();
  assert.ok(await toolbar.evaluate(element => element.scrollWidth > element.clientWidth), 'narrow toolbar should scroll horizontally');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'toolbar must not widen the page');
  await pattern.scrollIntoViewIfNeeded();
  await pattern.selectOption(first);
  assert.equal(await pattern.inputValue(), first);
  await toolbar.screenshot({ path: path.join(output, `${dimension}-unified-toolbar-narrow.png`) });
  await pattern.selectOption('');
  await page.setViewportSize({ width: 1440, height: 1000 });
  await toolbar.evaluate(element => { element.scrollLeft = 0; });
}

let browser;
const errors = [], blocked = [], checks = [];
try {
  await server.listen();
  console.log('Local fixture server ready');
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({ headless: true, ...(process.env.FEA_BROWSER_EXECUTABLE ? { executablePath: process.env.FEA_BROWSER_EXECUTABLE } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin || url.pathname.startsWith('/api/')) { blocked.push(url.origin + url.pathname); return route.abort(); }
    return route.continue();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  page.on('console', message => { if (message.type() === 'error') console.error(message.text().slice(0, 350)); });
  page.on('pageerror', error => { errors.push(error.message); console.error('UI error:', error.stack); });
  console.log('Opening 2D fixture');
  await page.goto(origin + '/__analysis-ui?module=2d-inspection', {waitUntil:'domcontentloaded'});
  console.log('2D fixture loaded');
  const inspector=page.getByRole('region',{name:'Selected Object Properties'});
  await page.getByRole('treeitem',{name:'F1',exact:true}).click();
  await inspector.getByText('Frame F1',{exact:true}).waitFor();
  await verifyObjectActions(inspector);
  assert.equal(await inspector.getByText('Connectivity:',{exact:false}).count(),0);
  assert.equal(await inspector.getByText('I start',{exact:true}).count(),1);
  assert.equal(await inspector.getByRole('region',{name:'Geometry',exact:true}).getByText('J end',{exact:true}).count(),1);
  assert.equal(await inspector.getByRole('spinbutton').count(),0);
  await inspector.getByRole('region',{name:'Constraints',exact:true}).getByRole('button',{name:'Edit',exact:true}).click();
  await inspector.getByLabel('End I local RZ release',{exact:true}).check();
  await page.getByRole('button',{name:'Hide left panel',exact:true}).click();
  assert.equal(await page.getByRole('dialog').count(),0);
  await page.getByRole('button',{name:'Show left panel',exact:true}).click();
  assert.ok(await inspector.getByLabel('End I local RZ release',{exact:true}).isChecked());

  await page.getByRole('button',{name:'Check model',exact:true}).click();
  await page.getByRole('button',{name:'Stay here',exact:true}).click();
  assert.ok(await inspector.getByLabel('End I local RZ release',{exact:true}).isChecked());
  await page.getByRole('button',{name:'Check model',exact:true}).click();
  await page.getByRole('button',{name:'Apply and continue',exact:true}).click();
  await page.getByRole('heading',{name:'Run analysis',exact:true}).waitFor();
  assert.equal(await page.getByRole('dialog').count(),1);
  await page.screenshot({path:path.join(output,'2d-checks.png')});
  await page.getByRole('contentinfo').getByRole('button',{name:'Close',exact:true}).click();
  await inspector.getByText('Frame F1',{exact:true}).waitFor();
  assert.ok((await inspector.innerText()).includes('RZ'));
  await inspector.getByRole('button',{name:'N1',exact:true}).click();
  await inspector.getByText('Node N1',{exact:true}).waitFor();
  await page.screenshot({path:path.join(output,'2d-node.png')});
  await page.getByRole('button',{name:'Back to previous object',exact:true}).click();
  await inspector.getByText('Frame F1',{exact:true}).waitFor();
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:path.join(output,'2d-narrow.png')});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.setViewportSize({width:1440,height:1000});
  await inspector.getByRole('region',{name:'Section',exact:true}).getByRole('button',{name:'Change',exact:true}).click();
  await inspector.getByRole('button',{name:'Create section definition from saved values',exact:true}).click();
  const definition=page.getByRole('dialog');
  await definition.getByText('Complete the unknown Iy and choose a material before saving this library definition.',{exact:true}).waitFor();
  const dimensions=await definition.locator('input[type="number"]').evaluateAll(inputs=>inputs.map(input=>input.value));
  assert.ok(dimensions.includes('10000'));assert.ok(dimensions.includes('8330000'));assert.ok(dimensions.includes(''));
  await definition.locator('input').first().fill('Named snapshot');
  assert.equal(await definition.locator('input').first().inputValue(),'Named snapshot');
  await page.keyboard.press('Escape');
  await inspector.getByRole('button',{name:'Cancel / return to summary',exact:true}).click();


  await verifyTypeDropdowns(inspector);
  await page.goto(origin + '/__analysis-ui?module=2d-inspection-area',{waitUntil:'domcontentloaded'});
  await page.getByRole('treeitem',{name:'A1',exact:true}).click();
  await inspector.getByText('Area A1',{exact:true}).waitFor();
  await verifyObjectActions(inspector);
  await verifyTypeDropdowns(inspector);
  await page.goto(origin + '/__analysis-ui?module=2d-inspection&missing=1',{waitUntil:'domcontentloaded'});
  await page.getByRole('treeitem',{name:'F1',exact:true}).click();
  for (const category of ['Material','Section']) {
    await inspector.getByRole('region',{name:category,exact:true}).getByRole('button',{name:'Change',exact:true}).click();
    const dropdown=inspector.getByLabel(category==='Material'?'Assigned material':'Assigned section',{exact:true});
    assert.equal(await dropdown.evaluate(select=>select.selectedOptions[0].textContent),'Removed '+category+' (saved values)');
    await inspector.getByRole('button',{name:'Cancel / return to summary',exact:true}).click();
  }

  await inspector.getByRole('button',{name:'Delete selected',exact:true}).click();
  assert.equal(await page.getByRole('treeitem',{name:'F1',exact:true}).count(),0);
  await page.getByRole('button',{name:'Undo',exact:true}).click();
  await page.getByRole('treeitem',{name:'F1',exact:true}).waitFor();

  await page.goto(origin + '/__analysis-ui?module=3d-inspection',{waitUntil:'networkidle'});
  await page.getByRole('treeitem',{name:/S1.*nodes/}).click();
  await inspector.getByText('Shell S1',{exact:true}).waitFor();
  await verifyObjectActions(inspector);
  assert.equal(await inspector.getByRole('spinbutton').count(),0);
  assert.equal(await inspector.getByRole('region',{name:'Constraints',exact:true}).count(),0);
  await inspector.getByRole('region',{name:'Section',exact:true}).getByRole('button',{name:'Change',exact:true}).click();
  assert.equal(await inspector.getByLabel('Surface thickness (m)',{exact:true}).count(),0);
  await inspector.getByLabel('Assigned shell section',{exact:true}).selectOption('2');
  assert.equal(await inspector.getByLabel('Assigned shell section',{exact:true}).inputValue(),'2');
  assert.equal(await inspector.getByLabel('Assigned shell section',{exact:true}).evaluate(select=>select.selectedOptions[0].textContent),'Other');
  await inspector.getByRole('button',{name:'Apply Properties',exact:true}).click();
  const stored=await page.evaluate(()=>JSON.parse(localStorage.getItem('test-pdf:fea3d:'+location.pathname)));
  assert.equal(stored.model.shells[0].sectionId,'2');assert.equal(stored.model.shells[1].sectionId,'1');
  assert.equal(stored.model.shellSections[0].thickness,0.2);
  await inspector.getByRole('region',{name:'Material',exact:true}).getByRole('button',{name:'Change',exact:true}).click();
  const compatible=inspector.getByLabel('Compatible material section',{exact:true});
  await compatible.selectOption('3');
  assert.equal(await compatible.inputValue(),'3');
  assert.ok((await compatible.evaluate(select=>select.selectedOptions[0].textContent)).startsWith('Other material · '));
  await inspector.getByRole('button',{name:'Cancel / return to summary',exact:true}).click();

  await page.screenshot({path:path.join(output,'3d-shell.png')});
  await inspector.getByRole('button',{name:'Delete selected',exact:true}).click();
  assert.equal(await page.getByRole('treeitem',{name:/S1.*nodes/}).count(),0);
  await page.getByRole('button',{name:'Undo',exact:true}).click();
  await page.getByRole('treeitem',{name:/S1.*nodes/}).waitFor();

  for (const dimension of ['2d','3d']) {
    await page.goto(origin+'/__analysis-ui?module='+dimension,{waitUntil:'domcontentloaded'});
    await page.getByRole('button',{name:'Preprocessing',exact:true}).waitFor();
    await verifyUnifiedToolbar(page, dimension);
    await page.goto(origin+'/__analysis-ui?module='+dimension+'-result',{waitUntil:'domcontentloaded'});
    await page.getByRole('button',{name:'Postprocessing',exact:true}).click();
    const toolbar=page.getByRole('toolbar',{name:`${dimension.toUpperCase()} FEA toolbar`,exact:true});
    assert.equal(await toolbar.getByRole('button',{name:'Postprocessing',exact:true}).getAttribute('aria-pressed'),'true');
    assert.equal(await toolbar.getByLabel('Displayed load pattern',{exact:true}).count(),0);
    assert.doesNotMatch(await toolbar.innerText(),/\p{Script=Han}/u);
    const graph=page.getByLabel('Frozen result geometry',{exact:true});
    await graph.waitFor();
    assert.equal(await page.getByRole('dialog').count(),0);
    assert.equal(await page.getByLabel('Deformation scale mode',{exact:true}).inputValue(),'auto');
    await graph.locator('[data-result-sample="true"]').first().focus();
    await page.keyboard.press('Enter');
    await page.getByRole('heading',{name:'Exact result probe · float64',exact:true}).waitFor();
    assert.equal(await page.getByRole('dialog').count(),0);
    await page.getByRole('button',{name:'Data table',exact:true}).click();
    await page.getByRole('table',{name:'Frozen result table',exact:true}).waitFor();
    await page.screenshot({path:path.join(output,dimension+'-graph-table.png')});
    assert.equal(await page.evaluate(()=>window.__calls.downloads),1);
  }
  assert.deepEqual(errors,[]);assert.deepEqual(blocked,[]);
  console.log('Workspace UI passed: compact endpoints, explicit edits, draft navigation, stage switching, shell assignment isolation.');
} finally { await browser?.close();await server.close(); }
