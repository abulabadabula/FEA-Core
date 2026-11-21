"""Independent two-column references and source-coordinate XY body kinematics."""

import copy
import json
from uuid import UUID

import numpy as np
import pytest
from scipy.sparse import diags

from fea_backend.domain.body_results import BodySolveRequest, BodySolveResult
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.body import check_body
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.body import solve_body
from fea_backend.solvers.native.body_transform import (
    recover_actions,
    transform_square,
    transformation,
)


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
                kind="Body",
                node_ids=["r", "s"],
                dofs=["UX", "UY", "RZ"],
                body=dict(reference_node_id="r"),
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
    return BodySolveRequest.model_validate(
        dict(
            model=value or columns(),
            revision_id=str(UUID(int=2210)),
            compiler=compiler or dict(constraint_policy="body_rigid_offline"),
            **settings,
        )
    )


def index(raw, node, axis):
    return next(d.index for d in raw.dof_map.entries if (d.node_id, d.dof) == (node, axis))


def checked(req):
    before = req.model.model_dump_json()
    raw = solve_body(req)
    quality = check_body(req, raw).quality
    assert quality.status == "passed", [
        (m.name, m.error, m.failure_limit) for m in quality.metrics if m.status != "passed"
    ]
    assert not raw.publication_ready and not raw.quality_certified
    assert req.model.model_dump_json() == before
    return raw


@pytest.mark.parametrize(
    "dy,theta,ux,uy", [(2, 1 / 280, 1 / 560, -1 / 280), (0, 1 / 40, -1 / 80, -1 / 40)]
)
def test_hand_condensed_rigid_columns_lock_slave_rotation(dy, theta, ux, uy):
    raw = checked(request(columns(dy=dy)))
    case = raw.cases[0]
    for node, axis, expected in (
        ("r", "UX", ux),
        ("r", "UY", uy),
        ("r", "RZ", theta),
        ("s", "UX", ux - dy * theta),
        ("s", "UY", uy + 2 * theta),
        ("s", "RZ", theta),
    ):
        assert case.displacements[index(raw, node, axis)] == pytest.approx(
            expected, rel=1e-11, abs=1e-13
        )
    if dy == 2:
        assert case.equation_multipliers == pytest.approx((-300 / 7, 25 / 7, -125 / 7))
        assert case.constraint_forces[index(raw, "r", "RZ")] == pytest.approx(-75)
        assert np.asarray(raw.reduced_stiffness.data).size > 0


def test_nonzero_rotation_recovery_keeps_physical_and_constraint_moments_separate():
    model = columns()
    model["supports"].append(dict(node_id="r", fixed_dofs=["RZ"]))
    raw = checked(
        request(
            model,
            compiler=dict(
                constraint_policy="body_rigid_offline",
                prescribed_displacements=[dict(node_id="r", dof="RZ", value=0.01)],
            ),
        )
    )
    c = raw.cases[0]
    assert c.displacements[index(raw, "s", "RZ")] == pytest.approx(0.01)
    assert c.support_reactions[index(raw, "r", "RZ")] == pytest.approx(180)
    assert c.constraint_forces[index(raw, "r", "RZ")] == pytest.approx(-210)


def test_slave_settlement_affine_rhs_and_shared_factorization():
    model = columns()
    model["supports"].append(dict(node_id="s", fixed_dofs=["UY"]))
    model["load_cases"].append(
        dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    raw = checked(
        request(
            model,
            compiler=dict(
                constraint_policy="body_rigid_offline",
                prescribed_displacements=[dict(node_id="s", dof="UY", value=0.02)],
            ),
        )
    )
    for c in raw.cases:
        theta = (100 if c.case_id == "c" else -50) + 40
        assert c.displacements[index(raw, "r", "RZ")] == pytest.approx(theta / 30000)
        assert c.displacements[index(raw, "s", "UY")] == 0.02
    c = next(c for c in raw.cases if c.case_id == "c")
    assert c.support_reactions[index(raw, "s", "UY")] == pytest.approx(92 / 3)
    assert raw.factorizations == 1


def test_full_rigid_body_prescribed_without_factorization():
    model = columns()
    model["supports"].append(dict(node_id="r", fixed_dofs=["UX", "UY", "RZ"]))
    raw = checked(
        request(
            model,
            compiler=dict(
                constraint_policy="body_rigid_offline",
                prescribed_displacements=[
                    dict(node_id="r", dof=d, value=v)
                    for d, v in (("UX", 0.005), ("UY", 0.02), ("RZ", 0.01))
                ],
            ),
        )
    )
    assert raw.factorizations == 0 and raw.reduced_stiffness is None
    assert raw.cases[0].displacements[index(raw, "s", "UX")] == pytest.approx(-0.015)
    assert raw.cases[0].displacements[index(raw, "s", "UY")] == pytest.approx(0.04)
    assert raw.cases[0].displacements[index(raw, "s", "RZ")] == pytest.approx(0.01)


def test_local_release_internal_rotation_remains_distinct_from_body_joint():
    model = columns()
    model["elements"][1]["releases_j"] = ["RZ"]
    raw = checked(request(model))
    c = raw.cases[0]
    m = next(m for m in raw.members if m.entity_id == "e1").cases[0]
    assert c.displacements[index(raw, "r", "RZ")] == pytest.approx(1 / 180)
    assert c.displacements[index(raw, "s", "RZ")] == pytest.approx(1 / 180)
    assert m.local_displacements[5] == pytest.approx(1 / 60)
    assert m.end_actions[5] == pytest.approx(0, abs=1e-10)


def test_body_mass_matrix_retains_rotary_inertia_and_arms():
    raw = checked(request())
    m = np.zeros(len(raw.dof_map.entries))
    for node, mass, inertia in (("r", 2, 5), ("s", 3, 7)):
        for axis in ("UX", "UY"):
            m[index(raw, node, axis)] = mass
        m[index(raw, node, "RZ")] = inertia
    assert transform_square(diags(m), raw.reduction).toarray() == pytest.approx(
        np.array([[5, 0, -6], [0, 5, 6], [-6, 6, 36]])
    )


@pytest.mark.parametrize(
    "damage,expected",
    [
        ("reference", "BODY_REFERENCE_REQUIRED"),
        ("outside", "MPC_INVALID_EQUATION"),
        ("duplicate-node", "MPC_INVALID_EQUATION"),
        ("duplicate-dof", "MPC_DUPLICATE_DOF"),
        ("partial", "UNSUPPORTED_FEATURE"),
        ("equal", "UNSUPPORTED_FEATURE"),
        ("diaphragm", "UNSUPPORTED_FEATURE"),
        ("duplicate", "MPC_DUPLICATE_EQUATION"),
        ("overlap", "MPC_OVERLAPPING_GROUP"),
        ("redundant", "MPC_REDUNDANT_SUPPORT"),
        ("conflict", "MPC_PRESCRIBED_CONFLICT"),
        ("inactive", "MPC_INACTIVE_DOF"),
    ],
)
def test_invalid_body_does_not_drop_equations(damage, expected):
    model = columns()
    c = model["constraints"][0]
    settings = dict(constraint_policy="body_rigid_offline")
    if damage == "reference":
        c.pop("body")
    elif damage == "outside":
        c["body"]["reference_node_id"] = "a0"
    elif damage == "duplicate-node":
        c["node_ids"].append("s")
    elif damage == "duplicate-dof":
        c["dofs"].append("UX")
    elif damage == "partial":
        c["dofs"] = ["UX", "UY"]
    elif damage in {"equal", "diaphragm"}:
        c.pop("body")
        c["kind"] = "Equal" if damage == "equal" else "Diaphragm"
    elif damage in {"duplicate", "overlap"}:
        duplicate = copy.deepcopy(c)
        duplicate["id"] = "other"
        if damage == "overlap":
            duplicate["body"]["reference_node_id"] = "s"
        model["constraints"].append(duplicate)
    elif damage in {"conflict", "redundant"}:
        model["supports"] += [dict(node_id=n, fixed_dofs=["RZ"]) for n in ("r", "s")]
        if damage == "conflict":
            settings["prescribed_displacements"] = [dict(node_id="s", dof="RZ", value=0.01)]
    elif damage == "inactive":
        model["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
        model["elements"][1].update(kind="truss2d", section_id="truss")
        model["supports"][1]["fixed_dofs"] = ["UX", "UY"]
    with pytest.raises(BackendError) as e:
        solve_body(request(model, compiler=settings))
    assert e.value.code == expected


def test_free_body_mechanism_is_not_repaired():
    model = columns()
    model["supports"] = []
    with pytest.raises(BackendError) as e:
        solve_body(request(model))
    assert e.value.code in {"NUMERICAL_INSTABILITY", "NUMERICAL_ILL_CONDITIONED"}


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
    assert check_body(req, BodySolveResult.model_validate(raw)).quality.status == "failed"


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
        quality = check_body(req, BodySolveResult.model_validate(raw)).quality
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
        raw[field]["equations"][0]["reference_terms"][0]["coefficient"] += 1
    else:
        raw[field] = "sha256:" + "0" * 64
    with pytest.raises(BackendError, match="frozen"):
        check_body(req, BodySolveResult.model_validate(raw))


@pytest.mark.parametrize("engine", ["native", "equal", "diaphragm", "plane", "pynite", "kernel"])
def test_production_and_plain_kernel_cannot_ignore_body(engine):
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
        assert caught.value.code == "BODY_OFFLINE_ONLY"
        return
    from fea_backend.solvers.native.adapter import NativeAdapter
    from fea_backend.solvers.native.diaphragm_adapter import NativeDiaphragmAdapter
    from fea_backend.solvers.native.equal_adapter import NativeEqualAdapter
    from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
    from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter

    adapter = {
        "native": NativeAdapter,
        "equal": NativeEqualAdapter,
        "diaphragm": NativeDiaphragmAdapter,
        "plane": NativePlaneAdapter,
        "pynite": PyniteAdapter,
    }[engine]()
    assert "UNSUPPORTED_FEATURE" in {i.code for i in adapter.validate(model, ())}


def spatial_source():
    from pathlib import Path

    model = json.loads(
        Path("examples/canonical/frame3d-cantilever.json").read_text(encoding="utf-8")
    )
    model["nodes"][1]["coordinates"] = [2, 3, 4]
    model["supports"] = []
    model["constraints"] = [
        dict(
            id="body",
            kind="Body",
            node_ids=["node:i", "node:j"],
            dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"],
            body=dict(reference_node_id="node:i"),
        )
    ]
    return model


def compiled_spatial(model=None, settings=None):
    from fea_backend.domain.compilation import CompileSettings
    from fea_backend.domain.models import CanonicalModel

    source = CanonicalModel.model_validate(model or spatial_source())
    result = compile_model(
        source,
        CompileRequest(
            revision_id=UUID(int=2220),
            revision_hash=content_hash(source),
            settings=CompileSettings.model_validate(
                settings or dict(constraint_policy="body_rigid_offline")
            ),
        ),
    )
    assert result.model is not None, result.report
    return result.model


@pytest.mark.parametrize("rotation", [(0.1, 0, 0), (0, 0.1, 0), (0, 0, 0.1), (0.1, 0.2, 0.3)])
def test_full_spatial_cross_product_and_rotation_lock(rotation):
    model = compiled_spatial()
    r = model.body_reduction
    t = transformation(r)
    reference = np.array([0.01, 0.02, 0.03, *rotation])
    q = np.array(
        [
            reference[j]
            for j, i in enumerate(r.groups[0].reference_indices)
            if i in r.representatives
        ]
    )
    # Representative order is original DOF order; all six reference DOFs are retained.
    assert r.representatives == r.groups[0].reference_indices
    u = t @ q + np.asarray(r.offsets)
    slave = next(n for n in r.groups[0].nodes if n.node_id == "node:j")
    assert u[list(slave.indices[:3])] == pytest.approx(
        reference[:3] + np.cross(rotation, [2, 3, 4])
    )
    assert u[list(slave.indices[3:])] == pytest.approx(rotation)
    assert len(r.equations) == 6 and len(model.dof_map.entries) == 12


def test_spatial_force_moment_duality_and_mass_energy():
    model = compiled_spatial()
    r = model.body_reduction
    t = transformation(r)
    g = r.groups[0]
    slave = next(n for n in g.nodes if n.node_id == "node:j")
    master = g.reference_indices
    f = np.array([7.0, 11.0, 13.0])
    moment = np.array([17.0, 19.0, 23.0])
    residual = np.zeros((12, 1))
    residual[list(slave.indices[:3]), 0] = f
    residual[list(slave.indices[3:]), 0] = moment
    residual[list(master[:3]), 0] = -f
    residual[list(master[3:]), 0] = -moment - np.cross([2, 3, 4], f)
    forces, supports, multipliers = recover_actions(r, residual, ())
    assert forces == pytest.approx(residual) and np.max(np.abs(supports)) == 0
    assert multipliers[:, 0] == pytest.approx(np.r_[f, moment])
    assert np.max(np.abs(t.T @ forces)) < 1e-12
    masses = np.arange(1.0, 13.0)
    q = np.array([0.01, 0.02, 0.03, 0.04, 0.05, 0.06])
    u = t @ q
    reduced = transform_square(diags(masses), r)
    assert q @ reduced @ q == pytest.approx(np.dot(masses * u, u))
    # Independent hand reference: unit slave translational masses create (r.r I-r r.T).
    masses = np.zeros(12)
    masses[list(slave.indices[:3])] = 1
    expected = np.array(
        [
            [1, 0, 0, 0, 4, -3],
            [0, 1, 0, -4, 0, 2],
            [0, 0, 1, 3, -2, 0],
            [0, -4, 3, 25, -6, -8],
            [4, 0, -2, -6, 20, -12],
            [-3, 2, 0, -8, -12, 13],
        ]
    )
    assert transform_square(diags(masses), r).toarray() == pytest.approx(expected)


def test_spatial_supported_nonzero_rotation_keeps_offsets_and_actual_reactions():
    model = spatial_source()
    model["supports"] = [dict(node_id="node:i", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])]
    settings = dict(
        constraint_policy="body_rigid_offline",
        prescribed_displacements=[dict(node_id="node:i", dof="RY", value=0.01)],
    )
    compiled = compiled_spatial(model, settings)
    r = compiled.body_reduction
    assert not r.representatives
    slave = next(n for n in r.groups[0].nodes if n.node_id == "node:j")
    assert np.asarray(r.offsets)[list(slave.indices)] == pytest.approx([0.04, 0, -0.02, 0, 0.01, 0])
    residual = np.zeros((12, 1))
    residual[list(slave.indices[:3]), 0] = [7, 11, 13]
    forces, supports, _ = recover_actions(r, residual, compiled.dof_map.constrained_indices)
    master = r.groups[0].reference_indices
    assert supports[list(master[:3]), 0] == pytest.approx([7, 11, 13])
    assert supports[list(master[3:]), 0] == pytest.approx(np.cross([2, 3, 4], [7, 11, 13]))
    assert supports + forces == pytest.approx(residual)
    with pytest.raises(BackendError) as e:
        solve_body(request(model))
    assert e.value.code == "BODY_SPATIAL_SOLVE_UNAVAILABLE"


def test_cli_bounded_body_scope_solve_and_check(tmp_path, capsys):
    from fea_backend.cli import main

    assert main(["body-capabilities"]) == 0
    caps = json.loads(capsys.readouterr().out)
    assert caps["compilation_dimensions"] == [2, 3] and caps["solve_dimensions"] == [2]
    assert not caps["production_enabled"] and not caps["pynite_enabled"]
    path = tmp_path / "request.json"
    path.write_text(request().model_dump_json(), encoding="utf-8")
    assert main(["body-solve", str(path)]) == 0
    raw = tmp_path / "raw.json"
    raw.write_text(capsys.readouterr().out, encoding="utf-8")
    assert main(["body-check", str(path), "--result", str(raw)]) == 0
    assert json.loads(capsys.readouterr().out)["quality"]["status"] == "passed"
    path.write_text('{"model":{},"model":{}}', encoding="utf-8")
    assert main(["body-solve", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "DUPLICATE_JSON_KEY"


@pytest.mark.parametrize(
    "kind,theta,slave_y",
    [
        ("uniform-local", 19 / 5600, 1 / 1120),
        ("uniform-global", 19 / 5600, 1 / 1120),
        ("self-weight", 1 / 280, -1 / 700),
    ],
)
def test_uniform_load_and_density_rhs_independently(kind, theta, slave_y):
    model = columns()
    if kind == "self-weight":
        model["materials"][0]["mass_density"] = 1
        model["gravity"] = [0, -10, 0]
        model["load_patterns"][0]["self_weight_multiplier"] = 1
    else:
        model["loads"].append(
            dict(
                id="udl",
                kind="uniform_frame",
                pattern_id="p",
                target_id="e1",
                coordinate_system=kind.split("-")[1],
                value=[-10, 0, 0] if kind == "uniform-local" else [0, -10, 0],
            )
        )
    raw = checked(request(model))
    c = raw.cases[0]
    assert c.displacements[index(raw, "r", "RZ")] == pytest.approx(theta, rel=1e-11)
    assert c.displacements[index(raw, "s", "UX")] == pytest.approx(-1.5 * theta, rel=1e-11)
    assert c.displacements[index(raw, "s", "UY")] == pytest.approx(slave_y, rel=1e-11)


def test_disjoint_body_groups_have_separate_rotations():
    model = columns()
    other = columns(dy=0)
    for node in other["nodes"]:
        node["id"] = "other:" + node["id"]
        node["coordinates"][0] += 10
    for e in other["elements"]:
        e["id"] = "other:" + e["id"]
        e["node_ids"] = ["other:" + n for n in e["node_ids"]]
    for v in other["supports"]:
        v["node_id"] = "other:" + v["node_id"]
    for c in other["constraints"]:
        c["id"] = "other:" + c["id"]
        c["node_ids"] = ["other:" + n for n in c["node_ids"]]
        c["body"]["reference_node_id"] = "other:r"
    for load in other["loads"]:
        load["id"] = "other:" + load["id"]
        load["target_id"] = "other:" + load["target_id"]
    for name in ("nodes", "elements", "supports", "constraints", "loads"):
        model[name] += other[name]
    raw = checked(request(model))
    c = raw.cases[0]
    assert c.displacements[index(raw, "r", "RZ")] == pytest.approx(1 / 280)
    assert c.displacements[index(raw, "other:r", "RZ")] == pytest.approx(1 / 40)
    assert raw.factorizations == 1


def test_original_truss_dofs_outside_body_remain_independent():
    model = columns()
    model["nodes"] += [dict(id="t0", coordinates=[10, 0, 0]), dict(id="t1", coordinates=[10, 1, 0])]
    model["sections"].append(dict(id="truss", kind="truss2d", material_id="m", A=1))
    model["elements"].append(
        dict(id="e2", kind="truss2d", node_ids=["t0", "t1"], section_id="truss")
    )
    model["supports"] += [
        dict(node_id="t0", fixed_dofs=["UX", "UY"]),
        dict(node_id="t1", fixed_dofs=["UX"]),
    ]
    model["loads"].append(
        dict(
            id="f2",
            kind="nodal",
            pattern_id="p",
            target_id="t1",
            force=[0, 20, 0],
            moment=[0, 0, 0],
        )
    )
    raw = checked(request(model))
    assert raw.cases[0].displacements[index(raw, "t1", "UY")] == pytest.approx(0.02)
    assert not any(d.node_id == "t1" and d.dof == "RZ" for d in raw.dof_map.entries)


def test_coincident_body_is_a_rotational_weld_without_snapping():
    model = columns(dx=0, dy=0)
    raw = checked(request(model))
    c = raw.cases[0]
    assert c.displacements[index(raw, "s", "RZ")] == pytest.approx(0.05)
    assert c.displacements[index(raw, "s", "UX")] == pytest.approx(-0.025)
    assert raw.reduction.groups[0].length_scale == 1


@pytest.mark.parametrize(
    "damage,code",
    [
        ("policy", "BODY_POLICY_REQUIRED"),
        ("budget", "MPC_RESOURCE_LIMIT"),
        ("cases", "MPC_RESOURCE_LIMIT"),
        ("combination", "UNSUPPORTED_FEATURE"),
    ],
)
def test_body_scope_and_work_budget_are_closed(damage, code):
    model = columns()
    settings = dict(constraint_policy="body_rigid_offline")
    if damage == "policy":
        settings["constraint_policy"] = "reject"
    elif damage == "budget":
        settings["topology_check_budget"] = 1
    elif damage == "cases":
        model["load_cases"] += [
            dict(
                id="extra" + str(i), kind="linear_static", patterns=[dict(pattern_id="p", factor=i)]
            )
            for i in range(32)
        ]
    else:
        model["load_combinations"] = [
            dict(id="sum", kind="linear_add", cases=[dict(case_id="c", factor=2)])
        ]
    with pytest.raises(BackendError) as e:
        solve_body(request(model, compiler=settings))
    assert e.value.code == code


def test_spatial_adapter_rejects_body_and_redundant_rotation_is_not_dropped():
    from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter

    compiled = compiled_spatial()
    assert "UNSUPPORTED_FEATURE" in {i.code for i in PyniteAdapter().validate(compiled, ())}
    model = spatial_source()
    model["supports"] = [dict(node_id=n, fixed_dofs=["RX"]) for n in ("node:i", "node:j")]
    from fea_backend.domain.compilation import CompileSettings
    from fea_backend.domain.models import CanonicalModel

    source = CanonicalModel.model_validate(model)
    result = compile_model(
        source,
        CompileRequest(
            revision_id=UUID(int=2220),
            revision_hash=content_hash(source),
            settings=CompileSettings(constraint_policy="body_rigid_offline"),
        ),
    )
    assert result.model is None and "MPC_REDUNDANT_SUPPORT" in {
        i.code for i in result.report.issues
    }


@pytest.mark.parametrize("bad", ["matrix", "vector", "metadata"])
def test_body_invalid_interface_data_fails(bad):
    from pydantic import ValidationError

    from fea_backend.domain.models import Constraint

    raw = checked(request())
    if bad == "matrix":
        with pytest.raises(BackendError):
            transform_square(np.eye(2), raw.reduction)
    elif bad == "vector":
        with pytest.raises(BackendError):
            recover_actions(raw.reduction, np.zeros((2, 1)), ())
    else:
        with pytest.raises(ValidationError):
            Constraint.model_validate(
                dict(
                    id="c",
                    kind="Equal",
                    node_ids=["r", "s"],
                    dofs=["UX"],
                    body=dict(reference_node_id="r"),
                )
            )


def test_spatial_slave_translation_supports_leave_exact_rigid_rotation_basis():
    model = spatial_source()
    model["supports"] = [dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ"])]
    settings = dict(
        constraint_policy="body_rigid_offline",
        prescribed_displacements=[
            dict(node_id="node:j", dof=d, value=v)
            for d, v in zip(("UX", "UY", "UZ"), (0.01, 0.02, 0.03), strict=True)
        ],
    )
    compiled = compiled_spatial(model, settings)
    r = compiled.body_reduction
    t = transformation(r)
    rotation = np.array([0.1, 0.2, 0.3])
    master = r.groups[0].reference_indices
    expected_reference = np.r_[
        np.array([0.01, 0.02, 0.03]) - np.cross(rotation, [2, 3, 4]), rotation
    ]
    q = np.array([expected_reference[master.index(i)] for i in r.representatives])
    u = t @ q + np.asarray(r.offsets)
    master = r.groups[0].reference_indices
    slave = next(n for n in r.groups[0].nodes if n.node_id == "node:j").indices
    assert len(r.representatives) == 3 and set(r.representatives) <= set(master)
    assert u[list(slave[:3])] == pytest.approx([0.01, 0.02, 0.03])
    assert u[list(master[:3])] == pytest.approx(
        np.array([0.01, 0.02, 0.03]) - np.cross(rotation, [2, 3, 4])
    )
    assert u[list(slave[3:])] == pytest.approx(rotation)


def test_body_equation_structure_and_support_interface_are_checked():
    from pydantic import ValidationError

    from fea_backend.domain.body import BodyReduction

    raw = checked(request())
    data = raw.reduction.model_dump(mode="json")
    data["equations"][-1]["slave_index"] = data["equations"][0]["slave_index"]
    with pytest.raises(ValidationError):
        BodyReduction.model_validate(data)
    with pytest.raises(BackendError):
        recover_actions(
            raw.reduction, np.zeros((len(raw.dof_map.entries), 1)), (index(raw, "s", "UX"),)
        )
