# M20 portable plane checks

Six explicit synthetic requests/results/check reports cover CST/Q4 tension in both
plane assumptions and body force. Run `fea plane-solve <name>.request.json`, then
`fea plane-check <name>.request.json --result <name>.result.json`.

Tension expectations are independently 120 N resultant, UX=6e-9 m (plane stress) or
5.46e-9 m (plane strain), and sigma_zz=0 or 360 Pa. Body force totals 200 N; coarse
body examples demonstrate loading/consistency, while existing mesh tests verify convergence.
Results now contain versioned CSR/node data. A passed check remains offline and unpublished.

`q4-coherent-forgery.result.json` deliberately doubles K/f/reactions/stress and the
reported discrete energy. Checking it against the original tension request returns
exit 2 and a failed report, even though the forged system's arrays agree internally.
This is a labeled rejection example, not a valid result.

The generator runs both commands using the installed wheel and requires executed
802-test ordinary, 27-selected-test real PostgreSQL, install and Node receipts:

```powershell
.\.venv\Scripts\python.exe examples/plane-quality/generate_evidence.py `
  --run-dir .pg-test/<completed-quality-run> `
  --pytest-dir <that-run-pytest-temporary-root> `
  --runtime-python .venv-m20-installed/Scripts/python.exe
```

The database selection covers new authorized frozen-revision quality, prior plane loads,
all Worker publication/fault tests and concurrent-owner handling. 220 cases were explicitly
deselected, and browser tests were not repeated. The previous full 245-case run remains
in [frozen-load evidence](../plane-freezing/README.md); these are separate test scopes.
Successful run database data is removed after shutdown while JUnit/logs remain.

See [quality semantics and limits](../../docs/plane-quality.md). Mixed-member quality,
production plane plan/attempt binding, ResultBundle and Worker publication remain pending.
Historical requests/results/receipts are never overwritten by this generator.
