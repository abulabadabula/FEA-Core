import test from 'node:test';
import assert from 'node:assert/strict';
import { nativeEvidence } from './native-evidence.mjs';

test('completion runs keep previous replay paths separate', t => {
  const originalStep=process.env.FEA_NATIVE_EVIDENCE_STEP,originalRun=process.env.FEA_NATIVE_EVIDENCE_RUN;
  t.after(()=>{for(const [name,value] of [['FEA_NATIVE_EVIDENCE_STEP',originalStep],['FEA_NATIVE_EVIDENCE_RUN',originalRun]]){if(value===undefined)delete process.env[name];else process.env[name]=value;}});
  process.env.FEA_NATIVE_EVIDENCE_STEP='R11';delete process.env.FEA_NATIVE_EVIDENCE_RUN;
  const prior=nativeEvidence('R07','receipt.json');
  process.env.FEA_NATIVE_EVIDENCE_RUN='S2';
  const current=nativeEvidence('R07','receipt.json');
  assert.ok(prior.pathname.endsWith('/R11/r07-replay/receipt.json'));
  assert.ok(current.pathname.endsWith('/R11/S2/r07-replay/receipt.json'));
  for(const run of ['../S1','/tmp','C:\\tmp','S2/sub','.','S2%2fS1']){
    process.env.FEA_NATIVE_EVIDENCE_RUN=run;
    assert.throws(()=>nativeEvidence('R07','receipt.json'),/Invalid native evidence run/);
  }
});
