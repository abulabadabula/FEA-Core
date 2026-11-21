"""Real optional production registration, frozen plan and public spatial raw contract."""

import json
import subprocess
import sys
from uuid import UUID

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.sparse import csr_matrix

from fea_backend.application.analysis_plans.planner import (
    Planner,
    plan_hash,
    require_frozen_adapter,
)
from fea_backend.cli import main
from fea_backend.domain.contracts import PlanInput, RawResult, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.pynite_adapter import verification
from fea_backend.solvers.pynite_adapter.adapter import PyniteOptions
from fea_backend.solvers.pynite_adapter.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.frame3d.helpers import compiled, split_document

OUTPUTS = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
)
REVISION, ATTEMPT = UUID(int=10), UUID(int=110)


def request(*, options=(), outputs=OUTPUTS, memory=256.0):
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=["case:1"],
                output_fields=outputs,
                wall_time_seconds=30,
                memory_mib=memory,
            ),
            settings=dict(solver_options=[dict(name=name, value=value) for name, value in options]),
        )
    )


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("pynite-3d",))
    assert len(value.available()) == 1, value.excluded
    return value


def preview(document, registry, req=None):
    canonical = CanonicalModel.model_validate(document)
    return Planner(registry).preview(
        canonical, REVISION, content_hash(canonical), req or request(), ResourceLimits()
    )


def planned(registry, document=None, req=None):
    document = document or benchmark_model()
    result = preview(document, registry, req)
    assert result.plan is not None, result
    model = compiled(document, result.plan.execution.settings.compiler)
    adapter = require_frozen_adapter(result.plan, model, registry).adapter
    return adapter, model, result.plan


def test_registered_capability_is_backed_by_real_analytic_observations(monkeypatch):
    reports = []
    original = verification.verification_report

    def record(adapter):
        report = original(adapter)
        reports.append(report)
        return report

    monkeypatch.setattr(verification, "verification_report", record)
    assert production_registry().available() == ()
    actual = production_registry(("native-2d", "pynite-3d"))
    assert [a.capabilities.engine for a in actual.available()] == ["native-2d", "pynite-3d"]
    assert actual.excluded == ()
    assert len(reports) == 1 and len(reports[0]["observations"]) >= 30
    assert reports[0]["quality_certified"] is False
    assert all(
        o["absolute_error"]
        <= o["absolute_tolerance"] + abs(o["expected"]) * o["relative_tolerance"]
        for o in reports[0]["observations"]
    )
    spatial = actual.available()[1]
    assert spatial.capabilities.result_stage == "raw"
    assert spatial.capabilities.engine_version == "3.2.0"
    assert spatial.registration.distribution == "PyniteFEA" and not spatial.registration.test_only
    assert spatial.registration.postprocessor_version is None
    assert spatial.verification.evidence_hash.startswith("sha256:")


def test_freezes_every_effective_setting_and_raw_schema(registry):
    one = preview(benchmark_model(), registry).plan
    two = preview(benchmark_model(), registry).plan
    assert one is not None and two is not None and one.plan_hash == two.plan_hash
    assert one.execution.result_schema_version == "fea-pynite-raw/1.0"
    assert one.execution.recovery_version == "pynite-public-recovery/1"
    assert {
        o.name: o.value for o in one.execution.settings.solver_options
    } == PyniteOptions().model_dump()
    changed = preview(benchmark_model(), registry, request(options=(("member_stations", 5),))).plan
    assert changed.plan_hash != one.plan_hash


def test_portable_raw_binding_arrays_fields_and_no_certification(registry):
    adapter, model, plan = planned(registry)
    raw = adapter.solve(adapter.prepare(model, plan), ATTEMPT)
    data = raw.spatial_data
    assert data is not None and raw.native_data is None
    assert raw.attempt_id == ATTEMPT and data.plan_hash == plan.plan_hash
    assert data.revision_id == REVISION and data.compiled_hash == model.compiled_hash
    assert not data.quality_certified and data.result_stage == "raw"
    assert len(data.cases) == len(data.submembers) == 1
    assert len(data.cases[0].displacements) == 12
    assert len(raw.fields) == 6 and all(len(f.components) == 3 for f in raw.fields)
    k = data.stiffness
    matrix = csr_matrix((k.data, k.indices, k.indptr), shape=(k.size, k.size))
    np.testing.assert_allclose(matrix.toarray(), matrix.T.toarray(), rtol=2e-12, atol=1e-10)
    case = data.cases[0]
    np.testing.assert_allclose(
        matrix @ case.displacements - case.applied_loads, case.reactions, rtol=2e-11, atol=1e-8
    )
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    assert "spatial_data" in raw.model_dump() and "native_data" not in raw.model_dump()
    manifest = ResultManifest(
        result_id=UUID(int=1),
        revision_id=REVISION,
        plan_id=plan.plan_id,
        attempt_id=ATTEMPT,
        engine=plan.solver.engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    with pytest.raises(BackendError) as error:
        adapter.normalize_results(raw, manifest)
    assert error.value.code == "POSTPROCESSOR_CONTEXT_REQUIRED"
    damaged = raw.model_dump(mode="json")
    damaged["spatial_data"]["cases"][0]["displacements"].pop()
    with pytest.raises(ValidationError):
        RawResult.model_validate(damaged)


@pytest.mark.parametrize("damage", ["payload", "model", "plan", "recovery", "schema"])
def test_modified_frozen_inputs_never_execute(registry, damage):
    adapter, model, plan = planned(registry)
    prepared = adapter.prepare(model, plan)
    if damage == "payload":
        prepared = PreparedAnalysis(model=model, plan=plan, payload=b"{}")
    elif damage == "model":
        prepared = PreparedAnalysis(
            model=model.model_copy(update={"loads": ()}), plan=plan, payload=prepared.payload
        )
    elif damage == "plan":
        prepared = PreparedAnalysis(
            model=model, plan=plan.model_copy(update={"plan_hash": "bad"}), payload=prepared.payload
        )
    else:
        update = (
            {"recovery_version": "wrong/1"}
            if damage == "recovery"
            else {"result_schema_version": "fea-native-raw/1.0"}
        )
        changed = plan.model_copy(update={"execution": plan.execution.model_copy(update=update)})
        changed = changed.model_copy(update={"plan_hash": plan_hash(changed)})
        prepared = PreparedAnalysis(model=model, plan=changed, payload=prepared.payload)
    with pytest.raises(BackendError) as error:
        adapter.solve(prepared, ATTEMPT)
    assert error.value.code in {
        "PLAN_MODEL_MISMATCH",
        "PLAN_INTEGRITY_INVALID",
        "PINNED_ENGINE_UNAVAILABLE",
    }


@pytest.mark.parametrize(
    "name,value",
    [
        ("unknown", 1),
        ("member_stations", True),
        ("member_stations", 1),
        ("member_stations", 102),
        ("split_at_existing_nodes", 1),
        ("residual_tolerance", 1e-5),
        ("condition_limit", 1e15),
    ],
)
def test_invalid_settings_are_rejected_during_preview(registry, name, value):
    report = preview(benchmark_model(), registry, request(options=((name, value),)))
    assert report.plan is None
    assert "PYNITE_SETTINGS_UNSUPPORTED" in report.candidates[0].reasons


def test_split_is_frozen_visible_and_results_retain_children(registry):
    document = split_document()
    rejected = preview(document, registry)
    assert rejected.plan is None
    assert "PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN" in rejected.candidates[0].reasons
    adapter, model, plan = planned(
        registry, document, request(options=(("split_at_existing_nodes", True),))
    )
    data = adapter.solve(adapter.prepare(model, plan), ATTEMPT).spatial_data
    assert len(data.submembers) == 3
    assert [m.entity_id for m in data.submembers].count("member:1") == 2


def test_nodal_only_request_omits_samples_and_low_memory_budget_fails(registry):
    adapter, model, plan = planned(registry, req=request(outputs=("nodal_translation",)))
    raw = adapter.solve(adapter.prepare(model, plan), ATTEMPT)
    assert {f.field for f in raw.fields} == {"nodal_translation"}
    assert raw.spatial_data.submembers[0].cases[0].samples == ()
    adapter, model, plan = planned(registry, req=request(memory=0.000001))
    with pytest.raises(BackendError) as error:
        adapter.prepare(model, plan)
    assert error.value.code == "PLAN_BUDGET_EXCEEDED"


def test_cli_real_spatial_raw_solve_and_explicit_opt_in(tmp_path, capsys):
    source, req = tmp_path / "model.json", tmp_path / "request.json"
    source.write_text(
        CanonicalModel.model_validate(benchmark_model()).model_dump_json(), encoding="utf-8"
    )
    req.write_text(request().model_dump_json(), encoding="utf-8")
    args = ["solve-model", str(source), "--request", str(req), "--revision-id", str(REVISION)]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["plan"] is None
    assert main(args + ["--engine", "pynite-3d", "--attempt-id", str(ATTEMPT)]) == 0
    raw = RawResult.model_validate_json(capsys.readouterr().out)
    assert raw.attempt_id == ATTEMPT and raw.spatial_data is not None
    assert raw.spatial_data.cases[0].displacements[7] == pytest.approx(-0.005625, rel=2e-11)


def test_missing_optional_engine_is_excluded_and_default_import_stays_lightweight():
    code = """
import sys, importlib.abc
class Missing(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] == 'Pynite':
            raise ModuleNotFoundError('TEST ONLY optional dependency absent')
sys.meta_path.insert(0, Missing())
from fea_backend.solvers.registry import production_registry
assert production_registry().available() == ()
assert 'Pynite' not in sys.modules and 'numpy' not in sys.modules
r = production_registry(('pynite-3d',))
assert not r.available() and r.excluded[0].code == 'ENGINE_NOT_INSTALLED'
print('optional exclusion verified')
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=45
    )
    assert result.returncode == 0, result.stderr


def test_no_renderer_or_figure_is_created(registry):
    import matplotlib.pyplot as plt

    adapter, model, plan = planned(registry)
    assert plt.get_fignums() == []
    adapter.solve(adapter.prepare(model, plan), ATTEMPT)
    assert plt.get_fignums() == []
    assert not any(
        k in sys.modules for k in ("vtk", "pyvista", "Pynite.Rendering", "Pynite.Visualization")
    )
