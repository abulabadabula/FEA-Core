"""Reuse existing source/FE/render assembly for the Cartesian quality gate."""

from collections import defaultdict

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.mesh import (
    AnalysisMesh,
    MeshEdge,
    MeshNodeOwners,
    MeshQualityReport,
    MeshRequest,
    MeshSourceMap,
    RenderFacet,
    RenderMember,
)
from fea_backend.domain.serialization import digest
from fea_backend.preprocessing.meshing import encoded


def assemble_explicit(
    request: MeshRequest,
    report: MeshQualityReport,
    geometry_hash: str,
    model: AnalysisModel,
    compiler: CompileSettings,
    plane_edges: dict[tuple[str, str], list[tuple[str, str, str]]],
    member_edges: dict[tuple[str, str], list[str]],
) -> AnalysisMesh:
    source_elements = {e.id: e for e in request.model.elements}
    by_source = {e.source_id: e for e in model.elements}
    node_elements: dict[str, list[str]] = defaultdict(list)
    for element in request.model.elements:
        for node_id in element.node_ids:
            node_elements[node_id].append(element.id)
    analysis_nodes = {n.source_id: n.analysis_id for n in model.nodes}
    facets: list[RenderFacet] = []
    for compiled_element in model.elements:
        if source_elements[compiled_element.source_id].kind != "surface":
            continue
        ids = source_elements[compiled_element.source_id].node_ids
        triangles = ((0, 1, 2),) if len(ids) == 3 else ((0, 1, 2), (0, 2, 3))
        for triangle in triangles:
            facets.append(
                RenderFacet(
                    render_id=f"render:facet:{len(facets)}",
                    analysis_element_id=compiled_element.analysis_id,
                    source_entity_id=compiled_element.source_id,
                    analysis_node_ids=(
                        analysis_nodes[ids[triangle[0]]],
                        analysis_nodes[ids[triangle[1]]],
                        analysis_nodes[ids[triangle[2]]],
                    ),
                )
            )
    render_members = tuple(
        RenderMember(
            render_id=f"render:member:{i}",
            analysis_element_id=member.analysis_id,
            source_entity_id=member.source_id,
            analysis_node_ids=(
                model.nodes[member.node_indices[0]].analysis_id,
                model.nodes[member.node_indices[1]].analysis_id,
            ),
        )
        for i, member in enumerate(
            e for e in model.elements if e.kind in {"frame2d", "truss2d", "frame3d"}
        )
    )
    renders_by_element: dict[str, list[str]] = defaultdict(list)
    renders_by_node: dict[str, list[str]] = defaultdict(list)
    render_topology: tuple[RenderFacet | RenderMember, ...] = (*facets, *render_members)
    for facet in render_topology:
        renders_by_element[facet.analysis_element_id].append(facet.render_id)
        for node_id in facet.analysis_node_ids:
            renders_by_node[node_id].append(facet.render_id)
    maps = []
    for mapping in model.entity_map:
        ids = (
            (analysis_nodes[mapping.source_entity_id],)
            if mapping.entity_kind == "node"
            else tuple(
                analysis_nodes[n] for n in source_elements[mapping.source_entity_id].node_ids
            )
        )
        renders = tuple(
            (renders_by_node if mapping.entity_kind == "node" else renders_by_element)[
                mapping.analysis_entity_id
            ]
        )
        maps.append(
            MeshSourceMap(
                source_entity_id=mapping.source_entity_id,
                entity_kind=mapping.entity_kind or "element",
                analysis_entity_ids=(mapping.analysis_entity_id,),
                analysis_node_ids=ids,
                render_entity_ids=renders,
            )
        )
    edges = tuple(
        MeshEdge(
            edge_id=f"mesh:edge:{i}",
            node_ids=(analysis_nodes[key[0]], analysis_nodes[key[1]]),
            plane_element_ids=tuple(
                sorted(by_source[o[0]].analysis_id for o in plane_edges.get(key, ()))
            ),
            member_element_ids=tuple(
                sorted(by_source[n].analysis_id for n in member_edges.get(key, ()))
            ),
        )
        for i, key in enumerate(sorted(set(plane_edges) | set(member_edges)))
    )
    mesh_owners = tuple(
        MeshNodeOwners(
            analysis_node_id=n.analysis_id,
            source_node_id=n.source_id,
            source_element_ids=tuple(sorted(node_elements[n.source_id])),
            analysis_element_ids=tuple(
                sorted(
                    by_source[compiled_element].analysis_id
                    for compiled_element in node_elements[n.source_id]
                )
            ),
        )
        for n in model.nodes
    )
    payload = dict(
        schema_version="fea-analysis-mesh/1.0",
        seed_effect="not_used_for_explicit_mesh",
        revision_id=request.revision_id,
        revision_hash=report.revision_hash,
        geometry_hash=geometry_hash,
        compiled_hash=model.compiled_hash,
        cache_key=report.cache_key,
        mesh_hash="sha256:" + "0" * 64,
        generator_version=request.settings.generator_version,
        implementation_hash=report.implementation_hash,
        settings=request.settings,
        compiler_settings=compiler,
        dof_map=model.dof_map,
        nodes=model.nodes,
        elements=model.elements,
        entity_map=model.entity_map,
        source_map=tuple(maps),
        node_owners=mesh_owners,
        edges=edges,
        render_facets=tuple(facets),
        render_members=render_members,
        quality=report,
    )
    # Canonical JSON roundtrip before hashing gives one public immutable representation.
    from pydantic_core import to_jsonable_python

    payload_json = to_jsonable_python(payload)
    payload_json["mesh_hash"] = digest(
        encoded({k: v for k, v in payload_json.items() if k != "mesh_hash"})
    )
    mesh = AnalysisMesh.model_validate(payload_json)
    return mesh
