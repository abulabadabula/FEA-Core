# R14-S1: verified numerical spectrum dependencies and peaks

Implemented 2026-11-08. This is a **local numerical increment** of R14. The
production spectrum plan/DAG, isolated Worker publication, query/export, SDK,
browser workflow and dependency lifecycle are still required. The registry does
not advertise a production spectrum capability. See the [R14 implementation
record](../../plans/native-completion-2026-11-01/implementation-notes/R14.md).

## Actual entry points

The existing `advanced3d.api.run/analyze` and local JSON CLI now require independent
spectrum verification before returning spectral output. `AdvancedResult` includes
separate `spectrum_quality` reports when spectra are computed. It remains a local
advanced result, never a static `ResultBundle` or a published result.

For reuse of saved raw modal data without replacing its eigenpairs:

```python
from fea_backend.postprocessing.spectrum import freeze_spectrum_inputs
from fea_backend.solvers.native.advanced3d.spectrum_api import run_verified_spectrum

frozen = freeze_spectrum_inputs(compiled_model, frozen_modal, modal_raw, settings)
verified = run_verified_spectrum(compiled_model, frozen, modal_raw)
```

The caller must supply the authoritative compiled model and dependency. This
numerical API has no identity, database, result ID, lease or publication authority.
A future application consumer must authorize actual persisted parents on every
use, check availability and revalidate current frozen lineage. A saved receipt
alone is never sufficient authorization or permission to reuse a modal result.

`FrozenSpectrumInput` binds the complete `FrozenModalInput`, the exact raw modal
contract hash, spectrum function points, pseudo-acceleration ordinate, SI scale,
interpolation/extrapolation, damping, directions, modal/direction combination and
mass-coverage policy. Its input identity differs from the physical dependency
hash and from a future job/plan hash. Different modal raw data changes this identity,
even for another valid basis of a repeated eigenspace.

Every use reruns the existing independent modal gate against the actual model.
Changed source revision, mesh binding, compiled contents, compiler, constraints,
mass, modal settings or implementation therefore refuses reuse. Failed modal
quality is rejected before spectrum execution. K/M and physical shape arrays are
rebuilt from the model and checked raw modal result; saved in-memory `ModalState`
matrices are not trusted by the verified entry points. No replacement eigen solve
is performed. Numerical/modal quality and coverage policy remain separate.

## Independent spectrum checks

`postprocessing.spectrum.verify_spectrum_result` revalidates Pydantic contracts,
including objects constructed with `model_copy`, and rechecks the dependency.
It does not call the production spectrum solve, correlation or quadratic-peak
functions. It independently evaluates:

- Binary-search/80-digit Decimal interpolation in period, explicit endpoint
  extrapolation and ordinate × `scale_m_s2` exactly once. There is no additional g.
- Participation from reassembled physical M and verified shapes, then
  `u_n = phi_n * Gamma_n * Sa(T_n) / lambda_n` and signed inertia/constraint actions.
- Equal-damping CQC from oscillator covariance equations, followed by a separate
  bounded matrix-product reduction of signed scalar responses. SRSS uses diagonal
  correlation; direction SRSS uses `hypot`, and ABS sums scalar directional peaks.
- Complete response identities/units, compiled element IDs, directional
  accelerations, captured/accessible ratios, coverage diagnostics and final peaks.

Physical assembly and signed response recovery are intentionally shared with the
native solver. The gate is an independent spectrum/dependency check, not a second
independent implementation of every beam/shell/MPC formulation. Analytical SDOF,
two-column support-resultant and two-story flexibility benchmarks separately
check recovery. Supports are summed and story displacements differenced **within
each signed mode before** scalar combination. Subtracting nodal peaks or summing
support peaks is invalid and has explicit counterexamples in the tests.

For oscillators `A_i = [[0,1],[-wi²,-2*z*wi]]`, the stationary cross covariance
solves `A_i C + C A_j.T + b b.T = 0`, with `b=[0,1]`. Eliminating the velocity
covariances yields

```text
Cxx(i,j) = 2*z / ((wi+wj) * ((wi-wj)^2 + 4*z^2*wi*wj))
Cxx(i,i) = 1 / (4*z*wi^3)
rho(i,j) = Cxx(i,j) / sqrt(Cxx(i,i)*Cxx(j,j))
```

This differs computationally from the solver's frequency-ratio expression. The
reference uses exact binary64 inputs converted to Decimal, with 80 significant
digits, to avoid underflow for tiny positive damping and cancellation near equal
roots. This is numerical verification, not a formal interval proof. Tests use an
independent full continuous Lyapunov solve as a third check for ordinary damping.
Separated zero-damping modes have the diagonal limiting rule. Repeated/near-root
SRSS or zero-damping CQC remains refused under the existing 1e-8 frequency rule.

Peak metrics are relative infinity-norm discrepancies **within each field/unit
group**, limited to 1e-8; accelerations and reported coverage use 1e-12. These
metrics do not prove a relative error bound for every arbitrarily small channel.
Malformed/unbound data raises typed errors; numerical discrepancies produce a
failed report, and the verified entry point refuses success. Reports bind actual
input, raw spectrum, raw modal, modal-quality and runtime-source hashes. The
`VerifiedSpectrumResult` contract checks these receipt identities on parsing.

## Semantics and limits

Peaks are nonnegative scalar statistical estimates with
`simultaneous_signed_vector=false`. They have their own raw/report contracts and
cannot be parsed as static fields or sent through signed static Linear Add.
Different channels/components do not occur simultaneously; there is no physical
deformed vector at a selected instant. `analysis_entity_id` distinguishes compiled
member segments and shell elements while retaining the source entity ID.

Coverage is an exact business comparison of the independently verified stored
captured/accessible ratio and the requested minimum. The old spectrum admission
slack of 1e-10 has been removed. Equality passes; even the next representable
minimum above the ratio rejects or warns as explicitly selected. Inaccessible
directions always reject. A minimum of 1 may reject a stored ratio just below 1;
there is no hidden rounding allowance. Numerical tolerances have not been widened.

Spectrum functions are bounded to 10,000 points per excitation. Existing caps
remain: 256 modes, 600 default/1200 explicit reduced DOFs, 6000 physical DOFs,
2000 elements, 32 static cases and two million response-channel × mode entries.
Quadratic scaling now retains representable subnormal peaks; zero remains zero.
Existing cooperative cancellation checks surround verification and run inside
reference loops. This increment does not qualify OS isolation, queue cancellation,
dependency waiting/failure/expiry or production resource enforcement for spectra.

No missing-mass correction, 100/30 rule, code-generated spectrum, signed static ±
spectrum design envelope, wall-pier spectrum resultant, time history, Linux/cloud
qualification or engineering-scale spectrum claim is added.

## Theory sources

- [OpenSees response-spectrum theory](https://opensees.github.io/OpenSeesDocumentation/user/manual/analysis/responseSpectrumAnalysis.html)
  gives modal displacement and distinguishes recovery from modal combination.
  It is documentation only; no OpenSees solver is run or used for expected values.
- [Altair response-spectrum theory](https://help.altair.com/2021/hwsolvers/os/topics/solvers/os/analysis_response_spectrum_r.htm)
  describes statistical modal/directional combination and the CQC coefficient.
- [SciPy continuous Lyapunov documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.solve_continuous_lyapunov.html)
  defines the covariance-equation solver used by independent tests/replay.

Dependency pins and vendor policy are unchanged. No Pynite/FEMaster import,
execution, historical comparison result or expected-value oracle is used.
