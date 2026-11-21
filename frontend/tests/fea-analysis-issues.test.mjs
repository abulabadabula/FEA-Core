import test from 'node:test';
import assert from 'node:assert/strict';
import { groupAnalysisIssues, analysisIssueMessage } from '../src/lib/backend/analysisIssues.ts';
import { FEAApi } from '../src/lib/backend/api.ts';

test('missing SHS torsion is blocking while unused library sections remain notices', () => {
  const warning = { code: 'UNUSED_LIBRARY_SECTION_RETAINED', pointer: '/library/sections/0', message: 'retained' };
  const missing = { code: 'SECTION_PROPERTY_MISSING', pointer: '/library/sections/5/J', message: 'missing' };
  const groups = groupAnalysisIssues([warning, missing, { code: 'CHECK_NOTE', pointer: '', severity: 'info' }]);
  assert.deepEqual(groups.errors, [missing]);
  assert.equal(groups.notices.length, 2);
  assert.equal(groups.unusedSections, 1);
  assert.match(analysisIssueMessage(missing), /torsion constant J/);
  assert.match(analysisIssueMessage(missing), /source/);
});

test('API error truncation preserves blocking errors ahead of repetitive warnings', async t => {
  const previous = globalThis.fetch;
  t.after(() => { globalThis.fetch = previous; });
  globalThis.fetch = async () => new Response(JSON.stringify({ code: 'REVISION_INPUT_INVALID', issues: [
    ...Array.from({ length: 40 }, (_, i) => ({ code: 'UNUSED_LIBRARY_SECTION_RETAINED', pointer: `/library/sections/${i}`, severity: 'warning' })),
    { code: 'SECTION_PROPERTY_MISSING', pointer: '/library/sections/40/J', severity: 'error' },
  ] }), { status: 422 });
  await assert.rejects(new FEAApi('http://127.0.0.1:8000', () => null).json('/api/v1/auth/me'), error => {
    assert.equal(error.issues.length, 32);
    assert.equal(error.issues[0].code, 'SECTION_PROPERTY_MISSING');
    assert.equal(error.issues[0].severity, 'error');
    assert.equal(error.issues[1].severity, 'warning');
    return true;
  });
});
