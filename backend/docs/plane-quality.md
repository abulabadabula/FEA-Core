# Portable plane data and independent checks

The portable commands below retain their offline meaning. Pure-plane production now
uses an explicit frozen execution wrapper and the same independent checker inside
shared normalization; see [production execution](plane-production.md). Mixed production
recovery remains pending. Historical offline receipts below retain their original scope.

The new explicit `allow_mixed` mode also verifies portable frame/truss + plane results;
see [mixed recovery and policy](plane-mixed-quality.md). Default pure-plane behavior
is retained. This setting alone does not authorize mixed production publication.

`fea plane-solve request.json` now adds a versioned `system` payload to its offline
result: real CSR stiffness, indexed compiled nodes and the pinned NumPy/SciPy versions.
Together with the existing DOF map, signed case vectors, raw integration-point fields
and request/revision/compiled hashes, this is portable UTF-8 JSON with finite float64
values. It contains no SciPy object, pickle, database connection or fabricated plan ID.

```powershell
.\.venv\Scripts\fea.exe plane-solve examples/plane-quality/q4-plane-stress.request.json > raw.json
.\.venv\Scripts\fea.exe plane-check examples/plane-quality/q4-plane-stress.request.json --result raw.json
```

`plane-check` accepts an optional `--settings policy.json`. It returns JSON and exit
0 for passed/warning numerical reports, exit 2 for failed reports or invalid inputs.
A failed numerical check retains its measured report and checksum. Input/schema/read
errors use the existing stable CLI error format. Request input is bounded to 10 MiB,
result input to 64 MiB and settings to 1 MiB; oversized files are rejected, not truncated.

## What is independently checked

The checker never calls the numerical engine or solves for a new displacement vector.
It compiles the supplied immutable offline request, checks exact request/hash/node/DOF/
case bindings, and reconstructs the discrete operators from its frozen geometry and
material. CST uses signed polygon area and explicit barycentric gradients. Q4 uses
explicit bilinear derivatives, the actual Jacobian and full 2×2 Gauss integration.
The constitutive matrices use direct plane-stress/plane-strain formulas, independently
of the solver's Lamé-parameter construction. No global dense matrix is formed.

Checks include:

- Independently assembled stiffness versus the supplied CSR matrix.
- Consistent nodal/body/edge loading, including thickness and selfweight density.
- Separate analytic polygon body-force and edge-centroid force/moment resultants.
- Free residuals, all reactions and prescribed boundary values against the rebuilt system.
- Discrete work/energy and independently integrated strain energy.
- Raw integration-point coordinates, natural locations, integration volumes, engineering
  strain, stress, epsilon_zz and sigma_zz, without smoothing or extrapolation.

Signed static case DAGs and repeated pattern terms are summed with a bounded expansion
budget. Nonzero prescribed displacements cannot be silently rescaled by combinations.
Unknown/missing/duplicate source mappings, wrong formulations and nonfinite data fail
closed. Coherently multiplying raw K, f, reactions and stress cannot pass simply because
the forged arrays agree with one another: the frozen physical model remains the reference.

The report reuses shared `QualityPolicy`, `QualityMetric` and `QualityReport`. Solver
residual/balance/condition diagnostics are not the acceptance criterion; the checker
computes its own measures and separately compares the reported discrete strain energy.

## Tolerances and scope

Global residual/reaction/force/moment/boundary/energy checks use the existing dimensional
absolute floors plus warning/failure relative limits in `QualityPolicy`. Point checks
use the worst point-local value of
`max(0, max_abs(observed-reference)-absolute_floor)/max(max_abs(reference),absolute_floor)`.
This dimensionless excess is compared with the shared relative thresholds. Stress's
default absolute floor is 1e-4 Pa (maximum configurable 1e-3 Pa); strain's is 1e-12
(maximum 1e-10). These floors are recorded in `PlaneCheckSettings`; low-signal accuracy
must be interpreted with the absolute floor, not as a universal relative guarantee.
Integration volumes and natural coordinates are checked relatively. Coordinate checks
account for the translation floor and float64 ULP scale at a large coordinate origin.

This substage checks **pure CST/Q4** plane stress/strain in an explicit offline request.
The existing solver can still emit mixed frame/plane nodal data, but independent mixed
recovery is rejected until the shared member/plane quality path is implemented. There
is no partial pass after dropping member contributions. Near-incompressible plane strain
nu>=0.49 and invalid/distorted Jacobians remain unsupported, as in the verified solver.
Limits remain 50,000 active DOFs, 32 requested signed RHSs, 100,000 integration-point
rows and 1,000,000 DOF×case rows, subject to compiler and CLI file limits.

A passed report means numerical consistency within its policy. It does not attest the
origin of a caller-supplied solver hash, authenticate a database revision, prove stiffness
stability, mesh convergence, absence of locking or design-code compliance. The explicit
`offline_plane_check` context and `publication_ready=false` remain. Server authorization,
production plan/attempt binding and Worker publication are separate required boundaries.
No production plane capability or certified ResultBundle is enabled by this command.

## Compatibility and evidence

Historical results lacking `system` remain readable and are never rewritten. The checker
returns `PLANE_SYSTEM_REQUIRED` for them; rerun their original request to obtain portable
data. It does not automatically re-solve. New result consumers must support the tagged
`fea-plane-system/1.0` extension; older strict readers should reject unknown fields.
Old request/revision/compiled hashes and numerical values remain compatible.

The 45 new tests include independent tension/body/shear references, distorted patches,
adversarial field and coherent-system corruption, immutable binding, no-engine-call checks,
JSON/CLI roundtrips, static combinations, legacy requests and mixed-model rejection.
Real PostgreSQL tests read an authorized frozen revision, compare HTTP compilation,
check serialized raw data, reject tampering and preserve source bytes and scope isolation.
See [examples](../examples/plane-quality/README.md) and [the substage note](../implementation-notes/M20-quality.md).
