# M21 frozen mesh-plan evidence

This directory preserves the earlier binding-stage source pin and receipts.
Boundary subdivision is now implemented; current evidence is in
[boundary-mesh](../boundary-mesh/README.md).

The database observations use four generated CST/Q4 stress/strain meshes and two
existing explicit plane/frame or plane/truss meshes. Real SDK requests publish
private mesh inputs, freeze plans selecting their exact artifact/hash, and execute
the installed Worker on the original source revision. No generated revision is
created as a substitute. The result queries retain source area IDs and distinct
mesh_cell_id values. A signed combination/envelope case checks that FE points are
not collapsed, and newer mesh publication does not replace the reviewed input.

The `*.context.json` files contain synthetic, credential-free source/mesh/plan data
assembled from these successful scenarios. The acceptance generator replays each with
the non-editable installed numerical entry under real Windows Job Object limits.
`*.raw.json`, `*.fields.jsonl`, `*.header.json` and `*.measurements.json` record those
offline replays. They do not publish additional database results; database provenance
is recorded separately in acceptance.json.

The acceptance generator requires successful actual full ordinary, mesh/plane,
targeted mesh-plan and broader plan/Worker PostgreSQL receipts, current installed
bytes, static checks, 70 frontend tests, 5 real API-example tests and local build.
It preserves the incomplete native-Windows crash and test-expectation failures.
Only fresh, successfully stopped test-cluster data is removed; failed data is retained.

```powershell
.\.venv\Scripts\python.exe examples/mesh-plans/generate_evidence.py `
  --runtime-python .venv-m20-installed/Scripts/python.exe `
  --run-dir .pg-test/<successful-broader-run> `
  --early-run-dir .pg-test/<successful-16-case-run> `
  --pytest-dir <broader-run-pytest-temp-directory>
```

See [semantics](../../docs/frozen-mesh-plans.md) and
[stage note](../../implementation-notes/M21-binding.md). M21 remains PARTIAL;
compatible boundary-member subdivision at load/section/geometry discontinuities is
the next substage. Native Windows crash root cause, actual Linux isolation and target
cloud acceptance retain their explicit unverified status. M22/M24 are not enabled.

Final checks: 1066 ordinary tests, 376 mesh/plane focused cases, 16 new real mesh-plan
cases and the final 100-case PostgreSQL regression passed (200 deselected; 2 browser
cases not collected). Static checks, installed source equality, 70 frontend tests,
5 API examples, local build and six installed isolated numerical replays passed.
The final successful database was stopped and its data removed; failed runs remain
retained. See [actual acceptance](acceptance.json).
