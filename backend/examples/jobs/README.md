# Local durable queue acceptance

The reproducible example is the real PostgreSQL suite:

```powershell
uv run --no-sync python scripts/run_postgres_tests.py --test-path tests/integration/db/test_jobs.py
```

It creates synthetic users, projects and immutable beam revisions, builds the actual verified
native-2d plan, submits durable jobs, then exercises claims/retries/cancellation through distinct
restricted API and worker database roles. It does not generate fake solver results or mark jobs
succeeded. The test harness uses a disposable loopback PostgreSQL 17.11 instance and closes it.

`postgres-acceptance.json` records the actual final full-suite receipt and source-tree hash at M13
acceptance. It is evidence of tested queue behavior, not a production deployment or M14 solve/
publish acceptance. The original 3D kernel remains Pynite; no new 3D calculation logic is included.

For application integration, an already composed/authorized JobService is called with
`submit(identity, project_id, revision_id, PlanInput, opaque_key, JobOptions())`. Repeating the
same key and input returns the same job without extra reservation; JobOptions contains only
resource_class and max_attempts. The identity must come from the existing provider, never request
JSON. The server service loads and validates the saved revision and freezes the plan itself.

Configuration, role grants, ledger units, limitations and M14's transaction-bound publication
fence are documented in [docs/jobs.md](../../docs/jobs.md).
