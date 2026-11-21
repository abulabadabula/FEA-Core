import json
from pathlib import Path

import pytest

from fea_backend.preprocessing.importers.frontend import import_document

ROOT = Path(__file__).resolve().parents[2]


def source():
    value = json.loads((ROOT / "examples/source/fea3d-frame.json").read_text())
    unused = {
        **value["library"]["sections"][0],
        "id": "unused-rectangle",
        "type": "Rectangular",
        "dimensions": {"width": 100, "height": 100},
    }
    value["library"]["sections"].append(unused)
    return value


def test_workspace_profile_preserves_full_source_without_inventing_unused_j():
    text = json.dumps(source()).encode()
    legacy = import_document(text, "frontend-fea3d-v2")
    assert legacy.canonical_model is None
    assert any(issue.code == "SECTION_PROPERTY_MISSING" for issue in legacy.issues)
    imported = import_document(text, "frontend-fea3d-workspace-v1")
    assert imported.canonical_model is not None, imported.issues
    assert imported.source_json == text
    assert len(json.loads(imported.source_json)["library"]["sections"]) == 2
    assert len(imported.canonical_model.sections) == 1
    assert any(
        issue.code == "UNUSED_LIBRARY_SECTION_RETAINED" and issue.severity == "warning"
        for issue in imported.issues
    )
    assert imported.canonical_model.metadata["library_scope"] == "assigned-frame-sections/1"


def test_assigned_missing_torsion_is_still_rejected():
    value = source()
    value["model"]["frames"][0]["sectionId"] = "unused-rectangle"
    imported = import_document(json.dumps(value).encode(), "frontend-fea3d-workspace-v1")
    assert imported.canonical_model is None
    assert any(issue.code == "SECTION_PROPERTY_MISSING" for issue in imported.issues)


@pytest.mark.parametrize("mutation", [None, "units", "format"])
def test_actual_export_wrapper_has_explicit_format_and_units(mutation):
    value = source()
    value.update(format="Test-PDF 3D Preprocessor", units={"force": "kN", "length": "m"})
    if mutation == "units":
        value["units"]["length"] = "mm"
    elif mutation == "format":
        value["format"] = "UNKNOWN"
    result = import_document(json.dumps(value).encode(), "frontend-fea3d-workspace-v1")
    assert (result.canonical_model is not None) == (mutation is None)
    if mutation is None:
        assert (
            import_document(json.dumps(value).encode(), "frontend-fea3d-v2").canonical_model is None
        )


def test_workspace_profile_keeps_all_physical_frames_including_invalid_references():
    value = source()
    value["model"]["frames"].append(
        {**value["model"]["frames"][0], "id": 2, "sectionId": "MISSING"}
    )
    imported = import_document(json.dumps(value).encode(), "frontend-fea3d-workspace-v1")
    assert imported.canonical_model is None
    assert len(json.loads(imported.normalized_json)["elements"]) == 2
    assert any(issue.severity == "error" for issue in imported.issues)
