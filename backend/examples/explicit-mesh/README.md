# M21 explicit planar mesh evidence

This substage validates existing CST/Q4 elements and compatible frame/truss boundary
members. It records immutable revision/settings/code hashes, source/FE/render maps,
reverse node ownership, FE edges, actual DOFs and explicit quality formulas. Render
triangles remain separate from FE elements. Automatic generation, holes, embedded
members and automatic coordinate merging are unsupported.

Six `*.mesh-request.json` / `*.mesh-result.json` pairs are executed through an
isolated, non-editable installed `fea mesh-check` CLI. Their corresponding
`*.solve-request.json` / `*.solve-result.json` pairs execute the installed M20
`plane-solve` with the mesh's exact compiler settings and check equal compiled hashes
and analytical stress values. These CLI samples do not publish database artifacts.

The acceptance generator separately requires successful actual PostgreSQL receipts
and four authenticated SDK/ASGI observations: pure CST stress, pure Q4 strain,
CST/frame stress and Q4/truss strain. These publish/download private mesh inputs,
run the installed Worker, and verify numerical source mapping. The plan receives
compiler settings explicitly; it **does not consume a mesh artifact reference**.

The generated `acceptance.json` binds successful test receipts, the failed initial
regressions, actual installation checks, source/test hashes and these CLI samples.
The database run is a selected integration regression, not the complete database,
TCP/SDK or browser suite. Failed initial database data and receipts are retained;
only the harness's fresh, stopped, successful cluster data is removed.

To reproduce after running the corresponding ordinary, selected PostgreSQL, static,
installation and frontend checks:

```powershell
.\.venv\Scripts\python.exe examples/explicit-mesh/generate_evidence.py `
  --runtime-python .venv-m20-installed/Scripts/python.exe `
  --run-dir .pg-test/<successful-run> `
  --pytest-dir <that-run-pytest-temp-directory>
```

M21 remains PARTIAL. Simple-region generation, generated-node interpolation/source
mapping and frozen plan mesh-artifact selection are the next M21 work. M22 is not
started; user-owned 3D integration stays deferred, with PyniteFEA 3.2.0 unchanged.
See [semantics](../../docs/explicit-mesh.md) and [stage note](../../implementation-notes/M21.md).

Final local checks: 998 ordinary tests (including 43 mesh tests), 48 selected real
PostgreSQL cases (including 8 mesh cases; 230 deselected), 70 frontend tests and
5 API examples passed, with zero failures/errors/skips. Windows/Linux-target strict
mypy, Ruff, offline base/full installations and the local frontend build passed.
The successful database cluster was stopped and its data removed by the harness.
