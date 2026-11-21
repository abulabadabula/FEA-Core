# M21 explicit planar mesh validation and mappings

This page describes the first explicit profile. The subsequent
[structured rectangle profile](generated-mesh.md) adds bounded generation with
separate provenance and the same private publication gate.

This first M21 substage validates already declared CST/Q4 cells, optional matching
boundary frame/truss members, and exterior member anchors. It does not generate or
refine geometry. The input is an immutable, M07-compilable 2D XY canonical revision.
This profile therefore retains M07's material/reference/case/support prerequisites;
it is not a geometry-only CAD import interface. Mesh quality does not certify
stiffness rank, numerical stability or design adequacy.

## Geometry and topology

MeshSettings declares absolute tolerance in metres plus a dimensionless relative
length tolerance. The effective tolerance is the maximum of these, relative extent,
and eight coordinate ULPs. Each cell's Jacobian is evaluated at the existing CST/Q4
locations after local translation/scaling. `minimum_scaled_jacobian` explicitly means
min det(J)/Lmax^2. `aspect_ratio` is max(Lmax/Lmin,Lmax^2/area), not an external mesher's
undocumented score. The report embeds these formula labels and physical area/edge
lengths. The compiler keeps its own finite range/size limits.

The default scaled-Jacobian floor (1e-10) and aspect-ratio ceiling (1000) are
explicit rejection policies for this validation profile. They do not certify
accuracy for every geometry or loading condition. The separate M20 CST/Q4
body-force refinement benchmark checks displacement convergence at n=2/4/8;
changing quality settings still requires suitable numerical verification.

Coincident IDs, duplicate connectivity, unused nodes, incomplete topology scans and
unsplit member-interior nodes are errors for this strict mesh profile. Coordinates
never cause an automatic merge or joint. A bounded node/edge scan detects hanging
nodes; convex separating-axis checks detect positive-area overlap and containment.
Shared FE edges use the same node IDs and opposite orientations, at most two plane
owners, and optional member owners. Embedded or crossing members are rejected in
this substage; matching boundary members and exterior anchors retain their actual
source DOFs and releases. No membrane rotational stiffness is introduced.

Each edge-connected surface region must have one closed boundary loop. Explicit
concave unions made of valid convex cells are supported; holes and arbitrary
polygon/automatic meshing remain disabled. Disconnected FE components are reported
without fabricating connections; the source must still pass the prerequisite M07
checks. A topology budget exhaustion produces no mesh and topology_complete=false.
The explicit profile allows at most 5000 nodes/elements and an 8 MiB mesh artifact.
Diagnostic count and candidate scans are bounded; excessive cases fail closed.

## Source, analysis and render identities

AnalysisMesh retains CompiledNode/CompiledElement, DofMap, exact compiler settings
and compiled_hash, and composes the existing EntityMap with richer MeshSourceMap
and MeshNodeOwners reverse links. IDs are scoped by immutable revision/hash.
A source Q4 remains one four-node FE element. Its two `render:facet:*` triangles
are marked rendering_only and never enter the FE compiler. Members have separate
`render:member:*` lines. Source nodes/elements map to all their render objects;
FE node ownership maps back to every incident source/analysis element.

Canonical collection order and negative-zero normalization make repeated equivalent
inputs deterministic. The revision, geometry, generator/settings/seed and actual
implementation hash bind cache_key; seed is explicitly unused by this explicit
algorithm. Unknown generator versions, generation mode and target sizes are rejected.
mesh_hash binds the full typed mesh payload except its own hash. It differs from the
artifact's byte checksum, which also covers serialization and the mesh_hash field.

## Authenticated immutable storage

For an authorized revision the API provides:

- GET `.../revisions/{revision_id}/mesh-capabilities` reports the verified profile.
- POST `.../mesh-validation` with MeshSettings returns MeshBuildResult. A completed
  validation returns 200 even when quality fails, matching the typed SDK/read-only
  validation semantics. Malformed settings/source schemas still fail normally.
- POST `.../meshes` validates and publishes a private M12 `input` JSON artifact only
  if all topology/quality checks pass. Failure returns MESH_INVALID without reserving
  a mesh file. The response includes immutable revision/mesh/cache hashes and the
  normal artifact descriptor, never a storage path.

Validation requires model:read; publication additionally requires analysis:submit
and freshly checks authorization before the metadata transaction. Files use the
existing scoped checksum-verifying download/Range endpoint and results:read access.
Revocation after staging cannot publish the artifact. This input publication does
not bypass M14's fenced result publication rules. Failed/unpublished reservations
remain private for the existing operator retention workflow.

The SDK offers validate_mesh and publish_mesh. Publication has no automatic retry:
repeating it creates another immutable artifact with the same deterministic content,
not an implied cache/deduplication operation. Clients retain the returned artifact ID.
`fea mesh-check request.json` provides the same typed check offline, exit 0/2 for
pass/failure; it does not claim database publication.

## Numerical handoff boundary

The tests pass the mesh's exact compiler settings into an ordinary frozen M20 plan,
verify compiled_hash equality, execute an installed Worker and map returned stress
locations back to the mesh. Additional M20 body-force refinement checks preserve
independent convergence values. This demonstrates explicit mesh/result mapping.
The first-stage observations above do **not** consume an artifact reference. The
subsequent [generation](generated-mesh.md) and [frozen-plan](frozen-mesh-plans.md) stages
now separately verify generated nodes/provenance and original-revision mesh-artifact
execution. Historical evidence is retained; compatible member subdivision remains pending.

See [stage note](../implementation-notes/M21.md) and
[executed examples](../examples/explicit-mesh/README.md). M21 is PARTIAL, M22/M24 stay
outside this substage, and 3D remains on pinned PyniteFEA 3.2.0.
