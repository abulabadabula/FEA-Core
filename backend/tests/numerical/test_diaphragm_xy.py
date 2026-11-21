"""Independent two-column references and source-coordinate XY diaphragm kinematics."""

import copy
import json
from uuid import UUID

import numpy as np
import pytest
from scipy.sparse import diags

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.diaphragm_results import DiaphragmSolveRequest, DiaphragmSolveResult
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.diaphragm import check_diaphragm
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.diaphragm import solve_diaphragm
from fea_backend.solvers.native.diaphragm_transform import transform_square


def columns(dx=2, dy=2):
    return dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id="a0", coordinates=[0, 0, 0]),
            dict(id="r", coordinates=[0, 1, 0]),
            dict(id="a1", coordinates=[dx, dy, 0]),
            dict(id="s", coordinates=[dx, dy + 1, 0]),
        ],
        materials=[dict(id="m", E=1000)],
        sections=[dict(id="sec", kind="frame2d", material_id="m", A=1, Iz=1)],
        elements=[
            dict(id="e0", kind="frame2d", node_ids=["a0", "r"], section_id="sec"),
            dict(id="e1", kind="frame2d", node_ids=["a1", "s"], section_id="sec"),
        ],
        supports=[
            dict(node_id="a0", fixed_dofs=["UX", "UY", "RZ"]),
            dict(node_id="a1", fixed_dofs=["UX", "UY", "RZ"]),
        ],
        constraints=[
            dict(
                id="floor",
                kind="Diaphragm",
                node_ids=["r", "s"],
                dofs=["UX", "UY"],
                diaphragm=dict(plane="XY", reference_node_id="r"),
            )
        ],
        load_patterns=[dict(id="p", name="moment", self_weight_multiplier=0)],
        loads=[
            dict(
                id="f",
                kind="nodal",
                pattern_id="p",
                target_id="r",
                force=[0, 0, 0],
                moment=[0, 0, 100],
            )
        ],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )


def request(value=None, compiler=None, **settings):
    return DiaphragmSolveRequest.model_validate(
        dict(
            model=value or columns(),
            revision_id=str(UUID(int=2210)),
            compiler=compiler or dict(constraint_policy="diaphragm_xy_2d_offline"),
            **settings,
        )
    )


def index(raw, node, axis):
    return next(d.index for d in raw.dof_map.entries if (d.node_id, d.dof) == (node, axis))


def checked(req):
    before = req.model.model_dump_json()
    raw = solve_diaphragm(req)
    quality = check_diaphragm(req, raw).quality
    assert quality.status == "passed", [
        (m.name, m.error, m.failure_limit) for m in quality.metrics if m.status != "passed"
    ]
    assert not raw.publication_ready and not raw.quality_certified
    assert req.model.model_dump_json() == before
    return raw


@pytest.mark.parametrize(
    "dy,theta,ux,uy", [(2, 1 / 180, 0, -1 / 180), (0, 1 / 36, -1 / 90, -1 / 36)]
)
def test_hand_condensed_columns_rotation_produces_eccentric_translations(dy, theta, ux, uy):
    raw = checked(request(columns(dy=dy)))
    case = raw.cases[0]
    for node, axis, expected in (
        ("r", "UX", ux),
        ("r", "UY", uy),
        ("r", "RZ", theta),
        ("s", "UX", ux - dy * theta),
        ("s", "UY", uy + 2 * theta),
        ("s", "RZ", 1 / 60),
    ):
        assert case.displacements[index(raw, node, axis)] == pytest.approx(
            expected, rel=1e-11, abs=1e-12
        )
    assert case.displacements[index(raw, "s", "RZ")] != pytest.approx(theta)
    if dy == 2:
        assert case.equation_multipliers == pytest.approx((-100 / 3, 50 / 9))
        assert case.constraint_forces[index(raw, "r", "RZ")] == pytest.approx(-700 / 9)
    assert raw.factorizations == 1


def test_nonzero_reference_rotation_and_physical_moment_recovery():
    value = columns()
    value["supports"].append(dict(node_id="r", fixed_dofs=["RZ"]))
    raw = checked(
        request(
            value,
            compiler=dict(
                constraint_policy="diaphragm_xy_2d_offline",
                prescribed_displacements=[dict(node_id="r", dof="RZ", value=0.01)],
            ),
        )
    )
    case = raw.cases[0]
    assert case.displacements[index(raw, "s", "UX")] == pytest.approx(-0.02)
    assert case.displacements[index(raw, "s", "UY")] == pytest.approx(0.01)
    assert case.support_reactions[index(raw, "r", "RZ")] == pytest.approx(80)
    assert case.constraint_forces[index(raw, "r", "RZ")] == pytest.approx(-140)


def test_slave_settlement_rhs_is_affine_for_each_case_and_one_factorization():
    value = columns()
    value["supports"].append(dict(node_id="s", fixed_dofs=["UY"]))
    value["load_cases"].append(
        dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    raw = checked(
        request(
            value,
            compiler=dict(
                constraint_policy="diaphragm_xy_2d_offline",
                prescribed_displacements=[dict(node_id="s", dof="UY", value=0.02)],
            ),
        )
    )
    cases = {c.case_id: c for c in raw.cases}
    for name, moment in (("c", 100), ("reverse", -50)):
        theta = (moment + 40) / 20000
        assert cases[name].displacements[index(raw, "r", "RZ")] == pytest.approx(theta)
        assert cases[name].displacements[index(raw, "s", "UY")] == 0.02
    assert cases["c"].support_reactions[index(raw, "s", "UY")] == pytest.approx(26)
    assert cases["c"].equation_multipliers == pytest.approx((-42, -6))
    assert raw.factorizations == 1


def test_supports_at_two_translations_determine_rotation_without_becoming_equal():
    value = columns()
    value["supports"] += [dict(node_id=n, fixed_dofs=["UX"]) for n in ("r", "s")]
    raw = checked(
        request(
            value,
            compiler=dict(
                constraint_policy="diaphragm_xy_2d_offline",
                prescribed_displacements=[dict(node_id="s", dof="UX", value=0.01)],
            ),
        )
    )
    case = raw.cases[0]
    assert case.displacements[index(raw, "r", "RZ")] == pytest.approx(-0.005)
    assert case.support_reactions[index(raw, "r", "UX")] == pytest.approx(-95)
    assert case.support_reactions[index(raw, "s", "UX")] == pytest.approx(95)


def test_fully_prescribed_affine_system_needs_no_factorization():
    value = columns()
    value["supports"] += [
        dict(node_id="r", fixed_dofs=["UX", "UY", "RZ"]),
        dict(node_id="s", fixed_dofs=["RZ"]),
    ]
    raw = checked(
        request(
            value,
            compiler=dict(
                constraint_policy="diaphragm_xy_2d_offline",
                prescribed_displacements=[
                    dict(node_id="r", dof="UX", value=0.005),
                    dict(node_id="r", dof="UY", value=0.02),
                    dict(node_id="r", dof="RZ", value=0.01),
                ],
            ),
        )
    )
    assert raw.factorizations == 0 and raw.reduced_stiffness is None
    assert raw.cases[0].displacements[index(raw, "s", "UX")] == pytest.approx(-0.015)
    assert raw.cases[0].displacements[index(raw, "s", "UY")] == pytest.approx(0.04)


def test_mass_congruence_retains_offset_rotation_coupling():
    raw = checked(request())
    masses = np.zeros(len(raw.dof_map.entries))
    for node, mass in (("r", 2), ("s", 3)):
        for axis in ("UX", "UY"):
            masses[index(raw, node, axis)] = mass
    actual = transform_square(diags(masses), raw.reduction).toarray()
    assert actual[:3, :3] == pytest.approx(np.array([[5, 0, -6], [0, 5, 6], [-6, 6, 24]]))
    with pytest.raises(BackendError, match="square"):
        transform_square(np.eye(2), raw.reduction)


@pytest.mark.parametrize(
    "damage,expected",
    [
        ("reference", "DIAPHRAGM_REFERENCE_REQUIRED"),
        ("outside", "MPC_INVALID_EQUATION"),
        ("duplicate-node", "MPC_INVALID_EQUATION"),
        ("dofs", "UNSUPPORTED_FEATURE"),
        ("duplicate-dof", "MPC_DUPLICATE_DOF"),
        ("duplicate", "MPC_DUPLICATE_EQUATION"),
        ("overlap", "MPC_OVERLAPPING_GROUP"),
        ("body", "UNSUPPORTED_FEATURE"),
        ("equal", "UNSUPPORTED_FEATURE"),
        ("redundant", "MPC_REDUNDANT_SUPPORT"),
        ("conflict", "MPC_PRESCRIBED_CONFLICT"),
        ("inactive", "MPC_INACTIVE_DOF"),
    ],
)
def test_invalid_constraints_or_supports_fail_without_dropping_rows(damage, expected):
    value = columns()
    settings = dict(constraint_policy="diaphragm_xy_2d_offline")
    constraint = value["constraints"][0]
    if damage == "reference":
        del constraint["diaphragm"]
    elif damage == "outside":
        constraint["diaphragm"]["reference_node_id"] = "a0"
    elif damage == "duplicate-node":
        constraint["node_ids"] = ["r", "r"]
    elif damage == "dofs":
        constraint["dofs"] = ["UX", "UY", "RZ"]
    elif damage == "duplicate-dof":
        constraint["dofs"] = ["UX", "UY", "UX"]
    elif damage in {"duplicate", "overlap"}:
        extra = copy.deepcopy(constraint)
        extra["id"] = "second"
        if damage == "overlap":
            extra["diaphragm"]["reference_node_id"] = "s"
        value["constraints"].append(extra)
    elif damage in {"body", "equal"}:
        constraint["kind"] = "Body" if damage == "body" else "Equal"
        del constraint["diaphragm"]
    elif damage in {"redundant", "conflict"}:
        value["supports"] += [
            dict(node_id="r", fixed_dofs=["UX", "RZ"]),
            dict(node_id="s", fixed_dofs=["UX"]),
        ]
        if damage == "conflict":
            settings["prescribed_displacements"] = [dict(node_id="r", dof="RZ", value=0.01)]
    else:
        for element in value["elements"]:
            element["kind"] = "truss2d"
        value["sections"][0] = dict(id="sec", kind="truss2d", material_id="m", A=1)
        for support in value["supports"]:
            support["fixed_dofs"] = ["UX", "UY"]
        value["loads"][0]["moment"] = [0, 0, 0]
    req = request(value, compiler=settings)
    compiled = compile_model(
        req.model,
        CompileRequest(
            revision_id=req.revision_id,
            revision_hash=content_hash(req.model),
            settings=req.compiler,
        ),
    )
    assert compiled.model is None
    assert expected in {i.code for i in compiled.report.issues}


def test_non_coplanar_xy_is_rejected_before_unavailable_3d_solver():
    from fea_backend.solvers.pynite_adapter.verification import benchmark_model

    value = benchmark_model()
    a, b = value["nodes"][:2]
    b["coordinates"][2] = a["coordinates"][2] + 1
    value["constraints"] = [
        dict(
            id="floor",
            kind="Diaphragm",
            node_ids=[a["id"], b["id"]],
            dofs=["UX", "UY"],
            diaphragm=dict(plane="XY", reference_node_id=a["id"]),
        )
    ]
    req = request(value)
    result = compile_model(
        req.model,
        CompileRequest(
            revision_id=req.revision_id,
            revision_hash=content_hash(req.model),
            settings=req.compiler,
        ),
    )
    assert result.model is None and "DIAPHRAGM_NOT_COPLANAR" in {
        i.code for i in result.report.issues
    }


def test_in_plane_rotation_and_large_translation_preserve_solution():
    value = columns()
    angle = 0.37
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    for node in value["nodes"]:
        node["coordinates"] = list(
            rotation @ np.asarray(node["coordinates"][:2]) + np.array([1e4, -2e4])
        ) + [0]
    raw = checked(request(value))
    case = raw.cases[0]
    for node, vector in (("r", [0, -1 / 180]), ("s", [-1 / 90, 1 / 180])):
        actual = [case.displacements[index(raw, node, axis)] for axis in ("UX", "UY")]
        assert actual == pytest.approx(rotation @ vector, rel=2e-10, abs=1e-12)
    assert case.displacements[index(raw, "r", "RZ")] == pytest.approx(1 / 180, rel=2e-10)


@pytest.mark.parametrize(
    "field",
    [
        "displacements",
        "reduced_displacements",
        "applied_loads",
        "support_reactions",
        "constraint_forces",
        "equation_multipliers",
        "stiffness",
        "reduced_stiffness",
    ],
)
def test_independent_checker_rejects_forged_original_data(field):
    req = request()
    raw = checked(req).model_dump(mode="json")
    if field in {"stiffness", "reduced_stiffness"}:
        raw[field]["data"][0] += 10
    else:
        raw["cases"][0][field][0] += 10
    assert check_diaphragm(req, DiaphragmSolveResult.model_validate(raw)).quality.status == "failed"


@pytest.mark.parametrize(
    "field",
    [
        "original_stiffness",
        "axial_rigidity",
        "consistent_loads",
        "effective_loads",
        "distributed",
        "samples",
    ],
)
def test_reported_member_inputs_cannot_bypass_independent_checks(field):
    req = request()
    raw = checked(req).model_dump(mode="json")
    member = raw["members"][0]
    if field == "axial_rigidity":
        member[field] *= 2
    elif field == "original_stiffness":
        member[field][0][0] += 10
    elif field == "samples":
        member["cases"][0]["samples"][0]["axial_force"] += 10
    else:
        member["cases"][0][field][0] += 10
    try:
        quality = check_diaphragm(req, DiaphragmSolveResult.model_validate(raw)).quality
    except BackendError:
        return
    assert quality.status == "failed"


@pytest.mark.parametrize(
    "field", ["request_hash", "compiled_hash", "implementation_hash", "reduction"]
)
def test_frozen_request_and_geometry_mapping_are_bound(field):
    req = request()
    raw = checked(req).model_dump(mode="json")
    if field == "reduction":
        raw[field]["equations"][0]["rotation_coefficient"] += 1
    else:
        raw[field] = "sha256:" + "0" * 64
    with pytest.raises(BackendError, match="frozen"):
        check_diaphragm(req, DiaphragmSolveResult.model_validate(raw))


@pytest.mark.parametrize("engine", ["native", "equal", "plane", "pynite", "kernel"])
def test_production_and_plain_kernel_cannot_ignore_diaphragm(engine):
    req = request()
    model = compile_model(
        req.model,
        CompileRequest(
            revision_id=req.revision_id,
            revision_hash=content_hash(req.model),
            settings=req.compiler,
        ),
    ).model
    assert model is not None
    if engine == "kernel":
        from fea_backend.solvers.native.kernel import solve

        with pytest.raises(BackendError) as caught:
            solve(model)
        assert caught.value.code == "DIAPHRAGM_OFFLINE_ONLY"
        return
    from fea_backend.solvers.native.adapter import NativeAdapter
    from fea_backend.solvers.native.equal_adapter import NativeEqualAdapter
    from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
    from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter

    adapter = {
        "native": NativeAdapter,
        "equal": NativeEqualAdapter,
        "plane": NativePlaneAdapter,
        "pynite": PyniteAdapter,
    }[engine]()
    assert "DIAPHRAGM_OFFLINE_ONLY" in {i.code for i in adapter.validate(model, ())}


def test_cli_capabilities_real_solve_check_and_strict_json(tmp_path, capsys):
    from fea_backend.cli import main

    assert main(["diaphragm-capabilities"]) == 0
    assert not json.loads(capsys.readouterr().out)["production_enabled"]
    path = tmp_path / "request.json"
    path.write_text(request().model_dump_json(), encoding="utf-8")
    assert main(["diaphragm-solve", str(path)]) == 0
    raw_path = tmp_path / "raw.json"
    raw_path.write_text(capsys.readouterr().out, encoding="utf-8")
    assert main(["diaphragm-check", str(path), "--result", str(raw_path)]) == 0
    assert json.loads(capsys.readouterr().out)["quality"]["status"] == "passed"
    path.write_text('{"model":{},"model":{}}', encoding="utf-8")
    assert main(["diaphragm-solve", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "DUPLICATE_JSON_KEY"


def test_transformed_mechanism_is_not_repaired():
    value = columns()
    value["supports"] = []
    with pytest.raises(BackendError) as caught:
        solve_diaphragm(request(value))
    assert caught.value.code in {"NUMERICAL_INSTABILITY", "NUMERICAL_ILL_CONDITIONED"}


def test_disjoint_groups_keep_independent_rotation_and_one_factorization():
    value = columns()
    other = columns(dy=0)
    for node in other["nodes"]:
        node["id"] = "g2:" + node["id"]
        node["coordinates"][0] += 10
    for element in other["elements"]:
        element["id"] = "g2:" + element["id"]
        element["node_ids"] = ["g2:" + n for n in element["node_ids"]]
    for support in other["supports"]:
        support["node_id"] = "g2:" + support["node_id"]
    for constraint in other["constraints"]:
        constraint["id"] = "g2:" + constraint["id"]
        constraint["node_ids"] = ["g2:" + n for n in constraint["node_ids"]]
        constraint["diaphragm"]["reference_node_id"] = "g2:r"
    for load in other["loads"]:
        load["id"] = "g2:" + load["id"]
        load["target_id"] = "g2:" + load["target_id"]
    for name in ("nodes", "elements", "supports", "constraints", "loads"):
        value[name] += other[name]
    raw = checked(request(value))
    assert len(raw.reduction.groups) == 2 and raw.factorizations == 1
    assert raw.cases[0].displacements[index(raw, "r", "RZ")] == pytest.approx(1 / 180)
    assert raw.cases[0].displacements[index(raw, "g2:r", "RZ")] == pytest.approx(1 / 36)


def test_released_member_rotation_recovers_independently_of_fixed_slave_node():
    value = columns()
    value["elements"][1]["releases_j"] = ["RZ"]
    value["supports"].append(dict(node_id="s", fixed_dofs=["RZ"]))
    raw = checked(request(value))
    member = next(m for m in raw.members if m.entity_id == "e1").cases[0]
    assert raw.cases[0].displacements[index(raw, "s", "RZ")] == 0
    assert member.local_displacements[5] == pytest.approx(1 / 60)
    assert member.end_actions[5] == pytest.approx(0, abs=1e-10)


def test_mixed_frame_truss_diaphragm_does_not_invent_slave_rotation():
    value = columns()
    value["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
    value["elements"][1].update(kind="truss2d", section_id="truss")
    value["supports"][1]["fixed_dofs"] = ["UX", "UY"]
    raw = checked(request(value))
    case = raw.cases[0]
    for node, axis, expected in (
        ("r", "RZ", 1 / 30),
        ("r", "UX", -1 / 60),
        ("r", "UY", -1 / 30),
        ("s", "UX", -1 / 12),
        ("s", "UY", 1 / 30),
    ):
        assert case.displacements[index(raw, node, axis)] == pytest.approx(expected, rel=1e-11)
    assert not any(d.node_id == "s" and d.dof == "RZ" for d in raw.dof_map.entries)
    assert case.equation_multipliers == pytest.approx((0, 100 / 3), abs=1e-10)
