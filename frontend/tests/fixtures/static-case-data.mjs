// Synthetic result documents for LOCAL tests only; never run a solver or hosted job.
import { resultJSON } from '../../src/features/fea/shared/resultJSON.ts';
export const caseFixtureId = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
export async function staticCaseData(native, count = 3) {
  const project = caseFixtureId(1), revisionId = caseFixtureId(110), revisionHash = native.overview.provenance.revision_hash;
  const records = [];
  for (let i = 1; i <= count; i++) {
    const caseId = `case:${i}`, jobId = caseFixtureId(200 + i), planId = caseFixtureId(300 + i), resultId = caseFixtureId(400 + i), attemptId = caseFixtureId(500 + i);
    const rows = structuredClone(native.rows.filter(row => row.case_id === native.rows[0].case_id)).map(row => ({ ...row, case_id: caseId, components: row.components.map(n => n === null ? null : n * i) }));
    const bytes = new TextEncoder().encode(rows.map(row => resultJSON(row)).join('\n') + '\n');
    const checksum = 'sha256:' + Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), n => n.toString(16).padStart(2, '0')).join('');
    const overview = JSON.parse(JSON.stringify(native.overview).replaceAll('"case:1"', JSON.stringify(caseId)));
    Object.assign(overview, { result_id: resultId, job_id: jobId, revision_id: revisionId, plan_id: planId, attempt_id: attemptId });
    overview.summary.case_ids = [caseId]; overview.summary.field_rows = rows.length;
    overview.provenance.plan_hash = 'sha256:' + i.toString(16).padStart(64, '0');
    for (const entry of overview.summary.extrema) { entry.minimum.value *= i; entry.maximum.value *= i; }
    const job = { kind: 'analysis', job_id: jobId, project_id: project, revision_id: revisionId, plan_id: planId, plan_hash: overview.provenance.plan_hash, state: 'succeeded', attempt_count: 1, event_sequence: 0, created_at: new Date(1700000000000 + i * 1000).toISOString() };
    const manifest = { result_id: resultId, revision_id: revisionId, plan_id: planId, attempt_id: attemptId, postprocessor_version: overview.provenance.version, raw_checksum: overview.provenance.raw_checksum, artifacts: [{ artifact_id: `fields-${i}`, byte_length: bytes.length, checksum }, { artifact_id: `raw-${i}`, checksum: overview.provenance.raw_checksum }] };
    records.push({ job, overview, manifest, bytes, descriptor: { result_id: resultId, job_id: jobId, revision_id: revisionId, plan_id: planId, attempt_id: attemptId, analysis: 'linear_static' } });
  }
  const model = structuredClone(native.model);
  model.load_cases = records.map((_, i) => ({ ...(model.load_cases[0] ?? {}), id: `case:${i + 1}`, kind: 'linear_static' }));
  const revision = { metadata: { revision_id: revisionId, content_hash: revisionHash, source_profile: model.dimension === 2 ? 'frontend-fea2d-v1' : 'frontend-fea3d-workspace-v1' }, source_document: '{}', canonical_model: model };
  const calls = { reads: 0, downloads: [], writes: 0 }, byJob = id => records.find(r => r.job.job_id === id);
  const api = {
    jobs: async () => { calls.reads++; return { items: records.map(r => r.job), next_cursor: null }; },
    job: async (_p, id) => { calls.reads++; return byJob(id).job; },
    revision: async () => { calls.reads++; return revision; },
    capabilities: async () => [], root: p => `/api/v1/projects/${p}`,
    json: async path => { if (!path.includes('/event-history')) throw new Error('UNEXPECTED_FIXTURE_API_CALL'); calls.reads++; return { items: [], has_more: false }; },
    resultDescriptor: async (_p, id) => { calls.reads++; return byJob(id).descriptor; },
    resultDescriptors: async (_p, ids) => { calls.reads++; return ids.flatMap(id => byJob(id)?.descriptor ?? []); },
    summary: async (_p, id) => { calls.reads++; return byJob(id).overview; },
    manifest: async (_p, id) => { calls.reads++; return records.find(r => r.manifest.result_id === id).manifest; },
    modalSummary: async () => { throw new Error('NOT_A_MODAL_FIXTURE'); },
    downloadArtifact: async (_p, ref, signal) => { signal?.throwIfAborted(); calls.downloads.push(ref.artifact_id); return new Blob([records.find(r => r.manifest.artifacts[0].artifact_id === ref.artifact_id).bytes]); },
  };
  return { project, revision, records, api, calls };
}
