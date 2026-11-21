"""Independent axial/EB references, affine offsets and explicit MPC failure modes."""

import copy
from uuid import UUID

import numpy as np
import pytest
from scipy.sparse import diags

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.equal_results import EqualSolveRequest, EqualSolveResult
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.equal import check_equal
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.equal import solve_equal
from fea_backend.solvers.native.equal_transform import transform_square


def bars(count=2):
    value = dict(
        schema_version="fea-model/1.0",
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[],
        materials=[dict(id="m", E=1000)],
        sections=[],
        elements=[],
        supports=[],
        constraints=[],
        load_patterns=[dict(id="p", name="axial", self_weight_multiplier=0)],
        loads=[],
        load_cases=[dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])],
    )
    for i in range(count):
        a, b = f"a{i}", f"b{i}"
        value["nodes"].extend(
            [dict(id=a, coordinates=[0, i, 0]), dict(id=b, coordinates=[1, i, 0])]
        )
        value["sections"].append(dict(id=f"s{i}", kind="truss2d", material_id="m", A=i + 1))
        value["elements"].append(
            dict(id=f"e{i}", kind="truss2d", node_ids=[a, b], section_id=f"s{i}")
        )
        value["supports"].extend(
            [dict(node_id=a, fixed_dofs=["UX", "UY"]), dict(node_id=b, fixed_dofs=["UY"])]
        )
        if i:
            value["constraints"].append(
                dict(id=f"tie{i}", kind="Equal", node_ids=[f"b{i - 1}", b], dofs=["UX"])
            )
    value["loads"] = [
        dict(
            id="f",
            kind="nodal",
            pattern_id="p",
            target_id="b0",
            force=[300, 0, 0],
            moment=[0, 0, 0],
        )
    ]
    return value


def request(value=None, compiler=None, **settings):
    return EqualSolveRequest.model_validate(
        dict(
            model=value or bars(),
            revision_id=str(UUID(int=220)),
            compiler=compiler or dict(constraint_policy="equal_2d_offline"),
            **settings,
        )
    )


def dof(result, node, axis="UX"):
    return next(d.index for d in result.dof_map.entries if (d.node_id, d.dof) == (node, axis))


def checked(req):
    before = req.model.model_dump_json()
    raw = solve_equal(req)
    quality = check_equal(req, raw).quality
    assert quality.status == "passed", [
        (m.name, m.error, m.failure_limit) for m in quality.metrics if m.status != "passed"
    ]
    assert req.model.model_dump_json() == before
    assert not raw.quality_certified and not raw.publication_ready
    return raw


def test_two_bar_load_sharing_constraint_actions_and_reactive_couple():
    raw = checked(request())
    c = raw.cases[0]
    assert c.displacements[dof(raw, "b0")] == pytest.approx(0.1)
    assert c.displacements[dof(raw, "b1")] == pytest.approx(0.1)
    assert c.support_reactions[dof(raw, "a0")] == pytest.approx(-100)
    assert c.support_reactions[dof(raw, "a1")] == pytest.approx(-200)
    assert c.constraint_forces[dof(raw, "b0")] == pytest.approx(-200)
    assert c.constraint_forces[dof(raw, "b1")] == pytest.approx(200)
    assert c.equation_multipliers == pytest.approx((200,))
    assert raw.factorizations == 1
    # Noncoincident global UX equality can supply a couple; it is not a rigid link.
    assert c.constraint_forces[dof(raw, "b1")] * -1 == pytest.approx(-200)


def test_nonzero_u0_enters_rhs_for_every_case_and_one_factorization():
    value = bars()
    value["load_cases"].append(
        dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    req = request(
        value,
        compiler=dict(
            constraint_policy="equal_2d_offline",
            prescribed_displacements=[dict(node_id="a0", dof="UX", value=0.2)],
        ),
    )
    raw = checked(req)
    cases = {c.case_id: c for c in raw.cases}
    for name, force in (("c", 300), ("reverse", -150)):
        expected = (force + 1000 * 0.2) / 3000
        assert cases[name].displacements[dof(raw, "b0")] == pytest.approx(expected)
        assert cases[name].displacements[dof(raw, "b1")] == pytest.approx(expected)
        assert cases[name].displacements[dof(raw, "a0")] == 0.2
    assert raw.factorizations == 1
    assert cases["reverse"].displacements[dof(raw, "b0")] != pytest.approx(
        -0.5 * cases["c"].displacements[dof(raw, "b0")]
    )


def test_fully_prescribed_equal_class_has_no_reduced_dof_and_physical_reaction_only():
    value = bars()
    value["supports"][1]["fixed_dofs"].append("UX")
    raw = checked(
        request(
            value,
            compiler=dict(
                constraint_policy="equal_2d_offline",
                prescribed_displacements=[dict(node_id="b0", dof="UX", value=0.05)],
            ),
        )
    )
    c = raw.cases[0]
    assert raw.factorizations == 0 and raw.reduced_stiffness is None
    assert c.reduced_displacements == ()
    assert c.displacements[dof(raw, "b1")] == 0.05
    assert c.support_reactions[dof(raw, "b0")] == pytest.approx(-150)
    assert c.support_reactions[dof(raw, "b1")] == 0
    assert c.constraint_forces[dof(raw, "b0")] == pytest.approx(-100)
    assert c.constraint_forces[dof(raw, "b1")] == pytest.approx(100)


def test_constraint_can_stabilize_a_component_without_its_own_x_support():
    value = bars()
    for node in value["nodes"]:
        if node["id"] == "a1":
            node["coordinates"] = [2, 1, 0]
        if node["id"] == "b1":
            node["coordinates"] = [3, 1, 0]
    value["supports"][2]["fixed_dofs"] = ["UY"]
    value["constraints"][0]["node_ids"] = ["b0", "a1"]
    value["loads"][0]["target_id"] = "b1"
    raw = checked(request(value))
    assert raw.cases[0].displacements[dof(raw, "b0")] == pytest.approx(0.3)
    assert raw.cases[0].displacements[dof(raw, "a1")] == pytest.approx(0.3)
    assert raw.cases[0].displacements[dof(raw, "b1")] == pytest.approx(0.45)


def test_three_bar_chain_has_independent_unique_equation_actions():
    value = bars(3)
    value["loads"][0]["force"] = [600, 0, 0]
    raw = checked(request(value))
    assert raw.cases[0].equation_multipliers == pytest.approx((500, 300))
    assert all(
        raw.cases[0].displacements[dof(raw, f"b{i}")] == pytest.approx(0.1) for i in range(3)
    )


@pytest.mark.parametrize("hinge", [False, True])
def test_frame_equal_rotation_and_end_release_use_member_local_recovery(hinge):
    value = bars()
    for i in range(2):
        value["sections"][i].update(kind="frame2d", Iz=i + 1)
        value["elements"][i]["kind"] = "frame2d"
        value["supports"][2 * i]["fixed_dofs"].append("RZ")
        value["supports"][2 * i + 1]["fixed_dofs"] = []
    value["constraints"][0]["dofs"] = ["UY", "RZ"]
    value["loads"][0].update(force=[0, -900, 0], moment=[0, 0, 30 if hinge else 0])
    if hinge:
        value["elements"][1]["releases_j"] = ["RZ"]
    raw = checked(request(value))
    assert raw.cases[0].displacements[dof(raw, "b0", "UY")] == pytest.approx(
        -0.095 if hinge else -0.1
    )
    assert raw.cases[0].displacements[dof(raw, "b1", "RZ")] == pytest.approx(
        -0.135 if hinge else -0.15
    )
    if hinge:
        member = next(m for m in raw.members if m.entity_id == "e1")
        assert member.cases[0].end_actions[5] == pytest.approx(0, abs=1e-10)
        assert member.cases[0].local_displacements[5] == pytest.approx(-0.1425)


@pytest.mark.parametrize(
    "damage,code",
    [
        ("duplicate", "MPC_DUPLICATE_EQUATION"),
        ("reverse", "MPC_DUPLICATE_EQUATION"),
        ("cycle", "MPC_REDUNDANT_EQUATION"),
        ("inactive", "MPC_INACTIVE_DOF"),
        ("duplicate-dof", "MPC_DUPLICATE_DOF"),
        ("same-node", "MPC_INVALID_EQUATION"),
        ("empty-dof", "MPC_INVALID_EQUATION"),
        ("redundant-support", "MPC_REDUNDANT_SUPPORT"),
        ("conflict", "MPC_PRESCRIBED_CONFLICT"),
        ("diaphragm", "UNSUPPORTED_FEATURE"),
        ("body", "UNSUPPORTED_FEATURE"),
    ],
)
def test_invalid_constraints_are_rejected_without_dropping_equations(damage, code):
    value = bars(3)
    compiler = dict(constraint_policy="equal_2d_offline")
    if damage in {"duplicate", "reverse"}:
        extra = copy.deepcopy(value["constraints"][0])
        extra["id"] = "another"
        if damage == "reverse":
            extra["node_ids"].reverse()
        value["constraints"].append(extra)
    elif damage == "cycle":
        value["constraints"].append(
            dict(id="loop", kind="Equal", node_ids=["b0", "b2"], dofs=["UX"])
        )
    elif damage == "inactive":
        value["constraints"][0]["dofs"] = ["RZ"]
    elif damage == "duplicate-dof":
        value["constraints"][0]["dofs"] = ["UX", "UX"]
    elif damage == "same-node":
        value["constraints"][0]["node_ids"] = ["b0", "b0"]
    elif damage == "empty-dof":
        value["constraints"][0]["dofs"] = []
    elif damage in {"redundant-support", "conflict"}:
        value["supports"][1]["fixed_dofs"].append("UX")
        value["supports"][3]["fixed_dofs"].append("UX")
        if damage == "conflict":
            compiler["prescribed_displacements"] = [dict(node_id="b0", dof="UX", value=0.1)]
    else:
        value["constraints"][0]["kind"] = "Diaphragm" if damage == "diaphragm" else "Body"
    with pytest.raises(BackendError) as e:
        solve_equal(request(value, compiler=compiler))
    assert e.value.code == code


def test_transformed_mechanism_is_not_repaired_with_weak_stiffness():
    value = bars()
    for support in value["supports"]:
        support["fixed_dofs"] = ["UY"]
    with pytest.raises(BackendError) as e:
        solve_equal(request(value))
    assert e.value.code == "NUMERICAL_INSTABILITY"


def test_mass_congruence_uses_same_mapping_and_nonzero_offsets_do_not_change_mass():
    raw = checked(request())
    diagonal = np.ones(len(raw.dof_map.entries))
    diagonal[dof(raw, "b0")] = 2
    diagonal[dof(raw, "b1")] = 3
    reduced = transform_square(diags(diagonal), raw.reduction)
    assert reduced.shape == (1, 1) and reduced[0, 0] == 5
    with pytest.raises(BackendError):
        transform_square(diags([1.0, 2.0]), raw.reduction)


def test_default_compiler_rejects_mpc_and_legacy_serialization_omits_extensions():
    req = request()
    result = compile_model(
        req.model,
        CompileRequest(revision_id=req.revision_id, revision_hash=content_hash(req.model)),
    )
    assert result.model is None and any(
        i.code == "UNSUPPORTED_FEATURE" for i in result.report.issues
    )
    assert "constraint_policy" not in CompileSettings().model_dump(mode="json")


@pytest.mark.parametrize(
    "field",
    [
        "displacements",
        "applied_loads",
        "support_reactions",
        "constraint_forces",
        "equation_multipliers",
        "reduced_displacements",
    ],
)
def test_independent_checker_rejects_forged_vectors(field):
    req = request()
    raw = solve_equal(req)
    data = raw.model_dump(mode="json")
    slot = 0 if field in {"equation_multipliers", "reduced_displacements"} else dof(raw, "b0")
    data["cases"][0][field][slot] += 0.02
    forged = EqualSolveResult.model_validate(data)
    assert check_equal(req, forged).quality.status == "failed"


@pytest.mark.parametrize("field", ["stiffness", "reduced_stiffness"])
def test_independent_quadrature_rejects_forged_original_or_transformed_matrix(field):
    req = request()
    raw = solve_equal(req)
    data = raw.model_dump(mode="json")
    data[field]["data"][0] *= 1.1
    assert check_equal(req, EqualSolveResult.model_validate(data)).quality.status == "failed"


def test_request_mapping_and_determinism_are_frozen():
    req = request()
    first = checked(req)
    data = req.model.model_dump(mode="json")
    for name in ("nodes", "elements", "sections", "constraints"):
        data[name].reverse()
    second = solve_equal(request(data))
    assert first == second
    changed = request(data, member_stations=7)
    with pytest.raises(BackendError) as e:
        check_equal(changed, first)
    assert e.value.code == "EQUAL_RESULT_MISMATCH"


@pytest.mark.parametrize(
    "kind",
    [
        "unknown-case",
        "duplicate-case",
        "missing-policy",
        "missing-constraints",
        "combination",
        "budget",
    ],
)
def test_closed_or_incomplete_offline_requests_fail_before_solution(kind):
    value = bars()
    args = {}
    compiler = dict(constraint_policy="equal_2d_offline")
    expected = "UNSUPPORTED_FEATURE"
    if kind == "unknown-case":
        args["case_ids"] = ["missing"]
        expected = "REFERENCE_NOT_FOUND"
    elif kind == "duplicate-case":
        args["case_ids"] = ["c", "c"]
        expected = "INPUT_INVALID"
    elif kind == "missing-policy":
        compiler["constraint_policy"] = "reject"
        expected = "EQUAL_POLICY_REQUIRED"
    elif kind == "missing-constraints":
        value["constraints"] = []
    elif kind == "budget":
        compiler["topology_check_budget"] = 1
        expected = "MPC_RESOURCE_LIMIT"
    else:
        value["load_combinations"] = [
            dict(id="comb", kind="linear_add", cases=[dict(case_id="c", factor=1)])
        ]
    with pytest.raises(BackendError) as e:
        solve_equal(request(value, compiler=compiler, **args))
    assert e.value.code == expected


@pytest.mark.parametrize("adapter", ["native", "plane", "pynite"])
def test_production_adapters_and_legacy_kernel_cannot_silently_ignore_equal(adapter):
    from fea_backend.solvers.native.adapter import NativeAdapter
    from fea_backend.solvers.native.kernel import solve
    from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
    from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter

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
    selected = {"native": NativeAdapter, "plane": NativePlaneAdapter, "pynite": PyniteAdapter}[
        adapter
    ]()
    assert any(i.code == "EQUAL_OFFLINE_ONLY" for i in selected.validate(model, ()))
    with pytest.raises(BackendError) as e:
        solve(model, ("c",))
    assert e.value.code == "EQUAL_OFFLINE_ONLY"


def test_cli_scope_raw_check_and_invalid_input(tmp_path, capsys):
    import json

    from fea_backend.cli import main

    req = request()
    path = tmp_path / "request.json"
    path.write_text(req.model_dump_json(), encoding="utf-8")
    assert main(["equal-capabilities"]) == 0
    caps = json.loads(capsys.readouterr().out)
    assert not caps["production_enabled"] and caps["constraints"] == ["Equal"]
    assert main(["equal-solve", str(path)]) == 0
    data = capsys.readouterr().out
    rawpath = tmp_path / "raw.json"
    rawpath.write_text(data, encoding="utf-8")
    assert main(["equal-check", str(path), "--result", str(rawpath)]) == 0
    assert json.loads(capsys.readouterr().out)["quality"]["status"] == "passed"
    broken = json.loads(data)
    broken["cases"][0]["constraint_forces"][
        dof(EqualSolveResult.model_validate_json(data), "b0")
    ] += 1
    rawpath.write_text(json.dumps(broken), encoding="utf-8")
    assert main(["equal-check", str(path), "--result", str(rawpath)]) == 2
    assert json.loads(capsys.readouterr().out)["quality"]["status"] == "failed"
    path.write_text("{}", encoding="utf-8")
    assert main(["equal-solve", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "INPUT_SCHEMA_INVALID"


def test_reversed_equation_has_opposite_multiplier_and_identical_physical_actions():
    req = request()
    a = checked(req)
    value = bars()
    value["constraints"][0]["node_ids"].reverse()
    b = checked(request(value))
    assert b.cases[0].equation_multipliers == pytest.approx(
        tuple(-v for v in a.cases[0].equation_multipliers)
    )
    assert b.cases[0].constraint_forces == pytest.approx(a.cases[0].constraint_forces)
    assert b.cases[0].displacements == pytest.approx(a.cases[0].displacements)


@pytest.mark.parametrize("coordinate_system", ["global", "local"])
def test_uniform_axial_intensity_preserves_sum_and_independent_quadrature(coordinate_system):
    value = bars()
    value["loads"].append(
        dict(
            id="q",
            kind="uniform_frame",
            pattern_id="p",
            target_id="e1",
            coordinate_system=coordinate_system,
            value=[60, 0, 0],
        )
    )
    raw = checked(request(value))
    # Consistent load adds 30 N at the dependent tip, 30 N at its physical root.
    expected = (300 + 30) / 3000
    assert raw.cases[0].displacements[dof(raw, "b0")] == pytest.approx(expected)
    assert sum(raw.cases[0].support_reactions) == pytest.approx(-360)


@pytest.mark.parametrize(
    "property", ["rigidity", "local-stiffness", "consistent-load", "distributed"]
)
def test_member_metadata_and_load_forgeries_cannot_get_a_passed_check(property):
    req = request()
    raw = solve_equal(req)
    data = raw.model_dump(mode="json")
    member = data["members"][0]
    if property == "rigidity":
        member["axial_rigidity"] *= 1.1
    elif property == "local-stiffness":
        member["original_stiffness"][0][0] *= 1.1
    elif property == "consistent-load":
        member["cases"][0]["consistent_loads"][0] += 1
    else:
        member["cases"][0]["distributed"][0] += 1
    forged = EqualSolveResult.model_validate(data)
    if property == "rigidity":
        with pytest.raises(BackendError):
            check_equal(req, forged)
    else:
        assert check_equal(req, forged).quality.status == "failed"
