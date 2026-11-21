# HTTP client example

`fetch_events.mjs` is an importable browser example, not the M16 SDK or an installed frontend.
It uses native fetch, authorization headers, bounded SSE parsing, Last-Event-ID replay and
event-history polling. AbortController cancels the connection; POST cancel requests cancellation
of the durable job. Tokens remain in memory. Browser EventSource cannot set a Bearer header.

Configure API origin, allowed CORS origin, an existing authorized project/revision and a separate
running worker as described in [docs/api.md](../../docs/api.md). Supply actual credentials through
the app's identity provider; do not paste them into this file or query strings.

```javascript
import { createApi, watchJob } from './fetch_events.mjs';

const api = createApi({
  baseUrl: 'http://127.0.0.1:8000',
  getToken: () => identityProvider.currentAccessToken(),
});
// projectId, revisionId and planInput come from saved model/contract responses.
const root = `/api/v1/projects/${projectId}`;
const reviewed = await api.post(`${root}/analysis-plans`, {
  revision_id: revisionId, request: planInput,
});
// Present the frozen plan for review in the application before submitting.
const requestKey = crypto.randomUUID(); // Persist this key with the exact body for retries.
const submitBody = {
  plan_id: reviewed.plan.plan_id, expected_plan_hash: reviewed.plan.plan_hash,
};
const job = await api.post(`${root}/analysis-jobs`, submitBody, {
  headers: { 'Idempotency-Key': requestKey },
});
// Network retry uses the same requestKey and submitBody, never a new UUID.
const controller = new AbortController();
const status = await watchJob(api, job.links.status, {
  signal: controller.signal,
  after: loadSequence(job.job_id) ?? 0,
  onSequence: sequence => saveSequence(job.job_id, sequence),
  onEvent: (type, event) => applyEventToView(type, event),
  onStatus: value => renderJobStatus(value),
});
if (status.state === 'succeeded') {
  const overview = await api.json(job.links.result);
  let cursor = null;
  do {
    const page = await api.post(`${root}/results/${overview.result_id}/queries`, {
      field: 'nodal_translation', components: ['UY'], limit: 200, cursor,
    });
    renderRows(page.rows); // Respect units, availability and overview.revision_id.
    cursor = page.next_cursor; // Empty rows can still have a next page.
  } while (cursor);
}
// await api.post(job.links.cancel, {});
// controller.abort(); // Stops watching only; does not cancel the numerical job.
```

The named identity/UI/storage functions are application integration points, not provided globals.
For same-site cookie mode omit getToken and supply getCsrf; cross-origin cookie mode is deliberately
not enabled by this example. Restore jobs after refresh via GET analysis-jobs and use the current
GET response's links. Persist IDs/idempotency bodies/sequences separately from credentials.

Downloads use `api.request` plus `api.check`, stream to a temporary destination, verify complete
Content-Length and SHA-256 against the authorized descriptor, then commit the destination.
Never accept a truncated download after credential revocation. Range responses contain partial
bytes and must not be compared to the full-file checksum alone.

Actual Windows HTTP/TCP/database acceptance is recorded in `acceptance.json`, generated from
the real JUnit/cluster receipts by `generate_evidence.py`. No live identity or token is included.
