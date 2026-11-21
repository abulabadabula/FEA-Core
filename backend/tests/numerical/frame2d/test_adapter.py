"""Real production native registration, frozen plans, and portable raw output.

No fixture adapters or fabricated numerical results are used here. Each registry
performs the installed implementation's analytical acceptance suite.
"""

from uuid import UUID

import numpy as np
import pytest
from scipy.sparse import csr_matrix

from fea_backend.application.analysis_plans.planner import (
    Planner,
    plan_hash,
    require_frozen_adapter,
)
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, RawResult, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import PlanSettings, ResourceLimits, SolverOption
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native import verification
from fea_backend.solvers.registry import production_registry

REVISION = UUID("00000000-0000-0000-0000-000000000009")
ATTEMPT = UUID("00000000-0000-0000-0000-000000000109")
ALL_OUTPUTS = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
)


def request(*, outputs=ALL_OUTPUTS, options=(), memory_mib=256.0):
    return PlanInput.model_validate(
        {
            "analysis": {
                "kind": "linear_static",
                "case_ids": ["case:1"],
                "output_fields": outputs,
                "wall_time_seconds": 30.0,
                "memory_mib": memory_mib,
            },
            "settings": PlanSettings(
                solver_options=tuple(
                    SolverOption(name=name, value=value) for name, value in options
                )
            ),
        }
    )


@pytest.fixture
def registry():
    actual = production_registry(("native-2d",))
    assert len(actual.available()) == 1, actual.excluded
    return actual


def preview(document, registry, analysis_request=None):
    model = CanonicalModel.model_validate(document)
    return Planner(registry).preview(
        model,
        REVISION,
        content_hash(model),
        analysis_request or request(),
        ResourceLimits(),
    )


def planned(document, registry, analysis_request=None):
    result = preview(document, registry, analysis_request)
    assert result.plan is not None, result
    model = CanonicalModel.model_validate(document)
    compiled = compile_model(
        model,
        CompileRequest(
            revision_id=REVISION,
            revision_hash=content_hash(model),
            settings=result.plan.execution.settings.compiler,
        ),
    )
    assert compiled.model is not None, compiled.report.issues
    available = require_frozen_adapter(result.plan, compiled.model, registry)
    return available.adapter, compiled.model, result.plan


def assert_code(expected, operation):
    with pytest.raises(BackendError) as error:
        operation()
    assert error.value.code == expected


def test_production_allowlist_runs_real_analytical_self_verification(monkeypatch):
    original = verification.verification_report
    reports = []

    def record_real_acceptance(adapter):
        report = original(adapter)
        reports.append(report)
        return report

    monkeypatch.setattr(verification, "verification_report", record_real_acceptance)
    assert production_registry().available() == ()
    assert reports == []
    registry = production_registry(("native-2d",))
    available = registry.available()
    assert len(available) == len(reports) == 1, registry.excluded
    actual = available[0]
    assert actual.registration.test_only is False
    assert actual.registration.postprocessor_version is None
    assert actual.capabilities.result_stage == "raw"
    assert actual.capabilities.recovery_version == "native-recovery/1"
    assert actual.verification.suite_version == "native-analytic-acceptance/1"
    assert len(reports[0]["observations"]) >= 12
    assert reports[0]["source_hashes"]
    assert reports[0]["quality_certified"] is False
    assert {v["name"] for v in reports[0]["observations"]} >= {
        "cantilever_tip_v",
        "truss_axial_u",
        "settlement_reaction",
        "released_mid_v",
    }


def test_preview_materializes_all_effective_defaults_and_is_repeatable(cantilever, registry):
    first = preview(cantilever, registry).plan
    second = preview(cantilever, registry).plan
    assert first is not None and second is not None
    assert first.plan_id != second.plan_id
    assert first.plan_hash == second.plan_hash == plan_hash(first)
    execution = first.execution
    assert execution is not None
    assert execution.test_only is False
    assert execution.result_stage == "raw"
    assert execution.result_schema_version == "fea-native-raw/1.0"
    assert execution.postprocessor_version is None
    assert execution.recovery_version == "native-recovery/1"
    assert execution.settings.solver_options == first.solver.default_options
    assert {o.name: o.value for o in execution.settings.solver_options} == {
        "condition_limit": 1e12,
        "member_stations": 11,
        "residual_tolerance": 1e-8,
    }


def test_valid_override_is_frozen_alongside_defaults_and_changes_hash(cantilever, registry):
    normal = preview(cantilever, registry).plan
    modified = preview(cantilever, registry, request(options=(("member_stations", 5),))).plan
    assert normal is not None and modified is not None
    assert modified.plan_hash != normal.plan_hash
    assert {o.name: o.value for o in modified.execution.settings.solver_options} == {
        "condition_limit": 1e12,
        "member_stations": 5,
        "residual_tolerance": 1e-8,
    }
    adapter, model, plan = planned(cantilever, registry, request(options=(("member_stations", 5),)))
    raw = adapter.solve(adapter.prepare(model, plan), ATTEMPT)
    assert len(raw.native_data.members[0].cases[0].samples) == 5


def test_real_adapter_produces_analytical_raw_arrays_samples_and_source_mapping(
    cantilever, registry
):
    adapter, model, plan = planned(cantilever, registry)
    prepared = adapter.prepare(model, plan)
    raw = adapter.solve(prepared, ATTEMPT)
    assert raw.attempt_id == ATTEMPT
    data = raw.native_data
    assert data is not None
    assert data.result_stage == "raw" and data.quality_certified is False
    assert data.revision_id == REVISION and data.plan_id == plan.plan_id
    assert data.plan_hash == plan.plan_hash and data.revision_hash == plan.revision_hash
    assert data.compiled_hash == model.compiled_hash
    assert data.dof_map == model.dof_map and data.nodes == model.nodes
    assert data.factorizations == 1
    case = data.cases[0]
    tip_uy, root_uy, root_rz = (
        model.dofs.index(pair)
        for pair in (
            ("node:2", "UY"),
            ("node:1", "UY"),
            ("node:1", "RZ"),
        )
    )
    expected_tip = -1000.0 * 3.0**3 / (3.0 * 200e9 * 8.33e-6)
    assert case.displacements[tip_uy] == pytest.approx(expected_tip, rel=2e-11, abs=1e-13)
    assert case.applied_loads[tip_uy] == -1000.0
    assert case.reactions[root_uy] == pytest.approx(1000.0, abs=1e-7)
    assert case.reactions[root_rz] == pytest.approx(3000.0, abs=1e-7)
    csr = data.stiffness
    matrix = csr_matrix((csr.data, csr.indices, csr.indptr), shape=(csr.size, csr.size))
    assert matrix.shape == (6, 6) and matrix.nnz > 0
    np.testing.assert_allclose(
        matrix @ case.displacements - case.applied_loads, case.reactions, rtol=2e-11, atol=1e-7
    )
    assert case.measurements.quality_certified is False
    assert case.measurements.free_residual < 1e-10
    member = data.members[0]
    assert member.entity_id == "frame:1"
    assert member.analysis_id == model.elements[0].analysis_id
    assert member.node_ids == ("node:1", "node:2")
    assert member.cases[0].samples[0].x == 0.0
    assert member.cases[0].samples[-1].x == 3.0
    assert member.cases[0].samples[-1].transverse_displacement == pytest.approx(
        expected_tip, rel=2e-11
    )
    assert "RAW_RESULT_UNCERTIFIED" in {i.code for i in raw.diagnostics}
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw


@pytest.mark.parametrize(
    "output,components,unit,entities",
    [
        ("nodal_translation", 2, "m", {"node:1", "node:2"}),
        ("nodal_rotation", 1, "rad", {"node:1", "node:2"}),
        ("support_force", 2, "N", {"node:1"}),
        ("support_moment", 1, "N*m", {"node:1"}),
    ],
)
def test_requested_nodal_fields_use_planar_components_only(
    cantilever,
    registry,
    output,
    components,
    unit,
    entities,
):
    adapter, model, plan = planned(cantilever, registry, request(outputs=(output,)))
    raw = adapter.solve(adapter.prepare(model, plan), ATTEMPT)
    assert {f.field for f in raw.fields} == {output}
    assert {f.entity_id for f in raw.fields} == entities
    assert all(len(f.components) == components and f.unit == unit for f in raw.fields)
    assert all(f.coordinate_system == "global" and f.case_id == "case:1" for f in raw.fields)
    tip = next((f for f in raw.fields if f.entity_id == "node:2"), None)
    if output == "nodal_translation":
        assert tip.components == pytest.approx(
            (0.0, -1000 * 3**3 / (3 * 200e9 * 8.33e-6)), rel=2e-11, abs=1e-13
        )
    elif output == "nodal_rotation":
        assert tip.components == pytest.approx((-1000 * 3**2 / (2 * 200e9 * 8.33e-6),), rel=2e-11)
    elif output == "support_force":
        assert raw.fields[0].components == pytest.approx((0.0, 1000.0), abs=1e-7)
    else:
        assert raw.fields[0].components == pytest.approx((3000.0,), abs=1e-7)
    assert all(member.cases[0].samples == () for member in raw.native_data.members)


def test_adapter_cannot_normalize_without_frozen_postprocessing_context(cantilever, registry):
    adapter, model, plan = planned(cantilever, registry)
    raw = adapter.solve(adapter.prepare(model, plan), ATTEMPT)
    manifest = ResultManifest(
        result_id=UUID(int=209),
        revision_id=REVISION,
        plan_id=plan.plan_id,
        attempt_id=ATTEMPT,
        engine=plan.solver.engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    assert_code("POSTPROCESSOR_CONTEXT_REQUIRED", lambda: adapter.normalize_results(raw, manifest))


@pytest.mark.parametrize(
    "option,value",
    [
        ("unknown_solver_switch", True),
        ("condition_limit", 1e13),
        ("residual_tolerance", 1e-3),
        ("member_stations", 1),
        ("member_stations", True),
        ("member_stations", 2.5),
    ],
)
def test_unknown_or_invalid_options_never_produce_executable_plan(
    cantilever, registry, option, value
):
    result = preview(cantilever, registry, request(options=((option, value),)))
    assert result.plan is None
    assert any(
        c.code == "ADAPTER_SETTINGS_UNSUPPORTED" and "NATIVE_SETTINGS_UNSUPPORTED" in c.reasons
        for c in result.candidates
    )


def test_prepare_rejects_known_arrays_larger_than_frozen_memory_budget(cantilever, registry):
    adapter, model, plan = planned(cantilever, registry, request(memory_mib=0.00001))
    assert_code("PLAN_BUDGET_EXCEEDED", lambda: adapter.prepare(model, plan))


@pytest.mark.parametrize("tampering", ["plan", "compiled_model", "prepared_payload"])
def test_plan_model_and_prepared_payload_tampering_are_rejected(cantilever, registry, tampering):
    adapter, model, plan = planned(cantilever, registry)
    prepared = adapter.prepare(model, plan)
    if tampering == "plan":
        altered = plan.model_copy(
            update={
                "request": plan.request.model_copy(
                    update={"wall_time_seconds": 1.0},
                )
            }
        )
        assert_code("PLAN_INTEGRITY_INVALID", lambda: adapter.prepare(model, altered))
    elif tampering == "compiled_model":
        altered = model.model_copy(update={"loads": ()})
        assert_code("PLAN_MODEL_MISMATCH", lambda: adapter.prepare(altered, plan))
    else:
        altered = prepared.model_copy(update={"payload": b'{"member_stations": 3}'})
        assert_code("PLAN_INTEGRITY_INVALID", lambda: adapter.solve(altered, ATTEMPT))


def test_changed_live_version_cannot_replace_frozen_adapter(cantilever, registry, monkeypatch):
    adapter, model, plan = planned(cantilever, registry)
    changed = adapter.capabilities().model_copy(update={"adapter_version": "native-2d/CHANGED"})
    monkeypatch.setattr(adapter, "capabilities", lambda: changed)
    assert registry.available() == ()
    assert_code("PINNED_ENGINE_UNAVAILABLE", lambda: require_frozen_adapter(plan, model, registry))
    assert_code("PINNED_ENGINE_UNAVAILABLE", lambda: adapter.prepare(model, plan))


@pytest.mark.parametrize("feature", ["envelope", "plane", "shell", "mpc", "transverse_truss"])
def test_real_native_selection_rejects_unsupported_whole_model_features(
    cantilever, registry, feature
):
    if feature == "envelope":
        cantilever["load_combinations"] = [
            {
                "id": "combo:envelope",
                "kind": "envelope",
                "cases": [{"case_id": "case:1", "factor": 1.0}],
            }
        ]
    elif feature in {"plane", "shell"}:
        formulation = "plane-stress" if feature == "plane" else "Shell-Thin"
        cantilever["nodes"].append({"id": "node:3", "coordinates": [0.0, 1.0, 0.0]})
        cantilever["sections"].append(
            {
                "id": "sec:surface",
                "kind": "surface",
                "material_id": "mat:steel",
                "thickness": 0.1,
                "behavior": formulation,
            }
        )
        cantilever["elements"].append(
            {
                "id": "surface:1",
                "kind": "surface",
                "formulation": formulation,
                "node_ids": ["node:1", "node:2", "node:3"],
                "section_id": "sec:surface",
            }
        )
    elif feature == "mpc":
        cantilever["constraints"] = [
            {"id": "mpc:1", "kind": "Equal", "node_ids": ["node:1", "node:2"], "dofs": ["UX"]}
        ]
    else:
        cantilever["elements"][0].update(kind="truss2d", formulation="linear_axial")
        cantilever["sections"][0] = {
            "id": "sec:1",
            "kind": "truss2d",
            "material_id": "mat:steel",
            "A": 0.01,
        }
        cantilever["supports"] = [
            {"node_id": "node:1", "fixed_dofs": ["UX", "UY"]},
            {"node_id": "node:2", "fixed_dofs": ["UY"]},
        ]
        cantilever["loads"] = [
            {
                "id": "udl:1",
                "kind": "uniform_frame",
                "pattern_id": "pattern:1",
                "target_id": "frame:1",
                "coordinate_system": "local",
                "value": [1e12, 0.1, 0.0],
            }
        ]
    result = preview(cantilever, registry)
    assert result.plan is None
    assert result.code in {"SOLVER_CAPABILITY_UNSUPPORTED", "PLAN_MODEL_INVALID"}
    assert any(
        c.code in {"CAPABILITY_MISMATCH", "ADAPTER_SETTINGS_UNSUPPORTED", "MODEL_REJECTED"}
        for c in result.candidates
    )
