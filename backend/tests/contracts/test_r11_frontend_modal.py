"""Explicit frontend modal inputs remain part of the immutable source revision."""

import json

import pytest

from fea_backend.preprocessing.importers import import_document
from tests.contracts.test_modal_pipeline import modal_request
from tests.r05_cases import document, source_profile


def test_frontend_modal_mapping_preserves_si_and_source_definitions():
    source = document(3)
    value = modal_request().settings.modal.model_dump(mode="json")
    value["mass"]["nodal"][0]["node_id"] = "node:2"
    source["model"]["modalAnalysis"] = value
    imported = import_document(json.dumps(source).encode(), source_profile(3))
    model = imported.canonical_model
    assert model is not None, imported.issues
    assert model.metadata["modal_analysis"] == value
    assert len(model.load_cases) == len(source["model"]["loadCases"])
    assert len(model.load_patterns) == len(source["model"]["patterns"])


@pytest.mark.parametrize("fault", ["negative", "unknown", "budget", "no-mass", "reference"])
def test_invalid_frontend_modal_mapping_is_not_silently_dropped(fault):
    source = document(3)
    value = modal_request().settings.modal.model_dump(mode="json")
    value["mass"]["nodal"][0]["node_id"] = "node:2"
    if fault == "negative":
        value["mass"]["nodal"][0]["mass_kg"] = -1
    elif fault == "unknown":
        value["ignored"] = True
    elif fault == "budget":
        value["settings"]["max_reduced_dofs"] = 1201
    elif fault == "reference":
        value["mass"]["nodal"][0]["node_id"] = "node:999"
    else:
        value["mass"] = {}
    source["model"]["modalAnalysis"] = value
    imported = import_document(json.dumps(source).encode(), source_profile(3))
    assert imported.canonical_model is None
    assert any("modalAnalysis" in issue.pointer for issue in imported.issues)
