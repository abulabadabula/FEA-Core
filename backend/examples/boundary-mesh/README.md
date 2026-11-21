# Generated boundary members

`request.json` and `mesh.json` are a reproducible synthetic balanced axial patch:
one square plane region, one boundary beam and an original intermediate node at
0.3 m. The source geometry remains coarse. Generation inserts the station into
the plane mesh and beam chain and records their source/FE/render lineage.

The `boundary-observed-*.json` files come from actual PostgreSQL SDK/ASGI tests
executing the non-editable installed Worker under Windows process isolation.
They record frozen plans, signed member queries/envelopes, process measurements,
source revision preservation and tenant rejection. They contain synthetic data
and no credentials. `acceptance.json` binds the successful test receipts and source
hashes. These tests do not claim independent TCP/browser or actual Linux coverage.

Regenerate only after successful ordinary and full real mesh-plan runs:

```powershell
.\.venv\Scripts\python.exe examples/boundary-mesh/generate_evidence.py `
  --pg-run-dir .pg-test/<successful-run> `
  --pytest-dir <that-run-pytest-temp-directory> `
  --runtime-python .venv-m20-installed/Scripts/python.exe
```

See [semantics](../../docs/boundary-mesh.md) and
[stage note](../../implementation-notes/M21-boundary.md). Prior stage receipts
under `mesh-plans`, `generated-mesh` and `explicit-mesh` remain historical evidence
for their original source pins; a current mesh must be republished for the current
implementation pin.
