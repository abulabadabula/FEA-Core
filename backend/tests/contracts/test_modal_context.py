"""Coverage policy is explicit and checked against verified mass, outside the solver."""

import pytest
from pydantic import ValidationError

from fea_backend.domain.advanced3d import DirectionMass
from fea_backend.domain.modal import ModalCoverageAssessment, ModalCoveragePolicy
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_context import modal_mass_evidence
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from tests.numerical.native3d.test_modal_quality import fixture


def test_reported_direction_ratios_distinguish_met_insufficient_and_unavailable():
    mass = tuple(
        DirectionMass(
            direction=d,
            represented_mass_kg=100,
            accessible_mass_kg=a,
            captured_mass_kg=c,
            accessible_ratio=r,
        )
        for d, a, c, r in (("UX", 100, 75, 0.75), ("UY", 100, 0, 0), ("UZ", 0, 0, None))
    )
    policy = ModalCoveragePolicy(
        directions=("UX", "UY", "UZ"), minimum_ratio=0.5, insufficient="warn"
    )
    result = ModalCoverageAssessment.assess(policy, mass)
    assert [r.status for r in result.directions] == ["met", "insufficient", "unavailable"]
    assert result.status == "insufficient"


@pytest.mark.parametrize(
    "change",
    [
        dict(directions=[]),
        dict(directions=["UX", "UX"]),
        dict(minimum_ratio=0),
        dict(minimum_ratio=1.1),
        dict(minimum_ratio=float("nan")),
        dict(insufficient="auto"),
    ],
)
def test_no_implicit_or_invalid_coverage_policy(change):
    with pytest.raises(ValidationError):
        ModalCoveragePolicy.model_validate(
            dict(directions=["UX"], minimum_ratio=0.9, insufficient="reject") | change
        )


@pytest.fixture(scope="module")
def modal():
    return fixture(modes=1)


@pytest.mark.parametrize("action", ["warn", "reject"])
def test_real_tip_mass_truncation_warns_or_rejects_without_changing_the_mode(modal, action):
    model, original, raw = modal
    assert raw.result.direction_mass[0].direction == "UX"
    assert raw.result.direction_mass[0].accessible_ratio == pytest.approx(0, abs=1e-14)
    policy = ModalCoveragePolicy(directions=("UX",), minimum_ratio=0.9, insufficient=action)
    analysis = original.analysis.model_copy(update={"coverage": policy})
    frozen = freeze_modal_inputs(model, analysis)
    rebound = raw.model_copy(update={"input_hash": contract_hash(frozen)})
    if action == "reject":
        with pytest.raises(BackendError) as error:
            modal_mass_evidence(frozen, rebound)
        assert error.value.code == "MODAL_COVERAGE_INSUFFICIENT"
    else:
        evidence = modal_mass_evidence(frozen, rebound)
        assert evidence.coverage.status == "insufficient"
        assert evidence.contributions == original.mass_contributions
        assert evidence.dependency_hash == original.modal_dependency_hash
        assert raw.result == rebound.result


@pytest.mark.parametrize("field", ["mass_hash", "dependency_hash", "mass_contributions"])
def test_forged_reference_or_trace_is_rejected_against_frozen_plan(modal, field):
    _, frozen, raw = modal
    changed = raw.result.model_copy(
        update={field: () if field == "mass_contributions" else "sha256:" + "0" * 64}
    )
    with pytest.raises(BackendError) as error:
        modal_mass_evidence(frozen, raw.model_copy(update={"result": changed}))
    assert error.value.code == "RESULT_INTEGRITY_INVALID"
