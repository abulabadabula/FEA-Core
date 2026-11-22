import { resultJSON } from '../src/features/fea/shared/resultJSON.ts';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { nativeEvidence } from './native-evidence.mjs';
import { decodeResultData, queryResultData, RESULT_DATA_BYTES } from '../src/features/fea/shared/resultData.ts';
import { exportResultData } from '../src/features/fea/shared/localResultExport.ts';
import { loadResultView, probeResult } from '../src/features/fea/shared/resultLoading.ts';

const fixtures = JSON.parse(await readFile(nativeEvidence('R09','native-viewer-fixtures.json'),'utf8'));
const beam = fixtures.find(value => value.kind === 'beam2d');
const digest = bytes => 'sha256:' + createHash('sha256').update(bytes).digest('hex');
const overview = { ...beam.overview, revision_id: 'revision', plan_id: 'plan', attempt_id: 'attempt', job_id: 'job' };
const bytes = Buffer.from(beam.rows.map(row => resultJSON(row)).join('\n') + '\n');
function manifestFor(payload) { return { result_id: overview.result_id, revision_id: 'revision', plan_id: 'plan', attempt_id: 'attempt', postprocessor_version: overview.provenance.version, raw_checksum: overview.provenance.raw_checksum, artifacts: [{ artifact_id: 'fields', byte_length: payload.length, checksum: digest(payload), media_type: 'application/octet-stream' }, { artifact_id: 'raw', checksum: overview.provenance.raw_checksum }] }; }
const decode = (payload=bytes, info=overview, manifest=manifestFor(payload), signal=new AbortController().signal) => decodeResultData(Uint8Array.from(payload).buffer, info, manifest, signal);

test('complete native rows load once, then all tables, graphs and probes query memory', async () => {
  const data = await decode(); assert.deepEqual(data.rows, beam.rows);
  const fields = [...new Set(data.rows.map(row => row.field))];
  for (const field of fields) {
    const a = queryResultData(data, overview, { field, limit: 1000 });
    assert.deepEqual(a.rows, beam.rows.filter(row => row.field === field));
  }
  const query = async (request, signal, observe) => { signal.throwIfAborted(); observe({ receivedBytes:0, decodedBytes:100, decodeMs:0 }); return queryResultData(data,overview,request); };
  const settings = {mode:'deformation',caseId:'case:1',field:'nodal_translation',component:'vector',entity:'',scale:100,side:'top',ordinate:'y'};
  const viewed = await loadResultView(query,overview,settings,new AbortController().signal);
  assert.ok(viewed.rows.length); assert.equal(viewed.metrics.receivedBytes,0);
  const exact = await probeResult(query,overview,viewed.rows[0],new AbortController().signal);
  assert.deepEqual(exact,viewed.rows[0]);
});

test('full artifact validation refuses corruption, changed result lineage, oversized files, missing rows and aborts', async () => {
  const corrupt = Buffer.from(bytes); corrupt[20] ^= 1;
  await assert.rejects(decode(corrupt,overview,manifestFor(bytes)),/RESULT_BINDING_INVALID/);
  await assert.rejects(decode(bytes,{...overview,revision_id:'other'}),/RESULT_BINDING_INVALID/);
  await assert.rejects(decode(bytes,{...overview,provenance:{...overview.provenance,raw_checksum:'changed'}}),/RESULT_BINDING_INVALID/);
  await assert.rejects(decode(bytes,{...overview,summary:{...overview.summary,field_rows:1}}),/RESULT_BINDING_INVALID/);
  await assert.rejects(decode(Buffer.alloc(RESULT_DATA_BYTES+1)),/RESULT_DATA_TOO_LARGE/);
  const controller=new AbortController();controller.abort(); await assert.rejects(decode(bytes,overview,manifestFor(bytes),controller.signal),{name:'AbortError'});
});

test('memory pagination binds cursors to the filter and result and preserves all components', async () => {
  const data = await decode(); const query = {field:'member_force',limit:2};
  const first = queryResultData(data,overview,query); assert.equal(first.rows.length,2); assert.ok(first.next_cursor);
  const second = queryResultData(data,overview,{...query,cursor:first.next_cursor});
  assert.notDeepEqual(second.rows,first.rows);
  assert.throws(()=>queryResultData(data,overview,{...query,field:'nodal_translation',cursor:first.next_cursor}),/API_CURSOR_INVALID/);
  assert.throws(()=>queryResultData(data,{...overview,result_id:'foreign'},{...query,cursor:first.next_cursor}),/API_CURSOR_INVALID/);
  const row=beam.rows.find(row=>row.field==='member_force');const name=row.component_names[0];
  const projected=queryResultData(data,overview,{field:'member_force',components:[name],limit:1000});
  assert.ok(projected.rows.every(row=>row.components.length===1&&row.component_names[0]===name));
  assert.throws(()=>queryResultData(data,overview,{field:'member_force',components:['unknown']}),/QUERY_COMPONENT_INVALID/);
});

test('multi-table CSV and JSON export full selected data locally and retain provenance, masks and SI values', async () => {
  const data = await decode(), fields=['nodal_translation','member_force'], cases=['case:1'];
  const expected=data.rows.filter(row=>fields.includes(row.field)&&cases.includes(row.case_id));
  const csv=exportResultData(data,overview,fields,cases,'csv');
  assert.ok(csv.content.includes('nodal_translation'));assert.ok(csv.content.includes('member_force'));assert.equal(csv.rows,expected.length);
  const json=JSON.parse(exportResultData(data,overview,fields,cases,'json').content);
  assert.deepEqual(json.rows,expected);assert.deepEqual(json.provenance,overview.provenance);assert.equal(json.source_checksum,data.checksum);
  assert.throws(()=>exportResultData(data,overview,[],cases,'csv'),/Select at least/);
  assert.throws(()=>exportResultData(data,overview,fields,[],'csv'),/Select at least/);
  const malicious={...data,rows:[{...data.rows[0],entity_id:'=1+1',components:[null],component_names:['=HYPERLINK()'],availability:[false]}]};
  const safe=exportResultData(malicious,overview,[data.rows[0].field],[data.rows[0].case_id],'csv');assert.ok(safe.content.includes("'=1+1"));assert.ok(safe.content.includes(',false,'));
});

// Real native page bytes are repackaged as a complete immutable archive, without recalculation.
test('indexed archive verifies directory/block hashes and decodes native float64 payloads exactly', async () => {
  const page=Buffer.from(await readFile(nativeEvidence('R08','native-page.bin'))), values=JSON.parse(await readFile(nativeEvidence('R08','native-page.json'),'utf8'));
  const length=page.readUInt32LE(0), metadata=JSON.parse(page.subarray(4,4+length)), count=metadata.rows.length;
  const oldNpy=4+length, dataStart=oldNpy+12+page.readUInt32LE(oldNpy+8);
  const info={...overview,result_id:values.result_id,provenance:values.provenance,quality:values.quality,summary:{...overview.summary,field_rows:count,case_ids:[...new Set(values.rows.map(row=>row.case_id))]}};
  const blocks=[], chunks=[]; let offset=64;
  for(let start=0;start<count;start+=128){
    const end=Math.min(count,start+128), rows=metadata.rows.slice(start,end), head=Buffer.from(resultJSON({version:'fea-result-block/1',rows,page:null})), size=Buffer.alloc(4);size.writeUInt32LE(head.length);
    const headerText=Buffer.from(`{'descr': '<f8', 'fortran_order': False, 'shape': (${rows.length}, 6), }\n`);
    const npy=Buffer.alloc(12);Buffer.from([147,78,85,77,80,89,2,0]).copy(npy);npy.writeUInt32LE(headerText.length,8);
    const block=Buffer.concat([size,head,npy,headerText,page.subarray(dataStart+start*48,dataStart+end*48)]);
    blocks.push({offset,byte_length:block.length,row_start:start,row_count:rows.length,checksum:digest(block)});chunks.push(block);offset+=block.length;
  }
  const index={version:'fea-indexed-npy/1',dtype:'<f8',compression:'none',availability:'explicit-row-metadata',axis:'static_case',result_id:info.result_id,revision_id:'revision',plan_id:'plan',attempt_id:'attempt',compiled_hash:info.provenance.compiled_hash,row_count:count,blocks};
  const directory=Buffer.from(JSON.stringify(index)), header=Buffer.alloc(64);Buffer.from([70,69,65,78,80,89,0,1]).copy(header);header.writeBigUInt64LE(BigInt(offset),8);header.writeBigUInt64LE(BigInt(directory.length),16);header.writeBigUInt64LE(BigInt(count),24);Buffer.from(digest(directory).slice(7),'hex').copy(header,32);
  const pack=Buffer.concat([header,...chunks,directory]);const manifest={...manifestFor(pack),result_id:info.result_id,raw_checksum:info.provenance.raw_checksum,postprocessor_version:info.provenance.version};
  const data=await decode(pack,info,manifest);assert.deepEqual(data.rows,values.rows);
  const bad=Buffer.from(pack);bad[64+8]^=1;
  await assert.rejects(decode(bad,info,{...manifest,artifacts:[{...manifest.artifacts[0],checksum:digest(bad)},manifest.artifacts[1]]}),/RESULT_BINDING_INVALID/);
});
