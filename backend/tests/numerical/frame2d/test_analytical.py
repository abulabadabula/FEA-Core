"""Independent closed-form benchmarks; SI throughout, no solver-derived expectations.

These small, well-scaled, prismatic linear models have no spatial discretization
error for the quantities asserted. Float64 sparse solves are compared at 2e-11
relative tolerance; near-zero forces use 1e-7 N (moments: N m) and displacements
use 1e-13 m/rad absolute tolerances. Distributed-load member interpolation must
include the quartic particular solution, rather than only nodal Hermite motion.
"""

import copy
import math
from uuid import UUID

import numpy as np
import pytest

from fea_backend.domain.compilation import CompileRequest, CompileSettings, PrescribedDisplacement
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.kernel import sample_element, solve

REVISION = UUID("00000000-0000-0000-0000-000000000009")
REL = 2e-11
FORCE_ABS = 1e-7
DISPLACEMENT_ABS = 1e-13
E = 210e9
A = 0.01
IZ = 8.33e-6
L = 3.0
P = 1000.0


def beam_model(*, length=L, force=(0.0, -P, 0.0), moment=(0.0, 0.0, 0.0)):
    return {
        "dimension": 2,
        "coordinate_system": {"plane": "XY", "up_axis": "Y"},
        "nodes": [
            {"id": "node:i", "coordinates": [0.0, 0.0, 0.0]},
            {"id": "node:j", "coordinates": [length, 0.0, 0.0]},
        ],
        "materials": [{"id": "mat:steel", "E": E, "mass_density": 7850.0}],
        "sections": [
            {"id": "sec:beam", "kind": "frame2d", "material_id": "mat:steel", "A": A, "Iz": IZ}
        ],
        "elements": [
            {
                "id": "member:1",
                "kind": "frame2d",
                "node_ids": ["node:i", "node:j"],
                "section_id": "sec:beam",
            }
        ],
        "supports": [{"node_id": "node:i", "fixed_dofs": ["UX", "UY", "RZ"]}],
        "load_patterns": [{"id": "pattern:1", "name": "Applied", "self_weight_multiplier": 0.0}],
        "loads": [
            {
                "id": "load:tip",
                "kind": "nodal",
                "pattern_id": "pattern:1",
                "target_id": "node:j",
                "force": force,
                "moment": moment,
            }
        ],
        "load_cases": [
            {
                "id": "case:1",
                "kind": "linear_static",
                "patterns": [{"pattern_id": "pattern:1", "factor": 1.0}],
            }
        ],
    }


def compile_input(value, **settings):
    canonical = CanonicalModel.model_validate(value)
    compiled = compile_model(
        canonical,
        CompileRequest(
            revision_id=REVISION,
            revision_hash=content_hash(canonical),
            settings=CompileSettings(**settings),
        ),
    )
    assert compiled.model is not None, compiled.report.issues
    return compiled.model


def index(model, node, dof):
    return model.dofs.index((node, dof))


def response(model, result, source_id="member:1"):
    assert source_id in {e.source_id for e in model.elements}
    return result.elements[source_id]


def close(actual, expected, *, absolute=DISPLACEMENT_ABS):
    assert actual == pytest.approx(expected, rel=REL, abs=absolute)


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_axial_bar_pl_over_ea_and_reaction(kind):
    value = beam_model(force=(P, 0.0, 0.0))
    if kind == "truss2d":
        value["sections"][0] = {
            "id": "sec:beam",
            "kind": "truss2d",
            "material_id": "mat:steel",
            "A": A,
        }
        value["elements"][0]["kind"] = "truss2d"
        value["supports"] = [
            {"node_id": "node:i", "fixed_dofs": ["UX", "UY"]},
            {"node_id": "node:j", "fixed_dofs": ["UY"]},
        ]
    model = compile_input(value)
    result = solve(model)
    close(result.displacements[index(model, "node:j", "UX"), 0], P * L / (E * A))
    close(result.reactions[index(model, "node:i", "UX"), 0], -P, absolute=FORCE_ABS)
    samples = sample_element(response(model, result), 0, (0.0, 0.5, 1.0))
    for fraction, sample in zip((0.0, 0.5, 1.0), samples, strict=True):
        close(sample.x, L * fraction)
        close(sample.axial_force, P, absolute=FORCE_ABS)
        close(sample.axial_displacement, P * L * fraction / (E * A))
    if kind == "truss2d":
        assert all(dof != "RZ" for _, dof in model.dofs)


def test_cantilever_tip_force_displacement_rotation_reactions_and_energy():
    model = compile_input(beam_model())
    result = solve(model)
    uy = index(model, "node:j", "UY")
    rz = index(model, "node:j", "RZ")
    close(result.displacements[uy, 0], -P * L**3 / (3 * E * IZ))
    close(result.displacements[rz, 0], -P * L**2 / (2 * E * IZ))
    close(result.reactions[index(model, "node:i", "UY"), 0], P, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:i", "RZ"), 0], P * L, absolute=FORCE_ABS)
    np.testing.assert_allclose(
        response(model, result).end_forces[:, 0],
        (0.0, P, P * L, 0.0, -P, 0.0),
        rtol=REL,
        atol=FORCE_ABS,
    )
    u = result.displacements[:, 0]
    close(0.5 * u @ (result.stiffness @ u), P**2 * L**3 / (6 * E * IZ))
    assert result.stiffness.format == "csr"
    assert result.stiffness.dtype == result.displacements.dtype == np.dtype("float64")
    assert result.loads.shape == result.displacements.shape == result.reactions.shape


def test_tip_moment_benchmark_has_constant_moment_and_quadratic_deflection():
    applied = 1200.0
    model = compile_input(beam_model(force=(0.0, 0.0, 0.0), moment=(0.0, 0.0, applied)))
    result = solve(model)
    close(result.displacements[index(model, "node:j", "UY"), 0], applied * L**2 / (2 * E * IZ))
    close(result.displacements[index(model, "node:j", "RZ"), 0], applied * L / (E * IZ))
    for fraction, sample in zip(
        (0.0, 0.25, 0.5, 1.0),
        sample_element(response(model, result), 0, (0.0, 0.25, 0.5, 1.0)),
        strict=True,
    ):
        close(sample.bending_moment, applied, absolute=FORCE_ABS)
        close(sample.shear_force, 0.0, absolute=FORCE_ABS)
        close(sample.transverse_displacement, applied * (L * fraction) ** 2 / (2 * E * IZ))


def simply_supported_uniform(*, released=False, coordinate_system="local"):
    value = beam_model(length=6.0)
    value["supports"] = [
        {"node_id": "node:i", "fixed_dofs": ["UX", "UY"] + (["RZ"] if released else [])},
        {"node_id": "node:j", "fixed_dofs": ["UY"] + (["RZ"] if released else [])},
    ]
    if released:
        value["elements"][0]["releases_i"] = ["RZ"]
        value["elements"][0]["releases_j"] = ["RZ"]
    value["loads"] = [
        {
            "id": "load:udl",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "member:1",
            "coordinate_system": coordinate_system,
            "value": [0.0, -5000.0, 0.0],
        }
    ]
    return value


@pytest.mark.parametrize("released", [False, True])
@pytest.mark.parametrize("coordinates", ["local", "global"])
def test_uniform_simply_supported_reactions_sagging_moment_and_exact_quartic_deflection(
    released,
    coordinates,
):
    model = compile_input(
        simply_supported_uniform(released=released, coordinate_system=coordinates)
    )
    result = solve(model)
    length, w = 6.0, 5000.0
    for node in ("node:i", "node:j"):
        close(result.reactions[index(model, node, "UY"), 0], w * length / 2, absolute=FORCE_ABS)
    member = response(model, result)
    close(member.end_forces[2, 0], 0.0, absolute=FORCE_ABS)
    close(member.end_forces[5, 0], 0.0, absolute=FORCE_ABS)
    close(member.local_displacements[2, 0], -w * length**3 / (24 * E * IZ))
    close(member.local_displacements[5, 0], w * length**3 / (24 * E * IZ))
    samples = sample_element(member, 0, (0.0, 0.25, 0.5, 0.75, 1.0))
    for fraction, sample in zip((0.0, 0.25, 0.5, 0.75, 1.0), samples, strict=True):
        x = length * fraction
        close(sample.x, x)
        close(sample.shear_force, w * (length / 2 - x), absolute=FORCE_ABS)
        close(sample.bending_moment, w * x * (length - x) / 2, absolute=FORCE_ABS)
        close(
            sample.transverse_displacement,
            -w * x * (length**3 - 2 * length * x**2 + x**3) / (24 * E * IZ),
        )
    close(samples[2].bending_moment, w * length**2 / 8, absolute=FORCE_ABS)
    close(samples[2].transverse_displacement, -5 * w * length**4 / (384 * E * IZ))


def test_uniform_cantilever_interior_deflection_contains_distributed_load_contribution():
    value = beam_model()
    w = 500.0
    value["loads"] = [
        {
            "id": "load:udl",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "member:1",
            "coordinate_system": "local",
            "value": [0.0, -w, 0.0],
        }
    ]
    model = compile_input(value)
    result = solve(model)
    for fraction, sample in zip(
        (0.0, 0.25, 0.5, 0.75, 1.0),
        sample_element(response(model, result), 0, (0.0, 0.25, 0.5, 0.75, 1.0)),
        strict=True,
    ):
        x = fraction * L
        close(
            sample.transverse_displacement,
            -w * x**2 * (6 * L**2 - 4 * L * x + x**2) / (24 * E * IZ),
        )
        close(sample.bending_moment, -w * (L - x) ** 2 / 2, absolute=FORCE_ABS)
    close(result.displacements[index(model, "node:j", "UY"), 0], -w * L**4 / (8 * E * IZ))


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_uniform_axial_load_has_quadratic_axial_displacement(kind):
    value = beam_model(force=(0.0, 0.0, 0.0))
    if kind == "truss2d":
        value["sections"][0] = {
            "id": "sec:beam",
            "kind": "truss2d",
            "material_id": "mat:steel",
            "A": A,
        }
        value["elements"][0]["kind"] = "truss2d"
        value["supports"] = [
            {"node_id": "node:i", "fixed_dofs": ["UX", "UY"]},
            {"node_id": "node:j", "fixed_dofs": ["UY"]},
        ]
    q = 2000.0
    value["loads"] = [
        {
            "id": "load:udl",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "member:1",
            "coordinate_system": "local",
            "value": [q, 0.0, 0.0],
        }
    ]
    model = compile_input(value)
    result = solve(model)
    for fraction, sample in zip(
        (0.0, 0.5, 1.0),
        sample_element(response(model, result), 0, (0.0, 0.5, 1.0)),
        strict=True,
    ):
        x = fraction * L
        close(sample.axial_force, q * (L - x), absolute=FORCE_ABS)
        close(sample.axial_displacement, q * x * (2 * L - x) / (2 * E * A))


def test_nonzero_support_translation_and_rotation_enter_free_elimination_rhs():
    settlement, rotation = -0.002, 0.01
    model = compile_input(
        beam_model(),
        prescribed_displacements=(
            PrescribedDisplacement(node_id="node:i", dof="UY", value=settlement),
            PrescribedDisplacement(node_id="node:i", dof="RZ", value=rotation),
        ),
    )
    result = solve(model)
    close(
        result.displacements[index(model, "node:j", "UY"), 0],
        settlement + rotation * L - P * L**3 / (3 * E * IZ),
    )
    close(result.displacements[index(model, "node:j", "RZ"), 0], rotation - P * L**2 / (2 * E * IZ))
    close(result.reactions[index(model, "node:i", "UY"), 0], P, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:i", "RZ"), 0], P * L, absolute=FORCE_ABS)


def test_all_prescribed_dofs_restore_axial_support_reactions():
    delta = 0.001
    value = beam_model(force=(0.0, 0.0, 0.0))
    value["supports"].append({"node_id": "node:j", "fixed_dofs": ["UX", "UY", "RZ"]})
    model = compile_input(
        value,
        prescribed_displacements=(PrescribedDisplacement(node_id="node:j", dof="UX", value=delta),),
    )
    result = solve(model)
    assert model.dof_map.free_indices == ()
    close(result.reactions[index(model, "node:i", "UX"), 0], -E * A * delta / L, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:j", "UX"), 0], E * A * delta / L, absolute=FORCE_ABS)


def test_rigid_rotation_preserves_energy_and_transforms_global_displacements():
    value = beam_model()
    original = compile_input(value)
    base = solve(original)
    angle = 0.713
    c, s = math.cos(angle), math.sin(angle)
    value["nodes"][1]["coordinates"] = [L * c, L * s, 0.0]
    value["loads"][0]["force"] = [P * s, -P * c, 0.0]
    rotated = compile_input(value)
    actual = solve(rotated)
    uy = -P * L**3 / (3 * E * IZ)
    close(actual.displacements[index(rotated, "node:j", "UX"), 0], -s * uy)
    close(actual.displacements[index(rotated, "node:j", "UY"), 0], c * uy)
    close(
        actual.displacements[index(rotated, "node:j", "RZ"), 0],
        base.displacements[index(original, "node:j", "RZ"), 0],
    )
    u, u0 = actual.displacements[:, 0], base.displacements[:, 0]
    close(0.5 * u @ (actual.stiffness @ u), 0.5 * u0 @ (base.stiffness @ u0))


def test_rotated_global_and_local_uniform_loads_are_equivalent():
    angle, q = 0.713, 500.0
    c, s = math.cos(angle), math.sin(angle)
    value = beam_model(force=(0.0, 0.0, 0.0))
    value["nodes"][1]["coordinates"] = [L * c, L * s, 0.0]
    value["loads"] = [
        {
            "id": "load:udl",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "member:1",
            "coordinate_system": "global",
            "value": [q * s, -q * c, 0.0],
        }
    ]
    global_model = compile_input(value)
    global_result = solve(global_model)
    value["loads"][0].update(coordinate_system="local", value=[0.0, -q, 0.0])
    local_model = compile_input(value)
    local_result = solve(local_model)
    np.testing.assert_allclose(
        global_result.displacements, local_result.displacements, rtol=REL, atol=DISPLACEMENT_ABS
    )
    np.testing.assert_allclose(
        global_result.reactions, local_result.reactions, rtol=REL, atol=FORCE_ABS
    )
    close(response(global_model, global_result).local_displacements[4, 0], -q * L**4 / (8 * E * IZ))


def test_self_weight_is_physical_uniform_load_without_duplicate_nodal_weight():
    value = beam_model(force=(0.0, 0.0, 0.0))
    value["gravity"] = [0.0, -9.80665, 0.0]
    value["load_patterns"][0]["self_weight_multiplier"] = 1.0
    model = compile_input(value)
    result = solve(model)
    w = 7850.0 * A * 9.80665
    close(result.displacements[index(model, "node:j", "UY"), 0], -w * L**4 / (8 * E * IZ))
    close(result.reactions[index(model, "node:i", "UY"), 0], w * L, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:i", "RZ"), 0], w * L**2 / 2, absolute=FORCE_ABS)


def test_propped_cantilever_single_end_release_condenses_load_and_recovers_rotation():
    value = beam_model()
    w = 5000.0
    value["elements"][0]["releases_j"] = ["RZ"]
    value["supports"].append({"node_id": "node:j", "fixed_dofs": ["UY", "RZ"]})
    value["loads"] = [
        {
            "id": "load:udl",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "member:1",
            "coordinate_system": "local",
            "value": [0.0, -w, 0.0],
        }
    ]
    model = compile_input(value)
    result = solve(model)
    close(result.reactions[index(model, "node:i", "UY"), 0], 5 * w * L / 8, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:j", "UY"), 0], 3 * w * L / 8, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:i", "RZ"), 0], w * L**2 / 8, absolute=FORCE_ABS)
    close(result.reactions[index(model, "node:j", "RZ"), 0], 0.0, absolute=FORCE_ABS)
    member = response(model, result)
    close(member.local_displacements[5, 0], w * L**3 / (48 * E * IZ))
    close(member.end_forces[5, 0], 0.0, absolute=FORCE_ABS)


def test_mixed_frame_and_truss_share_translations_and_transfer_axial_load():
    value = beam_model()
    value["nodes"].append({"id": "node:k", "coordinates": [2 * L, 0.0, 0.0]})
    value["sections"].append(
        {"id": "sec:bar", "kind": "truss2d", "material_id": "mat:steel", "A": A}
    )
    value["elements"].append(
        {
            "id": "bar:1",
            "kind": "truss2d",
            "node_ids": ["node:j", "node:k"],
            "section_id": "sec:bar",
        }
    )
    value["supports"].append({"node_id": "node:k", "fixed_dofs": ["UY"]})
    value["loads"].append(
        {
            "id": "load:bar",
            "kind": "nodal",
            "pattern_id": "pattern:1",
            "target_id": "node:k",
            "force": [P, 0.0, 0.0],
            "moment": [0.0, 0.0, 0.0],
        }
    )
    model = compile_input(value)
    result = solve(model)
    close(result.displacements[index(model, "node:j", "UX"), 0], P * L / (E * A))
    close(result.displacements[index(model, "node:k", "UX"), 0], 2 * P * L / (E * A))
    close(result.displacements[index(model, "node:j", "UY"), 0], -P * L**3 / (3 * E * IZ))
    assert ("node:j", "RZ") in model.dofs and ("node:k", "RZ") not in model.dofs
    for member in ("member:1", "bar:1"):
        sample = sample_element(response(model, result, member), 0, (0.5,))[0]
        close(sample.axial_force, P, absolute=FORCE_ABS)


def test_multiple_rhs_equal_separate_cases_and_use_case_identifiers():
    value = beam_model()
    value["load_patterns"].append(
        {"id": "pattern:axial", "name": "Axial", "self_weight_multiplier": 0.0}
    )
    value["loads"].append(
        {
            "id": "load:axial",
            "kind": "nodal",
            "pattern_id": "pattern:axial",
            "target_id": "node:j",
            "force": [2 * P, 0.0, 0.0],
            "moment": [0.0, 0.0, 0.0],
        }
    )
    value["load_cases"].append(
        {
            "id": "case:axial",
            "kind": "linear_static",
            "patterns": [{"pattern_id": "pattern:axial", "factor": 1.0}],
        }
    )
    model = compile_input(value)
    together = solve(model, ("case:axial", "case:1"))
    for case in ("case:axial", "case:1"):
        separate = solve(model, (case,))
        column = together.cases.index(case)
        np.testing.assert_allclose(
            together.displacements[:, column],
            separate.displacements[:, 0],
            rtol=REL,
            atol=DISPLACEMENT_ABS,
        )
        np.testing.assert_allclose(
            together.reactions[:, column], separate.reactions[:, 0], rtol=REL, atol=FORCE_ABS
        )
    close(
        together.displacements[index(model, "node:j", "UX"), together.cases.index("case:axial")],
        2 * P * L / (E * A),
    )
    close(
        together.displacements[index(model, "node:j", "UY"), together.cases.index("case:1")],
        -P * L**3 / (3 * E * IZ),
    )


@pytest.mark.parametrize(
    "change,ratio", [("E", 0.5), ("length", 8.0), ("load", 2.0), ("boundary", 0.25)]
)
def test_changed_inputs_cannot_reuse_a_stale_factorization_or_solution(change, ratio):
    value = beam_model()
    original = compile_input(value)
    original_result = solve(original)
    if change == "E":
        value["materials"][0]["E"] *= 2
    elif change == "length":
        value["nodes"][1]["coordinates"][0] *= 2
    elif change == "load":
        value["loads"][0]["force"] = [0.0, -2 * P, 0.0]
    else:
        value["supports"].append({"node_id": "node:j", "fixed_dofs": ["RZ"]})
    changed = compile_input(value)
    actual = solve(changed)
    assert original.compiled_hash != changed.compiled_hash
    close(
        actual.displacements[index(changed, "node:j", "UY"), 0],
        ratio * original_result.displacements[index(original, "node:j", "UY"), 0],
    )


def truss_triangle():
    value = beam_model()
    value["nodes"] = [
        {"id": "node:i", "coordinates": [0.0, 0.0, 0.0]},
        {"id": "node:j", "coordinates": [4.0, 0.0, 0.0]},
        {"id": "node:k", "coordinates": [2.0, 3.0, 0.0]},
    ]
    value["sections"] = [{"id": "sec:beam", "kind": "truss2d", "material_id": "mat:steel", "A": A}]
    value["elements"] = [
        {"id": member, "kind": "truss2d", "node_ids": nodes, "section_id": "sec:beam"}
        for member, nodes in (
            ("bar:bottom", ["node:i", "node:j"]),
            ("bar:left", ["node:i", "node:k"]),
            ("bar:right", ["node:j", "node:k"]),
        )
    ]
    value["supports"] = [
        {"node_id": "node:i", "fixed_dofs": ["UX", "UY"]},
        {"node_id": "node:j", "fixed_dofs": ["UY"]},
    ]
    value["loads"][0]["target_id"] = "node:k"
    return value


def test_triangle_truss_member_equilibrium_and_castigliano_tip_displacement():
    model = compile_input(truss_triangle())
    result = solve(model)
    a, height, diagonal = 2.0, 3.0, math.sqrt(13)
    # Castigliano: delta/P = sum((N_member/P)^2 L_member / EA).
    close(
        result.displacements[index(model, "node:k", "UY"), 0],
        -P * (diagonal**3 + a**3) / (2 * height**2 * E * A),
    )
    close(result.displacements[index(model, "node:k", "UX"), 0], P * a**2 / (2 * height * E * A))
    for node in ("node:i", "node:j"):
        close(result.reactions[index(model, node, "UY"), 0], P / 2, absolute=FORCE_ABS)
    expected = {
        "bar:bottom": P * a / (2 * height),
        "bar:left": -P * diagonal / (2 * height),
        "bar:right": -P * diagonal / (2 * height),
    }
    for member, force in expected.items():
        sample = sample_element(response(model, result, member), 0, (0.5,))[0]
        close(sample.axial_force, force, absolute=FORCE_ABS)
        close(sample.shear_force, 0.0, absolute=FORCE_ABS)
        close(sample.bending_moment, 0.0, absolute=FORCE_ABS)
    assert len(model.dofs) == 6


def test_four_bar_truss_mechanism_fails_even_with_rigid_body_modes_restrained():
    value = truss_triangle()
    value["nodes"][2]["coordinates"] = [4.0, 3.0, 0.0]
    value["nodes"].append({"id": "node:l", "coordinates": [0.0, 3.0, 0.0]})
    value["elements"] = [
        {"id": f"bar:{i}", "kind": "truss2d", "node_ids": nodes, "section_id": "sec:beam"}
        for i, nodes in enumerate(
            (["node:i", "node:j"], ["node:j", "node:k"], ["node:k", "node:l"], ["node:l", "node:i"])
        )
    ]
    model = compile_input(value)
    with pytest.raises(BackendError) as error:
        solve(model)
    assert error.value.code == "NUMERICAL_INSTABILITY"


def test_rotational_release_without_a_rotation_gauge_fails_instead_of_deleting_dofs():
    value = simply_supported_uniform()
    value["elements"][0]["releases_i"] = ["RZ"]
    value["elements"][0]["releases_j"] = ["RZ"]
    model = compile_input(value)
    with pytest.raises(BackendError) as error:
        solve(model)
    assert error.value.code == "NUMERICAL_INSTABILITY"


@pytest.mark.parametrize(
    "failure,code", [("zero_length", "ZERO_LENGTH_ELEMENT"), ("no_support", "RIGID_BODY_MODE")]
)
def test_invalid_geometry_and_free_model_have_no_compiled_zero_result(failure, code):
    value = copy.deepcopy(beam_model())
    if failure == "zero_length":
        value["nodes"][1]["coordinates"] = [0.0, 0.0, 0.0]
    else:
        value["supports"] = []
    canonical = CanonicalModel.model_validate(value)
    compiled = compile_model(
        canonical,
        CompileRequest(
            revision_id=REVISION,
            revision_hash=content_hash(canonical),
        ),
    )
    assert compiled.model is None
    assert code in {issue.code for issue in compiled.report.issues}
