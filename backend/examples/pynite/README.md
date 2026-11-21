# Real Pynite spatial examples

Run from `backend/` with Python 3.12 and `uv sync --locked --extra pynite`.

```powershell
uv run --no-sync fea solve-model examples/canonical/frame3d-cantilever.json --engine pynite-3d --request examples/plans/pynite-raw-request.json --revision-id 00000000-0000-0000-0000-00000000000a
uv run --no-sync fea solve-model examples/canonical/frame3d-rotated.json --engine pynite-3d --request examples/plans/pynite-raw-request.json --revision-id 00000000-0000-0000-0000-00000000000a
uv run --no-sync fea solve-model examples/canonical/frame3d-released-udl.json --engine pynite-3d --request examples/plans/pynite-raw-request.json --revision-id 00000000-0000-0000-0000-00000000000a
uv run --no-sync python examples/pynite/solve_cantilever.py
uv run --no-sync python examples/pynite/generate_evidence.py
```

All are synthetic SI models, not customer engineering data. E=200 GPa, nu=0.3,
A=0.01 m², Iy=4e-6 m⁴, Iz=8e-6 m⁴, J=1e-5 m⁴, L=3 m. The base cantilever tip
load Fy=-1000 N gives Uy=-0.005625 m and tip rotation RZ=-0.0028125 rad;
support Fy=1000 N and Mz=3000 N*m. Iy differs from Iz deliberately.

`analytic-acceptance.json` is actual output of the installed-engine startup acceptance
suite: 32 observations, independent expected values, tolerances, errors, adapter and upstream
source hashes, and quality_certified=false. It checks axial extension, circular torsion,
orthogonal bending/rotation/reactions, rotated asymmetric section, released RY/RZ UDL
fields, a meaningful RX release load-path change, selfweight patterns/combination factors,
sequential model isolation and split-member UDL stiffness/load transfer. The numerical
tests additionally check six independent actions, multiple spatial directions/rotations,
1/2/4/8 explicit subdivisions, equivalent physical/explicit meshes and failure boundaries.

`cantilever.raw.json` is actual portable raw output, tied to fixed synthetic revision/attempt
UUIDs and a generated plan UUID/hash. Regeneration creates a new plan UUID. Do not copy
the evidence hash from an earlier source revision when changing adapter code.

`frame3d-mechanism.json` is structurally complete and compiles, but its released root
leaves a bending mechanism. The same CLI command with this source must exit 2 with
NUMERICAL_INSTABILITY; it must not repair the model or publish a result. Missing J/nu,
unverified features and split-without-opt-in rejection are covered in tests.

The raw schema preserves upstream section signs and distinguishes joint DOFs from
released internal end slopes. See [mapping and limits](../../docs/pynite-3d.md). None of
these outputs are an M11 quality certificate or a persisted production result.
