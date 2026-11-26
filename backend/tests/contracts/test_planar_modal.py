"""Local planar numerics, source persistence and frozen task boundaries."""

import json
from uuid import uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.modal import ModalRawResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.frame3d.verification import compiled
from fea_backend.solvers.native.modal.adapter import NativeModalAdapter
from fea_backend.solvers.native.modal.planar_verification import verify_planar
from fea_backend.solvers.native.plane_verification import benchmark_model as plane_model
from fea_backend.solvers.native.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.r05_cases import document, source_profile


def request(modes=2):
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="modal",
                case_ids=["modal:1"],
                output_fields=["modal_summary", "modal_shape"],
                wall_time_seconds=30,
                memory_mib=512,
            ),
            solver=dict(allowed_engines=["native-modal-3d"]),
            settings=dict(
                compiler=dict(constraint_policy="reject", shell_policy="reject"),
                modal=dict(
                    case_id="modal:1",
                    mass=dict(element_self_mass=True),
                    settings=dict(modes=modes, max_reduced_dofs=600),
                ),
            ),
        )
    )


def test_analytical_frequencies_for_each_mass_source():
    assert len(verify_planar(NativeModalAdapter())) == 8


@pytest.mark.parametrize("topology", ["q4", "cst"])
def test_area_mass_and_modes_pass_independent_reference(topology):
    source = plane_model(topology)
    source["loads"] = []
    model = compiled(source, CompileSettings())
    analysis = request(5).settings.modal
    assert analysis is not None
    frozen = freeze_modal_inputs(model, analysis)
    result = solve_modal(model, analysis.mass, analysis.settings).result
    assert sum(c.mass_kg for c in result.mass_contributions) == pytest.approx(100)
    assert all(dof in {"UX", "UY"} for _, dof in frozen.dof_keys)
    raw = ModalRawResult(input_hash=contract_hash(frozen), result=result)
    assert verify_modal_result(model, frozen, raw).status == "passed"
    assert result.direction_mass[2].represented_mass_kg == 0
    assert result.direction_mass[2].accessible_ratio is None
    assert {e.kind for e in frozen.geometry.elements} == (
        {"plane4"} if topology == "q4" else {"plane3"}
    )


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-modal-3d",))
    assert len(value.available()) == 1, value.excluded
    return value


@pytest.mark.parametrize("pure_modal", [False, True])
def test_plan_preserves_dofs_and_needs_no_static_case(registry, pure_modal):
    source = benchmark_model()
    if pure_modal:
        source["load_cases"] = []
        source["loads"] = []
        source["metadata"] = {"modal_analysis": request().settings.modal.model_dump(mode="json")}
    model = CanonicalModel.model_validate(source)
    preview = Planner(registry).preview(
        model, uuid4(), content_hash(model), request(), ResourceLimits()
    )
    assert preview.plan is not None, preview
    frozen = preview.plan.execution.modal
    assert frozen is not None
    assert frozen.physical_dofs == 6
    assert frozen.reduced_dofs == 3
    assert all(dof in {"UX", "UY", "RZ"} for _, dof in frozen.dof_keys)
    assert {e.kind for e in frozen.geometry.elements} == {"frame2d"}


@pytest.mark.parametrize("invalid_reference", [False, True])
def test_source_is_saved_and_orphan_mass_is_rejected(invalid_reference):
    source = document(2)
    value = request().settings.modal.model_dump(mode="json")
    value["mass"]["nodal"] = [
        {"node_id": "node:999" if invalid_reference else "node:2", "mass_kg": 1000}
    ]
    source["modalAnalysis"] = value
    imported = import_document(json.dumps(source).encode(), source_profile(2))
    if invalid_reference:
        assert imported.canonical_model is None
        assert any("modalAnalysis" in i.pointer for i in imported.issues)
    else:
        assert imported.canonical_model is not None, imported.issues
        assert imported.canonical_model.metadata["modal_analysis"] == value


def test_releases_are_explicitly_refused():
    source = benchmark_model()
    source["elements"][0]["releases_j"] = ["RZ"]
    model = compiled(source, CompileSettings())
    assert NativeModalAdapter().validate(model, ())[0].code == "MODAL_PLANAR_RELEASE_UNSUPPORTED"
