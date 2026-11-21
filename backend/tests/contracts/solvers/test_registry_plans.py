import hashlib
import json
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from fea_backend.application.analysis_plans.planner import (
    Planner,
    plan_hash,
    require_frozen_adapter,
)
from fea_backend.domain.capabilities import collect_requirements, mismatches
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisPlan, PlanInput, PlanPreview
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import (
    PlanSettings,
    ResourceLimits,
    SolverOption,
    SolverSelection,
)
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.registry import SolverRegistry, production_registry
from tests.solver_helpers import (
    TestOnlyAdapter,
    frame_rule,
    plan_input,
    receipt,
    registration,
    test_registry,
)

REVISION = UUID("00000000-0000-0000-0000-000000000008")
ROOT = Path(__file__).resolve().parents[3]


def preview(document, request=None, registry=None, limits=None):
    model = CanonicalModel.model_validate(document)
    return Planner(registry or test_registry()).preview(
        model,
        REVISION,
        content_hash(model),
        request or plan_input(),
        limits or ResourceLimits(),
    )


def test_production_never_advertises_fixtures_even_when_allowlisted():
    candidate = registration()
    registry = SolverRegistry((candidate,), allowed_engines=(candidate.engine,))
    assert registry.available() == () and registry.excluded == ()
    assert production_registry(("fixture-a", "pynite", "native")).available() == ()


@pytest.mark.parametrize(
    "change,code",
    [
        (
            {"distribution": "fea-engine-intentionally-not-installed-0008", "test_only": False},
            "ENGINE_NOT_INSTALLED",
        ),
        ({"distribution": None, "test_only": False}, "ENGINE_INSTALLATION_UNVERIFIED"),
        ({"engine_version": "2"}, "CAPABILITY_VERIFICATION_FAILED"),
    ],
)
def test_uninstalled_or_mismatched_engines_excluded(change, code):
    reg = registration(**change)
    registry = SolverRegistry((reg,), allowed_engines=(reg.engine,), test_mode=True)
    assert registry.available() == ()
    assert registry.excluded[0].code == code


def test_allowlist_does_not_invoke_disabled_factory():
    def forbidden():
        raise AssertionError("Disabled factory was invoked")

    registry = SolverRegistry((registration(factory=forbidden),), test_mode=True)
    assert registry.excluded[0].code == "ENGINE_DISABLED"


def test_verification_binds_rules_and_exact_capabilities():
    adapter = TestOnlyAdapter()
    old = receipt(adapter)
    adapter.caps = adapter.caps.model_copy(
        update={"verified_rules": (frame_rule(outputs=("other",)),)}
    )
    registry = SolverRegistry(
        (registration(adapter, verify=lambda a: old),),
        allowed_engines=("fixture-a",),
        test_mode=True,
    )
    assert registry.excluded[0].code == "CAPABILITY_VERIFICATION_FAILED"


def test_initialization_failure_is_redacted():
    def failed():
        raise RuntimeError("SECRET diagnostic")

    registry = SolverRegistry(
        (registration(factory=failed),), allowed_engines=("fixture-a",), test_mode=True
    )
    assert registry.excluded[0].code == "ENGINE_INITIALIZATION_FAILED"
    assert "SECRET" not in registry.excluded[0].model_dump_json()


def test_no_union_of_separate_rules_or_engines(cantilever):
    plane = frame_rule(
        rule_id="fixture-plane", elements=("surface:plane-stress",), formulation="plane-stress"
    )
    req = collect_requirements(
        CanonicalModel.model_validate(cantilever), plan_input().analysis, PlanSettings()
    )
    req = req.model_copy(update={"elements": ("frame2d:euler_bernoulli", "surface:plane-stress")})
    assert mismatches(req, frame_rule()) == ("elements:surface:plane-stress",)
    assert mismatches(req, plane) == ("elements:frame2d:euler_bernoulli",)
    # Both rules in one adapter or spread over two adapters remain independently insufficient.
    for registry in (
        test_registry(TestOnlyAdapter(rules=(frame_rule(), plane))),
        test_registry(TestOnlyAdapter(), TestOnlyAdapter("fixture-b", rules=(plane,))),
    ):
        assert not any(
            not mismatches(req, r)
            for a in registry.available()
            for r in a.capabilities.verified_rules
        )


def test_mixed_model_requires_one_joint_verified_rule(cantilever):
    cantilever["nodes"].append(dict(id="node:3", coordinates=[0, 1, 0]))
    cantilever["sections"].append(
        dict(
            id="surface:section",
            kind="surface",
            material_id="mat:steel",
            thickness=0.1,
            behavior="plane-stress",
        )
    )
    cantilever["elements"].append(
        dict(
            id="plane:1",
            kind="surface",
            formulation="plane-stress",
            node_ids=["node:1", "node:2", "node:3"],
            section_id="surface:section",
        )
    )
    plane = frame_rule(rule_id="fixture-plane", elements=("surface:plane-stress",))
    for registry in (
        test_registry(TestOnlyAdapter(rules=(frame_rule(), plane))),
        test_registry(TestOnlyAdapter(), TestOnlyAdapter("fixture-b", rules=(plane,))),
    ):
        result = preview(cantilever, registry=registry)
        assert result.plan is None and result.code == "SOLVER_CAPABILITY_UNSUPPORTED"
        assert all(d.code == "CAPABILITY_MISMATCH" for d in result.candidates)
    joint = frame_rule(
        rule_id="TEST-ONLY-joint", elements=("frame2d:euler_bernoulli", "surface:plane-stress")
    )
    assert (
        preview(cantilever, registry=test_registry(TestOnlyAdapter(rules=(joint,)))).plan
        is not None
    )


@pytest.mark.parametrize("feature", ["mpc", "shell", "mass"])
def test_declared_unsupported_features_cannot_be_hidden(cantilever, feature):
    if feature == "mpc":
        cantilever["constraints"] = [
            dict(id="mpc:1", kind="Equal", node_ids=["node:1", "node:2"], dofs=["UX"])
        ]
    elif feature == "shell":
        cantilever["nodes"].append(dict(id="node:3", coordinates=[0, 1, 0]))
        cantilever["sections"].append(
            dict(
                id="shell:section",
                kind="surface",
                material_id="mat:steel",
                thickness=0.1,
                behavior="Shell-Thin",
            )
        )
        cantilever["elements"].append(
            dict(
                id="shell:1",
                kind="surface",
                formulation="Shell-Thin",
                node_ids=["node:1", "node:2", "node:3"],
                section_id="shell:section",
            )
        )
    else:
        cantilever["mass_sources"] = [
            dict(id="mass:1", element_self_mass=True, from_loads=False, gravity=9.81, patterns=[])
        ]
    result = preview(cantilever)
    assert result.plan is None
    assert result.candidates[0].code == "CAPABILITY_MISMATCH"
    assert result.code == "PLAN_MODEL_INVALID"


def test_stable_hash_and_frozen_caps_budgets_and_unknown_estimate(cantilever):
    first, second = preview(cantilever), preview(cantilever)
    assert first.plan.plan_id != second.plan.plan_id
    assert first.plan.plan_hash == second.plan.plan_hash
    assert first.plan.execution.budgets == ResourceLimits()
    assert first.resource_estimate.dofs == 6
    assert first.resource_estimate.wall_time_seconds is None
    assert first.resource_estimate.memory_mib is None
    assert first.plan.execution.test_only and first.persisted is False
    assert PlanPreview.model_validate_json(first.model_dump_json()) == first


@pytest.mark.parametrize(
    "change",
    [
        "output",
        "parameter",
        "engine_version",
        "postprocessor",
        "budget",
        "compile",
        "revision",
        "model",
    ],
)
def test_execution_changes_change_hash(cantilever, change):
    before = preview(cantilever).plan.plan_hash
    request, registry = plan_input(), test_registry()
    if change == "output":
        request = plan_input(output_fields=["nodal_translation", "support_force"])
    elif change == "parameter":
        request = request.model_copy(
            update={
                "settings": PlanSettings(
                    solver_options=(SolverOption(name="pivot_tolerance", value=1e-8),)
                )
            }
        )
    elif change == "engine_version":
        registry = test_registry(TestOnlyAdapter(engine_version="2"))
    elif change == "postprocessor":
        registry = SolverRegistry(
            (registration(postprocessor_version="TEST-ONLY-post/2"),),
            allowed_engines=("fixture-a",),
            test_mode=True,
        )
    elif change == "budget":
        request = plan_input(wall_time_seconds=10.0)
    elif change == "compile":
        from fea_backend.domain.compilation import CompileSettings

        request = request.model_copy(
            update={"settings": PlanSettings(compiler=CompileSettings(length_tolerance=1e-8))}
        )
    elif change == "revision":
        model = CanonicalModel.model_validate(cantilever)
        result = Planner(registry).preview(
            model, UUID(int=9), content_hash(model), request, ResourceLimits()
        )
        assert result.plan.plan_hash != before
        return
    else:
        cantilever["nodes"][1]["coordinates"][0] += 1.0
    assert preview(cantilever, request, registry).plan.plan_hash != before


def test_canonical_order_and_output_set_normalization(cantilever):
    request = plan_input(output_fields=["support_force", "nodal_translation", "support_force"])
    before = preview(cantilever, request).plan.plan_hash
    cantilever["nodes"].reverse()
    request = plan_input(output_fields=["nodal_translation", "support_force"])
    assert preview(cantilever, request).plan.plan_hash == before


def test_explicit_requires_exact_versions_and_no_fallback(cantilever):
    request = plan_input().model_copy(
        update={
            "solver": SolverSelection(
                mode="explicit",
                engine="fixture-a",
                engine_version="missing",
                adapter_version="fixture-adapter/1",
            )
        }
    )
    result = preview(
        cantilever, request, test_registry(TestOnlyAdapter(), TestOnlyAdapter("fixture-b"))
    )
    assert result.code == "SOLVER_VERSION_UNAVAILABLE" and result.plan is None
    request = request.model_copy(
        update={"solver": request.solver.model_copy(update={"engine_version": "1"})}
    )
    assert preview(cantilever, request).plan.solver.engine == "fixture-a"


def test_auto_exclusions_and_deterministic_reason(cantilever):
    registry = test_registry(
        TestOnlyAdapter("fixture-z"),
        TestOnlyAdapter("fixture-b"),
        TestOnlyAdapter("fixture-a", rules=(frame_rule(outputs=("other",)),)),
    )
    result = preview(cantilever, registry=registry)
    assert result.plan.solver.engine == "fixture-b"
    assert [d.code for d in result.candidates] == [
        "CAPABILITY_MISMATCH",
        "SELECTED",
        "ELIGIBLE_NOT_SELECTED",
    ]
    assert "Deterministic lexicographic" in result.candidates[1].reasons[-1]


def test_requested_allowlist_and_invalid_options(cantilever):
    request = plan_input().model_copy(
        update={"solver": SolverSelection(allowed_engines=("other",))}
    )
    assert preview(cantilever, request).candidates[0].code == "REQUEST_ENGINE_EXCLUDED"
    request = plan_input().model_copy(
        update={
            "settings": PlanSettings(solver_options=(SolverOption(name="unsupported", value=True),))
        }
    )
    result = preview(cantilever, request)
    assert result.plan is None and result.candidates[0].code == "ADAPTER_SETTINGS_UNSUPPORTED"


def test_case_dag_transitive_dependencies_and_envelope_not_linear(cantilever):
    cantilever["load_combinations"] = [
        dict(id="combo:1", kind="linear_add", cases=[dict(case_id="case:1", factor=2)]),
        dict(id="combo:2", kind="linear_add", cases=[dict(case_id="combo:1", factor=-1)]),
    ]
    result = preview(cantilever, plan_input(case_ids=["combo:2"]))
    assert [c.id for c in result.plan.execution.case_dag] == ["case:1", "combo:1", "combo:2"]
    assert result.plan.execution.case_dag[1].cases[0].factor == 2
    cantilever["load_combinations"][0]["kind"] = "envelope"
    assert preview(cantilever, plan_input(case_ids=["combo:2"])).code == "PLAN_COMBINATION_INVALID"


@pytest.mark.parametrize(
    "analysis,code",
    [
        ({"case_ids": ["missing"]}, "PLAN_CASE_INVALID"),
        ({"case_ids": []}, "PLAN_REQUEST_INVALID"),
        ({"output_fields": []}, "PLAN_REQUEST_INVALID"),
        ({"kind": "modal"}, "PLAN_CASE_INVALID"),
    ],
)
def test_case_and_request_rejections(cantilever, analysis, code):
    assert preview(cantilever, plan_input(**analysis)).code == code


def test_budget_minimum_and_dof_limit_are_limits_only(cantilever):
    result = preview(
        cantilever,
        plan_input(wall_time_seconds=10.0, memory_mib=20.0),
        limits=ResourceLimits(wall_time_seconds=30.0, memory_mib=5.0, max_dofs=6),
    )
    assert result.plan.execution.budgets == ResourceLimits(
        wall_time_seconds=10.0, memory_mib=5.0, max_dofs=6
    )
    assert preview(cantilever, limits=ResourceLimits(max_dofs=5)).code == "PLAN_BUDGET_EXCEEDED"


def test_execution_guard_rejects_version_loss_and_tampering(cantilever):
    adapter = TestOnlyAdapter()
    registry = test_registry(adapter, TestOnlyAdapter("fixture-b"))
    plan = preview(cantilever, registry=registry).plan
    model = CanonicalModel.model_validate(cantilever)
    compiled = compile_model(
        model, CompileRequest(revision_id=REVISION, revision_hash=content_hash(model))
    ).model
    assert require_frozen_adapter(plan, compiled, registry).adapter is adapter
    modified_model = compiled.model_copy(update={"loads": ()})
    with pytest.raises(BackendError) as model_error:
        require_frozen_adapter(plan, modified_model, registry)
    assert model_error.value.code == "PLAN_MODEL_MISMATCH"
    changed = plan.model_copy(update={"request": plan_input(wall_time_seconds=1.0).analysis})
    with pytest.raises(BackendError, match="Frozen plan") as error:
        require_frozen_adapter(changed, compiled, registry)
    assert error.value.code == "PLAN_INTEGRITY_INVALID"
    adapter.alive = False
    assert len(registry.available()) == 1
    assert registry.excluded[0].code == "ENGINE_UNAVAILABLE"
    with pytest.raises(BackendError) as error:
        require_frozen_adapter(plan, compiled, registry)
    assert error.value.code == "PINNED_ENGINE_UNAVAILABLE"


def test_legacy_plan_readable_but_not_executable(cantilever):
    plan = preview(cantilever).plan.model_copy(update={"execution": None})
    plan = plan.model_copy(update={"plan_hash": plan_hash(plan)})
    assert AnalysisPlan.model_validate_json(plan.model_dump_json()).execution is None
    with pytest.raises(BackendError) as error:
        require_frozen_adapter(plan, None, test_registry())
    assert error.value.code == "PLAN_INTEGRITY_INVALID"


def test_precise_selection_and_options_schema():
    for payload in (
        {"mode": "explicit", "engine": "fixture-a"},
        {"mode": "auto", "engine_version": "1"},
    ):
        with pytest.raises(ValidationError):
            SolverSelection.model_validate(payload)
    with pytest.raises(ValidationError):
        PlanSettings(
            solver_options=(SolverOption(name="a", value=1), SolverOption(name="a", value=2))
        )


def test_exported_contracts_match_actual_types():
    for contract in (AnalysisPlan, PlanInput, PlanPreview, ResourceLimits, SolverSelection):
        assert (
            json.loads((ROOT / "contracts" / f"{contract.__name__}.schema.json").read_text("utf-8"))
            == contract.model_json_schema()
        )


def test_frozen_fixture_hash_against_independent_stdlib_and_literal(cantilever):
    raw = json.loads((ROOT / "examples/plans/TEST-ONLY-cantilever-plan.json").read_text("utf-8"))
    expected = "sha256:2ffce4e065d9a8fcb523e225eb5f63a37537f2443af0bed4956a10983b84e8e0"
    payload = {key: value for key, value in raw.items() if key not in {"plan_id", "plan_hash"}}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    assert "sha256:" + hashlib.sha256(encoded).hexdigest() == expected
    assert raw["plan_hash"] == expected == preview(cantilever).plan.plan_hash
    assert raw["execution"]["test_only"] is True


def test_requirements_preserve_releases_load_coordinates_mass_and_material(cantilever):
    cantilever["dimension"] = 3
    cantilever["coordinate_system"] = dict(plane="XYZ", up_axis="Z", handedness="right")
    cantilever["sections"][0].update(kind="frame3d", Iy=1e-5, J=2e-5)
    cantilever["elements"][0].update(kind="frame3d", releases_i=["RY"], releases_j=["RZ"])
    cantilever["constraints"] = [
        dict(id="mpc:1", kind="Diaphragm", node_ids=["node:1", "node:2"], dofs=["UX", "UY"])
    ]
    cantilever["loads"].append(
        dict(
            id="dist:1",
            kind="uniform_frame",
            target_id="frame:1",
            pattern_id="pattern:1",
            coordinate_system="local",
            value=[0, -100, 0],
        )
    )
    cantilever["load_patterns"][0]["self_weight_multiplier"] = 1
    cantilever["mass_sources"] = [
        dict(id="mass:1", element_self_mass=True, from_loads=True, gravity=9.81, patterns=[])
    ]
    required = collect_requirements(
        CanonicalModel.model_validate(cantilever), plan_input().analysis, PlanSettings()
    )
    assert required.elements == ("frame3d:euler_bernoulli",)
    assert required.materials == ("isotropic_elastic",)
    assert set(required.constraints) == {
        "global_fixed",
        "mpc:Diaphragm",
        "local_end_release:RY",
        "local_end_release:RZ",
    }
    assert set(required.loads) == {"nodal:global", "uniform_frame:local", "self_weight"}
    assert set(required.mass) == {"mass_source", "element_self_mass", "from_loads"}


def test_existing_adapter_port_is_single_protocol():
    from fea_backend.application.ports import SolverAdapter as Port
    from fea_backend.solvers.base import SolverAdapter

    assert Port is SolverAdapter


def test_changed_live_descriptor_is_no_longer_advertised():
    adapter = TestOnlyAdapter()
    registry = test_registry(adapter)
    adapter.caps = adapter.caps.model_copy(update={"engine_version": "2"})
    assert registry.available() == ()
    assert registry.excluded[0].code == "ENGINE_UNAVAILABLE"


def test_successful_plan_preserves_adapter_warnings(cantilever):
    from fea_backend.domain.models import Issue

    warning = Issue(
        code="TEST_ONLY_WARNING",
        message="Test-only warning",
        stage="capability",
        severity="warning",
    )

    class WarningAdapter(TestOnlyAdapter):
        def validate(self, model, options):
            return (warning,)

    result = preview(cantilever, registry=test_registry(WarningAdapter()))
    assert result.plan is not None and warning in result.issues


@pytest.mark.parametrize("rules", [(), (frame_rule(elements=()),), (frame_rule(), frame_rule())])
def test_empty_legacy_or_duplicate_rules_cannot_be_verified(rules):
    adapter = TestOnlyAdapter(rules=rules)
    registry = test_registry(adapter)
    assert registry.available() == ()
    assert registry.excluded[0].code == "CAPABILITY_VERIFICATION_FAILED"


def test_pure_planner_executes_without_transport_database_or_solver_imports():
    code = """
import importlib.abc, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'fastapi','sqlalchemy','numpy','scipy','Pynite','openai'}:
            raise RuntimeError('Forbidden planner dependency: '+fullname)
sys.meta_path.insert(0,Block())
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.solvers.registry import production_registry
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from pathlib import Path
from uuid import UUID
model=CanonicalModel.model_validate_json(Path('examples/canonical/cantilever.json').read_bytes())
request=PlanInput.model_validate_json(Path('examples/plans/plan-request.json').read_bytes())
result=Planner(production_registry()).preview(model,UUID(int=8),content_hash(model),request,ResourceLimits())
assert result.code=='SOLVER_CAPABILITY_UNSUPPORTED' and result.plan is None
print('pure planner execution passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "pure planner execution passed"
