"""Shared explicit quality gate and source/FE/render assembly for generated profiles."""

from collections import defaultdict

from pydantic_core import to_jsonable_python

from fea_backend.domain.mesh import (
    AnalysisMesh,
    MeshBuildResult,
    MeshGeneratedEntity,
    MeshGeneration,
    MeshMemberSpan,
    MeshNodeInterpolation,
    MeshNodeOwners,
    MeshQualityReport,
    MeshRequest,
    MeshSourceMap,
    RenderFacet,
    RenderMember,
)
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.preprocessing.meshing import MAX_BYTES, build_mesh, encoded


def assemble_generated(
    request: MeshRequest,
    base: MeshQualityReport,
    geometry_hash: str,
    derived: CanonicalModel,
    element_sources: tuple[MeshGeneratedEntity, ...],
    load_sources: tuple[MeshGeneratedEntity, ...],
    interpolation: dict[str, MeshNodeInterpolation],
    member_spans: tuple[MeshMemberSpan, ...] = (),
) -> MeshBuildResult:
    source, settings = request.model, request.settings
    points = {n.id: n.coordinates for n in source.nodes}
    explicit_settings = settings.model_copy(
        update=dict(
            generator="explicit",
            generator_version=(
                "explicit-cartesian/1"
                if settings.generator_version == "structured-cartesian/1"
                else "explicit-planar/1"
            ),
            target_size_m=None,
            generation=None,
        )
    )
    checked = build_mesh(
        MeshRequest(model=derived, revision_id=request.revision_id, settings=explicit_settings)
    )
    if checked.mesh is None:
        parent_ids = {e.generated_id: e.source_id for e in element_sources}
        issues = tuple(
            i.model_copy(
                update=dict(entity_ids=tuple(sorted({parent_ids.get(n, n) for n in i.entity_ids})))
            )
            for i in checked.quality.issues
        )
        return MeshBuildResult(
            quality=base.model_copy(
                update=dict(issues=issues, topology_complete=False, passed=False)
            )
        )
    raw = checked.mesh
    parent_ids = {e.generated_id: e.source_id for e in element_sources}
    report = base.model_copy(
        update=dict(
            issues=(),
            topology_complete=True,
            passed=True,
            cells=tuple(
                c.model_copy(update=dict(source_entity_id=parent_ids[c.source_entity_id]))
                for c in raw.quality.cells
            ),
            connected_components=tuple(
                tuple(sorted({parent_ids[n] for n in group}))
                for group in raw.quality.connected_components
            ),
        )
    )
    facets = tuple(
        f.model_copy(update=dict(source_entity_id=parent_ids[f.source_entity_id]))
        for f in raw.render_facets
    )
    lines = tuple(
        line.model_copy(update=dict(source_entity_id=parent_ids[line.source_entity_id]))
        for line in raw.render_members
    )
    analysis_nodes = {n.source_id: n.analysis_id for n in raw.nodes}
    by_analysis = {e.analysis_id: e for e in raw.elements}
    node_renders: dict[str, set[str]] = defaultdict(set)
    element_renders: dict[str, set[str]] = defaultdict(set)
    render_items: tuple[RenderFacet | RenderMember, ...] = (*facets, *lines)
    for facet in render_items:
        element_renders[facet.source_entity_id].add(facet.render_id)
        for n in facet.analysis_node_ids:
            node_renders[n].add(facet.render_id)
    maps = []
    source_node_members: dict[str, set[str]] = defaultdict(set)
    region_elements: dict[str, list[str]] = defaultdict(list)
    region_nodes: dict[str, set[str]] = defaultdict(set)
    for n, row in interpolation.items():
        for source_id in row.source_node_ids:
            source_node_members[source_id].add(analysis_nodes[n])
    for element in raw.elements:
        source_id = parent_ids[element.source_id]
        region_elements[source_id].append(element.analysis_id)
        region_nodes[source_id].update(raw.nodes[i].analysis_id for i in element.node_indices)
    for source_node in source.nodes:
        ids = tuple(sorted(source_node_members[source_node.id]))
        maps.append(
            MeshSourceMap(
                source_entity_id=source_node.id,
                entity_kind="node",
                analysis_entity_ids=ids,
                analysis_node_ids=ids,
                render_entity_ids=tuple(sorted({r for n in ids for r in node_renders[n]})),
            )
        )
    for entity in source.elements:
        ids = tuple(region_elements[entity.id])
        nodes = tuple(sorted(region_nodes[entity.id]))
        maps.append(
            MeshSourceMap(
                source_entity_id=entity.id,
                entity_kind="element",
                analysis_entity_ids=ids,
                analysis_node_ids=nodes,
                render_entity_ids=tuple(sorted(element_renders[entity.id])),
            )
        )
    owners = tuple(
        MeshNodeOwners(
            analysis_node_id=o.analysis_node_id,
            source_node_id=o.source_node_id if o.source_node_id in points else None,
            source_element_ids=tuple(
                sorted({parent_ids[by_analysis[e].source_id] for e in o.analysis_element_ids})
            ),
            analysis_element_ids=o.analysis_element_ids,
        )
        for o in raw.node_owners
    )
    provenance = MeshGeneration(
        version=settings.generator_version,
        member_spans=member_spans,
        source_model=source,
        generated_model=derived,
        generated_model_hash=content_hash(derived),
        element_sources=tuple(element_sources),
        load_sources=tuple(load_sources),
        node_interpolation=tuple(interpolation[n] for n in sorted(interpolation)),
    )
    payload = raw.model_dump(mode="python")
    payload.update(
        revision_hash=base.revision_hash,
        geometry_hash=geometry_hash,
        cache_key=base.cache_key,
        generator_version=settings.generator_version,
        seed_effect="not_used_for_structured_mesh",
        settings=settings,
        generation=provenance,
        quality=report,
        render_facets=facets,
        render_members=lines,
        source_map=tuple(maps),
        node_owners=owners,
    )
    value = to_jsonable_python(payload)
    value["mesh_hash"] = digest(encoded({k: v for k, v in value.items() if k != "mesh_hash"}))
    mesh = AnalysisMesh.model_validate(value)
    if len(mesh.model_dump_json().encode()) > MAX_BYTES:
        return MeshBuildResult(
            quality=base.model_copy(
                update=dict(
                    issues=(
                        Issue(
                            code="MESH_RESOURCE_LIMIT",
                            message="Generated mesh artifact exceeds 8 MiB",
                            stage="geometry",
                        ),
                    ),
                    topology_complete=False,
                    passed=False,
                )
            )
        )
    return MeshBuildResult(quality=report, mesh=mesh)
