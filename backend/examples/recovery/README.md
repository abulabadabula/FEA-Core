# M36 local lifecycle and recovery evidence

This is historical M36 evidence from its frozen source. Current M19 schema and
forward recovery compatibility are recorded in [M19 evidence](../proposals/README.md).
Do not regenerate this receipt from a later source tree; commands below describe
the original M36 workflow.

`acceptance.json` binds the final executed Windows checks, real PostgreSQL run,
fresh non-editable runtime, actual built-workspace browser and source hashes.
It includes synthetic two/three-dimensional backup and isolated restore timings,
old-token rejection, historical job/accounting preservation and new analysis.
These timings measure small-model preparation, not an operator RPO/RTO SLA.
Suite `elapsed_seconds` comes from JUnit `testsuite.time`; console totals include
additional report/teardown work and can differ slightly.

Regenerate only from the matching successful full run and its pytest temporary
directory, after the ordinary suite and both installed smoke checks.

This local aggregation also requires the retained `.venv-m17-installed` source
baseline for its 27-file numerical comparison and the historical M18 receipt.
It fails closed when those inputs are missing; this helper is not an installer
or a replacement for running acceptance in a new environment. Run:

```powershell
.\.venv\Scripts\python.exe examples/recovery/generate_evidence.py --run-dir .pg-test/RUN_ID --pytest-dir PYTEST_TEMP_DIRECTORY --runtime-python .venv-m36-installed/Scripts/python.exe
```

The generator rejects failed, skipped, empty, incomplete or missing required
checks; it requires 646 ordinary and 224 database cases, two actual recovery
receipts, 70 frontend and 5 API-example checks, matching installed sources and
unchanged numerical kernels. Inputs remain in ignored private test directories.
The public receipt excludes dumps, object files, configuration, URLs, tokens
and raw logs. No evidence is uploaded. M17/M18 receipts remain historical.

M36 remains **PARTIAL** and full G1 stays blocked. See the
[operator runbook](../../docs/lifecycle.md),
[implementation note](../../implementation-notes/M36.md) and receipt's explicit
remaining scope. This does not certify cloud/Linux recovery, real-user cutover,
large datasets, encrypted/off-site backup custody or automatic retention.
