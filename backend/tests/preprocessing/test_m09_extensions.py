"""M09 input extensions: no numerical solver or production capability claim here."""

import copy
import json
import math
from uuid import UUID

import pytest
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileRequest, CompileSettings, PrescribedDisplacement
from fea_backend.domain.models import CanonicalModel, Frame2D, Truss2D, Truss2DSection
from fea_backend.domain.serialization import canonical_bytes, content_hash
from fea_backend.domain.validation import reference_issues
from fea_backend.preprocessing.compiler import compile_model


def compile_input(raw, settings=None):
    model = CanonicalModel.model_validate(raw)
    return compile_model(
        model,
        CompileRequest(
            revision_id=UUID(int=7),
            revision_hash=content_hash(model),
            settings=settings or CompileSettings(),
        ),
    )


def axial_bar(cantilever):
    raw = copy.deepcopy(cantilever)
    raw["sections"][0] = {
        "id": "sec:1",
        "kind": "truss2d",
        "material_id": "mat:steel",
        "A": 0.01,
    }
    raw["elements"][0] = {
        "id": "truss:1",
        "kind": "truss2d",
        "node_ids": ["node:1", "node:2"],
        "section_id": "sec:1",
    }
    raw["supports"] = [
        {"node_id": "node:1", "fixed_dofs": ["UX", "UY"]},
        {"node_id": "node:2", "fixed_dofs": ["UY"]},
    ]
    raw["loads"][0]["force"] = [1000.0, 0.0, 0.0]
    return raw


def test_old_canonical_bytes_and_hash_survive_empty_planar_release_extension(cantilever):
    model = CanonicalModel.model_validate(cantilever)
    assert content_hash(model) == (
        "sha256:af4201830559c587feb1e826e18a1d1e4fcfad59fb8b47abd6fbc3ea896edcd3"
    )
    before = canonical_bytes(model)
    assert "releases_i" not in model.elements[0].model_dump()
    assert "releases_j" not in model.elements[0].model_dump(mode="json")
    cantilever["elements"][0].update(releases_i=[], releases_j=[])
    assert canonical_bytes(CanonicalModel.model_validate(cantilever)) == before
    assert canonical_bytes(CanonicalModel.model_validate_json(model.model_dump_json())) == before


def test_nonempty_release_is_canonical_data_and_changes_hash(cantilever):
    before = content_hash(CanonicalModel.model_validate(cantilever))
    cantilever["elements"][0]["releases_j"] = ["RZ"]
    model = CanonicalModel.model_validate(cantilever)
    assert content_hash(model) != before
    assert json.loads(canonical_bytes(model))["model"]["elements"][0]["releases_j"] == ["RZ"]
    assert CanonicalModel.model_validate_json(model.model_dump_json()) == model


@pytest.mark.parametrize("end", ["releases_i", "releases_j"])
def test_planar_release_keeps_every_rotational_dof(cantilever, end):
    cantilever["elements"][0][end] = ["RZ"]
    result = compile_input(cantilever)
    assert result.report.compilation_ready
    assert result.model is not None
    assert len(result.model.dofs) == 6
    assert getattr(result.model.elements[0], end) == ("RZ",)
    assert ("node:1", "RZ") in result.model.dofs and ("node:2", "RZ") in result.model.dofs
    assert "RELEASE_STABILITY_UNCHECKED" in {i.code for i in result.report.issues}


def test_both_planar_rotational_releases_do_not_silently_delete_joint_rotations(cantilever):
    cantilever["elements"][0].update(releases_i=["RZ"], releases_j=["RZ"])
    result = compile_input(cantilever)
    assert result.report.compilation_ready and result.model is not None
    assert len(result.model.dofs) == 6  # The native solver must diagnose unsupported mechanisms.
    assert result.model.elements[0].releases_i == result.model.elements[0].releases_j == ("RZ",)


def test_duplicate_planar_release_has_located_error(cantilever):
    cantilever["elements"][0]["releases_j"] = ["RZ", "RZ"]
    result = compile_input(cantilever)
    assert result.model is None
    assert any(
        i.code == "DUPLICATE_DOF" and i.pointer == "/elements/0/releases_j"
        for i in result.report.issues
    )


@pytest.mark.parametrize("unsupported", ["UX", "UY", "UZ", "RX", "RY"])
def test_planar_translation_or_out_of_plane_release_is_rejected(cantilever, unsupported):
    with pytest.raises(ValidationError):
        Frame2D.model_validate({**cantilever["elements"][0], "releases_j": [unsupported]})


def test_truss_discriminators_and_translations_only(cantilever):
    raw = axial_bar(cantilever)
    model = CanonicalModel.model_validate(raw)
    assert isinstance(model.elements[0], Truss2D)
    assert isinstance(model.sections[0], Truss2DSection)
    assert not reference_issues(model)
    result = compile_input(raw)
    assert result.report.compilation_ready and result.model is not None
    assert result.model.dofs == (
        ("node:1", "UX"),
        ("node:1", "UY"),
        ("node:2", "UX"),
        ("node:2", "UY"),
    )
    element = result.model.elements[0]
    assert element.kind == "truss2d" and element.formulation == "linear_axial"
    assert element.dof_indices == (0, 1, 2, 3) and element.measure == 3.0
    assert result.model.loads[0].nodal_values == ((2, 1000.0),)
    assert result.model.canonical_snapshot == canonical_bytes(model)


def test_truss_and_frame_share_translations_without_truss_rotation(cantilever):
    cantilever["nodes"].append({"id": "node:3", "coordinates": [6.0, 0.0, 0.0]})
    cantilever["sections"].append(
        {"id": "sec:truss", "kind": "truss2d", "material_id": "mat:steel", "A": 0.02}
    )
    cantilever["elements"].append(
        {
            "id": "truss:1",
            "kind": "truss2d",
            "node_ids": ["node:2", "node:3"],
            "section_id": "sec:truss",
        }
    )
    result = compile_input(cantilever)
    assert result.report.compilation_ready and result.model is not None
    frame, truss = result.model.elements
    assert frame.dof_indices == (0, 1, 2, 3, 4, 5)
    assert truss.dof_indices == (3, 4, 6, 7)
    assert ("node:2", "RZ") in result.model.dofs
    assert ("node:3", "RZ") not in result.model.dofs


def test_truss_uniform_and_selfweight_loads_preserve_local_components(cantilever):
    raw = axial_bar(cantilever)
    raw["nodes"][1]["coordinates"] = [3.0, 4.0, 0.0]
    raw["gravity"] = [0.0, -10.0, 0.0]
    raw["load_patterns"][0]["self_weight_multiplier"] = 1.0
    raw["loads"].append(
        {
            "id": "load:uniform",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "truss:1",
            "coordinate_system": "global",
            "value": [10.0, 0.0, 0.0],
        }
    )
    result = compile_input(raw)
    assert result.report.compilation_ready and result.model is not None
    explicit = next(load for load in result.model.loads if load.source_id == "load:uniform")
    generated = next(load for load in result.model.loads if load.origin == "self_weight")
    assert explicit.kind == generated.kind == "uniform_frame"
    assert explicit.coordinate_system == generated.coordinate_system == "local"
    assert explicit.values == pytest.approx((6.0, -8.0, 0.0))
    assert generated.values == pytest.approx((-628.0, -471.0, 0.0))
    # Transverse components remain explicit so the adapter can reject them; none is discarded.
    assert generated.values[1] != 0.0


def test_inclined_truss_global_axial_load_has_exact_zero_transverse_component(cantilever):
    raw = axial_bar(cantilever)
    raw["nodes"][1]["coordinates"] = [1.0, 3.0, 0.0]
    raw["loads"] = [
        {
            "id": "load:axial",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "truss:1",
            "coordinate_system": "global",
            "value": [3.0, 9.0, 0.0],
        },
        {
            "id": "load:tiny_transverse",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "truss:1",
            "coordinate_system": "local",
            "value": [3.0, 1e-15, 0.0],
        },
    ]
    result = compile_input(raw)
    assert result.report.compilation_ready and result.model is not None
    axial, transverse = result.model.loads
    assert axial.source_id == "load:axial"
    assert axial.values == (pytest.approx(3.0 * math.sqrt(10.0)), 0.0, 0.0)
    assert transverse.values == (3.0, 1e-15, 0.0)


def test_inclined_truss_parallel_selfweight_has_exact_zero_transverse_component(cantilever):
    raw = axial_bar(cantilever)
    raw["nodes"][1]["coordinates"] = [1.0, 3.0, 0.0]
    raw["gravity"] = [1.0, 3.0, 0.0]
    raw["load_patterns"][0]["self_weight_multiplier"] = 1.0
    result = compile_input(raw)
    assert result.report.compilation_ready and result.model is not None
    weight = next(load for load in result.model.loads if load.origin == "self_weight")
    assert weight.values == (pytest.approx(78.5 * math.sqrt(10.0)), 0.0, 0.0)


def test_truss_nonzero_settlement_retains_only_real_supported_dofs(cantilever):
    result = compile_input(
        axial_bar(cantilever),
        CompileSettings(
            prescribed_displacements=(
                PrescribedDisplacement(node_id="node:1", dof="UX", value=0.002),
            )
        ),
    )
    assert result.report.compilation_ready and result.model is not None
    assert result.model.dof_map.entries[0].prescribed_value == 0.002
    assert len(result.model.dofs) == 4


def test_truss_moment_is_an_inactive_load_error(cantilever):
    raw = axial_bar(cantilever)
    raw["loads"][0]["moment"] = [0.0, 0.0, 1.0]
    result = compile_input(raw)
    assert result.model is None
    assert "LOAD_ON_INACTIVE_DOF" in {i.code for i in result.report.issues}


@pytest.mark.parametrize("problem", ["wrong_section", "zero_length", "spatial"])
def test_truss_reference_and_geometry_errors_are_not_plane_fallbacks(cantilever, problem):
    raw = axial_bar(cantilever)
    if problem == "wrong_section":
        raw["sections"][0] = cantilever["sections"][0]
        expected = "REFERENCE_NOT_FOUND"
    elif problem == "zero_length":
        raw["nodes"][1]["coordinates"] = [0.0, 0.0, 0.0]
        expected = "ZERO_LENGTH_ELEMENT"
    else:
        raw.update(dimension=3, coordinate_system={"plane": "XYZ", "up_axis": "Z"})
        expected = "DIMENSION_MISMATCH"
    result = compile_input(raw)
    assert result.model is None
    assert expected in {i.code for i in result.report.issues}
