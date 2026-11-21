# M21 frozen mesh inputs

With the verified `native-plane-2d` engine enabled, a plan can select a published
mesh input on the same project/revision:

```json
{
  "settings": {
    "mesh": {
      "artifact_id": "<published mesh artifact UUID>",
      "mesh_hash": "sha256:<published mesh content hash>"
    },
    "postprocessing": {}
  }
}
```

This extends the existing PlanInput, preview/create-plan and SDK create_plan APIs.
The other required analysis/solver fields retain their existing semantics. The mesh
must be published, JSON/input, revision-bound, and have no job/attempt. Selecting
it requires results:read in addition to model:read and analysis:submit, reusing M12
private artifact access. A missing/unreadable artifact never falls back to source cells.

The loader verifies blob bytes, immutable metadata, typed mesh hash and producer
serialization, and deterministically replays meshing against the actual source
revision/settings/code. A self-consistent uploaded hash is insufficient. Older mesh
implementation pins require a fresh publication; plans never silently upgrade them.
The mesh owns compiler settings: default plan settings resolve to those recorded
on the mesh; conflicting custom settings fail with MESH_COMPILER_CONFLICT.

PlanExecution freezes artifact/checksum/length, mesh/cache hashes, source revision
hash, analysis-model hash, mesher implementation/version and the FE input/source
element map. Its mesh strategy is frozen_mesh_artifact. All are included in plan_hash.
Repeated publication of equal content remains a distinct artifact/plan reference.
Plans without a mesh omit the new fields and preserve their legacy hash format.

## Worker and identity

The job, result and all published output artifacts remain bound to the original
source revision. Compilation/raw numerical data use the generated canonical model's
hash under that same revision UUID; this is explicitly separate from source identity.
No new revision is created as an execution shortcut. Budgets and whole-model capability
selection operate on the actual FE input, and no runtime engine/mesh fallback is used.

The Worker reloads the exact private artifact by UUID/checksum, then supplies both
the immutable source and mesh to the isolated installed child. The child independently
checks plan/source/content/byte/implementation bindings and replays the mesh before
compilation. It has no database or storage credentials. Fresh mesh access/state checks
run at submission, heartbeat and the final fenced publication callback. Missing,
corrupt, stale or revoked input cannot produce a published result.

## Result queries and envelopes

Plane integration-point entity_id refers to the original source area;
analysis_entity_id remains the actual solver entity. Optional mesh_cell_id identifies
the precise FE input cell, including when several cells share the same source area
and local point index. Summary controls and component envelopes retain this identifier,
and envelope grouping includes it. Values remain unsmoothed at their physical points.

Generated node rows keep their actual generated node IDs and coordinates. They do
not impersonate original nodes or add displacement interpolation constraints. The
frozen mesh artifact retains node coordinate weights/source ownership for callers
that need geometry lineage. NormalizationMetadata.mesh contains the same frozen
artifact/map/analysis-model binding as the plan; the parent verifies it before upload.

New codes distinguish hash/revision/compiler conflicts (409), invalid mesh input
(422), unavailable pinned implementation/service (503), and existing private-artifact
authorization/corruption failures. API responses never expose storage paths.

See [stage note](../implementation-notes/M21-binding.md),
[generation](generated-mesh.md), and [explicit validation](explicit-mesh.md).
M21 remains PARTIAL until compatible boundary-member subdivision is delivered;
unsupported geometry and M22/M24 retain their existing boundaries.
