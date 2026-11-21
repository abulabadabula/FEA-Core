"""Frozen execution and independently reconstructed results for other surface types."""

from uuid import uuid4

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.contracts import RawResult, ResultField
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.shell.adapter import ENGINE, NativeShellAdapter
from fea_backend.solvers.native.shell.verification import (
    SURFACE_POLICY,
    compiled,
    surface_benchmark,
    surface_outputs,
)
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned
from tests.numerical.shells.test_surface_behaviors import BEHAVIORS, surface_grid


@pytest.fixture(scope="module")
def registry():
    value = production_registry((ENGINE,))
    assert len(value.available()) == 1, value.excluded
    return value


def run(registry, behavior, value=None, settings=SURFACE_POLICY):
    return planned(
        registry,
        value or surface_benchmark(behavior),
        engine=ENGINE,
        compile_settings=settings,
        outputs=surface_outputs(behavior),
    )


@pytest.mark.parametrize("behavior", BEHAVIORS)
@pytest.mark.parametrize(
    "mode", ["pure", "mixed", "traction", "selfweight", "settlement", "reversed", "cases"]
)
def test_other_surface_actual_adapter_and_independent_quality(registry, behavior, mode):
    value = surface_benchmark(behavior, mixed=mode == "mixed")
    settings = SURFACE_POLICY
    if mode == "traction":
        value["loads"] = [
            dict(
                id="q",
                kind="surface_traction",
                pattern_id="pattern",
                target_id="shell",
                coordinate_system="global",
                value=[1, 0, 0] if behavior == "Membrane" else [0, 0, -1],
            )
        ]
    if mode == "selfweight":
        value["loads"] = []
        value["gravity"] = [10, 0, 0] if behavior == "Membrane" else [0, 0, -10]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
    if mode == "settlement":
        settings = SURFACE_POLICY.model_copy(
            update={
                "prescribed_displacements": SURFACE_POLICY.model_validate(
                    dict(
                        prescribed_displacements=[
                            dict(
                                node_id=n, dof="UX" if behavior == "Membrane" else "UZ", value=0.002
                            )
                            for n in ("n0", "n3")
                        ]
                    )
                ).prescribed_displacements
            }
        )
    if mode == "reversed":
        value["elements"][0]["node_ids"] = ["n0", "n3", "n2", "n1"]
    if mode == "cases":
        value["load_cases"].append(
            dict(id="double", kind="linear_static", patterns=[dict(pattern_id="pattern", factor=2)])
        )
        value["load_combinations"] = [
            dict(
                id="signed",
                kind="linear_add",
                cases=[dict(case_id="case", factor=-1), dict(case_id="double", factor=2)],
            )
        ]
    raw, manifest, model, plan = run(registry, behavior, value, settings)
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", [
        (m.name, m.error, m.failure_limit)
        for m in bundle.normalization.quality.metrics
        if m.status != "passed"
    ]
    formulation = {
        "Membrane": "q4_membrane",
        "Plate-Thin": "kirchhoff_adini",
        "Shell-Thin": "q4_adini",
    }[behavior]
    stress = [r for r in bundle.fields if r.field == "shell_surface_stress"]
    assert len(stress) == (8 if behavior == "Membrane" else 18) * len(plan.request.case_ids)
    assert {r.formulation for r in stress} == {formulation}
    assert {r.surface_side for r in stress} == {"top", "bottom"}
    assert sum(
        p.integration_measure for p in raw.shell_data.shells[0].cases[0].points
    ) == pytest.approx(1)
    assert max(r.point_index for r in stress) == (3 if behavior == "Membrane" else 8)
    fields = {r.field for r in bundle.fields}
    assert ("shell_membrane_force" in fields) == (behavior != "Plate-Thin")
    assert ("shell_bending_moment" in fields) == (behavior != "Membrane")
    assert ("shell_shear_force" in fields) == (behavior != "Membrane")
    if mode != "mixed":
        node = next(
            r for r in bundle.fields if r.entity_id == "n1" and r.field == "nodal_translation"
        )
        rotation = next(
            r for r in bundle.fields if r.entity_id == "n1" and r.field == "nodal_rotation"
        )
        assert node.availability == (
            (True, True, False)
            if behavior == "Membrane"
            else ((False, False, True) if behavior == "Plate-Thin" else (True, True, True))
        )
        assert rotation.availability == (
            (False, False, False) if behavior == "Membrane" else (True, True, False)
        )


@pytest.mark.parametrize("behavior", BEHAVIORS)
@pytest.mark.parametrize(
    "target", ["matrix", "load", "stress", "curvature", "shear", "nodal-moment"]
)
def test_independent_other_surface_checker_rejects_corruption(registry, behavior, target):
    raw, manifest, model, plan = run(registry, behavior)
    data = raw.model_dump(mode="json")
    shell = data["shell_data"]
    if target == "matrix":
        shell["stiffness"]["data"][0] *= 1.2
    elif target == "load":
        shell["cases"][0]["applied_loads"][0] += 1
    elif target == "nodal-moment":
        shell["shells"][0]["cases"][0]["end_actions"][4] += 1
    else:
        name = {"stress": "top_stress", "curvature": "curvature", "shear": "shear_force"}[target]
        shell["shells"][0]["cases"][0]["points"][0][name][0] += 100
    bad = RawResult.model_validate(data)
    result = normalize(bad, manifest, model=model, plan=plan)
    assert result.quality == "failed"


@pytest.mark.parametrize("behavior", BEHAVIORS)
def test_other_surface_rotation_covariance_and_physical_faces(registry, behavior):
    source = surface_benchmark(behavior, mixed=True)
    first = run(registry, behavior, source)
    reference = normalize(first[0], first[1], model=first[2], plan=first[3])
    # Cartesian cyclic change of plane and a proper in-plane rotation together.
    angle = 0.37
    R = np.array(
        [[np.cos(angle), -np.sin(angle), 0], [0, 0, 1], [-np.sin(angle), -np.cos(angle), 0]]
    )
    assert np.linalg.det(R) == pytest.approx(1)
    for n in source["nodes"]:
        n["coordinates"] = (R @ np.array(n["coordinates"])).tolist()
    for load in source["loads"]:
        load["force"] = (R @ np.array(load["force"])).tolist()
        load["moment"] = (R @ np.array(load["moment"])).tolist()
    settings = SURFACE_POLICY.model_copy(
        update={"reference_axis": tuple(R @ np.array([0.0, 1.0, 0.0]))}
    )
    second = run(registry, behavior, source, settings)
    transformed = normalize(second[0], second[1], model=second[2], plan=second[3])
    assert transformed.quality == "passed"
    for name in ("nodal_translation", "nodal_rotation"):
        a = next(r for r in reference.fields if r.entity_id == "n1" and r.field == name)
        b = next(r for r in transformed.fields if r.entity_id == "n1" and r.field == name)
        np.testing.assert_allclose(b.components, R @ np.array(a.components), atol=1e-12)
    reverse = surface_benchmark(behavior)
    reverse["elements"][0]["node_ids"] = ["n1", "n0", "n3", "n2"]
    reverse_data = run(registry, behavior, reverse)
    reverse_result = normalize(
        reverse_data[0], reverse_data[1], model=reverse_data[2], plan=reverse_data[3]
    )
    assert reverse_result.quality == "passed"
    if behavior != "Membrane":
        top = next(
            r
            for r in reference.fields
            if r.entity_id == "shell"
            and r.field == "shell_surface_stress"
            and r.surface_side == "top"
        )
        bottom = next(
            r
            for r in reverse_result.fields
            if r.field == "shell_surface_stress" and r.surface_side == "bottom"
        )
        # First comparison is mixed; normalize by known load sharing ratio.
        ratio = (1e7 * 0.1**3 / 12) / (1e7 * 0.1**3 / 12 + 200)
        assert bottom.components[0] * ratio == pytest.approx(top.components[0], rel=2e-10)


@pytest.mark.parametrize("behavior", BEHAVIORS)
@pytest.mark.windows_process
def test_other_surface_actual_isolated_worker(registry, tmp_path, behavior):
    from fea_backend.workers.runner.numerical import execute

    raw, manifest, model, plan = run(registry, behavior)
    canonical = CanonicalModel.model_validate(surface_benchmark(behavior))
    header, measurement = execute(
        SolveContext(
            model=canonical,
            plan=plan,
            attempt_id=uuid4(),
            result_id=uuid4(),
            limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=512),
        ),
        tmp_path / behavior,
    )
    assert header.quality == "passed" and measurement.exit_code == 0
    from fea_backend.application.result_queries.codec import read_file_rows

    rows = list(
        read_file_rows(
            tmp_path / behavior / "output/fields.bin", header.fields_index, header.field_rows
        )
    )
    assert any(r.field == "shell_surface_stress" for r in rows)


def test_other_surface_hanging_node_cannot_be_hidden_by_a_frame(registry):
    value = surface_benchmark("Shell-Thin", mixed=True)
    value["nodes"].append(dict(id="hanging", coordinates=[0.5, 0, 0]))
    value["elements"][1]["node_ids"] = ["n0", "hanging"]
    model = compiled(value, SURFACE_POLICY)
    issues = NativeShellAdapter().validate(model, ())
    assert issues and issues[0].code == "SHELL_CONNECTION_UNSUPPORTED"


@pytest.mark.parametrize(
    "behavior,field",
    [
        ("Membrane", "shell_bending_moment"),
        ("Membrane", "shell_shear_force"),
        ("Plate-Thin", "shell_membrane_force"),
    ],
)
def test_behavior_does_not_advertise_nonexistent_outputs(registry, behavior, field):
    with pytest.raises(AssertionError):
        planned(
            registry,
            surface_benchmark(behavior),
            engine=ENGINE,
            compile_settings=SURFACE_POLICY,
            outputs=(field,),
        )


def test_old_plane_and_mitc4_point_index_limits_are_not_widened(registry):
    raw, manifest, model, plan = run(registry, "Shell-Thin")
    bundle = normalize(raw, manifest, model=model, plan=plan)
    row = next(r for r in bundle.fields if r.field == "shell_surface_stress" and r.point_index == 8)
    assert ResultField.model_validate_json(row.model_dump_json()) == row
    for update in ({"formulation": "mindlin_mitc4"}, {"formulation": "q4_membrane"}):
        with pytest.raises(ValidationError):
            ResultField.model_validate({**row.model_dump(), **update})
    with pytest.raises(ValidationError):
        ResultField.model_validate(
            dict(
                field="plane_stress",
                unit="Pa",
                coordinate_system="global",
                location="integration_point",
                entity_id="e",
                analysis_entity_id="a",
                case_id="c",
                components=[1],
                component_names=["SXX"],
                availability=[True],
                point_index=8,
                coordinates=[0, 0, 0],
                natural_coordinates=[0, 0],
                topology="plane4",
                formulation="plane-stress",
                integration_measure=1,
                basis="raw_integration_points_global_XY",
            )
        )


def test_mixed_surface_formulations_are_preserved_per_entity(registry):
    value = surface_grid("Shell-Thin", 3, 1)
    value["sections"] += [
        {**value["sections"][0], "id": b, "behavior": b} for b in ("Membrane", "Plate-Thin")
    ]
    for e, b in zip(value["elements"], ("Membrane", "Plate-Thin", "Shell-Thin"), strict=True):
        e["formulation"] = b
        e["section_id"] = b if b != "Shell-Thin" else "section"
    value["supports"] = [
        dict(node_id=n["id"], fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
        for n in value["nodes"]
    ]
    raw, manifest, model, plan = run(registry, "Shell-Thin", value)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    assert {r.formulation for r in bundle.fields if r.field == "shell_surface_stress"} == {
        "q4_membrane",
        "kirchhoff_adini",
        "q4_adini",
    }


@pytest.mark.parametrize("behavior", BEHAVIORS)
@pytest.mark.parametrize("target", ["formulation", "weight", "location", "missing-point"])
def test_other_surface_point_identity_cannot_be_relabelled(registry, behavior, target):
    raw, manifest, model, plan = run(registry, behavior)
    value = raw.model_dump(mode="json")
    member = value["shell_data"]["shells"][0]
    points = member["cases"][0]["points"]
    if target == "formulation":
        member["formulation"] = "q4_adini" if behavior == "Membrane" else "mindlin_mitc4"
    elif target == "weight":
        points[0]["integration_measure"] *= 2
    elif target == "location":
        points[0]["coordinates"][0] += 0.1
    else:
        points.pop()
    with pytest.raises((ValidationError, BackendError)):
        normalize(RawResult.model_validate(value), manifest, model=model, plan=plan)


@pytest.mark.parametrize(
    "behavior,mode",
    [
        ("Membrane", "pressure"),
        ("Membrane", "gravity"),
        ("Plate-Thin", "traction"),
        ("Plate-Thin", "gravity"),
    ],
)
def test_out_of_plane_membrane_and_in_plane_plate_loads_block_plans(registry, behavior, mode):
    value = surface_benchmark(behavior, mixed=True)
    value["loads"] = []
    if mode == "gravity":
        value["load_patterns"][0]["self_weight_multiplier"] = 1
        value["gravity"] = [0, 0, -10] if behavior == "Membrane" else [10, 0, 0]
    elif mode == "pressure":
        value["loads"] = [
            dict(
                id="bad",
                kind="normal_pressure",
                pattern_id="pattern",
                target_id="shell",
                pressure=1,
            )
        ]
    else:
        value["loads"] = [
            dict(
                id="bad",
                kind="surface_traction",
                pattern_id="pattern",
                target_id="shell",
                coordinate_system="global",
                value=[1, 0, 0],
            )
        ]
    model = compiled(value, SURFACE_POLICY)
    assert any(
        i.code == "SURFACE_LOAD_UNSUPPORTED" for i in NativeShellAdapter().validate(model, ())
    )
    with pytest.raises(AssertionError):
        run(registry, behavior, value)
