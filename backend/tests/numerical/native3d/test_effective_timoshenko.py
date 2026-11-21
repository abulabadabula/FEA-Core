"""Effective stiffness and shear-flexible 3D production mechanics, no vendor expected values."""

from copy import deepcopy
from uuid import UUID

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.contracts import RawResult
from fea_backend.domain.models import (
    CanonicalModel,
    FrameStiffnessModifiers,
    SurfaceStiffnessModifiers,
)
from fea_backend.domain.serialization import content_hash
from fea_backend.postprocessing.inputs import member_views_from_members
from fea_backend.postprocessing.processor import normalize
from fea_backend.postprocessing.recovery import coefficients, recover
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.connected3d.adapter import ENGINE
from fea_backend.solvers.native.connected3d.effective_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import OUTPUTS, POLICY
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned


@pytest.fixture(scope="module")
def registry():
    r = production_registry((ENGINE,))
    assert len(r.available()) == 1, r.excluded
    return r


def run(registry, doc, settings=POLICY):
    outputs = OUTPUTS
    behaviors = {e["formulation"] for e in doc["elements"] if e["kind"] == "surface"}
    if behaviors:
        outputs += ("shell_surface_stress",)
        if behaviors != {"Plate-Thin"}:
            outputs += ("shell_membrane_force",)
        if behaviors != {"Membrane"}:
            outputs += ("shell_bending_moment", "shell_shear_force")
    raw, manifest, model, plan = planned(
        registry, doc, engine=ENGINE, compile_settings=settings, outputs=outputs, stations=5
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", [
        m for m in bundle.normalization.quality.metrics if m.status != "passed"
    ]
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    return raw, manifest, model, plan, bundle


@pytest.mark.parametrize("modified", (False, True))
@pytest.mark.parametrize("axis", range(6))
def test_six_axis_independent_tip_compliance(registry, axis, modified):
    doc = benchmark("modified" if modified else "point")
    load = np.zeros(6)
    load[axis] = 1000
    doc["loads"][0].update(force=load[:3].tolist(), moment=load[3:].tolist())
    raw, _, model, _, bundle = run(registry, doc)
    E, G, length = 200e9, 200e9 / 2.6, 3.0
    EA, EIy, EIz, GJ = E * 0.01, E * 4e-6, E * 8e-6, G * 1e-5
    GAy, GAz = G * 2e-5, G * 3e-5
    if modified:
        EA *= 0.7
        EIy *= 0.4
        EIz *= 0.35
        GJ *= 0.2
        GAy *= 0.5
        GAz *= 0.6
    C = np.zeros((6, 6))
    C[0, 0] = length / EA
    C[3, 3] = length / GJ
    for t, r, EI, GA, sign in ((1, 5, EIz, GAy, 1), (2, 4, EIy, GAz, -1)):
        C[t, t] = length**3 / (3 * EI) + length / GA
        C[r, r] = length / EI
        C[t, r] = C[r, t] = sign * length**2 / (2 * EI)
    observed = [
        raw.shell_data.cases[0].displacements[e.index]
        for e in model.dof_map.entries
        if e.node_id == "node:j"
    ]
    np.testing.assert_allclose(observed, C @ load, rtol=2e-10, atol=1e-12)
    assert model.elements[0].section.A == 0.01
    assert any(
        m.name == "timoshenko_continuous_energy" for m in bundle.normalization.quality.metrics
    )


@pytest.mark.parametrize("hinged", (False, True))
@pytest.mark.parametrize(
    "axis,rotation,EI,area", ((1, "RZ", 200e9 * 8e-6, 2e-5), (2, "RY", 200e9 * 4e-6, 3e-5))
)
def test_uniform_fixed_and_released_beam_exact_fields(registry, hinged, axis, rotation, EI, area):
    doc = benchmark("uniform")
    load = [0, 0, 0]
    load[axis] = -1000
    doc["loads"][0]["value"] = load
    doc["supports"].append(dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]))
    if hinged:
        doc["elements"][0].update(releases_i=[rotation], releases_j=[rotation])
    raw, _, model, _, bundle = run(registry, doc)
    case = raw.shell_data.submembers[0].cases[0]
    expected = -1000 * (
        3**4 / (384 * EI) * (5 if hinged else 1) + 3**2 / (8 * (200e9 / 2.6) * area)
    )
    assert case.samples[2].local_translation[axis] == pytest.approx(expected, rel=2e-10)
    view = member_views_from_members(
        raw.shell_data.submembers, model, raw_sign_convention="native-positive-x-cut/1"
    )[0]
    slope = coefficients(view)[axis, 1]
    section_rotation = recover(view, 0).rotation[2 if axis == 1 else 1] * (1 if axis == 1 else -1)
    assert slope - section_rotation == pytest.approx(
        -1000 * 3 / (2 * (200e9 / 2.6) * area), rel=1e-9
    )
    if hinged:
        assert case.end_actions[5 if axis == 1 else 4] == pytest.approx(0, abs=1e-8)
        assert abs(section_rotation) == pytest.approx(1000 * 27 / (24 * EI))
    else:
        assert section_rotation == pytest.approx(0, abs=1e-10)
    assert bundle.quality == "passed"


@pytest.mark.parametrize("length", (0.2, 3.0, 300.0))
def test_deep_and_slender_limit(registry, length):
    doc = benchmark("point")
    doc["nodes"][1]["coordinates"][0] = length
    raw, _, model, _, _ = run(registry, doc)
    i = next(e.index for e in model.dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
    bending = -1000 * length**3 / (3 * 200e9 * 8e-6)
    shear = -1000 * length / ((200e9 / 2.6) * 2e-5)
    assert raw.shell_data.cases[0].displacements[i] == pytest.approx(bending + shear, rel=2e-9)
    if length == 300.0:
        assert abs(shear / bending) < 1e-4
    if length == 0.2:
        assert abs(shear) > abs(bending)


@pytest.mark.parametrize(
    "mode",
    ("floor", "wall", "rigid-uniform", "Membrane", "Plate-Thin", "Shell-Thin", "Shell-Thick"),
)
def test_full_connected_effective_roundtrips(registry, mode):
    raw, _, model, _, bundle = run(registry, benchmark(mode))
    assert bundle.quality == "passed"
    if mode in {"wall", "rigid-uniform"}:
        assert any(
            r.station_reference == "elastic_face"
            for r in bundle.fields
            if r.location == "member_station"
        )
    if mode in {"Membrane", "Plate-Thin", "Shell-Thin", "Shell-Thick"}:
        baseline = benchmark(mode)
        baseline["elements"][0].pop("stiffness_modifiers")
        plain, _, _, _, _ = run(registry, baseline)
        assert raw.shell_data.cases[0].displacements == pytest.approx(
            np.array(plain.shell_data.cases[0].displacements) * 2, rel=2e-9, abs=1e-12
        )
        assert raw.shell_data.cases[0].applied_loads == plain.shell_data.cases[0].applied_loads


def test_directional_shell_poisson_energy_patch(registry):
    doc = benchmark("Shell-Thick")
    doc["materials"][0]["nu"] = 0.25
    doc["loads"] = []
    doc["elements"][0]["stiffness_modifiers"] = dict(
        basis="directional patch", membrane_x=0.25, membrane_y=0.64, membrane_xy=0.49
    )
    dofs = ["UX", "UY", "UZ", "RX", "RY"]
    doc["supports"] = [dict(node_id=n["id"], fixed_dofs=dofs) for n in doc["nodes"]]
    prescribed = []
    for n in doc["nodes"]:
        x, y, _ = n["coordinates"]
        prescribed += [
            dict(node_id=n["id"], dof="UX", value=0.001 * x + 0.0003 * y),
            dict(node_id=n["id"], dof="UY", value=0.002 * y),
        ]
    settings = CompileSettings.model_validate(
        {**POLICY.model_dump(), "prescribed_displacements": prescribed}
    )
    raw, _, _, _, _ = run(registry, doc, settings)
    E, nu, t = 1e7, 0.25, 0.1
    D = (
        E
        / (1 - nu * nu)
        * np.array(
            [
                [0.25, nu * np.sqrt(0.25 * 0.64), 0],
                [nu * np.sqrt(0.25 * 0.64), 0.64, 0],
                [0, 0, (1 - nu) / 2 * 0.49],
            ]
        )
    )
    expected = t * D @ np.array([0.001, 0.002, 0.0003])
    for p in raw.shell_data.shells[0].cases[0].points:
        assert p.membrane_force == pytest.approx(expected, rel=1e-9)
        assert p.top_stress == pytest.approx(expected / t)


def test_modifiers_preserve_selfweight_geometry_and_load_resultants(registry):
    doc = benchmark("modified")
    doc["loads"] = []
    doc["gravity"] = [0, 0, -10]
    doc["load_patterns"][0]["self_weight_multiplier"] = 1
    modified, _, m, _, bundle = run(registry, doc)
    plain = deepcopy(doc)
    plain["elements"][0].pop("stiffness_modifiers")
    baseline, _, _, _, _ = run(registry, plain)
    assert modified.shell_data.cases[0].applied_loads == baseline.shell_data.cases[0].applied_loads
    assert m.elements[0].section.A == 0.01 and m.elements[0].measure == 3.0
    support = next(
        r for r in bundle.fields if r.field == "support_force" and r.entity_id == "node:i"
    )
    assert support.components[2] == pytest.approx(2355.0)


@pytest.mark.parametrize("coordinates,angle", (([3.0, 0, 0], 0.7), ([2.0, -1.0, 3.0], -0.4)))
def test_oblique_rotated_section_force_compliance(registry, coordinates, angle):
    doc = benchmark("modified")
    doc["nodes"][1]["coordinates"] = coordinates
    doc["elements"][0]["rotation"] = angle
    doc["loads"][0].update(force=[300.0, -700.0, 1100.0], moment=[100.0, 200.0, -150.0])
    raw, _, model, _, _ = run(registry, doc)
    R = np.array(model.elements[0].local_axes)
    L = np.linalg.norm(coordinates)
    localforce = R @ np.array([300.0, -700.0, 1100.0])
    localmoment = R @ np.array([100.0, 200.0, -150.0])
    E, G = 200e9, 200e9 / 2.6
    Fy, Fz = localforce[1:]
    My, Mz = localmoment[1:]
    expected = np.array(
        [
            localforce[0] * L / (E * 0.01 * 0.7),
            Fy * (L**3 / (3 * E * 8e-6 * 0.35) + L / (G * 2e-5 * 0.5))
            + Mz * L * L / (2 * E * 8e-6 * 0.35),
            Fz * (L**3 / (3 * E * 4e-6 * 0.4) + L / (G * 3e-5 * 0.6))
            - My * L * L / (2 * E * 4e-6 * 0.4),
        ]
    )
    tip = np.array(
        [
            raw.shell_data.cases[0].displacements[e.index]
            for e in model.dof_map.entries
            if e.node_id == "node:j"
        ]
    )
    np.testing.assert_allclose(R @ tip[:3], expected, rtol=2e-9, atol=1e-11)


@pytest.mark.parametrize(
    "problem",
    (
        "missing_shear",
        "missing_basis",
        "eb_shear_modifier",
        "membrane_bending",
        "thin_shear",
        "old_policy",
        "blank_basis",
    ),
)
def test_unsupported_or_missing_properties_fail_closed(problem):
    doc = benchmark("modified")
    settings = POLICY
    if problem in {"missing_shear", "missing_basis"}:
        if problem == "missing_shear":
            for name in ("Ay", "Az", "shear_area_basis"):
                doc["sections"][0].pop(name)
        else:
            doc["sections"][0].pop("shear_area_basis")
            with pytest.raises(ValidationError):
                CanonicalModel.model_validate(doc)
            return
    if problem == "eb_shear_modifier":
        doc["elements"][0]["formulation"] = "euler_bernoulli"
    if problem == "membrane_bending":
        doc = benchmark("Membrane")
        doc["elements"][0]["stiffness_modifiers"]["bending_x"] = 0.5
    if problem == "thin_shear":
        doc = benchmark("Shell-Thin")
        doc["elements"][0]["stiffness_modifiers"]["shear_xz"] = 0.5
    if problem == "old_policy":
        settings = CompileSettings()
    if problem == "blank_basis":
        doc["elements"][0]["stiffness_modifiers"]["basis"] = " "
    source = CanonicalModel.model_validate(doc)
    result = compile_model(
        source,
        CompileRequest(
            revision_id=UUID(int=1), revision_hash=content_hash(source), settings=settings
        ),
    )
    assert result.model is None


@pytest.mark.parametrize("value", (0.0, -1.0, 1.1, float("nan"), float("inf"), True))
def test_invalid_stiffness_factors(value):
    for cls, field in (
        (FrameStiffnessModifiers, "bending_y"),
        (SurfaceStiffnessModifiers, "membrane_x"),
    ):
        with pytest.raises(ValidationError):
            cls.model_validate({"basis": "test", field: value})


def test_independent_reference_rejects_raw_stiffness_and_field_corruption(registry):
    raw, manifest, model, plan, _ = run(registry, benchmark("modified"))
    data = raw.shell_data
    matrix = data.stiffness
    altered = matrix.model_copy(update=dict(data=tuple(v * 1.2 for v in matrix.data)))
    bad = raw.model_copy(update=dict(shell_data=data.model_copy(update=dict(stiffness=altered))))
    assert normalize(bad, manifest, model=model, plan=plan).quality == "failed"


def test_old_engines_reject_explicit_new_properties():
    from fea_backend.solvers.native.connected3d.verification import compiled
    from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter
    from fea_backend.solvers.native.shell.adapter import NativeShellAdapter

    model = compiled(benchmark("modified"))
    assert Native3DAdapter().validate(model, ())
    assert NativeShellAdapter().validate(model, ())


@pytest.mark.parametrize("axis", (0, 1, 2, 3))
def test_effective_eb_preserves_explicit_no_shear_formulation(registry, axis):
    doc = benchmark("modified")
    doc["elements"][0]["formulation"] = "euler_bernoulli"
    doc["elements"][0]["stiffness_modifiers"].update(shear_y=1.0, shear_z=1.0)
    load = np.zeros(6)
    load[axis] = 1000
    doc["loads"][0].update(force=load[:3].tolist(), moment=load[3:].tolist())
    raw, _, model, _, _ = run(registry, doc)
    rigidities = [
        200e9 * 0.01 * 0.7,
        200e9 * 8e-6 * 0.35,
        200e9 * 4e-6 * 0.4,
        (200e9 / 2.6) * 1e-5 * 0.2,
    ]
    expected = 1000 * 3 / rigidities[axis] if axis in (0, 3) else 1000 * 27 / (3 * rigidities[axis])
    i = next(
        e.index
        for e in model.dof_map.entries
        if e.node_id == "node:j" and e.dof == ("UX", "UY", "UZ", "RX")[axis]
    )
    assert raw.shell_data.cases[0].displacements[i] == pytest.approx(expected)


def test_cst_effective_membrane(registry):
    doc = benchmark("Membrane")
    e = doc["elements"][0]
    doc["elements"] = [
        {**e, "id": "tri0", "node_ids": ["n0", "n1", "n2"]},
        {**e, "id": "tri1", "node_ids": ["n0", "n2", "n3"]},
    ]
    modified, _, _, _, _ = run(registry, doc)
    for e in doc["elements"]:
        e.pop("stiffness_modifiers")
    plain, _, _, _, _ = run(registry, doc)
    assert modified.shell_data.cases[0].displacements == pytest.approx(
        np.array(plain.shell_data.cases[0].displacements) * 2, abs=1e-12
    )


@pytest.mark.parametrize("mode", ("settlement", "signed", "oblique-rigid"))
def test_signed_settlement_and_oblique_rigid_timoshenko(registry, mode):
    doc = benchmark("rigid-uniform" if mode == "oblique-rigid" else "modified")
    settings = POLICY
    if mode == "settlement":
        settings = CompileSettings.model_validate(
            {
                **POLICY.model_dump(),
                "prescribed_displacements": [dict(node_id="node:i", dof="UY", value=0.002)],
            }
        )
    if mode == "signed":
        doc["load_cases"].append(
            dict(
                id="double", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=2)]
            )
        )
        doc["load_combinations"] = [
            dict(
                id="signed",
                kind="linear_add",
                cases=[dict(case_id="double", factor=2), dict(case_id="case:1", factor=-1)],
            )
        ]
    if mode == "oblique-rigid":
        doc["nodes"][1]["coordinates"] = [2.0, -1.0, 3.0]
        doc["elements"][0]["end_geometry"].update(
            offset_i=[0.0, 0.0, 0.2], offset_j=[0.0, 0.0, 0.2]
        )
    raw, _, _, _, _ = run(registry, doc, settings)
    if mode == "signed":
        cases = {c.case_id: c for c in raw.shell_data.cases}
        assert cases["signed"].displacements == pytest.approx(
            np.array(cases["case:1"].displacements) * 3
        )
