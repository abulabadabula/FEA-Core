# M19 actual proposal/template evidence

`acceptance.json` is generated only from the successful full 666-case ordinary
and 238-case real PostgreSQL/browser run, matching base/full non-editable
installations, 70 frontend and 5 API-example tests. It requires named M19
transaction/protection/template/legacy recovery cases and actual per-case receipts.
No credentials, configurations, database dumps or raw logs are copied or uploaded.

`move-node.request.json` has valid **synthetic placeholder UUIDs**: substitute your
authorized base revision and current branch ETag before posting it. Its diff and
candidate hash are checked against the actual HTTP/DB test. `geometry.json`
records generated two-storey/three-span geometry, independent counts and m/mm
equivalence. These are synthetic modeling examples, not engineering assumptions.

After all checks complete, regenerate from the matching run and its retained
pytest temporary directory:

```powershell
.\.venv\Scripts\python.exe examples/proposals/generate_evidence.py --run-dir .pg-test/RUN_ID --pytest-dir PYTEST_TEMP_DIRECTORY --runtime-python .venv-m19-installed/Scripts/python.exe
```

This local aggregator also requires the retained M36 non-editable numerical
baseline and historical receipt; missing or failed/skipped evidence is refused.
Suite timings come from JUnit and may differ slightly from console totals.
Historical M17/M18/M36 receipts remain unchanged. Full G1/G2 are still blocked;
see [the operator/API guide](../../docs/proposals.md) and
[M19 implementation note](../../implementation-notes/M19.md).
