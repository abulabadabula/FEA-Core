"""Actual TS request builder -> native whole-model planner, without vendor imports."""

import json
import subprocess
from pathlib import Path
from uuid import UUID

import pytest

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.capabilities import collect_requirements, mismatches
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import CapabilityRule, PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.serialization import content_hash
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.connected3d.verification import rigid_benchmark
from fea_backend.solvers.native.frame3d.verification import benchmark_model as frame3d
from fea_backend.solvers.native.plane_verification import benchmark_model as plane
from fea_backend.solvers.native.shell.verification import surface_benchmark
from fea_backend.solvers.native.verification import benchmark_model as frame2d
from fea_backend.solvers.registry import production_registry

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def actual_plans(tmp_path_factory):
    registry = production_registry(
        ("native-2d", "native-3d", "native-plane-2d", "native-shell-3d", "native-connected-3d")
    )
    models = [frame2d(), frame3d(), plane(), plane("cst", "plane-strain")]
    for behavior in ("Membrane", "Plate-Thin", "Shell-Thin", "Shell-Thick"):
        models += [surface_benchmark(behavior), surface_benchmark(behavior, mixed=True)]
    models += [rigid_benchmark()]
    canonical = [CanonicalModel.model_validate(m) for m in models]
    path = tmp_path_factory.mktemp("r04") / "input.json"
    path.write_text(
        json.dumps(
            dict(
                models=[m.model_dump(mode="json") for m in canonical],
                capabilities=[a.capabilities.model_dump(mode="json") for a in registry.available()],
            )
        )
    )
    result = subprocess.run(
        [
            "node",
            "--experimental-strip-types",
            str(ROOT / "frontend/tests/static-plan-bridge.mjs"),
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    requests = [PlanInput.model_validate(v) for v in json.loads(result.stdout)]
    return registry, canonical, requests


@pytest.mark.parametrize("index", range(13))
def test_actual_frontend_requests_have_a_whole_native_rule(actual_plans, index):
    registry, models, requests = actual_plans
    model, request = models[index], requests[index]
    # AnalysisPlanService.create injects these same default recovery/quality settings.
    request = request.model_copy(
        update={
            "settings": request.settings.model_copy(
                update={"postprocessing": PostprocessSettings()}
            )
        }
    )
    preview = Planner(registry).preview(
        model, UUID(int=1), content_hash(model), request, ResourceLimits()
    )
    assert preview.plan is not None, preview
    assert preview.plan.solver.engine.startswith("native-")
    if index in (2, 3):
        assert set(request.analysis.output_fields) == {
            "nodal_translation",
            "support_force",
            "plane_stress",
            "plane_strain",
        }
        assert preview.plan.solver.engine == "native-plane-2d"
    if 4 <= index < 12:
        assert request.settings.compiler.shell_policy == "planar_surface_cartesian"
    if index == 12:
        assert request.settings.compiler.constraint_policy == "spatial_rigid_3d"
        assert preview.plan.solver.engine == "native-connected-3d"
    assert set(request.analysis.output_fields) == set(preview.plan.request.output_fields)
    if 4 <= index < 12:
        plan = preview.plan
        compiled = compile_model(
            model,
            CompileRequest(
                revision_id=plan.revision_id,
                revision_hash=plan.revision_hash,
                settings=request.settings.compiler,
            ),
        ).model
        assert compiled is not None
        adapter = require_frozen_adapter(plan, compiled, registry).adapter
        raw = adapter.solve(adapter.prepare(compiled, plan), UUID(int=111))
        bundle = normalize(
            raw,
            ResultManifest(
                result_id=UUID(int=211),
                revision_id=plan.revision_id,
                plan_id=plan.plan_id,
                attempt_id=raw.attempt_id,
                engine=plan.solver.engine,
                engine_version=plan.solver.engine_version,
                adapter_version=plan.solver.adapter_version,
                artifacts=(),
            ),
            model=compiled,
            plan=plan,
        )
        assert bundle.quality == "passed"
        row = next(
            r for r in bundle.fields if r.field == "nodal_translation" and r.entity_id == "n1"
        )
        mixed = index % 2 == 1
        if index in (4, 5):
            expected = 1 / (1e7 * 0.1 + (2 * 1e7 * 0.01 if mixed else 0))
            actual = row.components[0]  # Nxx extension, F L / sum(EA).
        else:
            rigidity = 1e7 * 0.1**3 / 12 + (2 * 1e7 * 1e-5 if mixed else 0)
            expected, actual = -1 / (2 * rigidity), row.components[2]  # M L² / (2 sum(EI)).
        assert actual == pytest.approx(expected, rel=2e-10, abs=1e-14)


def test_policy_mismatch_is_part_of_whole_rule_and_old_descriptors_remain_readable(actual_plans):
    registry, models, requests = actual_plans
    required = collect_requirements(models[2], requests[2].analysis, requests[2].settings)
    rule = next(
        a.capabilities for a in registry.available() if a.capabilities.engine == "native-plane-2d"
    ).verified_rules[0]
    assert not mismatches(required, rule)
    changed = required.model_copy(update={"constraint_policy": "equal_2d"})
    assert "constraint_policy:equal_2d" in mismatches(changed, rule)
    old = rule.model_dump(mode="json", exclude={"shell_policies", "constraint_policies"})
    assert CapabilityRule.model_validate(old).model_dump(mode="json") == old


def test_unsupported_fields_budget_and_exact_engine_have_located_codes(actual_plans):
    registry, models, requests = actual_plans
    model, request = models[2], requests[2]
    bad = request.model_copy(
        update={
            "analysis": request.analysis.model_copy(update={"output_fields": ("member_force",)})
        }
    )
    preview = Planner(registry).preview(
        model, UUID(int=1), content_hash(model), bad, ResourceLimits()
    )
    assert preview.code == "SOLVER_CAPABILITY_UNSUPPORTED" and preview.plan is None
    assert any(
        i.pointer == "/elements/0" and i.entity_ids == (model.elements[0].id,)
        for i in preview.issues
    )
    limited = request.model_copy(
        update={"settings": request.settings.model_copy(update={"max_dofs": 1})}
    )
    preview = Planner(registry).preview(
        model, UUID(int=1), content_hash(model), limited, ResourceLimits()
    )
    assert preview.code == "PLAN_BUDGET_EXCEEDED"
    assert preview.issues[0].pointer == "/settings/max_dofs"
    explicit = request.model_dump(mode="json")
    explicit["solver"] = dict(
        mode="explicit", engine="native-plane-2d", engine_version="absent", adapter_version="absent"
    )
    preview = Planner(registry).preview(
        model,
        UUID(int=1),
        content_hash(model),
        PlanInput.model_validate(explicit),
        ResourceLimits(),
    )
    assert preview.code == "SOLVER_VERSION_UNAVAILABLE" and preview.plan is None
    assert preview.issues[-1].pointer == "/solver"
