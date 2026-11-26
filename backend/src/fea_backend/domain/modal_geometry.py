"""Frozen compiled nodal geometry, separate from modal amplitudes and static fields."""

import hashlib
import json
import struct
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Dof, Identifier, Vector


class ModalGeometryNode(Contract):
    node_id: Identifier
    analysis_id: Identifier
    source_id: Identifier
    coordinates: Vector
    dofs: Annotated[tuple[Dof, ...], Field(min_length=1, max_length=6)]
    generated_for_member: Identifier | None = None
    rigid_reference_node_id: Identifier | None = None


class ModalGeometryElement(Contract):
    analysis_id: Identifier
    input_id: Identifier
    source_id: Identifier
    kind: Literal["frame2d", "truss2d", "plane3", "plane4", "frame3d", "shell3", "shell4"]
    node_ids: Annotated[tuple[Identifier, ...], Field(min_length=2, max_length=4)]


class ModalViewGeometry(Contract):
    schema_version: Literal["fea-modal-geometry/1"] = "fea-modal-geometry/1"
    coordinate_system: Literal["global"] = "global"
    length_unit: Literal["m"] = "m"
    compiled_hash: Hash
    mesh_hash: Hash | None = None
    nodes: Annotated[tuple[ModalGeometryNode, ...], Field(min_length=1, max_length=6000)]
    elements: Annotated[tuple[ModalGeometryElement, ...], Field(min_length=1, max_length=2000)]
    rigid_links: Annotated[tuple[tuple[Identifier, Identifier], ...], Field(max_length=6000)] = ()

    @model_validator(mode="after")
    def topology(self) -> Self:
        nodes = {n.node_id: n for n in self.nodes}
        if (
            len(nodes) != len(self.nodes)
            or len({n.analysis_id for n in self.nodes}) != len(self.nodes)
            or len({e.analysis_id for e in self.elements}) != len(self.elements)
            or sum(len(n.dofs) for n in self.nodes) > 6000
            or any(len(set(n.dofs)) != len(n.dofs) for n in self.nodes)
            or any(
                len(e.node_ids)
                != {
                    "frame2d": 2,
                    "truss2d": 2,
                    "plane3": 3,
                    "plane4": 4,
                    "frame3d": 2,
                    "shell3": 3,
                    "shell4": 4,
                }[e.kind]
                or len(set(e.node_ids)) != len(e.node_ids)
                or any(i not in nodes for i in e.node_ids)
                for e in self.elements
            )
            or len(set(self.rigid_links)) != len(self.rigid_links)
            or any(a not in nodes or b not in nodes or a == b for a, b in self.rigid_links)
            or set(self.rigid_links)
            != {
                (n.rigid_reference_node_id, n.node_id)
                for n in self.nodes
                if n.rigid_reference_node_id is not None
            }
        ):
            raise ValueError("MODAL_GEOMETRY_TOPOLOGY_INVALID")
        return self

    def checksum(self) -> str:
        # Portable token: sorted UTF-8 JSON, coordinates encoded as little-endian
        # IEEE754 hex strings. This avoids Python/JS decimal formatting differences.
        value = self.model_dump(mode="json")
        for node in value["nodes"]:
            node["coordinates"] = ["f64:" + struct.pack("<d", x).hex() for x in node["coordinates"]]
        data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        return "sha256:" + hashlib.sha256(data).hexdigest()


class ModalGeometryOverview(Contract):
    result_id: UUID
    job_id: UUID
    revision_id: UUID
    plan_id: UUID
    attempt_id: UUID
    revision_hash: Hash
    plan_hash: Hash
    compiled_hash: Hash
    implementation_hash: Hash
    raw_checksum: Hash
    mesh_hash: Hash | None
    geometry: ModalViewGeometry | None
    geometry_hash: Hash | None
    shape_is_physical_displacement: Literal[False] = False

    @model_validator(mode="after")
    def binding(self) -> Self:
        if self.geometry is None:
            if self.geometry_hash is not None:
                raise ValueError("MODAL_GEOMETRY_BINDING_INVALID")
        elif (
            self.geometry.compiled_hash != self.compiled_hash
            or self.geometry.mesh_hash != self.mesh_hash
            or self.geometry.checksum() != self.geometry_hash
        ):
            raise ValueError("MODAL_GEOMETRY_BINDING_INVALID")
        return self
