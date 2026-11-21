# M20 offline plane continuum

This document describes the offline CST/Q4 entry point and its physical formulation.
The separate opt-in `native-plane-2d` adapter now connects pure-plane models to frozen
production plans, shared results and the isolated Worker. See
[production scope and acceptance](plane-production.md). Mixed production recovery remains pending.

From `backend/`, with the locked Python 3.12 environment installed:

```powershell
.\.venv\Scripts\fea.exe plane-solve examples/plane-freezing/q4-plane-stress.request.json
.\.venv\Scripts\fea.exe plane-solve examples/plane/cst-body-force.request.json
```

The single input is a `PlaneSolveRequest`: canonical SI model, explicit revision UUID,
compiler settings, optional requested case IDs, and a separate `edge_tractions` collection.
No database, account, job or network is required. Output is `offline_plane_raw`;
`quality_certified=false` and `publication_ready=false`. Existing numerical residual,
force/moment balance and discrete energy checks must pass before this output is returned.

New results also carry portable CSR/node data for a separate `fea plane-check` command.
This checker independently rebuilds pure plane operators and loads rather than relying
on the solver's reported success. See [quality scope and policy](plane-quality.md).
Historical results stay readable; missing-system results require an explicit new solve
before this independent check. Neither command enables production plane publication.

## Formulation

Each plane node has UX/UY. CST uses linear triangular shape functions and one centroid
point, with area weight 1/2 on its reference triangle. Q4 uses bilinear isoparametric
shape functions and full 2×2 Gauss integration at ±1/√3. In both cases,
`K = integral(t B.T D B dA)` and strain is `[exx, eyy, gamma_xy]`, where gamma is
engineering shear strain. The constitutive shear entry is `mu = E/(2(1+nu))`.
The normal entries are `D11=D22=lambda+2mu`, `D12=D21=lambda`, with
`lambda=E*nu/(1-nu²)` for plane stress and
`lambda=E*nu/((1+nu)*(1-2nu))` for plane strain.

Shape derivatives are transformed with the actual geometry Jacobian. Geometry is
translated to its first vertex for these calculations. Nodes must be counterclockwise;
negative determinants are rejected, never replaced with their absolute values. Q4
determinants are checked at all four corners and Gauss points, catching concave/folded
cells. Singular or severely distorted mappings with Jacobian condition above 1e6 fail;
condition above 10 produces a warning. These are numerical admissibility thresholds,
not a mesh-quality certification. The compiler's explicit geometry tolerances also apply.

E, nu and positive thickness must be supplied. Missing material parameters are not guessed.
Plane stress has sigma_zz=0 and epsilon_zz=-nu*(sigma_xx+sigma_yy)/E.
Plane strain has epsilon_zz=0 and sigma_zz=nu*(sigma_xx+sigma_yy).

The CST formulation and its constant-strain limitation follow the
[University of Alberta triangular-element derivation](https://engcourses-uofa.ca/books/introduction-to-solid-mechanics/finite-element-analysis/two-dimensional-solid-elements/triangular-elements/).
The [Alberta Q4 derivation](https://engcourses-uofa.ca/books/introduction-to-solid-mechanics/finite-element-analysis/two-dimensional-solid-elements/quadrilateral-elements/)
discusses parasitic shear in bending. The
[plane isotropic constitutive laws](https://engcourses-uofa.ca/books/introduction-to-solid-mechanics/constitutive-laws/linear-elastic-materials/plane-isotropic-linear-elastic-materials-constitutive-laws/)
give the two material assumptions. As a separate implementation reference,
[OpenSees Quad](https://opensees.github.io/OpenSeesDocumentation/user/manual/model/elements/Quad.html)
also distinguishes counterclockwise topology, explicit thickness, consistent loading
and integration-point material results. This implementation does not call OpenSees.

## Loading and results

Canonical `body_force` is a constant global XY vector in **N/m³**. Consistent nodal
loads integrate `N.T * b * t * det(J)`; self weight supplies density×explicit gravity×
pattern multiplier as the same body-force density. Do not multiply by thickness in
the input. Nonzero Z body force and local body-force coordinates are unsupported.

The preferred revision-owned load is `EdgeTractionLoad.kind=edge_traction`, inside
canonical `model.loads`. It records `target_id`, zero-based `edge`, `pattern_id`,
`coordinate_system=global` and a three-component `value` vector in Pa, with Z=0:

```json
{"id":"traction:right","kind":"edge_traction","pattern_id":"pattern:1","target_id":"cell:0","edge":1,"coordinate_system":"global","value":[1200,0,0]}
```

Saving/publishing this canonical model freezes all these fields in its revision;
compilation retains the source ID and original edge index. Changing its magnitude,
edge, target or pattern changes both revision and compiled hash. Pure plane DOFs
remain UX/UY. Bad references, a triangle's fourth edge and nonzero Z receive precise
load pointers. Publication/compilation do not enable production plane analysis.
Moving a loaded element's geometry requires the protected load-edit authority because
the integrated load depends on its geometry. Old canonical payloads and compiled-load
JSON remain readable without an added `edge:null`; older readers that do not know
this new kind must reject it explicitly instead of dropping it. There is no database
DDL migration or reinterpretation of older body/surface traction kinds.

The first substage's separate `EdgeTraction.kind=edge_traction` remains supported in
the offline request's `edge_tractions` collection for compatibility. It uses
`element_id` and two-component `traction`; its meaning is constant signed global XY surface
traction in **Pa=N/m²**, on edge `i` from connectivity node i to `(i+1)%node_count`.
Edge numbers are zero-based and retained from the original counterclockwise node list.
The equivalent nodal force is `traction * thickness * edge_length / 2` at each end.
An explicit traction is a vector; no pressure/normal direction or engineering value is
inferred. Distinct load IDs may intentionally add on one edge. Pattern factors and
linear combinations apply to body forces, tractions and nodal loads in the same RHS.
For these legacy separate tractions, the complete request hash includes their edge
indices and values, while the canonical revision hash alone does not. Prefer the
revision-owned form for saved models. Duplicate IDs between canonical and separate
loads are rejected; distinct IDs intentionally sum. Production plans use canonical
revision-owned loads and never accept the legacy separate offline traction list.

Output contains node/DOF mapping, each RHS's displacements/applied forces/reactions,
raw diagnostics and every plane element's original integration-point coordinates,
integration volume, strain, stress, epsilon_zz and sigma_zz. Stress units are Pa;
strain is dimensionless. The basis is global XY and `smoothed=false`. There is no
nodal extrapolation, averaging, contour smoothing or code-design assessment. Request,
compiled-model, revision and implementation hashes identify the actual calculation.

The sparse native assembly and scaled LU are shared with existing frames/trusses.
Mixed models share translations; only connected frame nodes gain RZ. A membrane
does not restrain a frame's rotation. Real mechanisms fail the existing stability
checks. This is not a rigid frame-to-continuum connection; that requires M22.
Mixed offline output now exports plane fields, global nodal values and complete
NativeMemberResult recovery. Explicit `allow_mixed` checking independently verifies
both contributions; see [mixed quality](plane-mixed-quality.md). This offline extension
does not enable mixed production publication or rigid membrane/frame joints.

## Limits and evidence

Only small-strain, static, linear isotropic elasticity and constant element/edge
loads are supported. There is no plate bending, shell, plasticity or reduced-integration
stabilization. Displacement CST/Q4 can lock: refine the mesh and independently assess
convergence. Plane-strain nu>=0.45 warns about volumetric locking; nu>=0.49 is rejected
until an appropriate formulation is verified. These implementation cutoffs do not
assert accuracy below the cutoff. Q4 full integration removes hourglass modes but
does not cure shear/volumetric locking.

The existing native bound is 50,000 active DOFs and 32 requested RHSs, subject to
compiler/input limits. Offline output additionally permits at most 100,000 integration
point rows and 1,000,000 DOF×case rows; large-result streaming is not implemented here.
The CLI input is capped at 10 MiB. This command runs in its caller's process; production
resource supervision uses the separate opt-in adapter and existing isolated Worker path.

The first substage's 46 M20 tests use independent affine patches, rigid translations/rotation, an exact
unit-triangle matrix, pure tension/shear boundary loads, thickness/E scaling, polygon
force and moment integrals, prescribed boundaries with a free distorted interior node,
plane stress/strain sigma_zz, real mixed mechanisms and the nonaffine exact body-force
solution `u_x=b/E*(x-x²/2)`. Meshes 2/4/8 verify stress L2 and boundary midpoint
displacement-error reduction. The CST L2 calculation includes analytical within-cell
variance instead of treating a centroid sample as an exact error integral. This is a
bounded acceptance suite, not proof of all geometries or engineering problems.
The frozen-load substage adds 31 tests for revision/hash/compiled-load/CLI compatibility
and protected geometry, plus real PostgreSQL/HTTP immutable revision and authorization checks.

See [revision-owned examples](../examples/plane-freezing/README.md),
[first-substage examples](../examples/plane/README.md), [M20 note](../implementation-notes/M20.md)
and the [development log](../development-log.md) for executed results and remaining work.
