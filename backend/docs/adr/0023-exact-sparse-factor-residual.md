# Exact sparse stored-factor residual for independent inertia (R13-S11)

## Decision and observed problem

Keep the independent symmetric block factorization, shifted inertia counts, eigenvalue brackets, numerical acceptance tolerances and all public resource budgets. Replace only its floating reconstruction-error estimate with an exact sparse residual of the stored binary factors. Default modal verification stays dense; this is part of the explicitly selected experimental sparse reference.

S10's480-coordinate axial chain refused because a global maximum-row rounding allowance dominated the first shifted eigenvalue's separation from zero. An S11 componentwise sparse dot-count trial reduced the bound but still refused: normalized error about1.490e-14 exceeded separation about1.050e-14. Its57-test pass and source/diagnostic trial are retained. It is not shipped as a fallback.

The conventional componentwise product-error framework is described in primary [Cornell matrix-computation notes](https://www.cs.cornell.edu/courses/cs6210/2025fa/lec/2025-09-10.html). Here, even a conventional count-sensitive bound remains too conservative. Instead of increasing brackets or allowed error, the implementation removes reconstruction-rounding uncertainty by computing the residual exactly.

## Arithmetic and bound

For the canonical stored finite binary float matrices H,L,D, every value is an exact dyadic rational. Python's standard-library [Fraction(float) documentation](https://docs.python.org/3.12/library/fractions.html) specifies preservation of the exact float value; decimal approximations and `limit_denominator` are not used.

Initialize sparse row dictionaries with H. For every stored nonzero D[a,b], and every i in column a of L and j in column b of L, subtract exactly L[i,a]*D[a,b]*L[j,b]. This computes R=H−LDLᵀ using rational integer arithmetic. Zero entries are removed exactly. It handles scalar/2×2 pivots, cancellation, subnormal factors and nonsymmetric intermediate residuals without a dense matrix or eigensolver.

Compute r=max_i sum_j abs(R[i,j]) exactly. Convert r to float; compare that binary float back against exact r. If below r, move upward by one representable float and compare again; refuse if the upper-bound postcondition is not met or conversion overflows. Therefore the returned finite bound is at least the exact infinity norm for these stored factors, including values smaller than the minimum subnormal. This bounds the stored-factor residual only. It is not a formal certification of the complete factorization/inertia/rank procedure.

The existing formation/normalization allowance remains separate. The reference uses (residual_bound + formation_allowance)/(1−gamma(n+8)) before subtracting it from the existing comparison-solve separation bound. No multiplier is chosen from the expected eigenvalue, and no selected-solver output supplies the residual. The approximate block inverse/comparison solves and formation allowances remain numerical assumptions requiring broader analysis; the overall reference is still experimental and not a machine-checked interval certificate.

## Work, storage and cancellation

The existing reconstruction precheck2*sum(column_nnz²)≤1000000 is retained. The exact helper additionally refuses when H.nnz+L.nnz+D.nnz+4*sum_(D[a,b] nonzero)(column_nnz[a]*column_nnz[b]) exceeds1000000. Residual dictionaries have at most200000 slots, checked during updates. Factor-storage limits are unchanged. These are bounded work estimates/entry counts, not bit-operation or hard allocator guarantees; rational arithmetic has a higher per-operation cost, so actual Worker CPU/wall/memory caps remain necessary.

Cancellation is checked for each D corner and each contributing L row. No full dense matrix conversion, external FE solver, new package/dependency, alternative result path, or automatic fallback is introduced. New app bytes change the runtime fingerprint even for default dense plans: old installed wheels must not execute new plans. Rebuild and audit before installed Worker qualification.

## Independent checks and qualification

Small tests use a separate dense rowwise rational four-index calculation to verify the returned sparse bound and its upward rounding. Cases include2×2 indefinite D, opposite-sign large factors, scale changes, underflow, exact zero, counted-budget refusal and cancellation. A deliberately unresolved shifted eigenvalue must still refuse. The480-coordinate analytic-chain test checks ordered enclosures, full finite rank and accessible mass; complete-gate/hostile-parent regressions remain required.

Final source301 strict typing/Ruff,59 focused checks,919 affected native checks (one historical comparison excluded), new source301 noneditable wheel audit and three real PG strict480 success/cancellation/wall-deadline checks pass. Exact installed reference probes resolve both coordinate orderings. Commands, bounds, measured resources and retained trials are in [S11 evidence](../../examples/native-completion/R13/S11). A small analytic reference result alone does not qualify real Worker execution, arbitrary matrix sizes/topologies, general dependent mass, other platforms or engineering scale. R13 remains PARTIAL until those scopes are independently evidenced. See [R13 implementation note](../../../plans/native-completion-2026-11-01/implementation-notes/R13.md).
