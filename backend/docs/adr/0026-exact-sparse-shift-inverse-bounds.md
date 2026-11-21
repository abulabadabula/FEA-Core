# Exact sparse shift residual and bounded inverse-norm refinement

2026-11-08 · R13-S15 · bounded numerical reference improvement.

The16/32-station planar cantilevers have genuine massless rotations. Their sparse
eigenpairs pass physical checks and independent point-load flexibility/slope
oracles, but the sparse inertia reference previously refused their first shifted
systems. Neither eigenvalue brackets nor tolerances are widened here.

## Stored-system argument

Let K and M denote the stored binary symmetric reduced matrices, S the stored
positive binary diagonal scale, and s the stored binary shift. Let A/B be the
floating computations SKS/SMS, H the floating sparse computation A−sB, and
F=L D Lᵀ the exact matrix represented by the stored binary factors. The reference already computes
an upward bound on the exact infinity norm of H−F using rational arithmetic.

The new shift helper computes ||S(K−sM)S−H||∞ exactly from binary rational entries,
one sparse row at a time, then rounds the final norm upward. It replaces the
global4u(||A||∞+|s| ||B||∞) formation allowance. Entries that are unchanged or
cancel exactly contribute their actual stored-system defect. Both diagonal
normalization and shift formation rounding are included; an identity scale can
also be used. FE assembly/reduction errors before the stored K/M are outside this
helper, and it is not a whole-reference formal certificate.

The existing factor comparison bound remains the first inverse estimate. It uses
absolute triangular comparisons, which can greatly overestimate the inverse
after sign cancellations. If its gap is unresolved, the new helper solves
L y=e_j, D z=y, Lᵀ x=z exactly for each unit column e_j. Stored unit-triangular
and symmetric nonsingular1/2-block factors are interpreted as exact binary
rationals. The largest exact absolute column sum of F⁻¹ is its1-norm; symmetry
makes it the infinity norm too. The result is rounded upward by exact comparison
against that rational value. Only one working column is stored; no full inverse,
dense FE matrix or eigensolver is formed.

For symmetric F, ||F⁻¹||₂<=||F⁻¹||∞, so the reciprocal of the upward norm bounds
its distance from singularity from below. The refined reciprocal is rounded
downward. If the existing inflated reconstruction-plus-formation error is smaller
than that lower separation, F+t(S(K−sM)S−F) stays nonsingular for0<=t<=1. Thus the
target shifted system has the same inertia as the stored factor. An unresolved
gap still refuses. Factor ordering, pivot rules, shift locations, rank assumptions,
reported eigenpairs and physical quality checks remain unchanged.

The exact target and factor are symmetric even if intermediate rounded matrices
are slightly asymmetric. The infinity-norm triangle bound on their difference
therefore also bounds its spectral norm. Positive exact diagonal congruence
preserves the inertia of K−sM.

## Bounds on work and storage

Exact shift work is prechecked with6*(nnz(K)+nnz(M)+nnz(H))+3n<=1000000.
Canonical finite sparse entries and1<=n<=1200 are required. One row dictionary is
retained at a time; binary float products have fixed finite exponent ranges.

Exact inverse refinement requires factor entries<=200000, a precheck
n*(4*nnz(L)+8*nnz(D)+4n)<=1000000, and a counted cap of1000000 checked arithmetic
results. Numerators and denominators are each limited to16384bits after arithmetic
operations. At most a single length-n rational column, sparse row/column factor
views and small block inverses are retained. Cancellation is polled per column,
triangular row and block. Budget, invalid/singular-factor, overflow or rounding
failure refuses; no approximate rescue or changed acceptance tolerance follows.

These caps bound estimates and integer sizes, not a constant-cost operation count,
hard allocator limit or SLA. Fraction arithmetic is standard library. Existing
actual Worker wall/CPU/memory/output isolation remains mandatory. The prior cheap
comparison path is retained when its gap is already positive.

## Validation and scope

Independent small dense rational Gauss–Jordan elimination validates the exact
factor norm, including an indefinite2×2 block and triangular sign cancellations.
An independent entrywise rational oracle validates shift residuals, exact zero,
mixed sparsity, cancellation and underflow. Tests forbid numerical inverse/eigen
oracles and full sparse-to-dense conversion inside the norm helper, and exercise
work/integer-size limits, interior cancellation and unresolved shifts.

Actual8/16/32-station bending quality, prior coupled/repeated/axial references and
parent publication binding remain required. Installed source and resource evidence
belongs to the S15 acceptance receipt. General dependent mass,64-station bending
admission, dense-fill engineering scale and other platforms are not qualified by
this change. No dependency, public contract, UI control or resource increase.

## Executed S15 evidence

Final963 affected native checks, typing302/Ruff, fresh source302 installed audit and five actual Worker cases pass.16/32 bending now uses sparse inertia;64 admission still refuses, prior480 axial publication remains within unchanged60s/512MiB. Whole-reference formal and general engineering/platform qualification remain open. See [R13 scope](../../../plans/native-completion-2026-11-01/implementation-notes/R13.md) and [acceptance](../../examples/native-completion/R13/S15/acceptance.json).
