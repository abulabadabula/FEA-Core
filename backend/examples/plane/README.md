# M20 offline plane examples

Run `fea plane-solve <name>.request.json` from the backend directory. Six explicit
synthetic SI requests/results cover CST/Q4 plane stress, plane strain, and body force.
Each tension specimen is a 1 m square, thickness 0.1 m, E=200 GPa, nu=0.3, with
1200 Pa global X traction on its right edge. Total force is 120 N. Expected right UX
is 6e-9 m for plane stress and 5.46e-9 m for plane strain; sigma_zz is respectively
0 and 360 Pa. These are independent elasticity expectations, checked during generation.

The body-force specimens use nu=0, density=1000 kg/m³ and explicit gravity=(2,0,0)
m/s², so total X body force is 200 N. The coarse examples demonstrate consistent
loading/balance; the separate 2/4/8 numerical tests assess mesh convergence.

The generator executes the **installed wheel's CLI** for all six results. It also
requires successful full ordinary/real-PostgreSQL JUnit and installed smoke receipts:

```powershell
.\.venv\Scripts\python.exe examples/plane/generate_evidence.py `
  --run-dir .pg-test/<completed-M20-run> `
  --runtime-python .venv-m20-installed/Scripts/python.exe
```

`acceptance.json` binds actual source/implementation hashes, JUnit and dependency lock,
installation source equality, isolated real-DB shutdown and the numerical observations.
Earlier M17/M18/M19/M36 evidence stays untouched. Numerical equality should be checked
within stated tolerances; floating point results and implementation hashes can differ
after future source changes.

All plane output is **offline raw**, unsmoothed and unpublished. Production plane
plan/Worker/result certification is not enabled. Full scope and formulation limits:
[plane-continuum.md](../../docs/plane-continuum.md).
