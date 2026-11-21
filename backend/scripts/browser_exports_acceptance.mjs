import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { appendFile, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
const require = createRequire(import.meta.url), { chromium } = require(process.env.FEA_BROWSER_MODULE);
const origin = process.env.FEA_BROWSER_ORIGIN, project = process.env.FEA_BROWSER_PROJECT;
const fixture = JSON.parse(await readFile(process.env.FEA_BROWSER_FIXTURE, 'utf8'));
const receipt = { status: 'running', checks: [], exports: [], external: [], pageErrors: [] };
const browser = await chromium.launch({ executablePath: process.env.FEA_BROWSER_EXECUTABLE, headless: true });
let page;
function csv(text) {
  const records = []; let record = [], value = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c === '"' && text[i + 1] === '"') { value += '"'; i++; } else if (c === '"') quoted = false; else value += c; }
    else if (c === '"') quoted = true;
    else if (c === ',') { record.push(value); value = ''; }
    else if (c === '\r' && text[i + 1] === '\n') { record.push(value); records.push(record); record = []; value = ''; i++; }
    else value += c;
  }
  assert.equal(quoted, false); return records;
}
try {
  const context = await browser.newContext({ viewport: { width: 1500, height: 1050 }, acceptDownloads: true });
  context.setDefaultTimeout(30000);
  await context.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.origin !== origin && !['blob:', 'data:'].includes(u.protocol)) { receipt.external.push(u.origin); return route.abort(); }
    return route.continue();
  });
  page = await context.newPage(); page.on('pageerror', error => receipt.pageErrors.push(error.message));
  await page.goto(origin + '/login');
  await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
  await page.getByLabel('Access token', { exact: true }).fill(process.env.FEA_BROWSER_TOKEN);
  await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
  await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
  await page.waitForURL('**/editor/' + project);
  async function openWorkflow() {
    await page.getByRole('button', { name: '3D FEA', exact: true }).click();
    await page.getByRole('button', { name: 'Tools', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Save & Analyze', exact: true }).click();
  }
  await openWorkflow();
  const panel = page.getByRole('region', { name: 'Analysis workflow' });
  await panel.getByRole('button', { name: 'Restore server jobs', exact: true }).click();
  await panel.getByRole('button', { name: new RegExp(fixture.job_id) }).click();
  await panel.getByRole('heading', { name: 'Results · passed', exact: true }).waitFor();
  const exports = page.getByRole('region', { name: 'Result export' });
  async function waitStatus(value) {
    await page.waitForFunction(text => document.querySelector('[aria-label="Export task status"]')?.textContent.startsWith(text), value, { timeout: 90000 });
  }
  async function submit(format, execute = true) {
    if(await exports.getByLabel('Export field', { exact: true }).inputValue()!=='member_force') await exports.getByLabel('Export field', { exact: true }).selectOption('member_force');
    await exports.getByLabel('Export format', { exact: true }).selectOption(format);
    const response = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/exports'));
    await exports.getByRole('button', { name: 'Create result export', exact: true }).click();
    const submitted = await response; assert.equal(submitted.status(), 202, await submitted.text());
    const status = await submitted.json(); assert.equal(status.source.source_result_id, fixture.result_id);
    if (execute) await appendFile(process.env.FEA_BROWSER_JOBS, status.job.job_id + '\n');
    return status;
  }
  await submit('json'); await waitStatus('succeeded');
  // A full remount recovers the frozen result and export task from identity-scoped storage.
  await page.reload();
  // Local credentials deliberately live only in memory; reconnect before recovery.
  await page.getByLabel('Tenant ID', { exact: true }).fill(process.env.FEA_BROWSER_TENANT);
  await page.getByLabel('Access token', { exact: true }).fill(process.env.FEA_BROWSER_TOKEN);
  await page.getByRole('button', { name: 'Connect', exact: true }).click(); await page.waitForURL('**/projects');
  await page.getByRole('heading', { name: process.env.FEA_BROWSER_PROJECT_NAME, exact: true }).locator('..').getByRole('button', { name: 'Open Project', exact: true }).click();
  await page.waitForURL('**/editor/' + project); await openWorkflow(); await exports.waitFor(); await waitStatus('succeeded');
  assert.equal(await exports.getByLabel('Export field', {exact:true}).inputValue(),'member_force');
  receipt.checks.push('refresh restores result and durable export task');
  for (const format of ['json', 'csv']) {
    if (format === 'csv') {
      await submit('csv', false);
      await exports.getByRole('button', { name: 'Cancel export task', exact: true }).click(); await waitStatus('cancelled');
      receipt.checks.push('queued task cancellation');
      await exports.getByLabel('Export case', {exact:true}).selectOption('case:r21_32');
      await exports.getByLabel('Export component', {exact:true}).selectOption(fixture.component);
      await exports.getByLabel('Export source entity', {exact:true}).fill('frame:1');
      await submit('csv'); await waitStatus('succeeded');
    }
    const download = page.waitForEvent('download');
    await exports.getByRole('button', { name: 'Download verified export', exact: true }).click();
    const file = await download; assert.equal(await file.failure(), null);
    const bytes = await readFile(await file.path());
    let metadata, rows;
    if (format === 'json') { const document = JSON.parse(bytes); metadata = document.metadata; rows = document.rows; }
    else { const records = csv(bytes.toString('utf8')), header = records.shift(); const chunks = records.filter(r=>r[0]==='metadata').map(r=>JSON.parse(r[1])); assert.deepEqual(chunks.map(c=>c.part),chunks.map((_,i)=>i)); assert.equal(chunks.length,chunks[0].parts); metadata = JSON.parse(chunks.map(c=>c.text).join('')); rows = records.filter(r=>r[0]==='field').map(record => Object.fromEntries(header.slice(2).map((name, i) => [name, JSON.parse(record[i + 2])]))); }
    assert.equal(metadata.source_manifest_checksum, fixture.manifest_checksum);
    assert.equal(metadata.source_overview.result_id, fixture.result_id);
    assert.equal(metadata.source_overview.quality_report.design_code_checked, false);
    const expected=format==='csv'?fixture.filtered_rows:fixture.rows;
    assert.equal(rows.length, expected.length);assert.ok(rows.length>0);
    for (let i = 0; i < rows.length; i++) for (const [key, value] of Object.entries(expected[i])) assert.deepEqual(rows[i][key], value);
    if(format==='csv'){assert.deepEqual(metadata.query.components,[fixture.component]);assert.deepEqual(metadata.query.case_ids,['case:r21_32']);assert.deepEqual(metadata.query.entity_ids,['frame:1']);receipt.checks.push('case, source entity and component filters match SDK');}
    receipt.exports.push({ format, rows: rows.length, checksum: 'sha256:' + createHash('sha256').update(bytes).digest('hex'), exact_component_error: 0 });
  }
  await exports.scrollIntoViewIfNeeded(); await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT });
  await writeFile(process.env.FEA_BROWSER_REVOKE, 'revoke');
  await new Promise(resolve => setTimeout(resolve, 300));
  await exports.getByRole('button', { name: 'Refresh export status', exact: true }).click();
  await exports.getByRole('alert').waitFor();
  assert.equal(await exports.getByRole('button', { name: 'Download verified export', exact: true }).isDisabled(), true);
  receipt.checks.push('revoked credentials disable download');
  assert.deepEqual(receipt.external, []); assert.deepEqual(receipt.pageErrors, []); receipt.status = 'passed';
} catch (error) {
  receipt.error = String(error); if (page) { receipt.pageText = (await page.locator('body').innerText()).slice(-15000); await page.screenshot({ path: process.env.FEA_BROWSER_SCREENSHOT }).catch(() => {}); } throw error;
} finally { await writeFile(process.env.FEA_BROWSER_RECEIPT, JSON.stringify(receipt, null, 2)); await browser.close(); }
