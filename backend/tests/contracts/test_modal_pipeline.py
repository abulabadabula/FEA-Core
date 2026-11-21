"""Real native adapter/frozen modal boundary and hostile child output."""

import json
import shutil
from uuid import UUID, uuid4

import pytest

from fea_backend.application.analysis_plans.planner import (
    Planner,
    plan_hash,
    require_frozen_adapter,
)
from fea_backend.domain.contracts import (
    AnalysisPlan,
    ModalBundle,
    PlanInput,
    ResultBundle,
    ResultManifest,
)
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.child import solve
from fea_backend.workers.runner.numerical import validate_output


def modal_request():
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="modal",
                case_ids=["modal:1"],
                output_fields=["modal_summary", "modal_shape"],
                wall_time_seconds=60.0,
                memory_mib=512.0,
            ),
            solver=dict(allowed_engines=["native-modal-3d"]),
            settings=dict(
                compiler=POLICY.model_dump(mode="json"),
                modal=dict(
                    case_id="modal:1",
                    mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
                    settings=dict(modes=3),
                ),
            ),
        )
    )


@pytest.fixture(scope="module")
def modal_plan():
    registry = production_registry(("native-modal-3d",))
    assert len(registry.available()) == 1, registry.excluded
    canonical = CanonicalModel.model_validate(benchmark_model())
    model = compiled(benchmark_model(), POLICY)
    preview = Planner(registry).preview(
        canonical, model.revision_id, content_hash(canonical), modal_request(), ResourceLimits()
    )
    assert preview.plan is not None, preview
    return registry, canonical, model, preview.plan


def test_production_modal_plan_adapter_and_distinct_normalization(modal_plan):
    registry, _, model, plan = modal_plan
    assert AnalysisPlan.model_validate_json(plan.model_dump_json()) == plan
    assert plan.execution.modal.analysis.case_id == "modal:1"
    assert plan.execution.case_dag == ()
    assert plan.execution.settings.postprocessing is None
    assert plan.solver.result_stage == "modal"
    adapter = require_frozen_adapter(plan, model, registry).adapter
    raw = adapter.solve(adapter.prepare(model, plan), uuid4())
    manifest = ResultManifest(
        result_id=uuid4(),
        revision_id=plan.revision_id,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=plan.solver.engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    bundle = adapter.normalize_results(raw, manifest, model=model, plan=plan)
    assert isinstance(bundle, ModalBundle) and not isinstance(bundle, ResultBundle)
    assert (
        bundle.quality == "passed"
        and bundle.normalization.summary.shape_is_physical_displacement is False
    )
    assert len(bundle.normalization.summary.modes) == 3
    mode = raw.modal_data.result.modes[0].model_copy(update={"frequency_hz": 1.0})
    corrupt = raw.model_copy(
        update={
            "modal_data": raw.modal_data.model_copy(
                update={
                    "result": raw.modal_data.result.model_copy(
                        update={"modes": (mode, *raw.modal_data.result.modes[1:])}
                    )
                }
            )
        }
    )
    with pytest.raises(BackendError, match="quality"):
        adapter.normalize_results(corrupt, manifest, model=model, plan=plan)


@pytest.mark.parametrize(
    "kind",
    [
        "missing",
        "static_alias",
        "two_cases",
        "static_kind",
        "static_outputs",
        "static_post",
        "unknown_mass",
        "budget",
    ],
)
def test_modal_mapping_and_limits_reject_before_solve(modal_plan, kind):
    registry, canonical, model, _ = modal_plan
    value = modal_request().model_dump(mode="json")
    if kind == "missing":
        value["settings"].pop("modal")
    elif kind == "static_alias":
        value["settings"]["modal"]["case_id"] = "case:1"
        value["analysis"]["case_ids"] = ["case:1"]
    elif kind == "two_cases":
        value["analysis"]["case_ids"].append("modal:2")
    elif kind == "static_kind":
        value["analysis"]["kind"] = "linear_static"
    elif kind == "static_outputs":
        value["analysis"]["output_fields"] = ["nodal_translation"]
    elif kind == "static_post":
        value["settings"]["postprocessing"] = {}
    elif kind == "unknown_mass":
        value["settings"]["modal"]["mass"]["nodal"][0]["node_id"] = "missing"
    else:
        value["settings"]["modal"]["settings"]["max_reduced_dofs"] = 2
    result = Planner(registry).preview(
        canonical,
        model.revision_id,
        content_hash(canonical),
        PlanInput.model_validate(value),
        ResourceLimits(),
    )
    assert result.plan is None


def test_modified_frozen_mass_never_prepares(modal_plan):
    registry, _, model, plan = modal_plan
    request = plan.execution.modal.analysis.model_copy(update={"case_id": "modal:other"})
    binding = plan.execution.modal.model_copy(update={"analysis": request})
    execution = plan.execution.model_copy(update={"modal": binding})
    changed = plan.model_copy(update={"execution": execution})
    changed = changed.model_copy(update={"plan_hash": plan_hash(changed)})
    with pytest.raises(BackendError):
        require_frozen_adapter(changed, model, registry).adapter.prepare(model, changed)


@pytest.fixture(scope="module")
def child_output(modal_plan, tmp_path_factory):
    _, canonical, _, plan = modal_plan
    context = SolveContext(
        model=canonical,
        plan=plan,
        attempt_id=UUID(int=1),
        result_id=UUID(int=2),
        limits=ProcessLimits(wall_seconds=60.0, cpu_seconds=60.0, memory_mib=512),
    )
    folder = tmp_path_factory.mktemp("modal-child-output")
    solve(context, folder)
    (folder / "outcome.json").write_text('{"status":"completed"}', encoding="utf-8")
    assert validate_output(context, folder).quality == "passed"
    return context, folder


@pytest.mark.parametrize(
    "kind",
    [
        "frequency",
        "shape_bytes",
        "dof_mapping",
        "quality",
        "mode_directory",
        "mass_evidence",
        "missing_mass_evidence",
        "geometry",
        "rehashed_geometry",
        "geometry_checksum",
        "missing_geometry",
    ],
)
def test_parent_rejects_tampered_modal_child_output(child_output, tmp_path, kind):
    context, source = child_output
    target = tmp_path / "output"
    shutil.copytree(source, target)
    header = json.loads((target / "header.json").read_bytes())
    if kind == "shape_bytes":
        data = bytearray((target / "fields.bin").read_bytes())
        data[-1] ^= 1
        (target / "fields.bin").write_bytes(data)
    elif kind == "frequency":
        raw = json.loads((target / "raw.json").read_bytes())
        raw["modal_data"]["result"]["modes"][0]["frequency_hz"] *= 2
        data = json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
        (target / "raw.json").write_bytes(data)
        header["manifest"]["raw_checksum"] = header["normalization"]["raw_checksum"] = digest(data)
    elif kind == "dof_mapping":
        header["dofs"] = header["dofs"][::-1]
    elif kind in {"geometry", "rehashed_geometry"}:
        header["geometry"]["nodes"][0]["coordinates"][0] += 1
        if kind == "rehashed_geometry":
            from fea_backend.domain.modal_geometry import ModalViewGeometry

            header["geometry_checksum"] = ModalViewGeometry.model_validate(
                header["geometry"]
            ).checksum()
    elif kind == "mass_evidence":
        header["mass_evidence"]["dependency_hash"] = "sha256:" + "0" * 64
    elif kind == "missing_mass_evidence":
        header.pop("mass_evidence")
    elif kind == "geometry_checksum":
        header["geometry_checksum"] = "sha256:" + "0" * 64
    elif kind == "missing_geometry":
        header.pop("geometry")
        header.pop("geometry_checksum")
    elif kind == "quality":
        header["normalization"]["quality"]["metrics"][0]["error"] = 1.0
    else:
        header["mode_checksums"] = header["mode_checksums"][::-1]
    (target / "header.json").write_text(json.dumps(header), encoding="utf-8")
    with pytest.raises(BackendError):
        validate_output(context, target)
