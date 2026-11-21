R13-S15 update (2026-11-08): sparse inertia now verifies the16/32-station massless bending-rotation fixtures. Exact sparse diagonal-congruence/shift residuals and bounded exact columnwise factor-inverse norms tighten uncertainty without widening brackets, tolerances or resource limits; no dense inverse/eigensolver fallback. Final963 affected native tests, typing302/Ruff, fresh source302 installed audit/unchanged34 versions and five actual installed-Worker PG cases pass, including prior480-coordinate success.64-station bending admission still refuses. UI/schemas/locks unchanged; R13 remains PARTIAL for broader admission/mass/scale/platform qualification. See [scope/evidence](../../plans/native-completion-2026-11-01/implementation-notes/R13.md).

# Bounded cantilever bending and massless rotations (R13-S14)

The fixture is a uniform Euler–Bernoulli cantilever of length3m and EI=1.6e6N·m²,
split into N straight members. Each of N free stations has explicit translational
mass240000/N kg; element self mass is off. The root has all six DOFs restrained.
Other stations restrain UX, UZ, RX and RY, leaving global UY and RZ free. Thus the
reduced system has2N DOFs, N finite modes and N genuinely massless rotations.
These are explicit fixture supports, not restraints added to user models. This
qualifies planar bending motion only, not arbitrary spatial frames or general MPC
mass nullspaces.

## Independent expected values

For a unit transverse force at x_j, the bending moment at coordinate s is
M_j(s)=(x_j−s) for s<x_j, zero otherwise. The point-force flexibility is therefore

G_ij = integral_0^min(x_i,x_j) (x_i−s)(x_j−s)/EI ds
     = min(x_i,x_j)² [3max(x_i,x_j)−min(x_i,x_j)]/(6EI).

Differentiate with respect to the observation position x_i to obtain the slope:
S_ij=x_i(2x_j−x_i)/(2EI) for x_i<=x_j, and x_j²/(2EI) otherwise.
With m=240000/N, eigenvectors of mG have eigenvalues1/lambda and give station
translations u. Rotations follow theta=S(m lambda u). The test oracle uses only
these integrated continuum point-load kernels and a small dense eigensystem; it
does not assemble FE stiffness, statically condense production matrices or call
another FE engine. The piecewise cubic field is exact between point forces for
this uniform Euler–Bernoulli structure.

Normalize the largest translation to+1, then compare every UY and RZ value and
every restrained component. Modal mass is m sum(u²), participation is
sum(u)/sum(u²), and effective mass is m[sum(u)]²/sum(u²). Accessible UY mass is
240000kg; constrained excitation directions have no accessible mass. Relative
eigenvalue and normalized shape/rotation comparisons retain1e-8 thresholds.

## Verification representation

Sparse FE matrix-vector multiplication and dense BLAS multiplication can round
strongly cancelling bending forces differently. The existing1e-12 absolute check
on agreement with the reported residual exposed differences of2.92e-12 and
7.57e-12 for16/32 stations, although the independently recomputed physical
residuals passed their unchanged1e-8 threshold.

The quality checker now retains independently reassembled sparse matrices for
physical residual checks when the selected solver is sparse. An explicitly
selected dense spectral reference receives separate dense matrix copies. Dense
solver verification retains its previous dense representation. No reported
residual is copied into the independent calculation; scientific thresholds,
reference eigenvalues, rank rules, eigenvectors and acceptance requirements are
unchanged. The full quality gate and hostile-output tests remain mandatory.

## Scope and refusals

Initial probes show that solving alone is insufficient to establish publication:
the sparse inertia reference resolves4/8 stations but refuses16/32 with
MODAL_SPARSE_REFERENCE_UNRESOLVED. The64-station fixture is refused earlier with
SPARSE_ADMISSION_UNRESOLVED. Those outcomes remain explicit negative cases.
The16/32-station success profiles explicitly select dense_spectral/1 alongside
the sparse solver; there is no automatic verifier or solver fallback.

Final tests, installed Worker measurements, source identity and publication
outcomes belong to the [R13 implementation note](../../plans/native-completion-2026-11-01/implementation-notes/R13.md)
and stage-local S14 receipts. No general engineering-scale, Linux/cloud or
whole-reference formal certification follows from this bounded fixture.
