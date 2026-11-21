# M21 structured rectangular regions

The `structured-rectangle/1` profile generates Q4 or CST cells from existing,
M07-compilable axis-aligned four-corner plane regions. It supports matching full
shared edges and concave unions of valid rectangles. It rejects triangular/skew
source regions, holes, embedded/boundary members, constraints, groups, mass sources
and functions. These remain explicit unsupported features; entities are never dropped.
The preceding [explicit profile](explicit-mesh.md) still handles its verified inputs.

Use existing revision-scoped `mesh-validation` and `meshes` endpoints, or SDK
`validate_mesh` / `publish_mesh`, with:

```json
{
  "generator": "generate",
  "generator_version": "structured-rectangle/1",
  "target_size_m": 0.5,
  "generation": { "output_topology": "plane4" }
}
```

`output_topology` also accepts `plane3`. The generator divides both rectangle axes
with ceil(length/step). Q4 uses step=target_size_m; CST uses step=target_size_m/sqrt(2)
and a fixed diagonal, so every generated cell edge satisfies the target bound.
Counts/work/serialized bytes remain bounded by the existing mesh limits. Original
and generated meshes must separately pass the explicit topology/quality gate; this
profile cannot repair an invalid source mesh. Budget exhaustion never returns a mesh.

Generated interior IDs bind source region and subdivision indices. Shared boundary
IDs bind the same source endpoint IDs and a reduced rational edge fraction. Boundary
coordinates use the same ordered endpoints on both sides. Coincident coordinates
do not create a connection. Seed/settings/algorithm/code pins bind the cache and
mesh hash; the deterministic algorithm records that it does not use random seed.

## Physical data and provenance

Original node IDs and coordinates remain unchanged. Point supports and nodal loads
stay at their original nodes; the generator never infers a restrained edge from
restrained endpoints. Body-force intensities are copied to each child cell in N/m³;
edge-traction intensities are copied to the matching child boundary segments in Pa.
They are integrated with each actual cell/edge geometry and thickness by M20.
Materials, sections, cases, combinations and gravity retain their source values.
Source revision bytes remain immutable; a generated canonical model is a separate value.

The optional `AnalysisMesh.generation` extension contains original and generated
canonical models, the generated-model hash, child element/load source IDs, and node
coordinate weights. The weights form a partition of unity using source corners.
They describe **coordinate provenance only**: generated FE DOFs are independent;
these weights do not constrain FE displacement to the coarse corner field.

`CompiledNode.source_id`, `CompiledElement.source_id`, `entity_map` and `dof_map`
refer to the generated canonical input. `source_map`, quality cell source IDs,
render facet source IDs and reverse element ownership refer to original geometry.
New nodes have `node_owners.source_node_id=null`; original corners retain their ID.
Node source maps include the FE nodes with a nonzero coordinate weight from that
source node. The `generation.element_sources` map links generated result entity IDs
back to original geometry and the corresponding FE entries in `source_map`.

The mesh revision hash binds the original source. Its compiled hash binds the
generated canonical input under the stated revision UUID/compiler settings. The
artifact byte checksum additionally covers its full serialized payload. Old explicit
JSON omits new optional fields and still passes its original mesh-content hash.

## Numerical and storage boundary

Synthetic analytical cases explicitly apply balanced opposite edge tractions, with
the stated point supports. This makes uniform stress an exact solution without
inventing edge restraints. Independent tests check stress/strain formulations,
two-material extension, load resultants/moments, and quadratic body-force refinement.

Generated meshes use the same authorized, checksum-verified private M12 input
publication transaction. The original generation-stage evidence explicitly saved
generated canonical input as a new revision for an ordinary plan/Worker test.
Those historical observations remain unchanged. The subsequent
[frozen mesh-plan stage](frozen-mesh-plans.md) now consumes the selected artifact
directly while retaining the original revision and explicit analysis-model hash.

See [generation stage note](../implementation-notes/M21-generation.md) and
[installed examples](../examples/generated-mesh/README.md). M21 remains PARTIAL;
compatible boundary-member subdivision remains next work.
M22 is not started and user-owned 3D integration/M24 stays deferred.
