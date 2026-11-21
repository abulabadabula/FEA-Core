"""Optional historical metadata and actual parent binding of versioned diagnostics."""

import json
import shutil

import pytest

from fea_backend.domain.modal import ModalSummary
from fea_backend.errors import BackendError
from fea_backend.workers.runner.numerical import validate_output
from tests.contracts.test_sparse_quality_pipeline import sparse_child as sparse_child


def test_actual_diagnostics_and_historical_summary_read(sparse_child):
    context, directory = sparse_child
    header = validate_output(context, directory)
    assert (
        header.normalization.summary.solver_diagnostics.version
        == context.plan.execution.modal.solver_diagnostics_version
    )
    old = header.normalization.summary.model_dump(mode="json")
    old.pop("solver_diagnostics")
    assert ModalSummary.model_validate(old).solver_diagnostics is None


@pytest.mark.parametrize(
    "fault", ["missing", "version", "counter", "rank", "raw_mismatch", "negative", "elapsed"]
)
def test_parent_rejects_diagnostics_mutations(sparse_child, tmp_path, fault):
    context, original = sparse_child
    directory = tmp_path / "output"
    shutil.copytree(original, directory)
    value = json.loads((directory / "header.json").read_bytes())
    summary = value["normalization"]["summary"]
    d = summary["solver_diagnostics"]
    if fault == "missing":
        summary.pop("solver_diagnostics")
    elif fault == "version":
        d["version"] = "native-modal-sparse-diagnostics/2"
    elif fault == "counter":
        d["inverse_applications"] += 1
    elif fault == "rank":
        d["finite_modes"] -= 1
        d["massless_dofs"] += 1
    elif fault == "raw_mismatch":
        d["arpack_inverse_applications"] += 1
        d["inverse_applications"] += 1
    elif fault == "negative":
        d["range_residuals_xyz"][0] = -1
    else:
        d["eigenpair_elapsed_seconds"] = context.limits.wall_seconds + 1
    (directory / "header.json").write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(BackendError):
        validate_output(context, directory)
