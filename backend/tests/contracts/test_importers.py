import copy
import json
import math
from pathlib import Path

import pytest

from fea_backend.domain.models import Frame3DSection, Material
from fea_backend.domain.sections import circular_properties
from fea_backend.domain.serialization import digest
from fea_backend.preprocessing.importers import import_document

ROOT = Path(__file__).resolve().parents[2] / "examples/source"


def source(name):
    return (ROOT / name).read_bytes()


def imported(value, profile="frontend-fea3d-v2"):
    return import_document(json.dumps(value).encode(), profile)


@pytest.mark.parametrize(
    "filename,profile",
    [
        ("fea2d-frame.json", "frontend-fea2d-v1"),
        ("fea2d-area.json", "frontend-fea2d-v1"),
        ("fea2d-geometry.json", "frontend-fea2d-v1"),
        ("fea3d-frame.json", "frontend-fea3d-v2"),
        ("fea3d-shell.json", "frontend-fea3d-v2"),
    ],
)
def test_valid_fixtures_are_complete_and_source_is_retained(filename, profile):
    raw = source(filename)
    result = import_document(raw, profile)
    assert result.canonical_model is not None, result.issues
    assert result.source_json == raw
    assert result.source_hash == digest(raw)
    assert result.normalized_json is not None
    assert result.mapping


def test_mixed_material_units():
    two = import_document(source("fea2d-frame.json"), "frontend-fea2d-v1").canonical_model
    three = import_document(source("fea3d-frame.json"), "frontend-fea3d-v2").canonical_model
    assert two.materials[0].E == three.materials[0].E == 200000000000
    assert two.sections[0].A == 0.01
    assert two.sections[0].Iz == 8.33e-6
    assert two.materials[0].nu is None
    assert two.materials[0].mass_density is None
    assert three.materials[0].mass_density == 7850


def test_missing_j_preserves_draft_and_locates_source():
    result = import_document(source("fea3d-frame-missing-j.json"), "frontend-fea3d-v2")
    assert result.canonical_model is None
    issue = next(i for i in result.issues if i.code == "SECTION_PROPERTY_MISSING")
    assert issue.pointer == "/library/sections/0/J"
    draft = json.loads(result.normalized_json)
    assert draft["sections"][0]["A"] == pytest.approx(0.06)
    assert draft["sections"][0]["Iy"] == pytest.approx(0.00045)
    assert draft["sections"][0]["Iz"] == pytest.approx(0.0002)
    assert "J" not in draft["sections"][0]


def test_explicit_j_with_provenance_non_square_axes_and_rotation():
    value = json.loads(source("fea3d-frame-missing-j.json"))
    value["library"]["sections"][0]["torsion"] = {
        "J": 12000000,
        "unit": "mm4",
        "source": "Synthetic externally supplied property",
    }
    result = imported(value)
    assert result.canonical_model is not None, result.issues
    section = result.canonical_model.sections[0]
    frame = result.canonical_model.elements[0]
    assert section.Iy == pytest.approx(0.00045)
    assert section.Iz == pytest.approx(0.0002)
    assert section.J == pytest.approx(0.000012)
    assert frame.rotation == pytest.approx(math.pi / 2)
    assert frame.releases_j == ("RZ",)
    assert frame.release_coordinates == "local"
    # Rotation conversion does not exchange the stored section axes.
    assert result.canonical_model.supports[0].coordinate_system == "global"


def test_explicit_j_requires_source():
    value = json.loads(source("fea3d-frame-missing-j.json"))
    value["library"]["sections"][0]["torsion"] = {"J": 1, "unit": "mm4", "source": ""}
    result = imported(value)
    assert result.canonical_model is None
    assert result.issues[0].code == "SECTION_PROPERTY_PROVENANCE_REQUIRED"


def test_missing_library_does_not_guess_properties():
    result = import_document(source("fea3d-missing-library.json"), "frontend-fea3d-v2")
    assert result.canonical_model is None
    assert result.issues[0].code == "PROPERTY_LIBRARY_MISSING"
    assert result.issues[0].pointer == "/library"
    assert json.loads(result.normalized_json)["materials"] == []


def test_body_force_and_surface_traction_and_nodal_moment():
    two = import_document(source("fea2d-area.json"), "frontend-fea2d-v1").canonical_model
    three = import_document(source("fea3d-shell.json"), "frontend-fea3d-v2").canonical_model
    body, traction = two.loads[1], three.loads[1]
    assert body.kind == "body_force"
    assert body.value == (2000, -3000, 0)  # N/m³, not N/m²
    assert traction.kind == "surface_traction"
    assert traction.value == (0, 0, -2000)  # N/m²
    assert two.loads[0].moment == (0, 0, 500)
    assert three.loads[0].moment == (0, 500, 0)
    assert two.loads[0].force == (0, -1000, 0)


def test_geometry_does_not_create_loads_selfweight_or_gravity():
    result = import_document(source("fea2d-geometry.json"), "frontend-fea2d-v1")
    model = result.canonical_model
    assert model.loads == model.load_cases == model.load_patterns == ()
    assert model.gravity is None


def test_legacy_keeps_geometry_as_incomplete_draft():
    result = import_document(source("fea3d-legacy.json"), "frontend-fea3d-legacy-v0")
    assert result.canonical_model is None
    assert any(i.code == "PROPERTY_LIBRARY_MISSING" for i in result.issues)
    draft = json.loads(result.normalized_json)
    assert draft["elements"][0]["node_ids"] == ["node:1", "node:2"]
    assert draft["load_patterns"] == []
    assert draft["nodes"][1]["coordinates"] == [3, 0, 0]


def test_dynamic_mass_cases_and_combination_preserved_without_running_them():
    value = json.loads(source("fea3d-frame.json"))
    model = value["model"]
    model["loadCases"].extend(
        [
            {
                "id": 2,
                "name": "Modal",
                "type": "Modal",
                "massSourceId": 1,
                "modes": 3,
                "method": "Eigen",
            },
            {
                "id": 3,
                "name": "History",
                "type": "Linear Modal Time History",
                "modalCaseId": 2,
                "damping": 0.05,
                "timeStep": 0.01,
                "steps": 100,
                "excitations": [{"direction": "UX", "functionId": 1, "scale": 2.5}],
            },
        ]
    )
    original = copy.deepcopy(value)
    result = imported(value)
    assert result.canonical_model is not None, result.issues
    canonical = result.canonical_model
    assert canonical.functions[0].points[1] == (1, 1)
    assert canonical.load_cases[2].excitations[0].scale == 2.5  # m/s²; not multiplied by g
    assert canonical.load_cases[2].modal_case_id == "case:2"
    assert canonical.mass_sources[0].gravity == 9.80665
    assert canonical.load_combinations[0].kind == "linear_add"
    assert value == original


@pytest.mark.parametrize(
    "diameter,thickness,area,inertia,torsion",
    [
        (2.0, None, math.pi, math.pi / 4, math.pi / 2),
        (2.0, 0.5, 3 * math.pi / 4, 15 * math.pi / 64, 15 * math.pi / 32),
    ],
)
def test_circular_properties_against_analytical_integrals(
    diameter, thickness, area, inertia, torsion
):
    actual = circular_properties(diameter, thickness)
    assert (actual.A, actual.Iy, actual.Iz, actual.J) == pytest.approx(
        (area, inertia, inertia, torsion), rel=1e-14
    )


def test_isotropic_g_consistency():
    assert Material(id="material:test", E=200e9, nu=0.25, G=80e9).G == 80e9
    with pytest.raises(ValueError, match="MATERIAL_INCONSISTENT"):
        Material(id="material:test", E=200e9, nu=0.25, G=60e9)


@pytest.mark.parametrize(
    "raw,profile,code",
    [
        (b"{", "frontend-fea2d-v1", "SOURCE_JSON_INVALID"),
        (b"{}", "guess", "UNIT_PROFILE_REQUIRED"),
        (b'{"version":NaN}', "frontend-fea2d-v1", "NONFINITE_VALUE"),
        (b'{"version":1,"version":2}', "frontend-fea2d-v1", "DUPLICATE_JSON_KEY"),
        (b'{"version":2}', "frontend-fea2d-v1", "SOURCE_VERSION_UNSUPPORTED"),
    ],
)
def test_invalid_sources_are_diagnosed(raw, profile, code):
    result = import_document(raw, profile)
    assert result.canonical_model is None
    assert result.issues[0].code == code


def test_unknown_physical_field_does_not_silently_disappear():
    value = json.loads(source("fea3d-frame.json"))
    value["model"]["frames"][0]["pretension"] = 100
    result = imported(value)
    assert result.canonical_model is None
    assert result.issues[0].pointer == "/model/frames/0/pretension"
    assert json.loads(result.source_json)["model"]["frames"][0]["pretension"] == 100


def test_bad_reference_and_numeric_bool_and_size_limit():
    result = import_document(source("invalid-reference.json"), "frontend-fea2d-v1")
    assert result.canonical_model is None
    assert any(i.code == "REFERENCE_NOT_FOUND" for i in result.issues)
    value = json.loads(source("fea3d-frame.json"))
    value["model"]["nodes"][0]["x"] = True
    assert imported(value).issues[0].pointer == "/model/nodes/0/x"
    assert (
        import_document(b"{}", "frontend-fea2d-v1", max_bytes=1).issues[0].code == "INPUT_TOO_LARGE"
    )


def test_section_contract_cannot_omit_j():
    with pytest.raises(ValueError):
        Frame3DSection(id="section:test", material_id="material:test", A=1, Iy=1, Iz=1)



def test_pdelta_project_settings_preserve_source_and_canonical_defaults():
    value = json.loads(source("fea3d-frame.json"))
    value["model"]["pDeltaAnalysis"] = {"case_ids": ["case:1", "combination:1"], "load_steps": 7}
    raw = json.dumps(value).encode()
    result = import_document(raw, "frontend-fea3d-v2")
    assert result.canonical_model is not None, result.issues
    assert result.source_json == raw
    settings = result.canonical_model.metadata["p_delta_analysis"]
    assert settings == {
        "case_ids": ["case:1", "combination:1"], "formulation": "iterated_initial_force_eb/1",
        "load_steps": 7, "max_iterations": 30, "max_reduced_dofs": 600,
        "displacement_tolerance": 1e-8, "residual_tolerance": 1e-8,
    }
    legacy = imported(json.loads(source("fea3d-frame.json")))
    assert "p_delta_analysis" not in legacy.canonical_model.metadata


@pytest.mark.parametrize("case_id", ["case:999", "combination:999", "combination:1"])
def test_pdelta_project_rejects_missing_or_envelope_references(case_id):
    value = json.loads(source("fea3d-frame.json"))
    value["model"]["combinations"][0]["method"] = "Envelope"
    value["model"]["pDeltaAnalysis"] = {"case_ids": [case_id]}
    result = imported(value)
    assert result.canonical_model is None
    assert any(i.code == "PDELTA_CASE_REFERENCE_INVALID" and i.pointer == "/model/pDeltaAnalysis/case_ids/0" for i in result.issues)


@pytest.mark.parametrize("settings", [
    None, {}, {"case_ids": []}, {"case_ids": ["case:1", "case:1"]},
    {"case_ids": ["case:1"], "review_hash": "untrusted"},
    {"case_ids": ["case:1"], "load_steps": "4"},
    {"case_ids": ["case:1"], "load_steps": 0},
    {"case_ids": ["case:1"], "max_iterations": 1},
    {"case_ids": ["case:1"], "residual_tolerance": 1e-13},
    {"case_ids": ["case:1"], "displacement_tolerance": 1e-4},
    {"case_ids": ["case:1"], "max_reduced_dofs": 1201},
    {"case_ids": [f"case:{i}" for i in range(11)], "load_steps": 100, "max_iterations": 100},
])
def test_pdelta_project_rejects_invalid_settings(settings):
    value = json.loads(source("fea3d-frame.json"))
    value["model"]["pDeltaAnalysis"] = settings
    result = imported(value)
    assert result.canonical_model is None
    assert any(i.pointer.startswith("/model/pDeltaAnalysis") for i in result.issues)


def test_nonlinear_workspace_cases_keep_distinct_saved_solution_controls():
    value = json.loads(source("fea3d-frame.json"))
    model = value.get("model", value)
    model["loadCases"] = [
        {"id": 10, "name": "Gravity second order", "type": "Nonlinear Static",
         "patterns": [{"patternId": model["patterns"][0]["id"], "factor": 1.2}],
         "geometricNonlinearity": "p_delta", "pDelta": {"load_steps": 7}},
        {"id": 11, "name": "Material only", "type": "Nonlinear Static",
         "patterns": [{"patternId": model["patterns"][0]["id"], "factor": 1}],
         "geometricNonlinearity": "none"},
    ]
    model["combinations"] = []
    result = imported(value)
    assert result.canonical_model is not None, result.issues
    cases = result.canonical_model.metadata["nonlinear_static_cases"]
    assert cases["case:10"]["p_delta"]["case_ids"] == ["case:10"]
    assert cases["case:10"]["p_delta"]["load_steps"] == 7
    assert cases["case:11"] == {"geometric_nonlinearity": "none"}
    assert result.canonical_model.load_cases[0].patterns[0].factor == 1.2

    model["combinations"] = [
        {"id": 8, "name": "Invalid", "method": "Linear Add", "cases": [{"caseId": 10, "factor": 1}]}
    ]
    result = imported(value)
    assert result.canonical_model is None
    assert any("solved independently" in issue.message for issue in result.issues)
