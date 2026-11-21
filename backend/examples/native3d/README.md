# Native spatial frame replay

Reuse the SI [spatial cantilever](../canonical/frame3d-cantilever.json). No
`pynite` extra is needed. From `backend` in the existing Python 3.12 environment:

```powershell
.venv/Scripts/python.exe -m fea_backend.cli solve-model examples/canonical/frame3d-cantilever.json --engine native-3d --request examples/native3d/request.json --revision-id 00000000-0000-0000-0000-000000000024 --normalize
```

Independent values: `node:j UY = -0.005625 m`, `RZ = -0.0028125 rad`;
`node:i FY = +1000 N`, `MZ = +3000 N*m`. A normalized result must report
`quality="passed"`, engine `native-3d` and shared postprocessor `fea-post/1`.
Raw output (omit `--normalize` and use a request without postprocessing when
desired) is explicitly uncertified, identified by `fea-native3d-raw/1.0`.

For API/Worker use, add `native-3d` to **both** services' explicit
`FEA_SOLVER_ALLOWLIST`; the request's `allowed_engines` above ensures selection.
New installations support `fea init --solver native-3d`. Existing frozen Pynite
plans retain their pinned engine; create new native plans for the same revision.

See [formulation, signs, limits and migration](../../docs/native-3d.md) and
[implementation evidence](../../implementation-notes/M24.md). The JSON receipts
in this directory describe executed checks and do not authorize a production deployment.

To replay a non-editable installation (select its Python interpreter):

```powershell
.tools/native3d-installed/Scripts/python.exe -I scripts/replay_native3d.py
```

The script exercises the installed CLI and actual Windows isolation, compares the
installed package with the checkout, then writes `installed-replay.json`.
The [acceptance manifest](acceptance.json) includes 1542 ordinary tests (including
67 new native-3D checks), five real PostgreSQL tests and archived JUnit evidence.
