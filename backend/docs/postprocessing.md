# Shared static results and numerical quality (M11)

Pynite is a temporary 3D kernel. The shared processor consumes immutable compiled models,
frozen plans and portable RawResult DTOs; it imports no engine, database or transport.
Both actual adapters delegate normalization here. Replacing the 3D program later means
implementing its adapter/raw translation, not changing this result protocol or future jobs/API.

## Execution boundary

Use `solve-model ... --normalize` or freeze `PlanSettings.postprocessing` and call
`adapter.normalize_results(raw, manifest, model=model, plan=plan)`. The normalizer rejects
missing context, changed compiled content, another attempt/model/plan/engine, unknown raw
payloads and non-finite data. All effective policy, derived-case and envelope settings enter
the plan hash. Planning also freezes the actual shared implementation source hash; changed
implementations fail PINNED_POSTPROCESSOR_UNAVAILABLE rather than reinterpreting old plans.

Solver capabilities/result_stage remain **raw**. Their postprocessor_version is still null:
the solver does not certify itself. The optional additional shared step is explicitly frozen
in PlanSettings.postprocessing. Its output manifest records fea-post/1 and raw checksum;
normalization metadata binds revision/plan/compiled hashes, implementation and policy hash.
This is numerical verification for the stated static subset, not design-code certification.
No result is persisted/published by this module. M12 owns bytes, M13/M14 own execution and
atomic publication, M15 owns authorized result delivery.

```powershell
uv sync --locked --extra pynite
uv run --no-sync fea solve-model examples/canonical/cantilever.json --request examples/plans/static-normalized-request.json --revision-id 00000000-0000-0000-0000-00000000000b --normalize
uv run --no-sync fea solve-model examples/canonical/frame3d-cantilever.json --engine pynite-3d --request examples/plans/static-normalized-request.json --revision-id 00000000-0000-0000-0000-00000000000b --normalize
uv run --no-sync python examples/postprocessing/generate_evidence.py
```

## Fields, signs and unavailable values

The existing ResultField gains optional component names, availability, analysis entity,
physical station, child/side, global position and local axes. Absent extensions serialize away
for legacy hashes. New fields use explicit masks: null/false means unavailable, 0/true means
a computed zero. Non-model UZ/RX/RY in planar results, truss rotations/bending moments and
free-DOF support reactions are never filled with zero. A reported support zero is available
only when that DOF is constrained. Metadata declares static_case/entity/station/component
axes and float64. Modal/time/nonlinear results have no generic Linear Add permission.

| Field | Components | Unit/coordinates |
| --- | --- | --- |
| nodal_translation | UX,UY,UZ | m/global |
| nodal_rotation | RX,RY,RZ | rad/global |
| support_force | FX,FY,FZ | N/global |
| support_moment | MX,MY,MZ | N*m/global |
| member_force | N,Vy,Vz | N/local |
| member_moment | T,My,Mz | N*m/local |
| member_displacement | dx,dy,dz | m/local |
| member_rotation | rx,ry,rz | rad/local, recovered internal section rotation |
| member_axial_stress | sigma_x_axial=N/A | Pa/local; axial contribution only |

Member force/moment acts on the **positive-x cut face of the left free body**, x along I→J.
With i-end nodal action Fi/Mi and local uniform q:

```
F(x) = -Fi - q*x
M(x) = -Mi + cross(x*ex, Fi + q*x/2)
N'=-qx, Vy'=-qy, Vz'=-qz, My'=Vz, Mz'=-Vy
```

Tension N is positive. Native N/Mz retain their former section signs, Vy changes sign.
Pynite section N/Fy/Fz and torque/Mz change sign, My retains its public sign. This mapping
is checked against independent free-body equilibrium, actual end actions, all source samples
and actual common-plane native/Pynite baselines. Nodal end actions are not section actions.

Stress does not include bending-fiber stress, shear stress, von Mises or design limits:
current canonical sections do not supply fiber coordinates/geometry for those claims.

## Curves, releases and control stations

For this verified constant-section linear EB/truss subset, integrate N/EA, Mz/EIz and
-My/EIy. End translations fix the integration slopes, so released internal end rotations
are recovered without reusing constrained joint rotations. Torsion integrates T/GJ from
an unreleased end; an unobservable rotation is masked. The finite-element solve remains
entirely in the engine; these are shared field-recovery equations.

Include source-grid/end stations plus numerical stationary candidates of the displacement/
rotation/moment polynomials. Solve in x/L and deflate boundary factors that vanish within
roundoff, avoiding spurious split roots at a free UDL end. Candidates are numerical roots,
not a claim that an arbitrary 21-point grid captures peaks or a general analytic bound.
The summary labels its uniform-EB polynomial-candidate basis. Changes of member/section,
load transfer or nodal load retain separate child/end sides: x=0 right, x=L left. Physical
child ranges must cover the source without gaps/overlaps and preserve source coordinates.

## Static combinations and envelopes

PostprocessSettings.combinations declares ordered linear_add cases over results in this
one frozen stiffness/mesh/constraint system; nested derived cases are allowed. Unknown/
duplicate/shadowed IDs and differing grids are rejected. Nonzero prescribed displacements
require coefficient sum=1; affine support motion cannot be multiplied as ordinary loading.
Derived u/f/reactions/end actions/load factors are independently checked again.

PostprocessSettings.envelopes takes explicit case IDs, including derived cases. Each
entity/child/station/component retains separate min/max and controlling case/position.
co_occurring_vector is fixed false. Unavailable constituents make that envelope component
unavailable. Never assemble different components' peaks into a simultaneous force vector.
Canonical model-level envelope cases remain rejected by the existing raw solver rules;
this module's verified envelope entry is the frozen postprocessing settings, without silently
removing unsupported model features. Spectrum/time-history/nonlinear combinations remain
unsupported. Limits: <=32 derived cases/envelopes, <=128 terms/references, default 200,000
field rows/envelope components (hard configurable maximum 1,000,000).

## Quality and provenance

Checks independently compare K*u-f, reported reactions, free residuals, compiled physical
load resultants (including selfweight), global support force/moment balance, prescribed
translations/rotations, work-conjugate stiffness symmetry, and condensed nodal energy.
Use a nearby recorded moment origin to avoid large absolute coordinates. Force, moment,
translation, rotation and energy have separate units/scales/floors. Member checks compare
source samples/end actions, constitutive recovery and joint-to-local transformations.
Consistently zeroing u/f/reactions cannot conceal nonzero compiled loads.

Default warning/failure relatives are 1e-10/1e-8; force/moment floors are 1e-7 N/N*m,
translation/rotation floors 1e-12 m/rad, energy floor 1e-9 J. Thresholds are floor+relative×
appropriate model scale; force norms do not set rotational-equation residual tolerances.
These account for binary64 solve/cancellation error, not engineering acceptance limits.
Energy is explicitly condensed nodal and excludes distributed-load bubble energy; small
residuals/energy identity are not a proof of model correctness or absence of mechanisms.

Quality is passed/warning/failed. Metric/report/bundle status must agree. Hard failures
remain failed diagnostic bundles; CLI exits 2. Non-finite/integrity failures raise stable
errors before usable output. Summary extrema include controls; manifest traces source IDs
and actual raw/implementation/policy hashes. No artifact writing, job success or database
mutation occurs here. Actual evidence: [examples/postprocessing](../examples/postprocessing/).
