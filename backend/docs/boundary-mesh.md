# Boundary members in generated planar meshes

`MeshSettings(generator="generate", generator_version="structured-boundary/1",
target_size_m=0.25)` selects boundary subdivision. `generation.output_topology`
selects `plane3` (CST) or `plane4` (Q4). The default generation profile remains
`structured-rectangle/1`, whose rejection of members is unchanged.

This profile accepts axis-aligned four-corner XY plane regions and 2D frame/truss
members following complete chains of region boundary edges. Adjacent regions use
the same original IDs at the ends of their complete common edge. A member may
span several contiguous collinear region edges. All original nodes must lie on
region boundaries; distinct IDs at exactly coincident coordinates are rejected.
Partial coarse interfaces, gaps, overlapping regions, interior/diagonal members,
holes, arbitrary CAD, constraints, groups, mass sources and functions are not
supported by generation. Final explicit topology checks reject incompatible
interfaces rather than inferring connections. This adds no M22 rigid links or MPC.

Source geometry can contain intermediate boundary nodes without being an existing
FE mesh. Global rational X/Y station sets insert these original nodes and preserve
original member endpoints, point loads/supports, and section/load discontinuities.
Input references and globally unique IDs are checked before transformation.
Every generated model must then pass the complete M07 compiler and M21 explicit
quality gate. A passed mesh report does not certify structural stability.

Boundary FE node IDs use original edge endpoint identity and reduced rational
position. Interior IDs use the original region identity and rational local
coordinates. Coordinates are not a general-purpose node-merging rule. Source
ordering is canonicalized, settings/seed/code pin enter the cache hash, and target
size bounds Q4 sides or all CST edges including diagonals. Global cuts can refine
other regions and can produce small cells; quality limits still apply. Generation
has bounded work, nodes, elements, load copies and artifact bytes. A station whose
positive interpolation weights underflow in float64 returns a source-located
`MESH_DOMAIN_UNSUPPORTED` report; it is never silently rounded into a connection.

Each child member follows the direction of its source member, retains its section
and formulation, and shares actual plane FE nodes. Only frame incidence activates
RZ; a membrane gains no rotational stiffness. Original member releases occur only
at the original outside ends. Uniform member loads keep their signed intensity
(N/m) and coordinate system, body forces retain N/m³, and edge tractions retain Pa.
Point supports and nodal forces/moments remain on the original node IDs. A change
in section or distributed intensity is expressed by separate original members
sharing an explicit source node; generation preserves that boundary.

`MeshGeneration.member_spans` records each child member's original ID and ordered
start/end distance in metres from its original i-end. Typed provenance checks
full, contiguous coverage, directed geometry, section/formulation and outer-end
release preservation. `FrozenMeshBinding.elements[].member_span_m` freezes the
same interval. Empty optional extensions remain omitted in historical payloads.

Plans select the exact published private mesh artifact and original revision.
Service and Worker deterministic replay, byte checksums, implementation pins,
authorization and publication fencing remain in effect. No generated revision is
created. Member result `entity_id` names the original member, `station` uses its
original directed length coordinate, and `subelement_id` retains the generated
member ID plus recovery child ID. At a subdivision station, both left and right
rows remain distinct. Extrema and envelopes keep that same identity without
averaging. Plane integration points retain the existing `mesh_cell_id` mapping.

The native mathematical kernels and Pynite engine are unchanged. 3D continues to
use PyniteFEA 3.2.0; the user's own 3D integration remains M24 DEFERRED.
