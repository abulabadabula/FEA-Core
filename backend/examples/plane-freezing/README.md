# M20 revision-owned edge traction

These four synthetic SI canonical models put `edge_traction` in `model.loads`.
The same load is accepted by `compile-model` and the offline `plane-solve` entry point:

```powershell
.\.venv\Scripts\fea.exe compile-model examples/plane-freezing/q4-plane-stress.canonical.json --revision-id 00000000-0000-0000-0000-000000000014
.\.venv\Scripts\fea.exe plane-solve examples/plane-freezing/q4-plane-stress.request.json
```

Each is a 1 m square with E=200 GPa, nu=0.3 and thickness 0.1 m. Constant right-edge
traction is 1200 Pa, producing 120 N total X force. The independent right-corner UX
expectation is 6e-9 m for plane stress and 5.46e-9 m for plane strain; sigma_zz is
respectively 0 and 360 Pa. Both CST and Q4 are executed by the installed wheel's CLI.
These results are raw and unpublished. Production plane planning remains disabled.

Real PostgreSQL/HTTP tests additionally publish 1200/2400 Pa as distinct immutable
revisions, independently check 120/240 N, retain the original bytes/hash/solution,
enforce scoped compilation and require manage authority to move loaded geometry.
The acceptance receipt binds all four real revision observations and exact JUnit.

```powershell
.\.venv\Scripts\python.exe examples/plane-freezing/generate_evidence.py `
  --run-dir .pg-test/<completed-run> `
  --pytest-dir <that-run-pytest-temporary-root> `
  --runtime-python .venv-m20-installed/Scripts/python.exe
```

The generator requires successful full ordinary/real-DB/installation/Node receipts
and actual removal of only the stopped successful run's database data. Earlier
[offline-stage evidence](../plane/README.md) is preserved. The legacy extra-traction
request form remains supported, with hash and numeric compatibility checks; canonical
loads are preferred for saved revisions. See [load semantics](../../docs/plane-continuum.md)
and [test-data retention](../../docs/test-data-retention.md).
