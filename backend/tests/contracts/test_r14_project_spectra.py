"""Project spectrum definitions remain SI parameters, never trusted saved results."""

import json

import pytest

from fea_backend.preprocessing.importers import import_document
from tests.numerical.native3d.test_spectrum_quality import spectrum
from tests.r05_cases import document, source_profile


def test_project_spectra_preserve_source_and_si_without_creating_analysis_cases():
    source = document(3)
    definition = spectrum().model_dump(mode="json")
    source["model"]["spectrumDefinitions"] = [definition]
    raw = json.dumps(source).encode()
    value = import_document(raw, source_profile(3))
    assert value.canonical_model is not None, value.issues
    assert value.source_json == raw
    assert value.canonical_model.metadata["spectrum_definitions"] == [definition]
    assert definition["excitations"][0]["scale_m_s2"] == 2
    assert len(value.canonical_model.load_cases) == len(source["model"]["loadCases"])
    assert not value.canonical_model.functions


@pytest.mark.parametrize(
    "fault", ["duplicate", "budget", "unknown", "policy", "ordinate", "damping", "order"]
)
def test_bad_project_spectra_refuse_with_source_pointer(fault):
    source = document(3)
    definition = spectrum().model_dump(mode="json")
    values = [definition]
    if fault == "duplicate":
        values *= 2
    elif fault == "budget":
        values *= 33
    elif fault == "unknown":
        definition["result_id"] = "cannot-store-trusted-results"
    elif fault == "policy":
        del definition["minimum_mass_ratio"]
    elif fault == "ordinate":
        definition["excitations"][0]["ordinate"] = "g"
    elif fault == "damping":
        definition["excitations"][0]["function"]["damping"] = 1
    else:
        definition["excitations"][0]["function"]["points"] = [[1, 1], [0, 1]]
    source["model"]["spectrumDefinitions"] = values
    value = import_document(json.dumps(source).encode(), source_profile(3))
    assert value.canonical_model is None
    assert any("spectrumDefinitions" in issue.pointer for issue in value.issues)
