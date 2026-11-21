# Pure-plane production execution

M20 now connects the existing CST and fully integrated Q4 plane-stress/plane-strain
numerics to frozen plans, shared numerical quality, `ResultBundle`, the isolated
Windows Worker, private artifacts and authorized result queries. Enable the separate
engine explicitly:

```dotenv
FEA_SOLVER_ALLOWLIST=["native-2d","native-plane-2d","pynite-3d"]
```

The default allowlist remains empty. Installation, pinned NumPy/SciPy initialization
and actual analytical verification must pass before the rule is advertised. Existing
`native-2d` frame/truss and pinned PyniteFEA 3.2.0 frame rules stay separate. No default
fallback converts a plane model into a frame model.

Use the existing revision/plan/job endpoints. The plan request selects
`native-plane-2d` and requests any of `nodal_translation`, `support_force`,
`plane_stress`, `plane_strain`. Job submission freezes the shared postprocessing
policy and implementation hash. HTTP preflight compiles and validates without
running the requested analysis. The Worker recompiles the frozen revision inside
the constrained child and checks the exact engine descriptor and verification
receipt before solving. The normalizer independently reconstructs CST/Q4 stiffness,
physical loads, reactions, boundary conditions, work/energy and point fields; a
failed shared quality report prevents publication through the existing Worker gate.

`RawResult.plane_data` is `fea-plane-execution/1.0`: revision ID, plan ID/hash,
engine/adapter/recovery versions and a `PlaneSolveResult` mathematical payload.
The outer `RawResult.attempt_id` binds the attempt. The mathematical payload retains
its honest offline context; it has no fabricated plan ID and never claims publication
readiness. Production identity and shared normalization are separate layers.
`plane-solve` and `plane-check` remain available with their previous meanings.

The common row contract adds:

| Field | Unit | Components | Location |
| --- | --- | --- | --- |
| `plane_stress` | Pa | `SXX,SYY,TXY,SZZ` | raw integration point |
| `plane_strain` | `1` (dimensionless) | `EXX,EYY,GXY,EZZ` | raw integration point |

`GXY` is engineering shear strain. Values use global XY axes. Every point row carries
the source and analysis element IDs, formulation, `plane3`/`plane4` topology,
zero-based `point_index`, natural coordinates, physical coordinates and positive
`integration_measure` in m³ (thickness times quadrature area). CST has index 0;
Q4 retains its original four Gauss-point ordering. No extrapolation, averaging,
smoothing or fictitious nodal stress is performed. Plane strain reports nonzero
`SZZ` and zero `EZZ`; plane stress reports zero `SZZ` and the constitutive `EZZ`.

Pure plane nodes have UX/UY only. Shared translation rows retain the three-component
interface with UZ unavailable (`null`, mask false). Support components are available
only for prescribed DOFs. No RZ stiffness, rotation or support moment is invented.
Summary extrema come from the raw integration points and retain their controlling
case, entity, point index and natural/physical coordinates. They do not claim extrema
between integration points. The shared metadata explicitly identifies plane tensors
instead of beam section signs or beam-only stress semantics.

The existing result query endpoint supports field/case/entity filters, component
projection and checksum-bound pagination. Projected rows retain their point metadata
and selected component names. Member station filters are rejected for plane fields.
The current API has no separate point-index filter; scan and response budgets still
apply. Existing result identity, RLS, Range downloads and private storage are reused.

Model-declared linear-add cases are supported. Extra **postprocessing** combinations
and envelopes were not supported by the first production plane rule; the
[derived stage](plane-derived-results.md) now implements them separately. Frame/Pynite
rules explicitly retain their already implemented postprocessing capabilities.
The subsequent [mixed production rule](plane-mixed-production.md) adds frame/truss
rows alongside raw plane points using the [independent mixed checker](plane-mixed-quality.md).
This page retains the pure-plane field semantics and historical acceptance.
No M21 or M22 capability is implied.

This changes shared schemas, OpenAPI and the postprocessor implementation hash.
Optional new fields are excluded from old-shaped JSON. Existing saved revisions,
results and historical acceptance evidence are not rewritten. Exact old execution
pins may become unavailable after this implementation update; create a reviewed new
plan rather than modifying old plans or bypassing their checks. Older strict clients
must upgrade their schemas/generated types before reading the new plane fields.

Numerical checks do not establish mesh convergence, incompressible behavior,
locking-free behavior, design-code compliance or engineering suitability. Existing
Jacobian/geometry/material limits and plane-strain near-incompressibility restrictions
remain unchanged. Linux process isolation, cloud storage acceptance and large async
exports retain their existing pending scopes.

See [M20 production acceptance](../implementation-notes/M20-production.md) and
[executed production examples](../examples/plane-production/README.md).
