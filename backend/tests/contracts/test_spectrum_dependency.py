"""Admission against actual checked modal child output; no replacement FE solve."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from fea_backend.api.error_mapping import status_for
from fea_backend.application.result_queries.spectrum_dependency import review_settings
from fea_backend.domain.modal import ModalContext, ModalReferenceQuery
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery
from fea_backend.errors import BackendError
from fea_backend.workers.runner.numerical import validate_output
from tests.contracts.test_modal_pipeline import child_output as child_output
from tests.contracts.test_modal_pipeline import modal_plan as modal_plan
from tests.numerical.native3d.test_spectrum_quality import spectrum


@pytest.fixture(scope="module")
def pair(child_output):
    execution, directory = child_output
    header = validate_output(execution, directory)
    meta = header.normalization
    frozen = execution.plan.execution.modal
    context = ModalContext(
        result_id=execution.result_id,
        job_id=UUID(int=90),
        revision_id=execution.plan.revision_id,
        plan_id=execution.plan.plan_id,
        attempt_id=execution.attempt_id,
        created_at=datetime.now(UTC),
        provenance=meta,
        mass=None,
    )
    reference = ModalReferenceQuery(
        revision_id=context.revision_id,
        input=frozen.analysis,
        input_hash=meta.quality.input_hash,
        mass_hash=frozen.mass_hash,
        dependency_hash=frozen.modal_dependency_hash,
        compiled_hash=meta.compiled_hash,
        mesh_hash=None,
        implementation_hash=meta.implementation_hash,
    )
    return context, SpectrumDependencyQuery(modal=reference, settings=spectrum())


def test_checked_modal_is_eligible(pair):
    context, query = pair
    assert review_settings(context, query) == ()


@pytest.mark.parametrize(
    "code",
    [
        "SPECTRUM_NO_ACCESSIBLE_MASS",
        "SPECTRUM_MASS_COVERAGE",
        "SPECTRUM_PERIOD_RANGE",
        "SPECTRUM_REPEATED_ZERO_DAMPING",
    ],
)
def test_admission_failures_are_input_errors(code):
    assert status_for(code) == 422


def test_period_extrapolation_must_be_explicit(pair):
    context, query = pair
    data = query.model_dump()
    data["settings"]["excitations"][0]["function"]["points"] = [(0.0, 1.0), (1e-6, 1.0)]
    with pytest.raises(BackendError) as error:
        review_settings(context, SpectrumDependencyQuery.model_validate(data))
    assert error.value.code == "SPECTRUM_PERIOD_RANGE"
    data["settings"]["excitations"][0]["extrapolation"] = "constant"
    assert review_settings(context, SpectrumDependencyQuery.model_validate(data)) == ()


@pytest.mark.parametrize("action", ["reject", "warn"])
def test_coverage_action_and_inaccessible_mass(pair, action):
    context, query = pair
    summary = context.provenance.summary
    rows = tuple(r.model_copy(update={"accessible_ratio": 0.5}) for r in summary.direction_mass)
    context = context.model_copy(
        update={
            "provenance": context.provenance.model_copy(
                update={"summary": summary.model_copy(update={"direction_mass": rows})}
            )
        }
    )
    query = query.model_copy(
        update={"settings": query.settings.model_copy(update={"insufficient_mass": action})}
    )
    if action == "reject":
        with pytest.raises(BackendError, match="Insufficient"):
            review_settings(context, query)
    else:
        assert review_settings(context, query)


def test_repeated_roots_require_positive_cqc(pair):
    context, query = pair
    summary = context.provenance.summary
    modes = tuple(m.model_copy(update={"frequency_hz": 1.0}) for m in summary.modes)
    context = context.model_copy(
        update={
            "provenance": context.provenance.model_copy(
                update={"summary": summary.model_copy(update={"modes": modes})}
            )
        }
    )
    query = query.model_copy(
        update={"settings": query.settings.model_copy(update={"modal_combination": "SRSS"})}
    )
    with pytest.raises(BackendError) as error:
        review_settings(context, query)
    assert error.value.code == "SPECTRUM_REPEATED_ZERO_DAMPING"
