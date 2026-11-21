"""Production modal entry point under a valid cap; runtime selected by test profile."""

import json
import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.monitor.process import run_process
from tests.contracts.test_modal_pipeline import modal_request
from tests.evidence import completion_evidence
from tests.reliability.workers.test_process import wait_dead

pytestmark = pytest.mark.windows_process


def test_sparse_child_wall_cap(tmp_path):
    selected_runtime = os.environ.get("FEA_TEST_RUNTIME_PYTHON")
    executable = Path(selected_runtime or sys.executable).resolve()
    source = CanonicalModel.model_validate(benchmark_model())
    request = modal_request().model_dump(mode="json")
    request["settings"]["modal"]["settings"]["method"] = "reciprocal_sparse_coordinate/1"
    from fea_backend.domain.contracts import PlanInput

    preview = Planner(production_registry(("native-modal-3d",))).preview(
        source, uuid4(), content_hash(source), PlanInput.model_validate(request), ResourceLimits()
    )
    assert preview.plan is not None, preview
    context = SolveContext(
        model=source,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=0.5, cpu_seconds=0.5, memory_mib=512),
    )
    assert context.limits.wall_seconds <= context.plan.request.wall_time_seconds
    path = tmp_path / "context.json"
    path.write_text(context.model_dump_json(), encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    measurements = run_process(
        (str(executable), "-I", "-m", "fea_backend.workers.child", str(path)),
        output,
        context.limits,
    )
    wait_dead(measurements.pid)
    assert measurements.error_code == "WALL_TIME_LIMIT"
    assert measurements.pid > 0 and measurements.isolation == "windows-job-object/1"
    assert not (output / "header.json").exists()
    filename = "installed-wall-process.json" if selected_runtime else "current-wall-process.json"
    (completion_evidence("R13") / filename).write_text(
        json.dumps(
            dict(
                python=str(executable),
                runtime_selected_by_profile=bool(selected_runtime),
                measurements=measurements.model_dump(mode="json"),
                process_limits=context.limits.model_dump(mode="json"),
                frozen_plan_wall_seconds=context.plan.request.wall_time_seconds,
                scope=(
                    "Actual child startup wall cap within frozen ceiling; "
                    "no solve/publication claimed"
                ),
            ),
            indent=2,
        ),
        encoding="utf-8",
    )
