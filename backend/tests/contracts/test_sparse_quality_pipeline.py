"""Actual sparse verifier child output and hostile parent-boundary metadata."""

import json
import shutil
from uuid import uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.child import solve
from fea_backend.workers.runner.numerical import validate_output
from tests.contracts.test_modal_pipeline import modal_request


@pytest.fixture(scope="module")
def sparse_child(tmp_path_factory):
    document = benchmark_model()
    model = compiled(document, POLICY)
    canonical = CanonicalModel.model_validate(document)
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"].update(
        method="reciprocal_sparse_coordinate/1", verification="sparse_inertia/1"
    )
    preview = Planner(production_registry(("native-modal-3d",))).preview(
        canonical,
        model.revision_id,
        content_hash(canonical),
        PlanInput.model_validate(request),
        ResourceLimits(),
    )
    assert preview.plan is not None, preview
    context = SolveContext(
        model=canonical,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
    )
    directory = tmp_path_factory.mktemp("sparse-quality-child")
    solve(context, directory)
    (directory / "outcome.json").write_text('{"status":"completed"}', encoding="utf-8")
    header = validate_output(context, directory)
    assert header.normalization.quality.reference_version == "sparse_inertia/1"
    assert header.normalization.quality.sparse_reference is not None
    return context, directory


def test_frozen_reference_version_is_part_of_plan_and_child(sparse_child):
    context, directory = sparse_child
    assert context.plan.execution.modal.reference_version == "sparse_inertia/1"
    assert validate_output(context, directory).normalization.version == "native-modal-quality/1"


@pytest.mark.parametrize("fault", ["version", "missing", "dimensions", "bracket", "count"])
def test_parent_rejects_forged_reference_metadata(sparse_child, tmp_path, fault):
    context, original = sparse_child
    directory = tmp_path / "output"
    shutil.copytree(original, directory)
    header = json.loads((directory / "header.json").read_bytes())
    quality = header["normalization"]["quality"]
    if fault == "version":
        quality["reference_version"] = "dense_spectral/1"
        quality.pop("sparse_reference")
    elif fault == "missing":
        quality.pop("sparse_reference")
    elif fault == "dimensions":
        quality["sparse_reference"]["reduced_dofs"] += 1
    elif fault == "bracket":
        bracket = quality["sparse_reference"]["brackets"][0]
        bracket[0] *= 2
        bracket[1] *= 2
    else:
        quality["sparse_reference"]["factorizations"] = 68
    (directory / "header.json").write_text(json.dumps(header), encoding="utf-8")
    with pytest.raises(BackendError):
        validate_output(context, directory)
