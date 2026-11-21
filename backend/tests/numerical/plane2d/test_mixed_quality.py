"""Independent mixed continuum/member recovery: analytical references and coherent forgeries."""

import json

import numpy as np
import pytest
from pydantic import ValidationError

from fea_backend.domain.plane import (
    PlaneCheckSettings,
    PlaneSolveRequest,
    PlaneSolveResult,
    plane_request_hash,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.plane import check_plane
from fea_backend.solvers.native.plane import solve_plane
from tests.numerical.plane2d.test_frozen_loads import frozen_request

MIXED = PlaneCheckSettings(allow_mixed=True)


def parallel(topology="q4", mode="plane-stress", kind="frame2d"):
    value = frozen_request(topology=topology, mode=mode)
    value["member_stations"] = 5
    section = dict(id="member-section", kind=kind, material_id="m", A=0.01)
    if kind == "frame2d":
        section["Iz"] = 1e-5
    value["model"]["sections"].append(section)
    value["model"]["elements"].append(
        dict(id="member", kind=kind, node_ids=["n:0:0", "n:1:0"], section_id="member-section")
    )
    if kind == "frame2d":
        value["model"]["supports"].extend(
            [dict(node_id="n:0:0", fixed_dofs=["RZ"]), dict(node_id="n:1:0", fixed_dofs=["RZ"])]
        )
    factor = 1 - 0.3**2 if mode == "plane-strain" else 1
    value["model"]["loads"].append(
        dict(
            id="member-tip",
            kind="nodal",
            pattern_id="p",
            target_id="n:1:0",
            force=[12 * factor, 0, 0],
            moment=[0, 0, 0],
        )
    )
    return value


def cantilever(topology="q4", *, released=False, both=False, angle=0.0):
    value = frozen_request(topology=topology)
    value["model"]["loads"] = []
    value["member_stations"] = 5
    value["model"]["sections"].append(
        dict(id="member-section", kind="frame2d", material_id="m", A=0.01, Iz=1e-5)
    )
    x, y = np.cos(angle), np.sin(angle)
    value["model"]["nodes"].append(dict(id="tip", coordinates=[1 + x, 1 + y, 0]))
    value["model"]["elements"].append(
        dict(
            id="member",
            kind="frame2d",
            section_id="member-section",
            node_ids=["n:1:1", "tip"],
            releases_i=["RZ"] if both else [],
            releases_j=["RZ"] if released else [],
        )
    )
    value["model"]["supports"].append(dict(node_id="n:1:1", fixed_dofs=["RZ"]))
    if released:
        # Explicit rigid supports for this analytical released-beam benchmark only.
        # A membrane by itself cannot provide the missing rotation restraint.
        value["model"]["supports"] = [
            dict(
                node_id=n["id"],
                fixed_dofs=["UX", "UY"] + (["RZ"] if n["id"] in {"n:1:1", "tip"} else []),
            )
            for n in value["model"]["nodes"]
        ]
        value["model"]["loads"] = [
            dict(
                id="q",
                kind="uniform_frame",
                pattern_id="p",
                target_id="member",
                coordinate_system="local",
                value=[0, -1000, 0],
            )
        ]
    else:
        value["model"]["loads"] = [
            dict(
                id="tip-force",
                kind="nodal",
                pattern_id="p",
                target_id="tip",
                force=[1000 * y, -1000 * x, 0],
                moment=[0, 0, 0],
            )
        ]
    return value


def run(value):
    request = PlaneSolveRequest.model_validate(value)
    raw = solve_plane(request)
    checked = check_plane(
        request, PlaneSolveResult.model_validate_json(raw.model_dump_json()), MIXED
    )
    return request, raw, checked


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_parallel_affine_tension_shares_translations_and_recovers_independent_member_force(
    topology, mode, kind
):
    request, raw, checked = run(parallel(topology, mode, kind))
    assert checked.quality.status == "passed", [
        m for m in checked.quality.metrics if m.status != "passed"
    ]
    assert not checked.publication_ready and not raw.quality_certified
    member = raw.members[0]
    coefficient = 1 - 0.3**2 if mode == "plane-strain" else 1
    assert member.cases[0].end_actions[0] == pytest.approx(-12 * coefficient, abs=1e-8)
    assert all(s.axial_force == pytest.approx(12 * coefficient) for s in member.cases[0].samples)
    assert member.cases[0].samples[-1].axial_displacement == pytest.approx(
        1200 / 200e9 * coefficient
    )
    assert {e.node_id for e in raw.dof_map.entries if e.dof == "RZ"} == (
        {"n:0:0", "n:1:0"} if kind == "frame2d" else set()
    )
    for element in raw.plane_elements:
        for point in element.points:
            assert point.stress == pytest.approx((1200, 0, 0), abs=1e-7)
            assert point.sigma_zz == pytest.approx(360 if mode == "plane-strain" else 0, abs=1e-7)
    with pytest.raises(BackendError, match="Mixed"):
        check_plane(request, raw)


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("angle", [0.0, 0.37, -0.43])
def test_free_plane_anchor_and_oblique_cantilever_have_analytic_relative_deflection(
    topology, angle
):
    _, raw, checked = run(cantilever(topology, angle=angle))
    assert checked.quality.status == "passed", [
        m for m in checked.quality.metrics if m.status != "passed"
    ]
    member = raw.members[0].cases[0]
    assert member.local_displacements[4] - member.local_displacements[1] == pytest.approx(
        -1000 / (3 * 200e9 * 1e-5), rel=3e-11
    )
    assert member.local_displacements[5] == pytest.approx(-1000 / (2 * 200e9 * 1e-5), rel=3e-11)
    assert member.end_actions[2] == pytest.approx(1000, rel=3e-11)
    assert any(d.dof == "RZ" for d in raw.dof_map.entries)


@pytest.mark.parametrize("both", [False, True])
@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_explicitly_supported_released_beam_recovers_hinge_slopes_and_closed_form_midspan(
    topology, both
):
    _, raw, checked = run(cantilever(topology, released=True, both=both))
    assert checked.quality.status == "passed", [
        m for m in checked.quality.metrics if m.status != "passed"
    ]
    member = raw.members[0].cases[0]
    assert member.end_actions[5] == pytest.approx(0, abs=1e-8)
    assert member.local_displacements[5] == pytest.approx(
        1000 / ((24 if both else 48) * 200e9 * 1e-5), rel=3e-11
    )
    assert member.samples[2].transverse_displacement == pytest.approx(
        -1000 / (200e9 * 1e-5) * (5 / 384 if both else 1 / 192), rel=3e-11
    )
    assert all(
        c.displacements[d.index] == 0
        for c in raw.cases
        for d in raw.dof_map.entries
        if d.dof == "RZ"
    )


@pytest.mark.parametrize(
    "field",
    [
        "original_stiffness",
        "EA",
        "EI",
        "translation",
        "rotation",
        "end_force",
        "end_moment",
        "consistent",
        "effective",
        "density",
        "sample_force",
        "sample_moment",
        "sample_displacement",
        "sample_grid",
        "global_rotation_k",
        "global_moment_rhs",
        "reaction_moment",
        "plane_stress",
    ],
)
def test_independent_mixed_checks_reject_member_and_rotational_corruption(field):
    request, raw, checked = run(cantilever(released=True))
    assert checked.quality.status == "passed"
    data = raw.model_dump(mode="json")
    member = data["members"][0]
    case = member["cases"][0]
    if field == "original_stiffness":
        member["original_stiffness"][2][2] *= 2
    elif field == "EA":
        member["axial_rigidity"] *= 2
    elif field == "EI":
        member["bending_rigidity"] *= 2
    elif field == "translation":
        case["local_displacements"][1] += 0.001
    elif field == "rotation":
        case["local_displacements"][5] += 0.001
    elif field == "end_force":
        case["end_actions"][1] += 1
    elif field == "end_moment":
        case["end_actions"][2] += 1
    elif field == "consistent":
        case["consistent_loads"][2] += 1
    elif field == "effective":
        case["effective_loads"][2] += 1
    elif field == "density":
        case["distributed"][1] += 1
    elif field == "sample_force":
        case["samples"][1]["shear_force"] += 1
    elif field == "sample_moment":
        case["samples"][1]["bending_moment"] += 1
    elif field == "sample_displacement":
        case["samples"][1]["transverse_displacement"] += 0.001
    elif field == "sample_grid":
        case["samples"][1]["x"] += 0.01
    elif field == "global_rotation_k":
        index = next(d.index for d in raw.dof_map.entries if d.dof == "RZ")
        for p in range(
            data["system"]["stiffness"]["indptr"][index],
            data["system"]["stiffness"]["indptr"][index + 1],
        ):
            if data["system"]["stiffness"]["indices"][p] == index:
                data["system"]["stiffness"]["data"][p] += 1e9
    elif field in {"global_moment_rhs", "reaction_moment"}:
        index = next(d.index for d in raw.dof_map.entries if d.dof == "RZ")
        data["cases"][0]["applied_loads" if field == "global_moment_rhs" else "reactions"][
            index
        ] += 1
    else:
        data["plane_elements"][0]["points"][0]["stress"][0] += 1
    checked = check_plane(request, PlaneSolveResult.model_validate(data), MIXED)
    assert checked.quality.status == "failed"


def test_checker_has_no_solver_calls_or_dense_global_matrix(monkeypatch):
    request, raw, _ = run(cantilever(released=True))
    from scipy.sparse import csr_matrix

    import fea_backend.solvers.native.kernel as kernel
    import fea_backend.solvers.native.raw_members as exporter

    def fail(*args, **kwargs):
        raise AssertionError("Checker must not solve or export solver fields")

    monkeypatch.setattr(kernel, "solve", fail)
    monkeypatch.setattr(exporter, "member_results", fail)
    monkeypatch.setattr(csr_matrix, "toarray", fail)
    assert check_plane(request, raw, MIXED).quality.status == "passed"


def test_default_request_shape_and_legacy_mixed_readability():
    value = parallel()
    value.pop("member_stations")
    request = PlaneSolveRequest.model_validate(value)
    assert "member_stations" not in request.model_dump(mode="json")
    request_hash = plane_request_hash(request)
    assert request_hash == plane_request_hash(request.model_copy(update={"member_stations": 11}))
    raw = solve_plane(request)
    data = raw.model_dump(mode="json")
    data.pop("members")
    legacy = PlaneSolveResult.model_validate(data)
    with pytest.raises(BackendError) as exc:
        check_plane(request, legacy, MIXED)
    assert exc.value.code == "RESULT_MAPPING_INVALID"
    for count in (True, 1, 102):
        with pytest.raises(ValidationError):
            PlaneSolveRequest.model_validate({**value, "member_stations": count})


def test_static_combination_and_nodal_moment_are_independently_balanced():
    value = cantilever()
    value["model"]["loads"][0]["moment"] = [0, 0, 300]
    value["model"]["load_combinations"] = [
        dict(id="combo", kind="linear_add", cases=[dict(case_id="c", factor=2)])
    ]
    request, raw, checked = run(value)
    assert checked.quality.status == "passed", [
        m for m in checked.quality.metrics if m.status != "passed"
    ]
    for c in raw.members[0].cases:
        factor = 1 if c.case_id == "c" else 2
        assert c.local_displacements[4] - c.local_displacements[1] == pytest.approx(
            factor * (-1000 / 3 + 300 / 2) / (200e9 * 1e-5), rel=3e-11
        )
    assert request.member_stations == 5


def test_mixed_cli_roundtrip_with_explicit_settings(tmp_path, capsys):
    from fea_backend.cli import main

    request = PlaneSolveRequest.model_validate(parallel())
    source = tmp_path / "request.json"
    rawpath = tmp_path / "raw.json"
    settings = tmp_path / "settings.json"
    source.write_text(request.model_dump_json(), encoding="utf-8")
    settings.write_text(MIXED.model_dump_json(), encoding="utf-8")
    assert main(["plane-solve", str(source)]) == 0
    rawpath.write_text(capsys.readouterr().out, encoding="utf-8")
    assert (
        main(["plane-check", str(source), "--result", str(rawpath), "--settings", str(settings)])
        == 0
    )
    assert json.loads(capsys.readouterr().out)["quality"]["status"] == "passed"


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_mixed_selfweight_density_has_independent_force_and_moment_resultants(topology):
    value = cantilever(topology)
    value["model"]["loads"] = []
    value["model"]["gravity"] = [0, -3, 0]
    value["model"]["load_patterns"][0]["self_weight_multiplier"] = 1
    _, raw, checked = run(value)
    assert checked.quality.status == "passed", [
        m for m in checked.quality.metrics if m.status != "passed"
    ]
    data = raw.cases[0]
    nodes = {n.source_id: n.coordinates for n in raw.system.nodes}
    fy, mz = 0.0, 0.0
    for d in raw.dof_map.entries:
        v = data.applied_loads[d.index]
        x, y, _ = nodes[d.node_id]
        if d.dof == "UX":
            mz -= y * v
        elif d.dof == "UY":
            fy += v
            mz += x * v
        elif d.dof == "RZ":
            mz += v
    assert fy == pytest.approx(-330, abs=1e-9)
    assert mz == pytest.approx(-195, abs=1e-9)
    member = raw.members[0].cases[0]
    assert member.local_displacements[4] - member.local_displacements[1] == pytest.approx(
        -30 / (8 * 200e9 * 1e-5), rel=3e-11
    )


def test_coherent_doubled_system_and_member_fields_cannot_certify_wrong_model():
    request, raw, _ = run(parallel(mode="plane-strain"))
    data = raw.model_dump(mode="json")
    data["system"]["stiffness"]["data"] = [2 * v for v in data["system"]["stiffness"]["data"]]
    for case in data["cases"]:
        for label in ("applied_loads", "reactions"):
            case[label] = [2 * v for v in case[label]]
        case["measurements"]["discrete_strain_energy"] *= 2
    for member in data["members"]:
        member["axial_rigidity"] *= 2
        member["bending_rigidity"] *= 2
        member["original_stiffness"] = [
            [2 * v for v in row] for row in member["original_stiffness"]
        ]
        for case in member["cases"]:
            for label in ("end_actions", "consistent_loads", "effective_loads", "distributed"):
                case[label] = [2 * v for v in case[label]]
            for sample in case["samples"]:
                for label in ("axial_force", "shear_force", "bending_moment"):
                    sample[label] *= 2
    for element in data["plane_elements"]:
        for point in element["points"]:
            point["stress"] = [2 * v for v in point["stress"]]
            point["sigma_zz"] *= 2
    checked = check_plane(request, PlaneSolveResult.model_validate(data), MIXED)
    assert checked.quality.status == "failed"
    assert {m.name for m in checked.quality.metrics if m.status == "failed"} >= {
        "mixed_member_EA",
        "plane_stiffness",
        "plane_consistent_rhs",
        "plane_point_stress",
    }


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_later_good_member_cannot_overwrite_an_earlier_stiffness_error(kind):
    value = parallel(kind=kind)
    value["model"]["elements"].append(
        dict(id="z-member", kind=kind, section_id="member-section", node_ids=["n:0:1", "n:1:1"])
    )
    value["model"]["loads"].append(
        dict(
            id="upper-member-tip",
            kind="nodal",
            pattern_id="p",
            target_id="n:1:1",
            force=[12, 0, 0],
            moment=[0, 0, 0],
        )
    )
    if kind == "frame2d":
        value["model"]["supports"].extend(
            [dict(node_id=n, fixed_dofs=["RZ"]) for n in ("n:0:1", "n:1:1")]
        )
    request, raw, checked = run(value)
    assert checked.quality.status == "passed"
    assert [m.entity_id for m in raw.members] == ["member", "z-member"]
    data = raw.model_dump(mode="json")
    data["members"][0]["original_stiffness"][0][0] *= 2
    report = check_plane(request, PlaneSolveResult.model_validate(data), MIXED)
    assert report.quality.status == "failed"
    assert (
        next(
            m for m in report.quality.metrics if m.name == "mixed_member_original_stiffness"
        ).status
        == "failed"
    )


@pytest.mark.parametrize("E", [1e100, 1e200])
def test_dimensionless_mixed_stiffness_scaling_avoids_intermediate_diagonal_overflow(E):
    value = parallel()
    value["model"]["materials"][0]["E"] = E
    _, raw, checked = run(value)
    assert checked.quality.status == "passed", [
        m for m in checked.quality.metrics if m.status != "passed"
    ]
    assert raw.members[0].cases[0].samples[-1].axial_force == pytest.approx(12, rel=3e-11)
