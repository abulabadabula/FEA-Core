# Native isolated workers and atomic publication

Current Windows execution uses the same persistent queue, frozen revision/plan, isolated process and private artifact pipeline for native static analyses and bounded CSV/JSON report tasks. Pynite interfaces/history remain on disk but are not installed as an extra, registered, imported, solved or used as a numerical oracle. FEMaster is not integrated.

Use the native-only [runtime runbook](runtime.md), packaged migration head `0012_result_exports`, restricted API/queue roles and a private DATA_DIR. `fea worker --env-file PRIVATE/.env` is the product command; `python -I -m fea_backend.workers --env-file PRIVATE/.env --once` is also supported. Explicitly enable verified native engine IDs. Default Worker concurrency is 1, BLAS threads 1, solve output 64 MiB, counted/discarded logs 64 KiB and cancellation grace 0.5 seconds. Actual plan and tenant/project budgets apply. Reports have the separate fixed bounds in [static exports](static-exports.md).

## Isolation and failures

The parent revalidates the captured credential/binding/expiry, current project/model access, frozen input hashes, exact engine/adapter/verification and resource policy. Numerical children receive only SolveContext JSON and a controlled directory. Report children receive bounded structured-query rows and provenance metadata. Credentials, DB URLs, PATH/PYTHONPATH and user profile settings do not cross either boundary; Python runs with `-I`.

The existing Windows Job Object assigns processes atomically at creation, disallows descendant breakaway, uses KILL_ON_JOB_CLOSE and enforces aggregate committed memory/user CPU/process count. The parent additionally measures total CPU, wall time, output/log bytes and cancellation. Actual OS high-water accounting is retained, including failed allocations; it is not clamped or described as RSS. Real probes cover child/grandchild termination, abrupt supervisor death, CPU/wall/output failure, crashes, allocation denial and cancellation. A parent heartbeat thread remains independent of numerical work and storage I/O.

Cancellation signals the child, then terminates the tree after grace. Validation/publication occurs only after the tree has stopped and outputs have passed lineage/schema/count/checksum/quality checks. Operator shutdown is recoverable WORKER_LOST, distinct from user cancellation. Root exit does not permit grandchildren to continue writing. Unhandled failure/expired ownership never produces a partial successful result.

## Storage and publication

Current normalized fields primarily use versioned indexed float64 NPY blocks in an opaque artifact (`fea-indexed-npy/1`); bounded legacy JSONL reads remain supported. GPU/display float32 is separate from exact query/export float64. Static analyses stage raw, fields and manifest artifacts, then commit one unique result and terminal/accounting changes under the live fence. Report jobs stage one checked CSV/JSON artifact and atomically commit its receipt/attempt/accounting using the same job table and budgets.

Cancellation committed before the final publication transaction wins, including cancellation after file staging. Current permissions, server-clock lease/deadline, owner and fence are checked again. Uncertain-COMMIT replay accepts only identical committed content from the same owner; stale attempts cannot overwrite it. Source result tombstones also protect derived export downloads. File success followed by DB failure leaves private staged bytes for the existing conservative lifecycle cleanup, not a public partial file. No second queue or solver thread writes job truth.

## Scope

The verified execution platform is native Windows/Python 3.12 with actual local PostgreSQL and private local files. Linux numerical startup remains fail-closed with PROCESS_ISOLATION_UNAVAILABLE; Linux mypy/API/template checks do not count as execution. Cloud storage/accounts, long-session/full-platform reliability and engineering-scale throughput remain separately unverified. R02 and R22's cross-platform status remain PARTIAL. Current evidence is in the [R22 note](../../plans/native-completion-2026-11-01/implementation-notes/R22.md); older M14/M17 notes are historical.
