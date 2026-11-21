# Plane and mixed static combinations and component envelopes

The explicit `native-plane-2d` pure/mixed rules support `linear_add` and `envelope`
postprocessing. This extends M20's existing frozen raw, independent quality and
Windows Worker publication. It does not add another numerical solve per derived
case. Model-declared combinations remain available separately.

## Signed combinations and independent checks

`PostprocessSettings.combinations` is an ordered list of signed static sums. Terms
may refer to selected raw cases or earlier derived cases. Unknown/forward references
and IDs shadowing declared model cases fail with `RESULT_COMBINATION_INVALID`.
An envelope is a componentwise selection, not a case that can be added. Nonzero
prescribed boundary values require each derived sum's coefficients to add to one;
this preserves the same frozen displacement/rotation boundary values.

The raw payload is bound and independently checked first. Derived nodal vectors,
member end/load/sample fields and plane tensors are then superposed in a bounded
in-memory response view. The original raw artifact, revision, case IDs and hashes
are unchanged. The temporary view is never published as a new solver execution.
The independent plane/member assessor rebuilds stiffness, physical loads, releases,
reactions and integration-point fields for the expanded pattern coefficients.
Base and derived metrics are retained, so a zero sum cannot conceal a failed base
case. No solver or dense global matrix is used during postprocessing.

Energy is quadratic: the derived discrete energy is recomputed as u^T K u / 2,
not obtained by adding case energies. This remains condensed nodal energy for
loaded released members; it is not their full internal strain energy.
Plane-derived tensor rows use
`basis=linear_combination_at_integration_points_global_XY`; original rows keep
`raw_integration_points_global_XY`. Geometry, thickness integration measure,
formulation, point index and unsmoothed natural/global locations are retained.

There are at most 32 extra definitions; derived DOF/case values, integration points
and member samples retain the existing independent one-million/100k/100k bounds.
Coefficient expansion is capped at 500k terms. Linear combinations accumulate one
vector at a time. All field rows and envelope components respect the frozen
max_field_rows budget. Invalid/nonfinite arithmetic cannot publish a result.

## Component envelopes and locations

Each scalar envelope retains its minimum/maximum controlling case and full point
or member-station control. Different tensor components may come from different
cases; `co_occurring_vector=false` explicitly prevents treating them as one physical
stress vector. Multiple Q4 points belonging to one element are distinct entries.
`EnvelopeComponent` adds optional point_index, coordinates and natural_coordinates;
empty additions are omitted for existing frame/Pynite JSON. A point envelope and
its controls must have the same location. Member masks still distinguish truss
axial response, frame bending, actual joint rotations and unavailable components.
Member station grids include all participating polynomial control candidates.

## Bounded authenticated access

POST `/api/v1/projects/{project_id}/results/{result_id}/envelope-queries` accepts an
EnvelopeQuery with required envelope_id and optional field, entity_ids and components,
limit (1–500), and cursor. EnvelopeSlice returns typed rows, result provenance,
scanned_rows and next_cursor. Each page scans at most 5000 components, is time/byte
bounded, revalidates result access, and carries `Cache-Control: private, no-store`.
Cursors bind tenant/project/result, raw/policy/implementation hashes and filters.
A cursor is a position, not an authorization credential. Reusing it with different
filters fails. The SDK `FEAClient.query_envelopes` walks the same bounded pages and
rejects a stalled cursor. The existing summary stays small; tensor field queries
can filter the new case IDs using their usual `case_ids` option.

## Near-zero diagnostic arithmetic

An all-prescribed rigid translation exposed cancellation in the old kernel's
relative-only action/balance check. The diagnostic rejection now subtracts a
componentwise sparse accumulation/matvec roundoff bound before applying the
existing relative threshold. Reported diagnostic observations remain unchanged.
Force and moment error bounds are propagated with their conjugate DOFs and moment
arms; energy uses the associated work bound. This is not a changed QualityPolicy:
independent force/moment/energy tolerances, singularity and stability checks remain.
Tests cover zero-strain CST/Q4 motion and rejection of an injected 0.01 N imbalance.

## Verification and scope

The registry's acceptance suite `/3` first runs actual pure/mixed raw references,
then uses a private planning registry carrying that completed raw receipt to execute
real frozen-plan normalization and envelope references. The outer production
registry receives the combined receipt only after all checks pass. It uses no mock
adapter, fake response, production job or historical result rewriting.

See [stage note](../implementation-notes/M20-derived.md) and
[executed evidence](../examples/plane-derived/README.md). No M21, shell, nonlinear,
general MPC or moment-transferring frame/plane joint is enabled. 3D stays on pinned
PyniteFEA 3.2.0; user-owned 3D integration remains deferred to M24.
