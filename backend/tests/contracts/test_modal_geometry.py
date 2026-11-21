"""Actual compiled topology and independent rigid-face coordinate expectations."""

import json
from uuid import UUID

import pytest

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.modal_geometry import ModalViewGeometry
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.importers import import_document
from fea_backend.preprocessing.modal_geometry import build_modal_geometry
from tests.evidence import completion_evidence
from tests.r07_cases import document


def body_geometry():
    imported = import_document(json.dumps(document("body")).encode(), "frontend-fea3d-workspace-v1")
    source = imported.canonical_model
    assert source is not None, imported.issues
    compiled = compile_model(
        source,
        CompileRequest(
            revision_id=UUID(int=12),
            revision_hash=content_hash(source),
            settings=CompileSettings(
                constraint_policy="spatial_rigid_3d", shell_policy="planar_surface_cartesian"
            ),
        ),
    ).model
    assert compiled is not None
    return source, compiled, build_modal_geometry(compiled)


def test_actual_rigid_faces_have_authoritative_coordinates_dofs_and_links():
    source, compiled, geometry = body_geometry()
    assert len(source.nodes) == 6 and len(geometry.nodes) == 8
    faces = [n for n in geometry.nodes if n.generated_for_member]
    assert [n.coordinates for n in faces] == [(2, 0, 3), (4, 0, 3)]
    assert [n.rigid_reference_node_id for n in faces] == ["node:5", "node:6"]
    assert set(geometry.rigid_links) == {("node:5", faces[0].node_id), ("node:6", faces[1].node_id)}
    assert geometry.elements[0].node_ids == tuple(n.node_id for n in faces)
    assert {(n.node_id, d) for n in geometry.nodes for d in n.dofs} == {
        (e.node_id, e.dof) for e in compiled.dof_map.entries
    }
    assert geometry.compiled_hash == compiled.compiled_hash
    target = completion_evidence("R12") / "geometry-fixtures.json"
    target.write_text(
        json.dumps(
            dict(geometry=geometry.model_dump(mode="json"), checksum=geometry.checksum()), indent=2
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("fault", ["node", "edge", "dof", "link"])
def test_corrupt_geometry_topology_is_not_accepted(fault):
    _, _, geometry = body_geometry()
    value = geometry.model_dump(mode="json")
    if fault == "node":
        value["nodes"][1]["node_id"] = value["nodes"][0]["node_id"]
    elif fault == "edge":
        value["elements"][0]["node_ids"][0] = "missing"
    elif fault == "dof":
        value["nodes"][0]["dofs"].append(value["nodes"][0]["dofs"][0])
    else:
        value["rigid_links"] = []
    with pytest.raises(ValueError):
        ModalViewGeometry.model_validate(value)


def test_geometry_checksum_covers_coordinates_and_source_identity():
    _, _, geometry = body_geometry()
    for change in ("coordinates", "source_id"):
        value = geometry.model_dump(mode="json")
        if change == "coordinates":
            value["nodes"][0]["coordinates"][0] += 0.01
        else:
            value["elements"][0]["source_id"] = "another-parent"
        assert ModalViewGeometry.model_validate(value).checksum() != geometry.checksum()


def test_generated_mesh_preserves_fe_nodes_cells_and_original_parents():
    from fea_backend.domain.mesh import MeshRequest
    from fea_backend.domain.mesh_binding import FrozenMeshBinding
    from fea_backend.domain.serialization import digest
    from fea_backend.preprocessing.mesh_execution import mesh_elements
    from fea_backend.preprocessing.meshing import build_mesh
    from tests.r10_cases import wall_piers

    source = CanonicalModel.model_validate(wall_piers())
    result = build_mesh(
        MeshRequest.model_validate(
            dict(
                model=source.model_dump(mode="json"),
                revision_id=str(UUID(int=12)),
                settings=dict(
                    generator="generate",
                    generator_version="structured-cartesian/1",
                    target_size_m=1,
                ),
            )
        )
    )
    assert result.mesh is not None
    mesh = result.mesh
    generated = mesh.generation.generated_model
    binding = FrozenMeshBinding(
        artifact_id=UUID(int=8),
        checksum=digest(mesh.model_dump_json().encode()),
        byte_length=len(mesh.model_dump_json().encode()),
        mesh_hash=mesh.mesh_hash,
        cache_key=mesh.cache_key,
        source_revision_hash=content_hash(source),
        analysis_model_hash=content_hash(generated),
        implementation_hash=mesh.implementation_hash,
        generator_version=mesh.generator_version,
        elements=mesh_elements(mesh),
    )
    compiled = compile_model(
        generated,
        CompileRequest(
            revision_id=UUID(int=12),
            revision_hash=content_hash(generated),
            settings=mesh.compiler_settings,
        ),
    ).model
    assert compiled is not None
    geometry = build_modal_geometry(compiled, binding)
    assert geometry.mesh_hash == mesh.mesh_hash
    assert len(geometry.nodes) > len(source.nodes)
    assert {e.source_id for e in geometry.elements} <= {e.id for e in source.elements}
    assert {e.input_id for e in geometry.elements} == {e.source_id for e in compiled.elements}
    assert {n.node_id for n in geometry.nodes} == {e.node_id for e in compiled.dof_map.entries}
