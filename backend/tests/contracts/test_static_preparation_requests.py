"""The unified static defaults retain supported spatial behavior and free limits."""

from uuid import uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.application.analysis_plans.static_request import static_request
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.native.shell.verification import surface_benchmark
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.policy import STATIC_ENGINES, bounded_request


@pytest.mark.parametrize("kind", ["frame3d", "Shell-Thin", "Plate-Thin", "Membrane"])
def test_unified_static_defaults_keep_verified_3d_outputs_and_resource_caps(kind):
    model = CanonicalModel.model_validate(
        benchmark_model() if kind == "frame3d" else surface_benchmark(kind)
    )
    registry = production_registry(STATIC_ENGINES, offline_receipt=True)
    request = static_request(
        model, tuple(a.capabilities for a in registry.available()), model.load_cases[0].id, "", ()
    )
    request = bounded_request(
        model,
        request.model_copy(
            update={
                "settings": request.settings.model_copy(
                    update={"postprocessing": PostprocessSettings()}
                )
            }
        ),
    )
    preview = Planner(registry).preview(
        model,
        uuid4(),
        content_hash(model),
        request,
        ResourceLimits(wall_time_seconds=30, memory_mib=512, max_dofs=6000),
    )
    assert preview.plan is not None, preview.model_dump_json()
    assert len(preview.plan.request.case_ids) == 1
    assert preview.plan.execution.budgets.wall_time_seconds == 30
    assert preview.plan.execution.budgets.max_dofs <= 6000
    assert preview.plan.execution.budgets.memory_mib == 512
