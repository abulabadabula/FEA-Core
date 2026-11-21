// Test-only driver: actual built frontend, loopback API, PostgreSQL and numerical worker.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFile, writeFile } from 'node:fs/promises';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN;
const dimension = Number(process.env.FEA_BROWSER_DIMENSION);
const project = process.env.FEA_BROWSER_PROJECT;
const token = process.env.FEA_BROWSER_TOKEN;
const fixture = process.env.FEA_BROWSER_FIXTURE;
const receipt = { dimension, requests: [], external: [], pageErrors: [], resumedAfter: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
receipt.browserVersion = browser.version();
receipt.playwrightVersion = require(process.env.FEA_BROWSER_MODULE + '/package.json').version;
let page;
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin && !['data:', 'blob:'].includes(url.protocol)) {
      receipt.external.push(url.origin); return route.abort();
    }
    return route.continue();
  });
  page = await context.newPage();
  page.on('pageerror', error => receipt.pageErrors.push(error.name + ': ' + error.message));
  page.on('request', request => {
    const url = new URL(request.url());
    if (url.pathname.startsWith('/api/')) receipt.requests.push(request.method() + ' ' + url.pathname);
    if (url.pathname.endsWith('/events')) receipt.resumedAfter.push(request.headers()['last-event-id']);
  });
  async function connect() {
    await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
    await page.getByLabel('Access token', { exact: true }).fill(token);
    await page.getByRole('button', { name: 'Connect', exact: true }).click();
    await page.waitForURL('**/projects');
  }
  async function enter() {
    await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
    await page.waitForURL('**/editor/' + project);
    await page.getByRole('button', { name: dimension + 'D FEA', exact: true }).click();
    await page.getByRole('button', { name: 'Back to Start', exact: true }).waitFor();
    assert.equal(await page.getByLabel(dimension + 'D FEA toolbar', { exact: true }).getByRole('button').count(), 8);
  }
  async function openAnalysis() {
    await page.getByRole('button', { name: 'Tools', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click();
    await page.getByRole('region', { name: 'Analysis workflow' }).waitFor();
  }
  await page.goto(origin + '/login');
  await connect();
  await enter();
  await page.locator('input[type=file]').setInputFiles(fixture);
  await openAnalysis();
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  async function loadFrozenTip() {
    await panel.getByText('Frozen revision ' + receipt.revisionId, { exact: true }).waitFor();
    await panel.getByLabel('Result entity ID', { exact: true }).fill('node:2');
    await panel.getByLabel('Result component', { exact: true }).fill('UY');
    await panel.getByRole('button', { name: 'Load result slice', exact: true }).click();
    return panel.getByRole('table', { name: 'Frozen result slice' }).getByText(/^UY:/).innerText({ timeout: 15000 });
  }
  await panel.getByRole('button', { name: 'Save revision', exact: true }).click();
  await panel.getByText(/^Saved revision /).waitFor({ timeout: 30000 });
  await panel.getByRole('button', { name: 'Review analysis plan', exact: true }).click();
  await panel.getByText(/^Plan hash /).waitFor({ timeout: 30000 });
  const submitted = page.waitForResponse(response => response.request().method() === 'POST' && response.url().endsWith('/analysis-jobs'));
  await panel.getByRole('button', { name: 'Submit reviewed plan', exact: true }).click();
  const response = await submitted;
  assert.equal(response.status(), 202);
  const job = await response.json();
  receipt.jobId = job.job_id; receipt.revisionId = job.revision_id; receipt.planId = job.plan_id;
  await panel.getByText('Job ' + job.job_id, { exact: true }).waitFor();
  await page.waitForFunction(() => Object.keys(localStorage).some(key => key.startsWith('fea-analysis/1:') && JSON.parse(localStorage.getItem(key)).sequence > 0));
  // The worker is still gated: reload a genuine queued task and reauthenticate from memory loss.
  await page.reload();
  await page.getByLabel('Access token', { exact: true }).waitFor();
  receipt.refreshRequiredReauthentication = true;
  await connect();
  await enter();
  // Exercise real event-history fallback on 3D; retain actual SSE resume on 2D.
  if (dimension === 3) await page.route('**/events', route => route.abort('connectionfailed'));
  await openAnalysis();
  await panel.getByText('Job ' + job.job_id, { exact: true }).waitFor({ timeout: 30000 });
  await writeFile(process.env.FEA_BROWSER_START_WORKER, 'start');
  await panel.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor({ timeout: 90000 });
  await panel.getByLabel('Result entity ID', { exact: true }).fill('node:2');
  await panel.getByLabel('Result component', { exact: true }).fill('UY');
  await panel.getByRole('button', { name: 'Load result slice', exact: true }).click();
  const table = panel.getByRole('table', { name: 'Frozen result slice' });
  await table.getByText(/^UY:/).waitFor({ timeout: 15000 });
  const value = (await table.getByText(/^UY:/).innerText()).match(/UY: ([^ ]+) m/);
  assert.ok(value, 'Physical value and unit must be rendered');
  receipt.displayUY = Number(value[1]);
  const inertia = dimension === 2 ? 8.33e-6 : Math.PI * 0.1 ** 4 / 64;
  receipt.expectedUY = -1000 * 3 ** 3 / (3 * 200e9 * inertia);
  assert.ok(Math.abs(receipt.displayUY / receipt.expectedUY - 1) < 2e-6);
  // Importing edited geometry cannot relabel or rebind the existing frozen result.
  const edited = JSON.parse(await readFile(fixture, 'utf8'));
  (dimension === 2 ? edited : edited.model).nodes[1].x = 4;
  await page.locator('input[type=file]').setInputFiles({ name: 'edited.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(edited)) });
  await openAnalysis();
  await panel.getByText('Current model differs. These results belong to the frozen revision.', { exact: true }).waitFor();
  // Import/remount clears the transient query table. Reload the same frozen
  // result explicitly and retain the original numerical and revision assertions.
  assert.equal(await loadFrozenTip(), 'UY: ' + receipt.displayUY.toExponential(6) + ' m');
  await panel.getByText('Frozen revision ' + receipt.revisionId, { exact: true }).waitFor();
  assert.equal(await loadFrozenTip(), 'UY: ' + receipt.displayUY.toExponential(6) + ' m');
  receipt.editedModelRetainedFrozenResult = true;
  await panel.getByRole('button', { name: 'Save revision', exact: true }).click();
  await page.waitForFunction(old => Object.keys(localStorage).some(key => key.startsWith('fea-analysis/1:') && JSON.parse(localStorage.getItem(key)).revisionId !== old && JSON.parse(localStorage.getItem(key)).revisionId), receipt.revisionId);
  await panel.getByText('Frozen revision ' + receipt.revisionId, { exact: true }).waitFor();
  receipt.repeatedSaveRetainedFrozenResult = true;
  await page.waitForFunction(() => [...document.querySelectorAll('button')].some(button => button.textContent === 'Save revision' && !button.disabled));
  receipt.storageContainsCredential = await page.evaluate(secret => Object.values(localStorage).some(value => value.includes(secret)), token);
  assert.equal(receipt.storageContainsCredential, false);
  assert.ok(receipt.requests.some(path => path.endsWith('/manifest')));
  assert.ok(receipt.requests.some(path => path.endsWith('/queries')));
  if (dimension === 2) assert.ok(receipt.resumedAfter.some(value => Number(value) > 0), 'Refresh must resume after a durable event');
  else assert.ok(receipt.requests.some(path => path.endsWith('/event-history')), 'Blocked SSE must use actual polling');
  assert.deepEqual(receipt.pageErrors, []);
  await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true });
  await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2));
  console.log(JSON.stringify({ dimension, jobId: job.job_id, displayUY: receipt.displayUY, acceptance: 'passed' }));
} catch (error) {
  // Only sanitized diagnostics: never serialize browser context, headers or input values.
  console.error(String(error).replaceAll(token, '<redacted>'));
  if (page) {
    console.error(JSON.stringify({ url: page.url(), errors: receipt.pageErrors, requests: receipt.requests.slice(-10) }));
    await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT, fullPage: true }).catch(() => {});
  }
  process.exitCode = 1;
} finally { await browser.close(); }
