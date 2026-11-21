"""Analytical histories, return-map tangents, laminate integrals and nonlinear paths."""

import math

import numpy as np
import pytest

from fea_backend.domain.inelastic3d import (
    BilinearHinge,
    DirectHistorySettings,
    InelasticModel,
    J2Layer,
    ModalHistorySettings,
    StaticPathSettings,
)
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.inelastic_model import InelasticAssembly
from fea_backend.solvers.native.advanced3d.materials import (
    HingeState,
    J2State,
    hinge_trial,
    plane_stress_trial,
)
from fea_backend.solvers.native.advanced3d.nonlinear import direct_history, static_path
from fea_backend.solvers.native.advanced3d.time_history import modal_history
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from fea_backend.solvers.native.shell.kernel import solve
from fea_backend.solvers.native.shell.verification import surface_benchmark


def frame():
    doc = benchmark_model()
    doc["loads"][0]["force"] = [0, 1, 0]
    return compiled(doc, POLICY)


def hinge(**kw):
    return dict(
        id="hinge",
        element_id="member:1",
        end="I",
        axis="RZ",
        stiffness_nm_rad=1e7,
        yield_moment_nm=1000,
        hardening_ratio=0.02,
        **kw,
    )


def history(dt=0.001, steps=1000, **kw):
    return ModalHistorySettings.model_validate(
        dict(
            id="history",
            mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
            modal=dict(modes=3),
            grid=dict(dt=dt, steps=steps),
            damping=0.0,
            initial_coordinates=[0, 0.001, 0],
            **kw,
        )
    )


def channel(result, entity, field, component):
    return next(
        i
        for i, c in enumerate(result["channels"])
        if (c["entity_id"], c["field"], c["component"]) == (entity, field, component)
    )


@pytest.mark.parametrize("dt", [0.01, 0.005, 0.0025])
def test_modal_free_vibration_and_newmark_convergence(dt):
    r = modal_history(frame(), history(dt, round(1 / dt)))
    w = math.sqrt(3 * 200e9 * 8e-6 / 27 / 1000)
    actual = np.array(r["modal_coordinates"])[:, 1]
    expected = 0.001 * np.cos(w * np.arange(len(actual)) * dt)
    # Newmark phase omega_h=2 atan(omega*dt/2)/dt; Taylor bound over one second.
    phase = 2 * np.arctan(w * dt / 2) * np.arange(len(actual))
    assert actual == pytest.approx(0.001 * np.cos(phase), abs=1e-14)
    assert np.max(np.abs(actual - expected)) < 0.001 * w**3 * dt**2 / 12
    assert r["max_residual"] < 1e-10


def test_modal_step_ground_acceleration_absolute_and_sampling():
    settings = history(0.001, 500).model_dump()
    settings["initial_coordinates"] = []
    settings["grid"]["excitations"] = [
        dict(
            direction="UY",
            scale_m_s2=2,
            extrapolation="reject",
            function=dict(id="record", kind="time_history", damping=0.0, points=[[0, 1], [1, 1]]),
        )
    ]
    first = modal_history(frame(), ModalHistorySettings.model_validate(settings))
    w = math.sqrt(3 * 200e9 * 8e-6 / 27 / 1000)
    j = channel(first, "node:j", "nodal_displacement", "UY")
    actual = np.array(first["signed_responses"])[:, j]
    expected = -2 / w**2 * (1 - np.cos(w * np.array(first["times"])))
    assert actual == pytest.approx(expected, abs=2e-6)
    settings["grid"]["output_stride"] = 17
    sampled = modal_history(frame(), ModalHistorySettings.model_validate(settings))
    assert sampled["modal_coordinates"] == first["modal_coordinates"]
    assert sampled["maxima"] == first["maxima"]
    assert sampled["maximum_internal_steps"] == first["maximum_internal_steps"]
    i = next(e.index for e in frame().dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
    assert np.asarray(sampled["absolute_accelerations"])[:, i] - np.asarray(
        sampled["relative_accelerations"]
    )[:, i] == pytest.approx(2)


def test_history_initial_velocity_damping_and_record_range():
    settings = history(0.001, 500).model_dump()
    settings.update(damping=0.05, initial_coordinates=[0, 0, 0], initial_velocities=[0, 0.01, 0])
    r = modal_history(frame(), ModalHistorySettings.model_validate(settings))
    w = math.sqrt(3 * 200e9 * 8e-6 / 27 / 1000)
    t = np.array(r["times"])
    expected = (
        0.01
        / (w * math.sqrt(1 - 0.05**2))
        * np.exp(-0.05 * w * t)
        * np.sin(w * math.sqrt(1 - 0.05**2) * t)
    )
    assert np.array(r["modal_coordinates"])[:, 1] == pytest.approx(expected, abs=1e-7)
    settings["grid"]["excitations"] = [
        dict(
            direction="UY",
            scale_m_s2=1,
            extrapolation="reject",
            function=dict(id="record", kind="time_history", damping=0.0, points=[[0, 0], [0.1, 1]]),
        )
    ]
    with pytest.raises(BackendError, match="outside"):
        modal_history(frame(), ModalHistorySettings.model_validate(settings))


def test_hinge_yield_unload_reverse_and_trial_does_not_mutate():
    material = BilinearHinge.model_validate(hinge())
    state = HingeState()
    moment, k, plastic = hinge_trial(0.001, material, state)
    expected = 1000 + 0.02 * 1e7 * (0.001 - 0.0001)
    assert moment == pytest.approx(expected)
    assert k == pytest.approx(0.02 * 1e7)
    assert state == HingeState()
    zero_rotation = 0.001 - moment / 1e7
    assert hinge_trial(zero_rotation, material, plastic)[0] == pytest.approx(0, abs=1e-10)
    reverse = hinge_trial(-0.001, material, plastic)
    assert reverse[2].accumulated_rotation > plastic.accumulated_rotation
    eps = 1e-8
    tangent = (
        hinge_trial(0.001 + eps, material, state)[0] - hinge_trial(0.001 - eps, material, state)[0]
    ) / (2 * eps)
    assert tangent == pytest.approx(k)


@pytest.mark.parametrize("strain", [[1e-5, 0, 0], [0.005, -0.001, 0.002], [-0.003, 0.004, -0.006]])
def test_j2_plane_stress_consistent_tangent_and_rollback(strain):
    material = J2Layer(thickness=0.1, E=200e9, nu=0.3, yield_stress=250e6, hardening_pa=2e9)
    state = J2State()
    e = np.array(strain)
    stress, C, updated = plane_stress_trial(e, material, state)
    numerical = np.column_stack(
        [
            (
                plane_stress_trial(e + np.eye(3)[i] * 1e-8, material, state)[0]
                - plane_stress_trial(e - np.eye(3)[i] * 1e-8, material, state)[0]
            )
            / (2e-8)
            for i in range(3)
        ]
    )
    assert C == pytest.approx(numerical, rel=2e-6, abs=1e3)
    assert C == pytest.approx(C.T, abs=1e-4)
    assert state == J2State()
    assert updated.equivalent_plastic_strain >= 0


def test_j2_perfect_plastic_pure_shear_analytic():
    material = J2Layer(thickness=0.1, E=200e9, nu=0.3, yield_stress=250e6, hardening_pa=0.0)
    stress, _, state = plane_stress_trial(np.array([0.0, 0.0, 0.01]), material, J2State())
    assert stress[:2] == pytest.approx([0, 0], abs=1e-5)
    assert stress[2] == pytest.approx(250e6 / math.sqrt(3))
    assert state.equivalent_plastic_strain > 0


@pytest.mark.parametrize("control", ["load", "displacement"])
def test_series_hinge_pushover_analytical_and_cyclic_path(control):
    m = frame()
    forces = [100.0, 400.0, 800.0, 0.0, -800.0]
    L, EI, k, b, My = 3.0, 200e9 * 8e-6, 1e7, 0.02, 1000.0
    if control == "load":
        settings = dict(control="load", targets=forces)
    else:
        forces = forces[:3]
        targets = [
            F * L**3 / (3 * EI)
            + L * (F * L / k if abs(F * L) <= My else My / k + (F * L - My) / (k * b))
            for F in forces
        ]
        settings = dict(
            control="displacement", targets=targets, control_node="node:j", control_dof="UY"
        )
    result = static_path(
        m,
        StaticPathSettings.model_validate(
            dict(id="push", case_id="case:1", constitutive=dict(hinges=[hinge()]), **settings)
        ),
    )
    j = next(e.index for e in m.dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
    for sample, F in zip(result["samples"][:3], forces[:3], strict=True):
        expected = F * L**3 / (3 * EI) + L * (
            F * L / k if F * L <= My else My / k + (F * L - My) / (k * b)
        )
        assert sample["displacements"][j] == pytest.approx(expected, rel=1e-9)
        assert sample["load_factor"] == pytest.approx(F, rel=1e-9)
    assert result["samples"][-1]["constitutive"][0]["accumulated_rotation"] > 0


def test_layered_shell_elastic_limit_and_thickness_validation():
    m = compiled(surface_benchmark("Shell-Thick"), POLICY)
    layers = [dict(thickness=0.05, E=1e7, nu=0.0, yield_stress=1e20, hardening_pa=0.0)] * 2
    definition = InelasticModel.model_validate(
        dict(shells=[dict(element_id="shell", layers=layers)])
    )
    settings = StaticPathSettings(
        id="shell", case_id="case", control="load", targets=(1.0,), constitutive=definition
    )
    actual = static_path(m, settings)
    expected = solve(m).cases[0].displacements
    assert actual["samples"][0]["displacements"] == pytest.approx(expected, rel=1e-9, abs=1e-12)
    bad = definition.model_dump()
    bad["shells"][0]["layers"][0]["thickness"] = 0.04
    with pytest.raises(BackendError, match="thickness"):
        InelasticAssembly(m, InelasticModel.model_validate(bad))


def test_layered_unsymmetric_laminate_extension_bending_coupling():
    m = compiled(surface_benchmark("Shell-Thick"), POLICY)
    layers = [
        dict(thickness=0.05, E=E, nu=0.0, yield_stress=1e20, hardening_pa=0.0) for E in (1e7, 2e7)
    ]
    system = InelasticAssembly(
        m, InelasticModel.model_validate(dict(shells=[dict(element_id="shell", layers=layers)]))
    )
    # Constant epsilon_xx from u_x=epsilon*x respects the fixed x=0 edge.
    physical = np.array(
        [
            0.001 * next(n.coordinates[0] for n in m.nodes if n.source_id == e.node_id)
            if e.dof == "UX"
            else 0.0
            for e in m.dof_map.entries
        ]
    )
    q = np.linalg.lstsq(system.T, physical, rcond=None)[0]
    force, K, state, points = system.trial(q, system.initial)
    assert q @ force == pytest.approx(0.001**2 * (1e7 * 0.05 + 2e7 * 0.05))
    assert all(
        p["stress"][0] == pytest.approx((1e7 if ":l0:" in p["id"] else 2e7) * 0.001) for p in points
    )
    # Thickness stress first moment must match independent integral, not a symmetric-D assumption.
    moment = sum(
        (1e7 if ":l0:" in p["id"] else 2e7) * 0.001 * weight * z
        for p, (_, _, _, weight, z) in zip(points, system.points, strict=True)
    )
    assert moment == pytest.approx(0.001 * (2e7 - 1e7) * 0.05**2 / 2)


def test_nonlinear_direct_history_elastic_limit_against_modal_and_yield():
    m = frame()
    grid = dict(
        dt=0.001,
        steps=100,
        excitations=[
            dict(
                direction="UY",
                scale_m_s2=2.0,
                extrapolation="reject",
                function=dict(id="a", kind="time_history", damping=0.0, points=[[0, 1], [1, 1]]),
            )
        ],
    )
    settings = DirectHistorySettings.model_validate(
        dict(
            id="direct",
            constitutive={},
            mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
            grid=grid,
        )
    )
    result = direct_history(m, settings)
    j = next(e.index for e in m.dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
    w = math.sqrt(3 * 200e9 * 8e-6 / 27 / 1000)
    times = np.arange(101) * 0.001
    expected = -2 / w**2 * (1 - np.cos(w * times))
    assert [s["displacements"][j] for s in result["samples"]] == pytest.approx(expected, abs=1e-6)
    plastic = settings.model_dump()
    plastic["constitutive"]["hinges"] = [hinge()]
    nonlinear = direct_history(m, DirectHistorySettings.model_validate(plastic))
    assert nonlinear["max_residual"] < 1e-8
    assert nonlinear["samples"][-1]["constitutive"][0]["accumulated_rotation"] > 0


def test_state_independence_failure_and_cancellation():
    m = frame()
    settings = StaticPathSettings.model_validate(
        dict(
            id="push",
            case_id="case:1",
            control="load",
            targets=[100, 800],
            constitutive=dict(hinges=[hinge()]),
        )
    )
    first = static_path(m, settings)
    assert static_path(m, settings) == first
    with pytest.raises(BackendError, match="cancelled"):
        static_path(m, settings, cancelled=lambda: True)
    with pytest.raises(BackendError, match="No committed result"):
        static_path(
            m,
            settings.model_copy(
                update={"newton": settings.newton.model_copy(update={"max_iterations": 2})}
            ),
        )


def test_perfect_hinge_displacement_plateau_and_base_equilibrium():
    h = hinge()
    h["hardening_ratio"] = 0.0
    settings = StaticPathSettings.model_validate(
        dict(
            id="push",
            case_id="case:1",
            control="displacement",
            control_node="node:j",
            control_dof="UY",
            targets=[0.001, 0.01, 0.02],
            constitutive=dict(hinges=[h]),
        )
    )
    result = static_path(frame(), settings)
    for sample in result["samples"][1:]:
        assert sample["load_factor"] == pytest.approx(1000 / 3)
        assert sample["base_wrench_global_origin"][1] == pytest.approx(-1000 / 3)
        assert sample["base_wrench_global_origin"][5] == pytest.approx(-1000)


def test_layered_shell_uniaxial_yield_curve_and_reaction():
    doc = surface_benchmark("Shell-Thick")
    doc["supports"] = [
        dict(
            node_id=f"n{i}",
            fixed_dofs=["UZ", "RX", "RY"] + (["UX", "UY"] if i == 0 else ["UX"] if i == 3 else []),
        )
        for i in range(4)
    ]
    doc["loads"] = [
        dict(
            id=f"load{i}",
            kind="nodal",
            pattern_id="pattern",
            target_id=f"n{i}",
            force=[0.5, 0, 0],
            moment=[0, 0, 0],
        )
        for i in (1, 2)
    ]
    material = dict(thickness=0.05, E=1e7, nu=0.0, yield_stress=100.0, hardening_pa=1e5)
    settings = StaticPathSettings.model_validate(
        dict(
            id="wall",
            case_id="case",
            control="displacement",
            control_node="n1",
            control_dof="UX",
            targets=[1e-6, 1e-4, 2e-4],
            constitutive=dict(shells=[dict(element_id="shell", layers=[material, material])]),
        )
    )
    result = static_path(compiled(doc, POLICY), settings)
    for sample in result["samples"]:
        strain = sample["target"]
        stress = 1e7 * strain if strain <= 1e-5 else 100 + 1e7 * 1e5 / (1e7 + 1e5) * (strain - 1e-5)
        assert sample["load_factor"] == pytest.approx(stress * 0.1, rel=1e-7)
        assert sample["base_wrench_global_origin"][0] == pytest.approx(-stress * 0.1, rel=1e-7)
    assert all(p["equivalent_plastic_strain"] > 0 for p in result["samples"][-1]["constitutive"])


def test_preload_and_independent_nonproportional_path():
    doc = benchmark_model()
    doc["load_patterns"].append(dict(id="preload", name="preload", self_weight_multiplier=0.0))
    doc["loads"][0]["force"] = [0, 1, 0]
    doc["loads"].append(
        dict(
            id="pre",
            kind="nodal",
            pattern_id="preload",
            target_id="node:j",
            force=[0, 100, 0],
            moment=[0, 0, 0],
        )
    )
    doc["load_cases"].append(
        dict(
            id="case:preload",
            kind="linear_static",
            patterns=[dict(pattern_id="preload", factor=1.0)],
        )
    )
    settings = StaticPathSettings.model_validate(
        dict(
            id="push",
            case_id="case:1",
            preload_case_id="case:preload",
            preload_steps=2,
            control="load",
            targets=[100, 300],
            constitutive=dict(hinges=[hinge()]),
        )
    )
    result = static_path(compiled(doc, POLICY), settings)
    assert [s["phase"] for s in result["samples"]] == ["preload", "preload", "path", "path"]
    assert result["samples"][-1]["base_wrench_global_origin"][1] == pytest.approx(-400)


def test_direct_history_output_sampling_keeps_internal_extrema():
    settings = DirectHistorySettings.model_validate(
        dict(
            id="direct",
            constitutive=dict(hinges=[hinge()]),
            mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
            grid=dict(
                dt=0.002,
                steps=100,
                excitations=[
                    dict(
                        direction="UY",
                        scale_m_s2=2.0,
                        extrapolation="reject",
                        function=dict(
                            id="a",
                            kind="time_history",
                            damping=0.0,
                            points=[[0, 0], [0.05, 1], [0.1, -1], [0.2, 0]],
                        ),
                    )
                ],
            ),
        )
    )
    first = direct_history(frame(), settings)
    sampled = direct_history(
        frame(),
        settings.model_copy(
            update={"grid": settings.grid.model_copy(update={"output_stride": 13})}
        ),
    )
    assert first["displacement_extrema"] == sampled["displacement_extrema"]
    assert first["step_iterations"] == sampled["step_iterations"]
    assert len(sampled["samples"]) == 9


def test_material_closed_cycle_has_nonnegative_work_and_admissible_stress():
    from fea_backend.solvers.native.advanced3d.materials import elastic3d

    material = J2Layer(thickness=0.1, E=200e9, nu=0.3, yield_stress=250e6, hardening_pa=1e9)
    state = J2State()
    work = 0.0
    previous_stress = np.zeros(3)
    previous_strain = np.zeros(3)
    for gamma in np.r_[
        np.linspace(0, 0.01, 50), np.linspace(0.01, -0.01, 100), np.linspace(-0.01, 0, 50)
    ]:
        strain = np.array([0.0, 0.0, gamma])
        stress, _, state = plane_stress_trial(strain, material, state)
        work += (stress + previous_stress) @ (strain - previous_strain) / 2
        full = np.array([0.0, 0.0, state.strain_zz, gamma, 0.0, 0.0])
        sigma = elastic3d(material.E, material.nu) @ (full - state.plastic_strain)
        assert abs(sigma[2]) < 0.1
        dev = sigma.copy()
        dev[:3] -= sigma[:3].mean()
        q = np.sqrt(1.5 * (dev[:3] @ dev[:3] + 2 * dev[3:] @ dev[3:]))
        assert (
            q
            <= material.yield_stress + material.hardening_pa * state.equivalent_plastic_strain + 0.1
        )
        previous_stress, previous_strain = stress, strain
    assert work > 0


def test_actual_json_cli_all_analysis_types_and_schema(tmp_path):
    import json
    import subprocess
    import sys
    from uuid import UUID

    from fea_backend.solvers.native.advanced3d.inelastic_api import InelasticDocument, analyze

    doc = benchmark_model()
    doc["loads"][0]["force"] = [0, 1, 0]
    request = dict(
        model=doc,
        revision_id=str(UUID(int=28)),
        compiler=POLICY.model_dump(mode="json"),
        analysis=dict(
            modal_histories=[history(0.002, 10).model_dump(mode="json")],
            static_paths=[
                dict(
                    id="push",
                    case_id="case:1",
                    control="load",
                    targets=[100, 800],
                    constitutive=dict(hinges=[hinge()]),
                )
            ],
            direct_histories=[
                dict(
                    id="direct",
                    mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
                    grid=dict(dt=0.002, steps=10),
                    constitutive={},
                )
            ],
        ),
    )
    input_file = tmp_path / "request.json"
    output_file = tmp_path / "result.json"
    input_file.write_text(json.dumps(request), encoding="utf-8")
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "fea_backend.solvers.native.advanced3d.inelastic_api",
            str(input_file),
            str(output_file),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr
    result = json.loads(output_file.read_text())
    assert result == analyze(InelasticDocument.model_validate(request))
    assert {r["analysis"] for r in result["results"]} == {
        "linear_modal_time_history",
        "material_nonlinear_static",
        "nonlinear_direct_time_history",
    }
    assert InelasticDocument.model_json_schema()["properties"]["analysis"]
