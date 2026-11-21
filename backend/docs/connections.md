# M22 source connection inspection

The read-only `fea-connections/1.0` report describes original node incidence,
declared constraints, supports and local member releases. It neither assembles
stiffness nor selects a solver. `analysis_ready` and `stability_checked` remain
false. A successful report is not a stability or engineering certificate.

## Interface

`POST /api/v1/projects/{project_id}/revisions/{revision_id}/connection-check`
requires `model:read`. Its JSON body contains `ConnectionCheckSettings` only:

```json
{"compiler": {}, "maximum_items": 10000, "maximum_work": 200000}
```

The server loads the authorized immutable revision, runs inspection outside the
database transaction, verifies its source hash, then revalidates authorization
before returning. The response carries the revision ID/hash, settings hash,
implementation hash and complete report hash. The ETag is the quoted report hash;
cache policy is `private, no-store`. No plan, job, artifact or result is created.

```python
from fea_backend.sdk import FEAClient

with FEAClient("http://127.0.0.1:8000", token) as client:
    report = client.check_connections(project_id, revision_id)
```

The SDK validates the response schema, revision ID and recomputed report hash.
Offline CLI commands are `fea connection-capabilities` and
`fea connection-check request.json`. The latter accepts
`{"model": <canonical model>, "settings": {}, "revision_id": <optional UUID>}`.
It returns exit 0 only for a complete report with compilation-ready validation;
exit 2 also carries useful diagnostics for unsupported or invalid models.

## Kinematic meaning

| Attachment combination | Shared global DOFs | Rotation and transfer boundary |
| --- | --- | --- |
| 2D frame/frame | UX, UY, RZ | Local end releases still govern member action |
| 2D truss/truss | UX, UY | No truss rotation |
| 2D frame/truss | UX, UY | Frame RZ is independent of the truss |
| 2D plane/plane | UX, UY | CST/Q4 membrane response only |
| 2D frame/truss with plane | UX, UY | A plane node has no direct nodal moment transfer |
| 3D frame/frame | UX, UY, UZ, RX, RY, RZ | Pinned Pynite frame subset; local releases still apply |
| 3D frame/surface or future solid | Unknown until formulation is verified | No shell/solid connection is enabled |

`active_dofs` is the union for a fully understood shared node; `shared_dofs` is
the intersection across its attachments. If any attachment is unknown, these
fields are null and `known_active_dofs` retains only established information.
Null never means a zero displacement or absent physical DOF. Releases are
reported in element-local coordinates; they do not remove a global nodal DOF.

Distinct node IDs remain distinct even when their distance is below the compiler
length tolerance. Candidate pairs report common elements and explicit MPCs.
They are not automatically merged. The checker does not split crossing members
or create attachments to an element interior. Any mesh splitting remains the
separate explicit M21 operation with its existing provenance and verification.

Equal applies only its declared equality DOFs. XY diaphragm uses the explicit
reference RZ and geometric lever arms; slave RZ stays independent. Body uses
rigid translation/rotation compatibility. Required reference DOFs and actual
active reference DOFs are separate fields; missing rotations are not invented.
The compiler policy is explicit and existing validation diagnostics are retained.

Fourteen source profiles include semantic descriptions and candidate rule IDs.
These IDs are references to existing verified whole-model rules, not a promise
that a profile alone can be solved. Consult actual engine capabilities and the
analysis plan for the entire model, including loads, formulation and outputs.

## Limits and compatibility

The item budget counts emitted shared-node, candidate-pair and MPC records.
The work budget counts source incidences and candidate comparisons; it is not a
wall-clock estimate. Limits are checked explicitly and raise
`CONNECTION_RESOURCE_LIMIT` (HTTP 422), without a truncated success. Compiler
validation has its own model/topology budgets. Invalid references or unsafe
coordinates produce an incomplete report and omit topology rows.

Entity order is canonicalized before inspection. Historical canonical models,
database revisions, compiler outputs and numerical results retain their existing
schemas. This phase adds nine public DTOs and one endpoint; no migration or new
dependency is required. The default solver allowlist stays empty.

## Pynite boundary and verification

The installed source inventory records PyniteFEA 3.2.0, the FEModel3D source SHA
and selected node/member/support/prescribed-displacement/release/plate/quad API
signatures. Method names alone cannot establish MPC equivalence. This platform's
Pynite adapter still rejects external MPC reductions and unverified shell/solid
models. No external transform is layered over an engine constraint. The Pynite
engine implementation remains byte-identical.

Seven hand-reference cases exercise actual native frame/truss, mixed plane and
Pynite frame solves. Replays also reject a released mechanism, unsupported shell
and spatial Equal/Diaphragm/Body models. The CLI replay is offline and does not
claim new Worker publications. Real PostgreSQL tests separately verify the
authorized report API, SDK transport into that API, immutability, no numerical
execution and no analysis records, including revocation during inspection.

See [phase evidence](../implementation-notes/M22-connections.md) and
[permanent receipt](../examples/connections/acceptance.json). M22 remains PARTIAL;
mixed/overlapping MPC groups, MPC+plane/shell/solid, spatial MPC and unsupported
combinations remain closed. M23 must assess a precise shell formulation before
introducing its DOFs, loads, recovery or frame coupling. Own 3D/M24 stays deferred.
