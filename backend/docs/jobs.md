# Durable jobs and scheduling (M13)

Implemented: persisted analysis plans, job submission and idempotency, tenant/project reservations,
attempt ownership, leases, heartbeat, cancellation, bounded recovery, ledger and persisted fair
selection. PostgreSQL is the queue truth. No broker, in-memory job dictionary or FastAPI
BackgroundTasks is used. M14's [Windows worker](workers.md) executes independent solver processes
and atomically publishes verified results; M15 exposes HTTP jobs/events/results. API startup launches neither scheduler
nor computation. Pynite remains the replaceable temporary 3D adapter.

## Submission and identity

M15 HTTP uses `JobService.submit_plan` with a persisted reviewed plan ID/hash and current
authorization, plus an Idempotency-Key. See [api.md](api.md) for the 900-second plan validity,
expired-plan replay semantics, lists, SSE, result queries and downloads. The original Python
submission path described below remains available and performs planning itself.

`JobService.submit(identity, project_id, revision_id, PlanInput, idempotency_key, JobOptions)`
requires current `analysis:submit` and `model:read`. The authenticated identity supplies its
principal, credential/binding and expiry. These are captured unchanged, never replaced with an
unbounded worker identity. No bearer token is stored in jobs/events/plans. Public AnalysisJob
omits the private captured identity and idempotency hashes.

An 8–128 character opaque key is hashed. The unique binding is tenant/project/principal plus the
fixed submit operation; the request hash covers revision, typed analysis input and options. A
repeat returns the original job, plan and reservation; changed input with the same key conflicts.
Keys belonging to different principals are independent. Authorization is checked before replay.

Planning happens outside the write transaction and freezes actual verified engine/compiler/
postprocessor versions, settings, quality policy, hashes and resource limits. Missing shared
postprocessing settings are resolved explicitly for durable execution. The final short transaction
rechecks immutable revision content, creates plan/job/initial event/ledger and reserves budget.
Concurrent duplicates serialize on the tenant reservation lock and never insert unused plans or
charge twice. No mutable draft or latest material library is consulted during execution.

`analysis_plans` has a real scoped repository; `uow.plans.get(scope, plan_id)` and
`uow.jobs.plan(job_id)` return validated frozen plans. SQL triggers prevent rewriting persisted
plan payloads, job execution identity and resource parameters. Composite FKs bind all parents.

## Budgets

QueuePolicy is **server/operator configuration**, separate from client JobOptions. Client options
only select interactive/batch and 1–3 maximum attempts. Policy uses strict bounded integers.
The first submission initializes durable tenant/project budget rows. Existing rows keep their
frozen identity and limits: environment changes cannot reset funds or enlarge existing budgets.
Funding/reset administration requires an explicit operator migration; no top-up API is provided.

Time budgets are **wall-time milliseconds**, not billed CPU measurements or calendar quotas.
Each job reserves `ceil(frozen wall seconds * 1000) * max_attempts` at submission. The invariant
`reserved + spent <= budget` is enforced in both budget rows. Active count and reserved memory
also obey tenant/project limits; admission rejects a job that cannot fit an otherwise empty pool.
Open-count limits include queued, running and retry-wait jobs until terminal settlement.

Every transaction locks tenant budget → project budget → job → attempt, avoiding inconsistent
lock order. Claim reserves slots/memory; live settlement charges server elapsed wall time, bounded
by the attempt allowance. An expired/disconnected attempt conservatively consumes its full wall
allowance because remote work may still have run. Remaining reservations are refunded exactly
once at terminal completion. Append-only RESERVE/CHARGE/REFUND ledger entries reconcile to
remaining reservation and spent counters. Negative usage/client-reported zero cost is not accepted.

These are logical database reservations. Actual process memory, CPU usage, thread limits, killing
runaway work and verifying process exit belong to M14. Lease recovery does not prove that an old
process has stopped, and fencing does not promise exactly-once computation.

## Claim, lease and ownership

PostgresWorkerQueue uses a **separate restricted database role**. Ordinary application roles
cannot call global queue commands; worker roles cannot be used by the API's scoped UoW/identity
stores. Both reject superuser, owner and BYPASSRLS connections. Worker UUID is an audit identifier,
not an authentication credential. Never give worker database credentials to a browser or child solver.

Claim takes a short `FOR UPDATE SKIP LOCKED` transaction, selects a fitting tenant/project by
persisted `last_claimed_at`, then selects ready work. Fresh interactive/small work precedes fresh
batch work; jobs older than the configured aging threshold precede fresh arrivals in age order.
This prevents one busy tenant/project or stream of interactive work from starving other eligible
work. An ineligible pool with no free memory/slot waits for capacity. Large-scale fairness and
throughput have not been benchmarked.

The original submitter is reauthorized against current credentials, memberships, expiry, project
and immutable model parent before claim. Authorization failures retire queued jobs and refund;
database/configuration failures roll back instead of falsely labelling the model invalid.

Each claim creates a new attempt UUID and monotonic ordinal/fencing token. PostgreSQL clock
sets start, lease and fixed wall deadline; lease cannot exceed deadline. Default lease is 60s.
Heartbeat checks job/attempt/worker/fence/current lease, revalidates authorization and extends
only within that fixed deadline. It rechecks server time after potentially slow authorization,
so an expired heartbeat cannot revive ownership. Authorization revocation requests cancellation;
M14 must stop the process before acknowledging it.

The internal `transaction()` + `live(session, token)` integration point is for M14's publisher.
The live check and result/state/event commit must be in the **same transaction**. A successful
check followed by a separate transaction is not a publication authorization. M13 deliberately
has no success method: the database currently refuses `succeeded` without the future M14
result publication migration and implementation.

## States, retries and cancellation

| Trigger | Result |
| --- | --- |
| Submit | queued + SUBMITTED, reserve once |
| Claim | running + new attempt/fence + CLAIMED |
| Heartbeat phase change | state retained, PHASE_CHANGED; progress remains null |
| Cancel queued/retry_wait | cancelled, refund, idempotent |
| Cancel running / revoked during heartbeat | cancel_requested; keep ownership until stop/expiry |
| Acknowledge stopped process | cancelled, charge/refund once |
| Retryable failure / lease loss | retry_wait with finite backoff, if attempts/funds remain |
| Due retry | queued event, then a new running attempt |
| Model/resource error, deadline or exhausted retries | failed, terminal settlement |
| Verified result publication | M14; not implemented here |

Only WORKER_LOST, NETWORK_FAILURE and STORAGE_UNAVAILABLE are retryable. Model invalidity,
singularity, nonconvergence, OOM, wall timeout and unknown codes do not retry blindly. M14 must
classify infrastructure errors explicitly. Backoff is `min(60, 2**attempt_count)` seconds; three
total attempts means at most two automatic retries, always with the same frozen plan/engine.

Recovery scans indexed expired attempts in bounded batches and locks/rechecks each one before
settlement. A concurrent heartbeat may win; concurrent reapers only charge once. Old tokens
cannot heartbeat, fail, cancel-ack or enter the publication fence after expiration/replacement.
Lost database connections roll back partial state/events, leaving durable truth intact.

Events are append-only with strictly increasing per-job sequences. `JobService.events(...,
after=sequence, limit=...)` reauthorizes and reads bounded pages. They contain state/phase/code,
not full arrays or credentials. Parent model/project deletion hides jobs/plans/events from
ordinary readers; the worker can still retire/recover their abandoned attempts.

## Artifact integration

M12 job-bound artifacts now require revision and a live owned attempt. Authorization is checked
before upload and again before marking staged; scoped revision/job/attempt FKs prevent crossing
lineage. A file uploaded by an obsolete attempt remains unpublished and can be cleaned safely.
Standalone legacy upload grouping by attempt UUID is still supported when job_id is null; that
group UUID does not represent execution ownership. There is still no public storage publish API.

## Database grants and configuration

Apply migration 0006 with the separate operator migration connection. Startup does not migrate.
Add these grants to the existing restricted API runtime role:

```sql
GRANT SELECT,INSERT ON fea.analysis_plans,fea.job_events,fea.queue_budget_ledger TO fea_runtime;
GRANT SELECT ON fea.job_attempts TO fea_runtime;
GRANT SELECT,INSERT,UPDATE ON fea.analysis_jobs,fea.tenant_queue_budgets,
    fea.project_queue_budgets TO fea_runtime;
```

The operator separately creates a NOLOGIN `fea_queue_worker` group and a dedicated
`fea_worker_runtime` LOGIN role with NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOBYPASSRLS/NOINHERIT,
sets its password through a private credential channel, then grants:

```sql
GRANT fea_queue_worker TO fea_worker_runtime;
GRANT USAGE ON SCHEMA fea TO fea_worker_runtime;
GRANT SELECT ON fea.projects,fea.models,fea.memberships,fea.project_memberships
    TO fea_worker_runtime;
GRANT SELECT,INSERT,UPDATE ON fea.analysis_plans,fea.analysis_jobs,fea.job_attempts,
    fea.job_events,fea.queue_budget_ledger,fea.tenant_queue_budgets,
    fea.project_queue_budgets TO fea_worker_runtime;
```

The four old-table SELECT ACLs are required by PostgreSQL's policy-subquery privilege checks.
Their existing FORCE RLS is retained; without actor context the worker sees zero model/project
rows, as tested. No access to private auth_credentials/identity_bindings, schema CREATE, table
ownership, BYPASSRLS or DELETE is granted. M13 global policies cover the seven queue tables;
M14 adds result_sets and job-bound artifact publication, with the additional grants and guards
in [workers.md](workers.md). Role creation is not a cluster-global migration side effect.

Use FEA_DATABASE_URL for application identity/scope reads and FEA_WORKER_DATABASE_URL for the
controlled worker queue. Neither URL appears in diagnostic output. FEA_QUEUE_POLICY accepts
server JSON settings, for example `{"lease_seconds":60,"tenant_concurrency":2}`. This phase
provides Scheduler.tick(); M14 adds the Windows worker module command, with packaged profile
integration still M17. Unsupported platforms do not silently fall back to an in-process solver.

## Reproduce

From backend, `uv run --no-sync python scripts/run_postgres_tests.py` runs the complete real
database suite in a fresh local cluster. For the queue slice use
`--test-path tests/integration/db/test_jobs.py`; the harness permits only existing paths within
that real PostgreSQL test directory, always records actual totals, and stops the cluster.
Ordinary contracts run with `uv run --no-sync pytest tests/contracts/test_jobs.py -q`.
See the M13 implementation note, development log and examples/jobs for actual acceptance evidence.
