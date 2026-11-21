import math
from copy import deepcopy

import numpy as np
import pytest

from fea_backend.domain.planning import SolverOption
from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter
from fea_backend.solvers.pynite_adapter.engine import solve
from fea_backend.solvers.pynite_adapter.verification import benchmark_model
from tests.numerical.frame3d.helpers import compiled, run, split_document


@pytest.mark.parametrize(
    "release,direction,inertia,component,moment_component",
    [
        ("RZ", [0, -5000, 0], 8e-6, 1, 2),
        ("RY", [0, 0, -5000], 4e-6, 2, 1),
    ],
)
@pytest.mark.parametrize("both_ends", [False, True])
def test_released_uniform_beam_exact_fields(
    release, direction, inertia, component, moment_component, both_ends
):
    value = benchmark_model()
    value["supports"].append(
        dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
    )
    value["elements"][0]["releases_j"] = [release]
    if both_ends:
        value["elements"][0]["releases_i"] = [release]
    value["loads"] = [
        dict(
            id="q",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="global",
            value=direction,
        )
    ]
    result = run(value)
    member = result.submembers[0].cases[0]
    q, length = 5000, 3
    root_reaction = q * length * (0.5 if both_ends else 5 / 8)
    assert result.cases[0].reactions[component] == pytest.approx(root_reaction, abs=1e-7)
    assert member.end_actions[9 + moment_component] == pytest.approx(0, abs=1e-7)
    if both_ends:
        assert member.samples[5].local_translation[component] == pytest.approx(
            -5 * q * length**4 / (384 * 200e9 * inertia), rel=2e-11, abs=1e-13
        )
        assert abs(member.samples[5].local_moment[moment_component]) == pytest.approx(
            q * length**2 / 8, abs=1e-7
        )
    else:
        assert abs(member.end_actions[3 + moment_component]) == pytest.approx(
            q * length**2 / 8, abs=1e-7
        )
    # Fixed joint rotations are not the released member's internal end slopes.
    assert member.local_joint_displacements == (0.0,) * 12
    assert abs(member.samples[5].local_translation[component]) > 1e-5
    if both_ends:
        # A local hinge stays local after rotation; a global load bends both section axes.
        for angle in (math.pi / 6, -math.pi / 4):
            value["elements"][0]["rotation"] = angle
            c, s = math.cos(angle), math.sin(angle)
            local_y = c * direction[1] + s * direction[2]
            local_z = -s * direction[1] + c * direction[2]
            expected = [
                0.0,
                local_y * length**4 / (384 * 200e9 * 8e-6) * (5 if release == "RZ" else 1),
                local_z * length**4 / (384 * 200e9 * 4e-6) * (5 if release == "RY" else 1),
            ]
            rotated = run(value).submembers[0].cases[0]
            np.testing.assert_allclose(
                rotated.samples[5].local_translation, expected, rtol=2e-11, atol=1e-13
            )
            assert rotated.end_actions[9 + moment_component] == pytest.approx(0, abs=1e-7)


def test_torsional_release_changes_load_path_and_retains_free_joint_rotation():
    value = benchmark_model()
    value["nodes"].append(dict(id="node:k", coordinates=[6, 0, 0]))
    value["elements"].append(
        dict(id="member:2", kind="frame3d", node_ids=["node:j", "node:k"], section_id="sec:1")
    )
    value["supports"].append(
        dict(node_id="node:k", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
    )
    value["loads"][0].update(force=[0, 0, 0], moment=[500, 0, 0])
    joined = run(value)
    value["elements"][0]["releases_i"] = ["RX"]
    released = run(value)
    expected = 500 * 3 / (200e9 / 2.6 * 1e-5)
    assert joined.cases[0].displacements[9] == pytest.approx(expected / 2, rel=2e-11)
    assert released.cases[0].displacements[9] == pytest.approx(expected, rel=2e-11)
    assert released.submembers[0].cases[0].end_actions[3] == pytest.approx(0, abs=1e-8)
    assert released.cases[0].reactions[15] == pytest.approx(-500, abs=1e-8)


def test_self_weight_patterns_combinations_and_attempts_do_not_accumulate():
    value = benchmark_model()
    value["gravity"] = [0, 0, -10]
    value["loads"] = []
    value["load_patterns"][0]["self_weight_multiplier"] = 2
    value["load_patterns"].append(
        dict(id="pattern:2", name="independent", self_weight_multiplier=3)
    )
    value["load_cases"] += [
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="pattern:2", factor=4)]),
        dict(
            id="case:zero", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=0)]
        ),
    ]
    value["load_combinations"] = [
        dict(
            id="combo:1",
            kind="linear_add",
            cases=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
        )
    ]
    first, second = run(value), run(value)
    assert tuple(c.case_id for c in first.cases) == ("case:1", "case:2", "case:zero", "combo:1")
    assert first.cases == second.cases
    base = -7850 * 0.01 * 10 * 3**4 / (8 * 200e9 * 4e-6)
    for case, factor in zip(first.cases, (2, 12, 0, -8), strict=True):
        assert case.displacements[8] == pytest.approx(base * factor, rel=2e-11, abs=1e-13)
        assert case.reactions[2] == pytest.approx(factor * 7850 * 0.01 * 10 * 3, abs=1e-7)
    assert run(benchmark_model()).cases[0].displacements[8] == pytest.approx(0, abs=1e-13)


def test_physical_split_requires_frozen_opt_in_and_matches_explicit_mesh():
    document = split_document()
    model = compiled(document)
    assert PyniteAdapter().validate(model, ())[0].code == "PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN"
    assert not PyniteAdapter().validate(
        model, (SolverOption(name="split_at_existing_nodes", value=True),)
    )
    actual = solve(model, ("case:1",))
    pieces = [m for m in actual.submembers if m.entity_id == "member:1"]
    assert len(pieces) == 2
    assert [(m.station_start, m.station_end) for m in pieces] == [(0, 1.5), (1.5, 3)]
    assert [m.node_ids for m in pieces] == [("node:i", "node:m"), ("node:m", "node:j")]
    assert pieces[0].analysis_id == pieces[1].analysis_id
    assert pieces[0].engine_submember_id != pieces[1].engine_submember_id
    explicit = deepcopy(document)
    explicit["elements"][0]["node_ids"] = ["node:i", "node:m"]
    explicit["elements"].append(
        dict(id="member:2", kind="frame3d", node_ids=["node:m", "node:j"], section_id="sec:1")
    )
    explicit["loads"].append({**explicit["loads"][0], "id": "q:2", "target_id": "member:2"})
    reference = run(explicit)
    np.testing.assert_allclose(
        actual.cases[0].displacements, reference.cases[0].displacements, rtol=2e-11, atol=1e-13
    )
    np.testing.assert_allclose(
        actual.cases[0].reactions, reference.cases[0].reactions, rtol=2e-11, atol=1e-8
    )


@pytest.mark.parametrize("count", [1, 2, 4, 8])
def test_explicit_subdivision_converges_to_closed_form_without_physical_splitting(count):
    document = benchmark_model()
    document["nodes"] = [
        dict(id=f"node:n{i}", coordinates=[3 * i / count, 0, 0]) for i in range(count + 1)
    ]
    document["elements"] = [
        dict(
            id=f"member:n{i}",
            kind="frame3d",
            node_ids=[f"node:n{i}", f"node:n{i + 1}"],
            section_id="sec:1",
        )
        for i in range(count)
    ]
    document["supports"][0]["node_id"] = "node:n0"
    document["loads"][0]["target_id"] = f"node:n{count}"
    model = compiled(document)
    result = run(document)
    index = model.dofs.index((f"node:n{count}", "UY"))
    assert result.cases[0].displacements[index] == pytest.approx(
        -1000 * 3**3 / (3 * 200e9 * 8e-6), rel=3e-10
    )
    assert len(result.submembers) == count
