"""Independent analytical mass/modal, beam-column and response-spectrum references."""

import math
import subprocess
import sys
from uuid import UUID

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.advanced3d import (
    AdvancedDocument,
    AdvancedRequest,
    AdvancedResult,
    MassDefinition,
    ModalSettings,
    PDeltaSettings,
    SpectrumSettings,
)
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.api import analyze, run
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.advanced3d.pdelta import (
    condense_initial_force,
    geometric_stiffness,
    solve_pdelta,
)
from fea_backend.solvers.native.advanced3d.spectrum import (
    correlation,
    quadratic_peaks,
    solve_spectrum,
)
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY, floor_benchmark
from fea_backend.solvers.native.frame3d.elements import stiffness
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled
from fea_backend.solvers.native.shell.kernel import solve as linear_solve
from fea_backend.solvers.native.spatial_constraints import matrices


def model(doc=None):
    return compiled(doc or benchmark_model(), POLICY)


def mass(value=1000):
    return MassDefinition(nodal=({"node_id": "node:j", "mass_kg": value},))


def spectral(direction="UY", **changes):
    value = dict(
        id="EQ",
        modal_combination="CQC",
        direction_combination="SRSS",
        excitations=[
            dict(
                direction=direction,
                scale_m_s2=2.0,
                extrapolation="reject",
                function=dict(
                    id="spectrum", kind="response_spectrum", damping=0.05, points=[[0, 1], [100, 1]]
                ),
            )
        ],
    )
    value.update(changes)
    return SpectrumSettings.model_validate(value)


def index(m, node, dof):
    return next(e.index for e in m.dof_map.entries if e.node_id == node and e.dof == dof)


def column(elements=1, axial=0, lateral=1000):
    doc = benchmark_model()
    doc["nodes"] = [
        dict(id=f"n{i}", coordinates=[3 * i / elements, 0, 0]) for i in range(elements + 1)
    ]
    doc["elements"] = [
        dict(id=f"e{i}", kind="frame3d", node_ids=[f"n{i}", f"n{i + 1}"], section_id="sec:1")
        for i in range(elements)
    ]
    doc["supports"][0]["node_id"] = "n0"
    doc["loads"][0].update(target_id=f"n{elements}", force=[-axial, lateral, 0])
    return doc


@pytest.mark.parametrize("mass_factor,stiffness_factor", [(1, 1), (4, 1), (1, 9)])
def test_tip_mass_cantilever_frequencies_participation_and_massless_rotations(
    mass_factor, stiffness_factor
):
    doc = benchmark_model()
    doc["materials"][0]["E"] *= stiffness_factor
    m = model(doc)
    result = solve_modal(m, mass(1000 * mass_factor), ModalSettings(modes=3)).result
    expected = np.sqrt(
        np.array([3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3])
        * stiffness_factor
        / (1000 * mass_factor)
    ) / (2 * np.pi)
    assert [v.frequency_hz for v in result.modes] == pytest.approx(expected, rel=1e-10)
    assert result.resolved_finite_modes == 3
    assert result.reduced_dofs == 6
    assert result.orthogonality_error < 1e-11
    for d in result.direction_mass:
        assert d.captured_mass_kg == pytest.approx(1000 * mass_factor)
        assert d.accessible_ratio == pytest.approx(1)
    for v in result.modes:
        phi = np.array(v.shape)
        assert max(
            abs(phi[[e.index for e in m.dof_map.entries if e.dof.startswith("U")]])
        ) == pytest.approx(1)
        assert v.residual_relative < 1e-10


def test_lumped_self_mass_retains_supported_mass_separately():
    result = solve_modal(
        model(), MassDefinition(element_self_mass=True), ModalSettings(modes=3)
    ).result
    for d in result.direction_mass:
        assert d.represented_mass_kg == pytest.approx(7850 * 0.01 * 3)
        assert d.accessible_mass_kg == pytest.approx(7850 * 0.01 * 3 / 2)
        assert d.accessible_ratio == pytest.approx(1)
    assert sum(c.mass_kg for c in result.mass_contributions) == pytest.approx(235.5)


def test_rigid_line_mass_and_eccentric_kinetic_energy():
    doc = benchmark_model()
    doc["elements"][0]["end_geometry"] = dict(
        rigid_length_i=0.4, rigid_length_j=0.3, offset_i=[0, 0.2, 0], offset_j=[0, 0.2, 0]
    )
    m = model(doc)
    M = assemble_mass(m, MassDefinition(element_self_mass=True))
    e = m.elements[0]
    geometry = e.rigid_ends
    assert geometry is not None
    assert sum(c.mass_kg for c in M.contributions) == pytest.approx(235.5)
    # Global rigid rotation about Z: v=(-y,x,0), omega=(0,0,1).
    velocity = np.zeros(len(m.dof_map.entries))
    for n in m.nodes:
        for d, v in zip(
            ("UX", "UY", "UZ", "RX", "RY", "RZ"),
            (-n.coordinates[1], n.coordinates[0], 0, 0, 0, 1),
            strict=True,
        ):
            velocity[index(m, n.source_id, d)] = v
    density = 78.5
    expected = density * (
        (0.4**3 / 3 + 0.2**2 * 0.4)
        + (3**3 - 2.7**3) / 3
        + 0.2**2 * 0.3
        + 2.3 / 2 * (0.4**2 + 2.7**2 + 2 * 0.2**2)
    )
    assert velocity @ M.matrix @ velocity == pytest.approx(expected, rel=1e-12)


def test_load_derived_mass_projection_and_selfweight_duplicate():
    doc = benchmark_model()
    doc["loads"][0]["force"] = [500, -9810, 0]
    m = model(doc)
    source = MassDefinition(
        load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
        projection=(0, -1, 0),
        gravity_m_s2=9.81,
    )
    result = assemble_mass(m, source)
    assert sum(c.mass_kg for c in result.contributions) == pytest.approx(1000)
    with pytest.raises(BackendError, match="against"):
        assemble_mass(m, source.model_copy(update={"projection": (0, 1, 0)}))
    doc["gravity"] = [0, -9.81, 0]
    doc["load_patterns"][0]["self_weight_multiplier"] = 1
    with pytest.raises(BackendError) as error:
        assemble_mass(model(doc), source.model_copy(update={"element_self_mass": True}))
    assert error.value.code == "MASS_DOUBLE_SELF_WEIGHT"


@pytest.mark.parametrize(
    "changes",
    [
        dict(nodal=[dict(node_id="n", mass_kg=-1)]),
        dict(nodal=[dict(node_id="n", mass_kg=float("nan"))]),
        dict(nodal=[dict(node_id="n", mass_kg=1)] * 2),
        dict(load_patterns=[dict(pattern_id="p", factor=1)]),
        dict(
            load_patterns=[dict(pattern_id="p", factor=-1)],
            projection=(0, 0, -1),
            gravity_m_s2=9.81,
        ),
        dict(
            load_patterns=[dict(pattern_id="p", factor=1)], projection=(0, 0, -2), gravity_m_s2=9.81
        ),
    ],
)
def test_invalid_mass_definition(changes):
    with pytest.raises(ValidationError):
        MassDefinition.model_validate(changes)


def test_missing_density_moment_unknown_node_and_budget():
    doc = benchmark_model()
    doc["materials"][0].pop("mass_density")
    with pytest.raises(BackendError) as error:
        assemble_mass(model(doc), MassDefinition(element_self_mass=True))
    assert error.value.code == "MASS_DENSITY_REQUIRED"
    with pytest.raises(BackendError):
        assemble_mass(model(), MassDefinition(nodal=({"node_id": "missing", "mass_kg": 1},)))
    with pytest.raises(BackendError) as error:
        solve_modal(model(), mass(), ModalSettings(modes=4))
    assert error.value.code == "MODAL_MODE_COUNT"
    with pytest.raises(BackendError) as error:
        solve_modal(model(), mass(), ModalSettings(modes=1, max_reduced_dofs=1))
    assert error.value.code == "ADVANCED_RESOURCE_LIMIT"
    doc = benchmark_model()
    doc["loads"][0]["moment"] = [1, 0, 0]
    with pytest.raises(BackendError) as error:
        assemble_mass(
            model(doc),
            MassDefinition(
                load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
                projection=(0, -1, 0),
                gravity_m_s2=9.81,
            ),
        )
    assert error.value.code == "MASS_MOMENT_UNSUPPORTED"


def test_diaphragm_mass_eccentricity_congruent_transform():
    m = model(floor_benchmark())
    definition = MassDefinition(
        nodal=tuple(dict(node_id=f"t{i}", mass_kg=100 * (i + 1)) for i in range(3))
    )
    assembled = assemble_mass(m, definition)
    T, _ = matrices(m.spatial_reduction)
    mr = (T.T @ assembled.matrix @ T).toarray()
    r = m.spatial_reduction.representatives
    y = r.index(index(m, "t1", "UY"))
    theta = r.index(index(m, "t1", "RZ"))
    assert mr[y, y] == pytest.approx(600)
    assert mr[y, theta] == pytest.approx(400)
    assert mr[theta, theta] == pytest.approx(1600)
    result = solve_modal(m, definition, ModalSettings(modes=6)).result
    assert all(d.accessible_ratio == pytest.approx(1) for d in result.direction_mass)


def test_multistory_shell_mass_and_modal_residual():
    m = model(benchmark("frame-wall"))
    result = solve_modal(m, MassDefinition(element_self_mass=True), ModalSettings(modes=12)).result
    assert result.orthogonality_error < 1e-8
    assert all(v.residual_relative < 1e-8 for v in result.modes)
    # 4*9m columns + 3*4*6m beams; two 2m*9m walls.
    expected = 2500 * (108 * 0.09 + 36 * 0.2)
    assert sum(c.mass_kg for c in result.mass_contributions) == pytest.approx(expected)


@pytest.mark.parametrize("mode", ["SRSS", "CQC"])
def test_sdof_spectrum_displacement_base_shear_and_no_extra_g(mode):
    m = model()
    definition = mass()
    settings = ModalSettings(modes=3)
    state = solve_modal(m, definition, settings)
    result = solve_spectrum(m, state, definition, settings, spectral(modal_combination=mode))

    def value(field, component, entity):
        return next(
            v
            for c, v in zip(result.channels, result.peaks, strict=True)
            if (c.field, c.component, c.entity_id) == (field, component, entity)
        )

    assert value("nodal_displacement", "UY", "node:j") == pytest.approx(
        1000 * 2 * 27 / (3 * 200e9 * 8e-6)
    )
    assert value("support_resultant", "FY", "global-origin") == pytest.approx(2000)
    assert value("support_resultant", "MZ", "global-origin") == pytest.approx(6000)
    assert result.simultaneous_signed_vector is False
    assert result.directions[0].mass_ratio == pytest.approx(1)


def test_cqc_against_stationary_covariance_not_same_formula():
    # Independent continuous Lyapunov solve: unit white-noise driven oscillators.
    from scipy.linalg import solve_continuous_lyapunov

    omega = np.array([2.0, 2.03, 9.0])
    zeta = 0.05
    A = np.zeros((6, 6))
    B = np.zeros((6, 1))
    for i, w in enumerate(omega):
        A[2 * i : 2 * i + 2, 2 * i : 2 * i + 2] = [[0, 1], [-w * w, -2 * zeta * w]]
        B[2 * i + 1] = 1
    covariance = solve_continuous_lyapunov(A, -B @ B.T)[::2, ::2]
    expected = covariance / np.sqrt(np.outer(np.diag(covariance), np.diag(covariance)))
    assert correlation(omega, zeta, "CQC") == pytest.approx(expected, rel=2e-11, abs=1e-12)
    signed = np.array([[3.0, -2.0, 4.0]])
    assert quadratic_peaks(signed, expected)[0] == pytest.approx(
        math.sqrt((signed @ expected @ signed.T).item())
    )


def test_near_roots_zero_damping_and_srss_limit():
    assert correlation(np.array([1, 1 + 1e-12]), 0.05, "CQC")[0, 1] == pytest.approx(1)
    assert correlation(np.array([1, 100]), 0.001, "CQC")[0, 1] < 1e-7
    assert correlation(np.array([1, 2]), 0, "CQC") == pytest.approx(np.eye(2))
    assert correlation(np.array([1, 1]), 1e-200, "CQC") == pytest.approx(np.ones((2, 2)))
    for method, damping in [("SRSS", 0.05), ("CQC", 0)]:
        with pytest.raises(BackendError):
            correlation(np.array([1, 1]), damping, method)


def test_repeated_subspace_complete_and_spectrum_rotation_invariant():
    doc = benchmark_model()
    doc["sections"][0]["Iz"] = 4e-6
    m = model(doc)
    with pytest.raises(BackendError) as error:
        solve_modal(m, mass(), ModalSettings(modes=1))
    assert error.value.code == "MODAL_REPEATED_GROUP_TRUNCATED"
    state = solve_modal(m, mass(), ModalSettings(modes=2))
    modes = np.array([v.shape for v in state.result.modes]).T
    base = modes @ np.linalg.pinv(modes)
    rotated = modes @ np.array([[0.6, -0.8], [0.8, 0.6]])
    assert rotated @ np.linalg.pinv(rotated) == pytest.approx(base, abs=1e-12)
    result = solve_spectrum(m, state, mass(), ModalSettings(modes=2), spectral())
    peak = next(
        v
        for c, v in zip(result.channels, result.peaks, strict=True)
        if (c.entity_id, c.field, c.component) == ("node:j", "nodal_displacement", "UY")
    )
    assert peak == pytest.approx(2000 * 27 / (3 * 200e9 * 4e-6))


def test_spectrum_mass_coverage_period_and_dependency_guards():
    m = model()
    settings = ModalSettings(modes=1)
    state = solve_modal(m, mass(), settings)
    with pytest.raises(BackendError) as error:
        solve_spectrum(m, state, mass(), settings, spectral())
    assert error.value.code == "SPECTRUM_MASS_COVERAGE"
    warning = solve_spectrum(m, state, mass(), settings, spectral(insufficient_mass="warn"))
    assert warning.warnings
    with pytest.raises(BackendError) as error:
        solve_spectrum(m, state, mass(2000), settings, spectral())
    assert error.value.code == "MODAL_DEPENDENCY_MISMATCH"
    sp = spectral("UZ").model_dump()
    sp["excitations"][0]["function"]["points"] = [[0, 1], [0.001, 1]]
    with pytest.raises(BackendError) as error:
        solve_spectrum(m, state, mass(), settings, SpectrumSettings.model_validate(sp))
    assert error.value.code == "SPECTRUM_PERIOD_RANGE"


@pytest.mark.parametrize("force", [-1000, 0, 1000])
def test_geometric_stiffness_closed_form_and_double_hinge(force):
    L = 3.0
    expected = (
        force
        / (30 * L)
        * np.array(
            [
                [36, 3 * L, -36, 3 * L],
                [3 * L, 4 * L * L, -3 * L, -L * L],
                [-36, -3 * L, 36, -3 * L],
                [3 * L, -L * L, -3 * L, 4 * L * L],
            ]
        )
    )
    kg = geometric_stiffness(L, force, force)
    assert kg[np.ix_([1, 5, 7, 11], [1, 5, 7, 11])] == pytest.approx(expected, abs=1e-12)
    ke = stiffness(3, 200e9, 200e9 / 2.6, 0.01, 4e-6, 8e-6, 1e-5)
    reduced = condense_initial_force(ke + kg, (5, 11))
    assert reduced.stiffness[1, 1] == pytest.approx(force / L, abs=1e-8)


@pytest.mark.parametrize("segments", [1, 4, 8])
def test_pdelta_cantilever_analytical_beam_column(segments):
    EI = 200e9 * 8e-6
    L = 3
    P = 0.2 * np.pi**2 * EI / (4 * L**2)
    H = 1000
    m = model(column(segments, P, H))
    result = solve_pdelta(m, PDeltaSettings(case_ids=("case:1",), load_steps=3))[0]
    k = np.sqrt(P / EI)
    expected = H / P * (np.tan(k * L) / k - L)
    actual = result.displacements[index(m, f"n{segments}", "UY")]
    assert actual == pytest.approx(expected, rel={1: 8e-4, 4: 4e-6, 8: 3e-7}[segments])
    assert all(r.residual_relative < 1e-7 for r in result.history if r.displacement_change < 1e-8)
    assert result.support_reactions[index(m, "n0", "UY")] == pytest.approx(-H, rel=1e-10)


def test_pdelta_zero_load_linear_limit_independent_combo_and_no_state_leak():
    doc = column(4, axial=15000)
    doc["load_combinations"] = [
        dict(id="twice", kind="linear_add", cases=[dict(case_id="case:1", factor=2)])
    ]
    m = model(doc)
    results = solve_pdelta(m, PDeltaSettings(case_ids=("case:1", "twice"), load_steps=2))
    idx = index(m, "n4", "UY")
    assert results[1].displacements[idx] > 2 * results[0].displacements[idx]
    repeated = solve_pdelta(m, PDeltaSettings(case_ids=("twice", "case:1"), load_steps=2))
    assert repeated[1].displacements == pytest.approx(results[0].displacements, rel=1e-12)
    linear = model(column(4))
    native = solve_pdelta(linear, PDeltaSettings(case_ids=("case:1",), load_steps=1))[0]
    expected = linear_solve(linear).cases[0].displacements
    assert native.displacements == pytest.approx(expected, abs=1e-11)
    zero = model(column(1, 0, 0))
    assert all(
        v == 0 for v in solve_pdelta(zero, PDeltaSettings(case_ids=("case:1",)))[0].displacements
    )


def test_buckling_no_fallback_unsupported_shell_cancellation():
    m = model(column(8, axial=1.1 * np.pi**2 * 200e9 * 4e-6 / (4 * 9)))
    with pytest.raises(BackendError) as error:
        solve_pdelta(m, PDeltaSettings(case_ids=("case:1",)))
    assert error.value.code == "ADVANCED_INSTABILITY"
    with pytest.raises(BackendError) as error:
        solve_pdelta(model(benchmark()), PDeltaSettings(case_ids=("case:1",)))
    assert error.value.code == "PDELTA_ELEMENT_UNSUPPORTED"
    with pytest.raises(BackendError) as error:
        run(
            model(),
            AdvancedRequest(mass=mass(), modal=ModalSettings(modes=3)),
            cancelled=lambda: True,
        )
    assert error.value.code == "ANALYSIS_CANCELLED"


def test_local_cli_json_roundtrip_and_no_overwrite(tmp_path):
    document = AdvancedDocument(
        model=CanonicalModel.model_validate(benchmark_model()),
        revision_id=UUID(int=24),
        compiler=POLICY,
        analysis=AdvancedRequest(
            mass=mass(),
            modal=ModalSettings(modes=3),
            spectra=(spectral(),),
            p_delta=PDeltaSettings(case_ids=("case:1",)),
        ),
    )
    source = tmp_path / "request.json"
    result = tmp_path / "result.json"
    source.write_text(document.model_dump_json(), encoding="utf-8")
    command = [
        sys.executable,
        "-m",
        "fea_backend.solvers.native.advanced3d",
        str(source),
        str(result),
    ]
    process = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    parsed = AdvancedResult.model_validate_json(result.read_bytes())
    assert len(parsed.modal.modes) == 3
    assert parsed.spectra[0].simultaneous_signed_vector is False
    assert parsed.p_delta[0].converged
    assert subprocess.run(command, capture_output=True, timeout=60).returncode != 0
    direct = analyze(document)
    assert parsed.model_dump() == direct.model_dump()


@pytest.mark.parametrize("kind", ["triangle-membrane", "quad-membrane", "quad-shell"])
def test_planar_mass_first_moment_and_modal_scaling(kind):
    from fea_backend.solvers.native.shell.verification import planar_benchmark

    doc = planar_benchmark(kind)
    m = model(doc)
    definition = MassDefinition(element_self_mass=True)
    assembled = assemble_mass(m, definition)
    expected_mass, expected_first = 0.0, np.zeros(3)
    for e in m.elements:
        p = np.array([m.nodes[i].coordinates for i in e.node_indices])
        material = next(v for v in m.materials if v.id == e.section.material_id)
        rho = material.mass_density * e.section.thickness
        for j in range(1, len(p) - 1):
            a = np.linalg.norm(np.cross(p[j] - p[0], p[j + 1] - p[0])) / 2
            expected_mass += rho * a
            expected_first += rho * a * (p[0] + p[j] + p[j + 1]) / 3
    actual_first = np.zeros(3)
    actual_mass = 0.0
    for node in m.nodes:
        i = next(i for i in node.dof_indices if m.dof_map.entries[i].dof.startswith("U"))
        actual_mass += assembled.matrix[i, i]
        actual_first += assembled.matrix[i, i] * np.asarray(node.coordinates)
    assert actual_mass == pytest.approx(expected_mass)
    assert actual_first == pytest.approx(expected_first)
    original = solve_modal(m, definition, ModalSettings(modes=1)).result
    for material in doc["materials"]:
        material["mass_density"] *= 4
    scaled = solve_modal(model(doc), definition, ModalSettings(modes=1)).result
    assert scaled.modes[0].frequency_hz == pytest.approx(original.modes[0].frequency_hz / 2)


@pytest.mark.parametrize("behavior", ["Membrane", "Plate-Thin", "Shell-Thin", "Shell-Thick"])
def test_surface_modal_spectrum_shapes_and_physical_subspace(behavior):
    from fea_backend.solvers.native.shell.verification import surface_benchmark

    doc = surface_benchmark("Shell-Thin" if behavior == "Shell-Thick" else behavior)
    if behavior == "Shell-Thick":
        doc["sections"][0]["behavior"] = behavior
        doc["elements"][0]["formulation"] = behavior
    m = model(doc)
    source = MassDefinition(element_self_mass=True)
    settings = ModalSettings(modes=1)
    state = solve_modal(m, source, settings)
    direction = "UX" if behavior == "Membrane" else "UZ"
    result = solve_spectrum(
        m, state, source, settings, spectral(direction, insufficient_mass="warn")
    )
    assert np.isfinite(result.peaks).all()
    assert not any(e.dof == "RZ" for e in m.dof_map.entries)
    assert any(c.field == "surface_bending" for c in result.channels)


def test_timoshenko_effective_stiffness_modal_compliance():
    doc = benchmark_model()
    doc["elements"][0]["formulation"] = "timoshenko"
    doc["sections"][0].update(
        Ay=0.008, Az=0.006, shear_area_basis="effective_includes_shear_correction"
    )
    m = model(doc)
    result = solve_modal(m, mass(), ModalSettings(modes=3)).result
    E, G, L = 200e9, 200e9 / 2.6, 3
    compliances = [
        L**3 / (3 * E * 4e-6) + L / (G * 0.006),
        L**3 / (3 * E * 8e-6) + L / (G * 0.008),
        L / (E * 0.01),
    ]
    expected = np.sqrt(1 / (np.array(compliances) * 1000)) / (2 * np.pi)
    assert [v.frequency_hz for v in result.modes] == pytest.approx(expected, rel=1e-10)
    with pytest.raises(BackendError) as error:
        solve_pdelta(m, PDeltaSettings(case_ids=("case:1",)))
    assert error.value.code == "PDELTA_ELEMENT_UNSUPPORTED"


def test_mass_load_rigid_ends_matches_density_without_double_counting():
    doc = benchmark_model()
    doc["loads"] = []
    doc["elements"][0]["end_geometry"] = dict(rigid_length_i=0.4, rigid_length_j=0.3)
    doc["gravity"] = [0, -9.81, 0]
    doc["load_patterns"][0]["self_weight_multiplier"] = 1
    m = model(doc)
    density = assemble_mass(m, MassDefinition(element_self_mass=True))
    source = MassDefinition(
        load_patterns=({"pattern_id": "pattern:1", "factor": 1},),
        projection=(0, -1, 0),
        gravity_m_s2=9.81,
    )
    derived = assemble_mass(m, source)
    assert derived.matrix.toarray() == pytest.approx(density.matrix.toarray())
    assert sum(c.mass_kg for c in derived.contributions) == pytest.approx(235.5)


def test_modal_mechanism_and_nonzero_support_rejected():
    from fea_backend.solvers.native.advanced3d.common import spd

    doc = benchmark_model()
    doc["supports"][0]["fixed_dofs"] = ["UX", "UY", "UZ", "RX"]
    with pytest.raises(BackendError) as error:
        analyze(
            AdvancedDocument(
                model=CanonicalModel.model_validate(doc),
                revision_id=UUID(int=24),
                compiler=POLICY,
                analysis=AdvancedRequest(mass=mass(), modal=ModalSettings(modes=1)),
            )
        )
    assert error.value.code == "ADVANCED_COMPILATION_FAILED"
    assert "RIGID_BODY_MODE" in error.value.message
    with pytest.raises(BackendError) as error:
        spd(np.array([[1.0, -1.0], [-1.0, 1.0]]))
    assert error.value.code == "ADVANCED_INSTABILITY"
    settings = POLICY.model_validate(
        {
            **POLICY.model_dump(),
            "prescribed_displacements": [dict(node_id="node:i", dof="UY", value=0.01)],
        }
    )
    m = compiled(benchmark_model(), settings)
    with pytest.raises(BackendError) as error:
        solve_modal(m, mass(), ModalSettings(modes=1))
    assert error.value.code == "ADVANCED_PRESCRIBED_UNSUPPORTED"


def test_pdelta_nonconvergence_retains_diagnostic_history_only():
    from fea_backend.solvers.native.advanced3d.pdelta import PDeltaNonconvergence

    m = model(column(2, 15000))
    with pytest.raises(PDeltaNonconvergence) as error:
        solve_pdelta(m, PDeltaSettings(case_ids=("case:1",), load_steps=1, max_iterations=2))
    assert len(error.value.history) == 2
    assert error.value.history[-1].displacement_change > 1e-8


def test_pdelta_rigid_floor_and_end_offsets_linear_limit():
    doc = floor_benchmark()
    for e in doc["elements"]:
        e["end_geometry"] = dict(rigid_length_i=0.2, rigid_length_j=0.3)
    m = model(doc)
    actual = solve_pdelta(m, PDeltaSettings(case_ids=("case:1",)))[0]
    expected = linear_solve(m).cases[0]
    assert actual.displacements == pytest.approx(expected.displacements, abs=1e-11)


def test_pdelta_distributed_load_with_end_release_linear_limit():
    doc = benchmark_model()
    doc["elements"][0]["releases_j"] = ["RZ"]
    # Released joint rotation has no stiffness; fix that physical joint DOF explicitly.
    doc["supports"].append(dict(node_id="node:j", fixed_dofs=["RZ"]))
    doc["loads"] = [
        dict(
            id="q",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="global",
            value=[0, -1000, 0],
        )
    ]
    m = model(doc)
    actual = solve_pdelta(m, PDeltaSettings(case_ids=("case:1",)))[0]
    expected = linear_solve(m).cases[0]
    assert actual.displacements == pytest.approx(expected.displacements, abs=1e-11)


@pytest.mark.parametrize("combination", ["SRSS", "ABS"])
def test_direction_combination_uses_scalar_peaks(combination):
    first, second = spectral("UY"), spectral("UZ")
    settings = first.model_copy(
        update={
            "excitations": first.excitations + second.excitations,
            "direction_combination": combination,
        }
    )
    m = model()
    modal_settings = ModalSettings(modes=3)
    state = solve_modal(m, mass(), modal_settings)
    result = solve_spectrum(m, state, mass(), modal_settings, settings)
    a, b = [np.asarray(d.peaks) for d in result.directions]
    expected = np.sqrt(a * a + b * b) if combination == "SRSS" else a + b
    assert result.peaks == pytest.approx(expected)


def test_two_story_cantilever_two_mass_closed_form():
    doc = column(2)
    for n in ("n1", "n2"):
        doc["supports"].append(dict(node_id=n, fixed_dofs=["UX", "UZ", "RX", "RY"]))
    source = MassDefinition(nodal=tuple(dict(node_id=n, mass_kg=1000) for n in ("n1", "n2")))
    result = solve_modal(model(doc), source, ModalSettings(modes=2)).result
    # Exact flexibility at x=L,2L: L³/(6EI) * [[2,5],[5,16]].
    expected = [
        math.sqrt(6 * 200e9 * 8e-6 / (1000 * 1.5**3 * (9 + s * math.sqrt(74)))) / (2 * math.pi)
        for s in (1, -1)
    ]
    assert [v.frequency_hz for v in result.modes] == pytest.approx(expected, rel=1e-11)
    assert result.direction_mass[1].captured_mass_kg == pytest.approx(2000)


def test_stiffness_modifiers_change_frequency_without_changing_mass():
    from fea_backend.domain.models import FrameStiffnessModifiers

    doc = benchmark_model()
    # Use the published contract, retaining the explicit basis.
    modifier = FrameStiffnessModifiers.model_validate(
        dict(
            kind="frame",
            axial=1.0,
            shear_y=1.0,
            shear_z=1.0,
            torsion=1.0,
            bending_y=0.25,
            bending_z=0.25,
            basis="cracked_section_assumption",
        )
    )
    doc["elements"][0]["stiffness_modifiers"] = modifier.model_dump()
    original = solve_modal(model(), mass(), ModalSettings(modes=3)).result
    changed = solve_modal(model(doc), mass(), ModalSettings(modes=3)).result
    assert changed.modes[0].frequency_hz == pytest.approx(original.modes[0].frequency_hz / 2)
    assert changed.mass_contributions == original.mass_contributions
