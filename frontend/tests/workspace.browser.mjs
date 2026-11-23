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
  server: { host: '127.0.0.1', port: 0, open: false },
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

  await page.getByRole('button',{name:'后处理 · 结果',exact:true}).click();
  await page.getByRole('button',{name:'Stay here',exact:true}).click();
  assert.ok(await inspector.getByLabel('End I local RZ release',{exact:true}).isChecked());
  await page.getByRole('button',{name:'后处理 · 结果',exact:true}).click();
  await page.getByRole('button',{name:'Apply and continue',exact:true}).click();
  await page.getByLabel('Result directory',{exact:true}).waitFor();
  assert.equal(await page.getByRole('dialog').count(),0);
  await page.screenshot({path:path.join(output,'2d-results.png')});
  await page.getByRole('button',{name:'前处理 · 模型',exact:true}).click();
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
  await inspector.getByRole('button',{name:'Create section definition from saved values',exact:true}).click();
  const definition=page.getByRole('dialog');
  await definition.getByText('Complete the unknown Iy and choose a material before saving this library definition.',{exact:true}).waitFor();
  const dimensions=await definition.locator('input[type="number"]').evaluateAll(inputs=>inputs.map(input=>input.value));
  assert.ok(dimensions.includes('10000'));assert.ok(dimensions.includes('8330000'));assert.ok(dimensions.includes(''));
  await definition.locator('input').first().fill('Named snapshot');
  assert.equal(await definition.locator('input').first().inputValue(),'Named snapshot');
  await page.keyboard.press('Escape');


  await page.goto(origin + '/__analysis-ui?module=3d-inspection',{waitUntil:'networkidle'});
  await page.getByRole('treeitem',{name:/S1.*nodes/}).click();
  await inspector.getByText('Shell S1',{exact:true}).waitFor();
  assert.equal(await inspector.getByRole('spinbutton').count(),0);
  assert.equal(await inspector.getByRole('region',{name:'Constraints',exact:true}).count(),0);
  await inspector.getByRole('region',{name:'Section',exact:true}).getByRole('button',{name:'Change',exact:true}).click();
  assert.equal(await inspector.getByLabel('Surface thickness (m)',{exact:true}).count(),0);
  await inspector.getByLabel('Assigned shell section',{exact:true}).selectOption('2');
  await inspector.getByRole('button',{name:'Apply Properties',exact:true}).click();
  const stored=await page.evaluate(()=>JSON.parse(localStorage.getItem('test-pdf:fea3d:'+location.pathname)));
  assert.equal(stored.model.shells[0].sectionId,'2');assert.equal(stored.model.shells[1].sectionId,'1');
  assert.equal(stored.model.shellSections[0].thickness,0.2);
  await page.screenshot({path:path.join(output,'3d-shell.png')});
  for (const dimension of ['2d','3d']) {
    await page.goto(origin+'/__analysis-ui?module='+dimension+'-result',{waitUntil:'domcontentloaded'});
    await page.getByRole('button',{name:'后处理 · 结果',exact:true}).click();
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
