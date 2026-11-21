export function nativeEvidence(step,name){
  const active=process.env.FEA_NATIVE_EVIDENCE_STEP??step;
  if(!/^R[0-9]{2}$/.test(active))throw new Error('Invalid native evidence step');
  const run=process.env.FEA_NATIVE_EVIDENCE_RUN??'';
  if(run&&!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(run))throw new Error('Invalid native evidence run');
  return new URL(`../../backend/examples/native-completion/${active}/${run?run+'/':''}${active===step?'':step.toLowerCase()+'-replay/'}${name}`,import.meta.url);
}
