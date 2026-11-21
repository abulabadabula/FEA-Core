"""Focused real spectrum child and independent receipt checks; no DB publication claim."""

import json

import pytest
from pydantic import ValidationError

from fea_backend.domain.execution import ProcessLimits
from fea_backend.errors import BackendError
from fea_backend.postprocessing.spectrum import freeze_spectrum_inputs
from fea_backend.workers.runner.spectrum import execute_spectrum, validate_spectrum_output
from fea_backend.workers.spectrum_child import SpectrumSolveContext, solve
from tests.numerical.native3d.test_spectrum_quality import dependency, spectrum


@pytest.fixture(scope="module")
def context():
    model, frozen, raw, _ = dependency()
    return SpectrumSolveContext(
        model=model,
        modal_raw=raw,
        frozen=freeze_spectrum_inputs(model, frozen, raw, spectrum()),
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
    )


def test_real_child_receipt_and_analytical_base_action(context, tmp_path):
    solve(context, tmp_path)
    (tmp_path / "outcome.json").write_text('{"status":"completed"}')
    result = validate_spectrum_output(context, tmp_path)
    actual = next(
        p
        for c, p in zip(result.raw.result.channels, result.raw.result.peaks, strict=True)
        if (c.field, c.component) == ("support_resultant", "FY")
    )
    assert actual == pytest.approx(2000)
    data = json.loads((tmp_path / "spectrum.json").read_text())
    data["raw"]["result"]["peaks"][0] += 1
    (tmp_path / "spectrum.json").write_text(json.dumps(data))
    with pytest.raises(BackendError):
        validate_spectrum_output(context, tmp_path)


def test_child_cooperative_cancel_never_yields_success(context, tmp_path):
    (tmp_path / "cancel.signal").touch()
    with pytest.raises(BackendError):
        solve(context, tmp_path)
    assert not (tmp_path / "spectrum.json").exists()


def test_child_output_budget(context, tmp_path):
    small = context.model_copy(
        update={"limits": context.limits.model_copy(update={"output_bytes": 1024})}
    )
    with pytest.raises(BackendError) as error:
        solve(small, tmp_path)
    assert error.value.code == "OUTPUT_LIMIT"


@pytest.mark.parametrize(
    "key,value", [("wall_seconds", 121), ("memory_mib", 2049), ("cpu_seconds", 61)]
)
def test_context_caps_are_enforced(context, key, value):
    data = context.model_dump()
    data["limits"][key] = value
    with pytest.raises(ValidationError):
        SpectrumSolveContext.model_validate(data)


@pytest.mark.windows_process
def test_real_isolated_process(context, tmp_path):
    result, measurements = execute_spectrum(context, tmp_path / "isolated")
    assert result.quality.status == "passed"
    assert measurements.exit_code == 0 and measurements.error_code is None
    assert measurements.peak_memory_bytes <= 512 * 1048576


@pytest.mark.windows_process
def test_real_process_cancel(context, tmp_path):
    with pytest.raises(BackendError) as error:
        execute_spectrum(context, tmp_path / "cancelled", cancel=lambda: True)
    assert error.value.code == "CANCELLED"
