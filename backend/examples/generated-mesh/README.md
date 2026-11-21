# Executed M21 structured rectangle examples

Six installed CLI cases generate CST/Q4 in plane stress/strain, including finer
target sizes. Each `*.mesh-request.json` produces a typed `*.mesh-result.json` through
the isolated non-editable installed `mesh-check` command. A separate `*.solve-request.json`
uses the embedded generated canonical model and exact compiler settings. The installed
`plane-solve` and independent `plane-check` produce `*.solve-result.json` and `*.quality.json`.

These synthetic references explicitly apply balanced opposite edge tractions of
1200 Pa and the stated point supports. Uniform stress is the analytical solution.
Generated nodes remain independent FE nodes, with no invented edge supports or
coarse-field displacement constraints. The mesh hash refers to original geometry;
the numerical revision hash refers to its generated canonical input.

Database evidence is separate from these CLI samples. Four real SDK/ASGI cases
publish/download private generated mesh inputs, reject foreign tenant access,
explicitly save each generated canonical input as a new revision, and execute an
installed Worker on that ordinary frozen plan. Result mappings return to original
geometry. The planner does not directly consume mesh artifacts in this substage.

The acceptance generator requires final successful ordinary/focused/scoped PostgreSQL
receipts and actual install/static/frontend/build checks. It also preserves the initial
test expectation failures and the incomplete Windows native-crash run. Failed database
data is retained; only fresh, successfully stopped harness data is removed.

```powershell
.\.venv\Scripts\python.exe examples/generated-mesh/generate_evidence.py `
  --runtime-python .venv-m20-installed/Scripts/python.exe `
  --run-dir .pg-test/<final-successful-run> `
  --early-run-dir .pg-test/<successful-six-case-run> `
  --pytest-dir <final-run-pytest-temp-directory>
```

See [semantics](../../docs/generated-mesh.md) and [stage note](../../implementation-notes/M21-generation.md).
M21 remains PARTIAL: frozen mesh-artifact plans and compatible boundary-member
subdivision remain next work. Arbitrary CAD/holes, M22 and user-owned 3D integration
are not enabled by these examples.

Final local acceptance: 1041 ordinary tests (43 new generation cases), 86 mesh
focused tests, 54 selected real PostgreSQL cases (6 new generation cases; 230
deselected), 70 frontend and 5 actual API-example tests passed with no failures,
errors or skips. The complete database/TCP/SDK/browser suites were not rerun.
The initial Windows native access violation did not recur in the subsequent
successful six-case and 54-case runs; its root cause remains unconfirmed and its
failed data/logs are retained. See [actual receipt](acceptance.json).
