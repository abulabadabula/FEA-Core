import builtins
import json
import subprocess
import sys
from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.contracts import RawResult, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.shell.adapter import ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.verification import POLICY, benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned

ALL = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
    "shell_membrane_force",
    "shell_bending_moment",
    "shell_shear_force",
    "shell_surface_stress",
)


@pytest.fixture(scope="module")
def registry():
    value = production_registry((ENGINE,))
    assert len(value.available()) == 1, value.excluded
    return value


def run(registry, value=None, settings=POLICY):
    return planned(
        registry, value or benchmark_model(), engine=ENGINE, compile_settings=settings, outputs=ALL
    )


@pytest.mark.parametrize(
    "mode",
    [
        "pure",
        "mixed",
        "pressure",
        "traction",
        "selfweight",
        "settlement",
        "rotation",
        "reversed",
        "all-fixed",
        "cases",
    ],
)
def test_mitc4_complete_adapter_quality_and_fields(registry, mode):
    value = benchmark_model(mixed=mode == "mixed")
    settings = POLICY
    if mode in {"pressure", "traction", "selfweight"}:
        value["loads"] = []
        if mode == "pressure":
            value["loads"] = [
                dict(
                    id="pressure",
                    kind="normal_pressure",
                    pattern_id="pattern",
                    target_id="shell",
                    pressure=2.0,
                )
            ]
        elif mode == "traction":
            value["loads"] = [
                dict(
                    id="traction",
                    kind="surface_traction",
                    pattern_id="pattern",
                    target_id="shell",
                    coordinate_system="global",
                    value=[0, 0, -2],
                )
            ]
        else:
            value["gravity"] = [0, 0, -10]
            value["load_patterns"][0]["self_weight_multiplier"] = 1
    if mode in {"settlement", "rotation"}:
        settings = POLICY.model_copy(
            update={
                "prescribed_displacements": CompileSettings.model_validate(
                    dict(
                        prescribed_displacements=[
                            dict(node_id=n, dof="UZ" if mode == "settlement" else "RY", value=0.002)
                            for n in ("n0", "n3")
                        ]
                    )
                ).prescribed_displacements
            }
        )
    if mode == "reversed":
        value["elements"][0]["node_ids"] = ["n0", "n3", "n2", "n1"]
    if mode == "all-fixed":
        value["supports"] = [
            dict(node_id=f"n{i}", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]) for i in range(4)
        ]
    if mode == "cases":
        value["load_cases"].append(
            dict(id="case2", kind="linear_static", patterns=[dict(pattern_id="pattern", factor=2)])
        )
        value["load_combinations"] = [
            dict(
                id="combo",
                kind="linear_add",
                cases=[dict(case_id="case", factor=0.5), dict(case_id="case2", factor=0.5)],
            )
        ]
    raw, manifest, model, plan = run(registry, value, settings)
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", [
        (m.name, m.error, m.failure_limit)
        for m in bundle.normalization.quality.metrics
        if m.status != "passed"
    ]
    assert bundle.manifest.engine == ENGINE and raw.shell_data.factorizations == (
        0 if mode == "all-fixed" else 1
    )
    stress = [r for r in bundle.fields if r.field == "shell_surface_stress"]
    assert len(stress) == 8 * len(plan.request.case_ids) and {r.surface_side for r in stress} == {
        "top",
        "bottom",
    }
    assert all(r.coordinate_system == "local" and r.formulation == "mindlin_mitc4" for r in stress)
    if mode != "mixed":
        rotation = next(
            r for r in bundle.fields if r.field == "nodal_rotation" and r.entity_id == "n1"
        )
        assert rotation.components[2] is None and rotation.availability[2] is False
    if mode == "pure":
        top = next(r for r in stress if r.surface_side == "top")
        assert top.components[0] == pytest.approx(600, rel=2e-10)
        controls = [
            e.maximum
            for e in bundle.normalization.summary.extrema
            if e.field == "shell_surface_stress" and e.component == "SXX"
        ]
        assert controls[0].surface_side == "top" and controls[0].point_index is not None
    if mode == "cases":
        tip = next(
            r
            for r in bundle.fields
            if r.field == "nodal_translation" and r.entity_id == "n1" and r.case_id == "combo"
        )
        assert tip.components[2] == pytest.approx(-0.0009, rel=2e-10)


@pytest.mark.parametrize(
    "target",
    [
        "matrix",
        "load",
        "strain",
        "stress",
        "moment",
        "shear",
        "local_d",
        "beam_actions",
        "beam_samples",
    ],
)
def test_mitc4_independent_quality_rejects_corrupted_values(registry, target):
    raw, manifest, model, plan = run(registry, benchmark_model(mixed=target.startswith("beam")))
    value = raw.model_dump(mode="json")
    data = value["shell_data"]
    if target == "matrix":
        data["stiffness"]["data"][0] *= 1.2
    elif target == "load":
        data["cases"][0]["applied_loads"][0] += 100
    elif target == "local_d":
        data["shells"][0]["cases"][0]["local_displacements"][2] += 0.01
    elif target == "beam_actions":
        data["submembers"][0]["cases"][0]["end_actions"][2] += 100
    elif target == "beam_samples":
        data["submembers"][0]["cases"][0]["samples"][1]["local_translation"][2] += 0.01
    else:
        key = {
            "strain": "membrane_strain",
            "stress": "top_stress",
            "moment": "bending_moment",
            "shear": "shear_force",
        }[target]
        data["shells"][0]["cases"][0]["points"][0][key][0] += 100
    changed = RawResult.model_validate(value)
    assert normalize(changed, manifest, model=model, plan=plan).quality == "failed"


@pytest.mark.parametrize("target", ["plan", "coordinates", "weight", "shell_id", "beam_grid"])
def test_mitc4_raw_binding_and_locations_cannot_be_relabelled(registry, target):
    raw, manifest, model, plan = run(registry, benchmark_model(mixed=target == "beam_grid"))
    value = raw.model_dump(mode="json")
    data = value["shell_data"]
    if target == "plan":
        data["plan_id"] = str(uuid4())
    elif target == "coordinates":
        data["shells"][0]["cases"][0]["points"][0]["coordinates"][0] += 0.1
    elif target == "weight":
        data["shells"][0]["cases"][0]["points"][0]["integration_measure"] *= 2
    elif target == "shell_id":
        data["shells"][0]["entity_id"] = "unknown"
    else:
        data["submembers"][0]["cases"][0]["samples"] = []
    with pytest.raises((BackendError, ValidationError)):
        normalize(RawResult.model_validate(value), manifest, model=model, plan=plan)


def test_mitc4_no_pynite_runtime_dependency_and_failed_gate_is_closed(monkeypatch):
    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if "pynite" in name.lower():
            raise AssertionError("Native shell imported vendor")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    assert len(production_registry((ENGINE,)).available()) == 1

    def broken(*args, **kwargs):
        raise BackendError("RESULT_QUALITY_FAILED", "Synthetic gate failure")

    monkeypatch.setattr(NativeShellAdapter, "normalize_results", broken)
    assert not production_registry((ENGINE,)).available()


@pytest.mark.windows_process
@pytest.mark.parametrize("mixed", [False, True])
def test_mitc4_actual_isolated_worker(registry, tmp_path, mixed):
    from fea_backend.workers.runner.numerical import execute

    raw, _, model, plan = run(registry, benchmark_model(mixed=mixed))
    context = SolveContext(
        model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
        plan=plan,
        attempt_id=raw.attempt_id,
        result_id=uuid4(),
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
    )
    header, measurements = execute(context, tmp_path / "shell-attempt")
    assert (
        header.quality == "passed"
        and measurements.exit_code == 0
        and measurements.error_code is None
    )
    from fea_backend.application.result_queries.codec import read_file_rows

    fields = list(
        read_file_rows(
            tmp_path / "shell-attempt/output/fields.bin", header.fields_index, header.field_rows
        )
    )
    assert any(r.field == "shell_surface_stress" and r.surface_side == "top" for r in fields)


def test_mitc4_cli_uses_existing_pipeline(tmp_path):
    source = tmp_path / "source.json"
    source.write_text(
        CanonicalModel.model_validate(benchmark_model()).model_dump_json(), encoding="utf-8"
    )
    request = tmp_path / "request.json"
    request.write_text(
        json.dumps(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case"],
                    output_fields=list(ALL),
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
            )
        ),
        encoding="utf-8",
    )
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "fea_backend.cli",
            "solve-model",
            str(source),
            "--engine",
            ENGINE,
            "--request",
            str(request),
            "--revision-id",
            str(uuid4()),
            "--normalize",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    assert json.loads(process.stdout)["quality"] == "passed"


def test_mitc4_folded_shared_node_connection_has_only_physical_rotation_stiffness(registry):
    from tests.numerical.shells.test_mitc4_mechanics import folded_document

    raw, manifest, model, plan = run(registry, folded_document())
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    rotations = {r.entity_id: r.availability for r in bundle.fields if r.field == "nodal_rotation"}
    assert rotations["n1"] == (True, True, True)
    assert rotations["n2"] == (True, True, False)
    assert rotations["n5"] == (True, False, True)


@pytest.mark.parametrize("feature", ["default-policy", "envelope", "other-behavior", "no-shell"])
def test_mitc4_plan_does_not_silently_drop_unsupported_features(registry, feature):
    from fea_backend.application.analysis_plans.planner import Planner
    from fea_backend.domain.contracts import PlanInput
    from fea_backend.domain.planning import ResourceLimits
    from fea_backend.domain.serialization import content_hash
    from fea_backend.solvers.native.frame3d.verification import benchmark_model as frame_model

    value = benchmark_model()
    if feature == "no-shell":
        value = frame_model()
    if feature == "other-behavior":
        value["sections"][0]["behavior"] = "Shell-Thin"
        value["elements"][0]["formulation"] = "Shell-Thin"
    canonical = CanonicalModel.model_validate(value)
    settings = dict(
        compiler={} if feature == "default-policy" else POLICY.model_dump(mode="json"),
        postprocessing={},
    )
    if feature == "envelope":
        settings["postprocessing"] = {"envelopes": [dict(id="env", case_ids=["case"])]}
    request = PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=[c.id for c in canonical.load_cases],
                output_fields=list(ALL),
                wall_time_seconds=60,
                memory_mib=512,
            ),
            solver=dict(mode="auto", allowed_engines=[ENGINE]),
            settings=settings,
        )
    )
    preview = Planner(registry).preview(
        canonical, uuid4(), content_hash(canonical), request, ResourceLimits()
    )
    assert preview.plan is None


@pytest.mark.parametrize("metadata", [{"topology": "shell4"}, {"formulation": "mindlin_mitc4"}])
def test_plane_result_contract_does_not_accept_shell_metadata(metadata):
    value = dict(
        field="plane_stress",
        unit="Pa",
        location="integration_point",
        coordinate_system="global",
        entity_id="element",
        analysis_entity_id="analysis",
        case_id="case",
        components=[1.0, 2.0, 3.0],
        component_names=["SXX", "SYY", "TXY"],
        availability=[True, True, True],
        coordinates=[0.0, 0.0, 0.0],
        point_index=0,
        natural_coordinates=[0.0, 0.0],
        topology="plane4",
        formulation="plane-stress",
        integration_measure=1.0,
        basis="raw_integration_points_global_XY",
    )
    assert ResultField.model_validate(value)
    value.update(metadata)
    with pytest.raises(ValidationError):
        ResultField.model_validate(value)
