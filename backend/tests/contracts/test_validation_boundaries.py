import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from fea_backend.cli import main
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import CanonicalModel, Material
from fea_backend.domain.sections import circular_properties, shear_modulus
from fea_backend.errors import BackendError
from fea_backend.preprocessing.importers import import_document

ROOT = Path(__file__).resolve().parents[2]


def test_revision_loader_rejects_cross_reference(cantilever):
    cantilever["elements"][0]["section_id"] = "section:missing"
    with pytest.raises(BackendError) as failure:
        load_canonical(cantilever)
    assert failure.value.pointer == "/elements/0/section_id"


def test_duplicate_ids_and_invalid_namespace(cantilever):
    cantilever["nodes"].append(cantilever["nodes"][0].copy())
    with pytest.raises(BackendError) as failure:
        load_canonical(cantilever)
    assert failure.value.code == "DUPLICATE_ID"
    cantilever["nodes"][0]["id"] = "../../dangerous"
    with pytest.raises(ValidationError):
        CanonicalModel.model_validate(cantilever)


@pytest.mark.parametrize("unit,location", [("N", "node"), ("rad", "support")])
def test_result_cannot_use_wrong_quantity_unit_or_location(unit, location):
    with pytest.raises(ValidationError, match="RESULT_FIELD_INVALID"):
        ResultField(
            field="nodal_rotation",
            unit=unit,
            location=location,
            coordinate_system="global",
            entity_id="node:1",
            case_id="case:1",
            components=(0, 0, 0),
        )


@pytest.mark.parametrize("value", [True, "200000", None])
def test_model_material_requires_actual_numbers(cantilever, value):
    cantilever["materials"][0]["E"] = value
    with pytest.raises(ValidationError):
        CanonicalModel.model_validate(cantilever)


def test_circle_rejects_conflicting_explicit_torsion():
    value = json.loads((ROOT / "examples/source/fea3d-frame.json").read_bytes())
    value["library"]["sections"][0]["torsion"] = {"J": 1, "unit": "mm4", "source": "test"}
    result = import_document(json.dumps(value).encode(), "frontend-fea3d-v2")
    assert result.canonical_model is None
    assert any(issue.code == "SECTION_PROPERTIES_INCONSISTENT" for issue in result.issues)


def test_wrapper_cannot_hide_top_level_physical_fields():
    value = json.loads((ROOT / "examples/source/fea3d-frame.json").read_bytes())
    value["loads"] = []
    result = import_document(json.dumps(value).encode(), "frontend-fea3d-v2")
    assert result.canonical_model is None
    assert any(issue.pointer == "/loads" for issue in result.issues)


@pytest.mark.parametrize("diameter,thickness", [(0, None), (2, 1), (2, -1), (float("inf"), None)])
def test_circular_geometry_rejects_invalid_dimensions(diameter, thickness):
    with pytest.raises(BackendError):
        circular_properties(diameter, thickness)


def test_shear_service_does_not_guess_poisson_ratio():
    assert shear_modulus(Material(id="material:test", E=200e9, nu=0.25)) == 80e9
    with pytest.raises(BackendError) as failure:
        shear_modulus(Material(id="material:test", E=200e9))
    assert failure.value.code == "MATERIAL_PROPERTY_MISSING"


def test_cli_import_success_incomplete_and_missing_file(capsys):
    assert (
        main(
            [
                "import-model",
                str(ROOT / "examples/source/fea3d-frame.json"),
                "--profile",
                "frontend-fea3d-v2",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["status"] == "normalized"
    assert (
        main(
            [
                "import-model",
                str(ROOT / "examples/source/fea3d-frame-missing-j.json"),
                "--profile",
                "frontend-fea3d-v2",
            ]
        )
        == 2
    )
    response = json.loads(capsys.readouterr().out)
    assert response["status"] == "incomplete"
    assert response["model"] is None
    assert (
        main(
            [
                "import-model",
                str(ROOT / "examples/source/nonexistent.json"),
                "--profile",
                "frontend-fea3d-v2",
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out)["code"] == "SOURCE_READ_FAILED"
