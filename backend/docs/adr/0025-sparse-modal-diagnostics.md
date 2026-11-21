# Versioned sparse modal solver observations

2026-11-08 · R13-S13 · implemented for the existing bounded native sparse method.

New sparse plans freeze `solver_diagnostics_version=native-modal-sparse-diagnostics/1`.
The child writes that version and its actual observations into the raw modal result;
the adapter copies them into the published summary. Parent validation binds the
summary to the raw result and the expected frozen version, alongside the existing
source, request, shape, numerical quality and publication checks. Internally
inconsistent counts, dimensions, negative range statistics and unsupported versions
are rejected. This is metadata validation, not an independent reconstruction of the
child's execution history.

Historical plans and summaries may omit the fields. Dense output omits them, retaining
its previous serialization. No migration, dependency, algorithm fallback, resource
increase or new request control is introduced. New sparse plans require diagnostics;
the historical read allowance does not permit a new child to omit them.

The observations have deliberately narrow meanings:

- `arpack_inverse_applications` counts calls to the existing LU inverse while inside
  the actual ARPACK call. It is **not** an ARPACK iteration count, which the current
  interface does not expose. The configured ARPACK update limit remains 1000.
- Refinement records the existing zero-or-one bounded step and the number of selected
  projected modes. One inverse application per selected mode is counted separately.
  Total inverse applications equal the ARPACK and refinement counts combined.
- Eigenpair elapsed seconds cover `reciprocal_pairs` only, including its factorization
  and optional refinement. Admission, mass-range solve, independent verification and
  parent publication are outside that timing. Actual Worker resource measurements
  remain the source for whole-process elapsed/CPU/peak-memory observations.
- Matrix/factor entries and reduced/finite/massless dimensions describe actual inputs
  and factors. Mass-factor columns can include zero columns left by constraints.
- Admission stiffness and active-mass bounds refer to the normalized systems used by
  admission. Their reconstruction errors and reciprocal bounds are numerical
  observations, not physical-unit stiffness/mass values or formal certificates.
- Range iterations, residuals and condition estimates are the actual three LSMR
  results in UX/UY/UZ order. A zero-excitation direction returns zero iterations.
  The range iteration limit remains 1000.

The existing modal result panel displays these observations in a collapsible section,
separately from independent numerical quality. No mathematical acceptance threshold
or cancellation/worker budget changes. Failed runs retain the existing structured
errors; successful diagnostics do not replace failure reporting or authorize a result.

Validation uses spies around real LU solves, ARPACK, LSMR and admission on both a small
cantilever and a repeated-mode physical chain model; no mocked mathematical outputs.
Hostile parent metadata and dense/historical omission are tested separately. Installed
Worker and browser evidence belongs in the R13-S13 acceptance receipt.
