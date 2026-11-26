"""LOCAL-only modal policy and exact wheel tests; no hosted configuration or SDK."""

import subprocess
import sys
from uuid import uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.artifact import runtime_wheel
from fea_backend.workers.cloud.policy import CLOUD_ENGINES, bounded_request, require_cloud_execution
from fea_backend.workers.cloud.sandbox import bounded_context
from fea_backend.workers.cloud.sandbox_runner import unpack_runtime
from fea_backend.workers.runner.numerical import validate_output
from tests.contracts.test_cloud_runtime import free_compute_settings
from tests.contracts.test_modal_pipeline import modal_request


def modal_context(dimension=3):
    from fea_backend.domain.compilation import CompileSettings
    from fea_backend.solvers.native.verification import benchmark_model as planar_model

    model = CanonicalModel.model_validate(planar_model() if dimension == 2 else benchmark_model())
    request = modal_request()
    request = request.model_copy(
        update={"analysis": request.analysis.model_copy(update={"wall_time_seconds": 30})}
    )
    if dimension == 2:
        modal = request.settings.modal
        request = request.model_copy(
            update={
                "settings": request.settings.model_copy(
                    update={
                        "compiler": CompileSettings(),
                        "modal": modal.model_copy(
                            update={"settings": modal.settings.model_copy(update={"modes": 2})}
                        ),
                    }
                )
            }
        )
    request = bounded_request(model, request)
    preview = Planner(production_registry(CLOUD_ENGINES, offline_receipt=True)).preview(
        model,
        uuid4(),
        content_hash(model),
        request,
        ResourceLimits(wall_time_seconds=30, memory_mib=512, max_dofs=6000),
    )
    assert preview.plan is not None, preview
    return SolveContext(
        model=model,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=30, cpu_seconds=30, memory_mib=512, output_bytes=1048576),
    )


def test_explicit_modal_allowlist_keeps_all_original_resource_caps(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    require_cloud_execution(
        free_compute_settings(
            cloud_compute_profile="native-static-free-v2",
            solver_allowlist=CLOUD_ENGINES,
            analysis_max_dofs=6000,
        )
    )
    with pytest.raises(ValueError, match="CONFIG_CLOUD_COST_LOCK"):
        free_compute_settings(
            cloud_compute_profile="native-static-free-v2",
            solver_allowlist=(*CLOUD_ENGINES, "native-unknown"),
        )


@pytest.mark.parametrize(
    "change",
    [{"modes": 7}, {"max_reduced_dofs": 601}, {"method": "reciprocal_sparse_coordinate/1"}],
)
def test_api_and_frozen_sandbox_reject_excessive_or_sparse_modal(change):
    context = modal_context()
    modal = context.plan.execution.modal.analysis
    altered = modal.model_copy(update={"settings": modal.settings.model_copy(update=change)})
    settings = context.plan.execution.settings.model_copy(update={"modal": altered})
    with pytest.raises(BackendError, match="Free modal"):
        bounded_request(context.model, PlanInput(analysis=context.plan.request, settings=settings))
    frozen = context.plan.execution.modal.model_copy(update={"analysis": altered})
    execution = context.plan.execution.model_copy(update={"modal": frozen, "settings": settings})
    with pytest.raises(BackendError, match="Free modal"):
        bounded_context(
            context.model_copy(
                update={"plan": context.plan.model_copy(update={"execution": execution})}
            )
        )


def test_static_plan_cannot_impersonate_modal_and_vice_versa():
    context = modal_context()
    changed = context.plan.model_copy(
        update={"request": context.plan.request.model_copy(update={"kind": "linear_static"})}
    )
    with pytest.raises(BackendError):
        bounded_context(context.model_copy(update={"plan": changed}))


@pytest.mark.parametrize("dimension", [2, 3])
def test_exact_reviewed_modal_wheel_solves_locally_without_install_or_benchmarks(
    tmp_path, dimension
):
    context = modal_context(dimension)
    wheel, sha = runtime_wheel("snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7")
    archive = tmp_path / "runtime.whl"
    archive.write_bytes(wheel)
    package = tmp_path / "package"
    unpack_runtime(archive, sha, package)
    frozen = tmp_path / "context.json"
    frozen.write_bytes(bounded_context(context))
    output = tmp_path / "output"
    output.mkdir()
    program = (
        "import os,runpy,sys;sys.path.insert(0,sys.argv[1]);"
        "os.environ['FEA_OFFLINE_VERIFICATION']='1';"
        "sys.argv=['local-child',sys.argv[2]];"
        "runpy.run_module('fea_backend.workers.child',run_name='__main__')"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", program, str(package), str(frozen)],
        cwd=output,
        capture_output=True,
        timeout=35,
    )
    assert result.returncode == 0, (
        (output / "outcome.json").read_text()
        if (output / "outcome.json").exists()
        else result.stderr.decode()
    )
    assert validate_output(context, output).quality == "passed"
    assert sum(p.stat().st_size for p in output.iterdir()) <= 1048576
