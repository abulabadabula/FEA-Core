# Unified M21 acceptance

`acceptance.json` is produced only after current ordinary tests and the complete
mesh-focused PostgreSQL and publication concurrency suites pass, with installed application sources equal
to the workspace. Its requirement matrix identifies the actual named tests for
simple domains, geometry/quality rejection, compatible boundaries, source/FE/render
mapping, deterministic frozen inputs and independent mesh refinement. An external
mesher is not used, so that optional step is recorded as not applicable.

The generator executes 28 direct offline analytical replays: all supported
explicit/rectangle/boundary profiles, CST/Q4, plane stress/strain, and each supported
frame/truss mixture. A balanced affine reference checks 1200 Pa axial plane stress,
zero transverse/shear stress, 360 Pa sigma_zz in plane strain, and 12 N (10.92 N for
plane strain) axial member force. Each replay saves its request, typed mesh and raw
result; these direct replays do not claim database publication or process isolation.
Existing refinement and Euler–Bernoulli tests supply separate discretization and
beam-mechanics references in the requirement matrix.

The bundle also retains actual successful database observations: six original
source/mesh/plan contexts and observations, four boundary-member installed Worker
query/envelope cases, and six extreme finite-coordinate rejection cases. The latter
exercise HTTP and SDK capability discovery, normal quality diagnostics, unchanged
source revisions, foreign-tenant rejection and zero reserved artifacts. JUnit and
runner receipts are copied alongside them. The database Worker cases use the real
installed Windows process isolation; they are separate from direct offline replays.

Regenerate after the current checks:

```powershell
.\.venv\Scripts\python.exe examples/mesh-acceptance/generate_evidence.py `
  --pg-run-dir .pg-test/<successful-68-case-run> `
  --pytest-dir <that-run-pytest-temp-directory> `
  --runtime-python .venv-m20-installed/Scripts/python.exe
```

Large JSON decimal numbers can be expanded by JSONB into integers. Publication now
compares this numeric projection by decimal value and JSON type identity, while
retaining its independent original-byte, source-profile, ETag, branch/base and
permission checks. The 28 existing publication tests and eight new numeric/type
contract cases are included in the final requirement matrix. The first six new
database checks exposed this mismatch before reaching meshing; their failed data
and receipts are retained.

This bounded 2D scope does not enable holes, arbitrary CAD, embedded members, MPC,
3D shell meshing, actual Linux isolation or target cloud deployments. It does not
claim a rerun of the full database, TCP or browser suites, and does not resolve the
historical native Windows crash root cause. Pynite's engine and all numerical
kernels remain unchanged. See [profile semantics](../../docs/mesh-profiles.md).
