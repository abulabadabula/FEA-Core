"""Map the actual compiled nodes/FE elements; no new FE calculation or recovery."""

from fea_backend.domain.compilation import DofEntry
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.modal_geometry import (
    ModalGeometryElement,
    ModalGeometryNode,
    ModalViewGeometry,
)
from fea_backend.errors import BackendError


def build_modal_geometry(
    model: AnalysisModel, mesh: FrozenMeshBinding | None = None
) -> ModalViewGeometry:
    by_analysis: dict[str, list[DofEntry]] = {}
    for entry in model.dof_map.entries:
        by_analysis.setdefault(entry.analysis_node_id, []).append(entry)
    nodes = []
    for node in model.nodes:
        entries = by_analysis.get(node.analysis_id, [])
        if not entries:
            continue
        ids = {e.node_id for e in entries}
        if len(ids) != 1:
            raise BackendError("MODAL_GEOMETRY_INVALID", "Compiled node has inconsistent DOF keys")
        nodes.append(
            ModalGeometryNode(
                node_id=entries[0].node_id,
                analysis_id=node.analysis_id,
                source_id=node.source_id,
                coordinates=node.coordinates,
                dofs=tuple(e.dof for e in entries),
                generated_for_member=node.generated_for_member,
                rigid_reference_node_id=node.rigid_reference_node_id,
            )
        )
    keys = {n.analysis_id: n.node_id for n in nodes}
    parents = {e.analysis_id: e for e in mesh.elements} if mesh else {}
    elements = []
    for element in model.elements:
        if element.kind not in {
            "frame2d",
            "truss2d",
            "plane3",
            "plane4",
            "frame3d",
            "shell3",
            "shell4",
        }:
            raise BackendError("MODAL_GEOMETRY_INVALID", "Unsupported compiled modal element")
        parent = parents.get(element.analysis_id)
        if mesh and (parent is None or parent.input_id != element.source_id):
            raise BackendError("MODAL_GEOMETRY_INVALID", "Frozen mesh element mapping differs")
        elements.append(
            ModalGeometryElement(
                analysis_id=element.analysis_id,
                input_id=element.source_id,
                source_id=parent.source_id if parent else element.source_id,
                kind=element.kind,
                node_ids=tuple(keys[model.nodes[i].analysis_id] for i in element.node_indices),
            )
        )
    return ModalViewGeometry(
        compiled_hash=model.compiled_hash,
        mesh_hash=mesh.mesh_hash if mesh else None,
        nodes=tuple(nodes),
        elements=tuple(elements),
        rigid_links=tuple(
            (n.rigid_reference_node_id, n.node_id)
            for n in nodes
            if n.rigid_reference_node_id is not None
        ),
    )
