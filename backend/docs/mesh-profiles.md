# M21 profile discovery and verified scope

The mesh capability endpoint is authenticated and revision-scoped:
`GET /api/v1/projects/{project_id}/revisions/{revision_id}/mesh-capabilities`.
The Python SDK exposes `client.mesh_capabilities(project_id, revision_id)`.
Read `profiles` to select an algorithm and its requirements.

| Profile | Source domain | Source must already compile | Members | Size required |
| --- | --- | --- | --- | --- |
| `explicit-planar/1` | Explicit CST/Q4 planar mesh | Yes | Compatible explicit frame/truss topology | No |
| `structured-rectangle/1` | Axis-aligned four-corner rectangles | Yes | Rejected | Yes |
| `structured-boundary/1` | Axis-aligned four-corner rectangles with original boundary stations | No; generated mesh must compile | Frame/truss along compatible region boundaries; subdivided | Yes |

All profiles use actual FE connectivity, separate render IDs and immutable source
revision hashes. Generation can produce CST or Q4. The rectangle and boundary
profiles preserve material/section data, load intensity and original point supports.
Boundary subdivision preserves outer member releases and source length/side result
identity. It creates no rigid links, MPC or inferred restraints. A coarse boundary
source can contain original stations on an unsplit plane/member edge; it is not
required to be an already valid FE mesh. Final generated geometry always passes the
complete M07 and M21 explicit gates.

Existing top-level fields remain for compatibility: `requires_compilable_revision`
describes explicit validation; `generation_boundary_members` describes the default
rectangle generator. They are not universal requirements across all three profiles.
Historical capability responses without `profiles` parse to an empty profile list;
the SDK does not manufacture discovery data for an older server.

`maximum_geometry_span_m` is a conservative float64 preflight bound shared by every
profile: `sqrt(float64_max) / 16`. It leaves headroom for squared lengths, cross
products and sums over four vertices. It is a numerical representability bound,
not an engineering length limit or a structural-stability certificate. Finite
coordinates can still overflow when subtracted or squared. Such a source receives
`MESH_NUMERIC_RANGE`, with the source bounding-node IDs and `/nodes` pointer, before
meshing or compilation. The failed report retains a finite diagnostic tolerance,
has `topology_complete=false`, and contains no mesh. The source is not rescaled.
Validation returns the normal 200 quality report; attempted publication returns
422 `MESH_INVALID` and reserves no artifact. A smaller span must still pass the
ordinary geometry, topology, physical, resource and solver checks.

The delivered M21 scope is bounded 2D planar meshing. Holes, arbitrary CAD,
embedded members, automatic coordinate merging and 3D shell generation remain
unavailable. Generation of constraints/groups/mass/functions is explicitly
rejected. M22 supplies future constraint mechanics; M23 supplies future shell
capabilities. The user's own 3D integration remains M24 DEFERRED, and current 3D
frame calculations continue with PyniteFEA 3.2.0.

The [unified evidence bundle](../examples/mesh-acceptance/README.md) maps the module's
steps and acceptance criteria to actual tests and records all current profiles
under one source pin. Historical per-stage receipts retain their original pins.
