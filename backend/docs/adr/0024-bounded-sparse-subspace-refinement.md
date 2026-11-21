# Bounded physical-residual subspace refinement (R13-S12)

## Observed failure and decision

The S12 larger repeated-frequency fixture consists of two identical guided axial chains with120 free stations each. The installed S11 solver converged according to ARPACK but refused SPARSE_MODAL_RESIDUAL: four physical relative residuals were approximately3.53e-12,3.18e-12,1.594e-9,5.76e-11; orthogonality error1.89e-13. The internal physical tolerance was1e-9. Its21 sparse inverse applications and failed/no-publication job are retained. The coupled model and truncated-group rejection passed in that initial2-pass/1-fail PG profile; the stopped failed database remains retained.

[SciPy eigsh documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.linalg.eigsh.html) defines tol as relative eigenvalue accuracy. It is not a guarantee that a caller's differently scaled physical Kφ−λMφ residual meets the same number. Keep both the ARPACK tolerance and physical residual/Gram checks unchanged. After full convergence and repeated-boundary checks, permit at most one inverse-iteration plus Rayleigh–Ritz refinement if physical residual or orthogonality fails. Do not accept partial nonconverged output.

## Refinement and algebra

The existing operator is T=A⁻¹B with A=D K D, B=D M D and positive diagonal D. Original selected vectors Φ are mass-normalized in physical coordinates. For each selected mode i with reciprocal value μ_i, form

Y_i=D A⁻¹ B D⁻¹ Φ_i / μ_i.

This is one application of the same reciprocal sparse inverse operator, with μ scaling to keep the trial amplitude comparable. The existing sparse LU factor is reused; cancellation and the inverse-call counter apply to every application. There is no new ARPACK call, changed seed/tolerance/maxiter, shift parameter or alternate FE engine.

Form only the mode-sized projected matrices Kp=Yᵀ K Y and Mp=Yᵀ M Y, symmetrize them, and solve Kp Z=Mp Z Λ using generic [SciPy generalized eigh](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.eigh.html). Its Mp-normalized columns give Φ=Y Z. The actual sparse K/M matrices are never converted to dense. The projected dimension is the selected mode count, at most256 for this bounded refinement (the public selected sparse verifier further limits requests to32). The4-mode repeated fixture uses a4×4 projected problem. This is subspace refinement of converged pairs, not a dense full-spectrum fallback.

Recompute every physical residual and both mass/stiffness Gram matrices, using exactly the original tolerance. Nonfinite/nonpositive data, failed projected positive mass, or a still-failing residual/orthogonality result remain refusals. Truncated repeated groups are rejected before refinement; no modes are added or discarded. Existing full independent quality, source/mass/provenance and parent publication gates remain mandatory.

The one-step operation does not promise convergence for every model; the final numerical checks decide. It adds at most one sparse inverse call per requested vector and bounded projected algebra. ARPACK iteration cap, factor fill, model/mode limits, process wall/CPU/memory/output caps and scientific acceptance thresholds are unchanged. Runtime source fingerprint changes and requires rebuilding/auditing the installed wheel before new-plan use.

## Evidence and remaining scope

The read-only actual120-station repeated diagnostic changes from rejection above to passing physical residuals approximately2.50e-12,2.28e-12,1.71e-13,8.19e-12 and orthogonality4.93e-14. The inverse-call count becomes25 (21+4). This is a count of actual linear-solve applications, not an ARPACK iteration count. Traced timings are not resource evidence.

The larger repeated case and existing sparse-pair tests pass19 targeted checks. Final927 affected native tests (one historical comparison excluded), typing301/Ruff, fresh source301 installed audit and three actual PG coupled/repeated/truncated-group checks pass. Final run200.56s; initial2/1 failure remains retained in [S12 evidence](../../examples/native-completion/R13/S12). The independent oracle uses analytic branch spectra, both directions of eigenspace projection and invariant group effective mass; it does not demand a particular basis rotation or per-vector phase.

Neither this refinement nor the guided fixtures qualify arbitrary free-rotation frame buildings, general dependent mass nullspaces, dense fill, other platforms or an SLA. Public solver/admission/range iteration diagnostics remain separate work. See [physical fixture specification](../native-coupled-modal-scale.md) and [R13 scope](../../../plans/native-completion-2026-11-01/implementation-notes/R13.md). R13 remains PARTIAL.
