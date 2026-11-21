import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from fea_backend.domain.execution import (
    ChildOutcome,
    ProcessLimits,
    ProcessMeasurements,
    ProgressEvent,
    PublishedResult,
    ResultHeader,
    SolveContext,
)


@pytest.mark.parametrize(
    "change",
    [
        {"memory_mib": True},
        {"memory_mib": 31},
        {"blas_threads": 0},
        {"output_bytes": 0},
        {"cpu_seconds": float("nan")},
        {"wall_seconds": 0.0},
    ],
)
def test_process_resource_limits_are_bounded(change):
    with pytest.raises(ValidationError):
        ProcessLimits.model_validate(
            {"wall_seconds": 30.0, "cpu_seconds": 25.0, "memory_mib": 256, **change}
        )


def test_progress_never_fabricates_percent():
    assert ProgressEvent(phase="solving").percent is None
    with pytest.raises(ValidationError):
        ProgressEvent.model_validate({"phase": "solving", "percent": 50})


@pytest.mark.parametrize(
    "value",
    [
        {"status": "failed"},
        {"status": "completed", "error_code": "OUT_OF_MEMORY"},
        {"status": "failed", "error_code": "not a stable code"},
    ],
)
def test_child_outcome_is_unambiguous(value):
    with pytest.raises(ValidationError):
        ChildOutcome.model_validate(value)


def test_actual_execution_schemas_match_models():
    root = Path(__file__).resolve().parents[2] / "contracts"
    for contract in (
        ChildOutcome,
        ProcessLimits,
        ProgressEvent,
        ProcessMeasurements,
        PublishedResult,
        ResultHeader,
        SolveContext,
    ):
        assert (
            json.loads((root / (contract.__name__ + ".schema.json")).read_text("utf-8"))
            == contract.model_json_schema()
        )
