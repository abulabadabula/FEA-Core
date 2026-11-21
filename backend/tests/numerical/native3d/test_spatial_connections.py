"""Independent constrained references, analytical mechanics and frozen result integrity."""

from copy import deepcopy

import numpy as np
import pytest
from scipy.sparse import diags

from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.contracts import RawResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.connected3d.adapter import ENGINE
from fea_backend.solvers.native.connected3d.verification import (
    OUTPUTS,
    POLICY,
    compiled,
    floor_benchmark,
    rigid_benchmark,
    wall_benchmark,
)
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.native.spatial_constraints import congruent, matrices
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned


@pytest.fixture(scope="module")
def registry():
    r = production_registry((ENGINE,))
    assert len(r.available()) == 1, r.excluded
    return r


def run(registry, doc, settings=POLICY):
    fields = OUTPUTS + (
        (
            "shell_membrane_force",
            "shell_bending_moment",
            "shell_shear_force",
            "shell_surface_stress",
        )
        if any(e["kind"] == "surface" for e in doc["elements"])
        else ()
    )
    raw, manifest, model, plan = planned(
        registry, doc, engine=ENGINE, compile_settings=settings, outputs=fields
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.normalization.quality
    assert RawResult.model_validate_json(raw.model_dump_json()) == raw
    return raw, manifest, model, plan, bundle


@pytest.mark.parametrize("direction", range(6))
@pytest.mark.parametrize("geometry", ("rigid", "eccentric", "zero"))
def test_six_axis_rigid_arm_compliance(registry, direction, geometry):
    doc = benchmark_model()
    g = (
        dict(rigid_length_i=0.4, rigid_length_j=0.3)
        if geometry == "rigid"
        else dict(offset_i=[0, 0, 0.2], offset_j=[0, 0, 0.2])
        if geometry == "eccentric"
        else {}
    )
    doc["elements"][0]["end_geometry"] = g
    load = np.zeros(6)
    load[direction] = 1000
    doc["loads"][0].update(force=load[:3].tolist(), moment=load[3:].tolist())
    raw, _, model, _, bundle = run(registry, doc)
    length = 2.3 if geometry == "rigid" else 3.0
    arm = (
        np.array([0.3, 0, 0])
        if geometry == "rigid"
        else np.array([0, 0, -0.2])
        if geometry == "eccentric"
        else np.zeros(3)
    )
    # Closed-form six-axis tip compliance at elastic face; separate virtual-work arm.
    E, G = 200e9, 200e9 / 2.6
    C = np.zeros((6, 6))
    C[0, 0] = length / (E * 0.01)
    C[3, 3] = length / (G * 1e-5)
    for t, r, inertia, sign in ((1, 5, 8e-6, 1), (2, 4, 4e-6, -1)):
        C[t, t] = length**3 / (3 * E * inertia)
        C[r, r] = length / (E * inertia)
        C[t, r] = C[r, t] = sign * length**2 / (2 * E * inertia)
    x, y, z = arm
    H = np.eye(6)
    H[:3, 3:] = [[0, z, -y], [-z, 0, x], [y, -x, 0]]
    expected = H @ C @ H.T @ load
    observed = [
        raw.shell_data.cases[0].displacements[e.index]
        for e in model.dof_map.entries
        if e.node_id == "node:j"
    ]
    assert observed == pytest.approx(expected, rel=2e-9, abs=1e-12)
    assert all(
        r.station_reference == "elastic_face"
        for r in bundle.fields
        if r.location == "member_station"
    )
    assert not any(
        r.generated_for_member
        for r in bundle.fields
        if r.field.startswith("nodal_") or r.field.startswith("support_")
    )


@pytest.mark.parametrize("mode", ("point", "uniform", "selfweight", "settlement", "signed"))
def test_actual_connected_cases_and_physical_reactions(registry, mode):
    doc = rigid_benchmark(distributed=mode == "uniform")
    settings = POLICY
    if mode == "selfweight":
        doc["loads"] = []
        doc["gravity"] = [0, -10, 0]
        doc["load_patterns"][0]["self_weight_multiplier"] = 1
    if mode == "settlement":
        settings = POLICY.model_copy(update=dict(prescribed_displacements=()))
        settings = CompileSettings.model_validate(
            {
                **settings.model_dump(),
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
                cases=[dict(case_id="case:1", factor=-1), dict(case_id="double", factor=2)],
            )
        ]
    raw, _, model, _, bundle = run(registry, doc, settings)
    data = raw.shell_data
    assert data.engine == ENGINE and data.schema_version == "fea-connected3d-raw/1.0"
    reaction = next(
        r
        for r in bundle.fields
        if r.field == "support_force" and r.entity_id == "node:i" and r.case_id == "case:1"
    )
    assert reaction.components[1] == pytest.approx(
        3000 if mode == "uniform" else 2355 if mode == "selfweight" else 1000
    )
    # Independent dense saddle system, reconstructed source A without production matrices().
    n = len(model.dof_map.entries)
    reduction = model.spatial_reduction
    A = np.zeros((len(reduction.equations), n))
    for j, equation in enumerate(reduction.equations):
        for t in equation.terms:
            A[j, t.index] = t.coefficient
    K = data.stiffness
    from scipy.sparse import csr_matrix

    dense = csr_matrix((K.data, K.indices, K.indptr), shape=(n, n)).toarray()
    rhs = np.r_[data.cases[0].applied_loads, [e.value for e in reduction.equations]]
    answer = np.linalg.solve(np.block([[dense, -A.T], [A, np.zeros((len(A), len(A)))]]), rhs)
    assert data.cases[0].displacements == pytest.approx(answer[:n], rel=1e-8, abs=1e-10)


def test_rigid_floor_torsion_and_independent_slave_rotations(registry):
    doc = floor_benchmark()
    doc["loads"][0].update(force=[0, 0, 0], moment=[0, 0, 1000])
    raw, _, model, _, _ = run(registry, doc)
    values = {
        (e.node_id, e.dof): raw.shell_data.cases[0].displacements[e.index]
        for e in model.dof_map.entries
    }
    angle = 1000 / (8 * 3 * 200e9 * 8e-6 / 27 + (200e9 / 2.6) * 1e-5 / 3)
    assert values["t1", "RZ"] == pytest.approx(angle)
    assert values["t0", "UY"] == pytest.approx(-2 * angle)
    assert values["t2", "UY"] == pytest.approx(2 * angle)
    assert values["t0", "RZ"] == pytest.approx(0, abs=1e-12)


def test_wall_patch_moment_couple_without_drilling(registry):
    raw, _, model, _, bundle = run(registry, wall_benchmark())
    assert not any(e.node_id.startswith("w") and e.dof == "RY" for e in model.dof_map.entries)
    forces = {r.entity_id: r for r in bundle.fields if r.field == "constraint_force"}
    assert forces["w2"].components[2] - forces["w3"].components[2] == pytest.approx(-3000)
    assert raw.shell_data.connection_cases[0].constraint_actions
    assert any(
        r.generated_for_member == "beam" and r.rigid_reference_node_id == "master"
        for r in bundle.fields
    )


@pytest.mark.parametrize("kind", ("Equal", "Body"))
def test_coincident_connection_exact_transfer(registry, kind):
    doc = benchmark_model()
    doc["nodes"].append(dict(id="copy", coordinates=[3, 0, 0]))
    # Give the copy physical stiffness using a second cantilever with duplicate endpoint.
    doc["elements"].append(
        dict(id="second", kind="frame3d", node_ids=["node:i", "copy"], section_id="sec:1")
    )
    c = dict(
        id="tie", kind=kind, node_ids=["node:j", "copy"], dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]
    )
    if kind == "Body":
        c["body"] = dict(reference_node_id="node:j")
    doc["constraints"] = [c]
    raw, _, model, _, _ = run(registry, doc)
    i = next(e.index for e in model.dof_map.entries if e.node_id == "node:j" and e.dof == "UY")
    assert raw.shell_data.cases[0].displacements[i] == pytest.approx(
        -1000 * 27 / (6 * 200e9 * 8e-6)
    )


@pytest.mark.parametrize("corruption", ("action", "support", "multiplier", "affine", "rigid_load"))
def test_independent_checker_rejects_tampering(registry, corruption):
    raw, manifest, model, plan, _ = run(registry, rigid_benchmark(distributed=True))
    data = raw.shell_data
    if corruption in {"action", "support", "multiplier"}:
        record = data.connection_cases[0]
        name = {
            "action": "constraint_actions",
            "support": "support_reactions",
            "multiplier": "multipliers",
        }[corruption]
        values = list(getattr(record, name))
        values[0] += 100
        changed = record.model_copy(update={name: tuple(values)})
        data = data.model_copy(update=dict(connection_cases=(changed,)))
    elif corruption == "affine":
        changed = model.spatial_reduction.model_copy(
            update=dict(offsets=tuple(v + 0.01 for v in model.spatial_reduction.offsets))
        )
        data = data.model_copy(update=dict(spatial_reduction=changed))
    else:
        model = model.model_copy(
            update=dict(loads=tuple(load for load in model.loads if load.rigid_zone_parent is None))
        )
    if corruption in {"action", "support", "multiplier"}:
        corrupted = normalize(
            raw.model_copy(update=dict(shell_data=data)), manifest, model=model, plan=plan
        )
        assert corrupted.quality == "failed"
    else:
        with pytest.raises(BackendError):
            normalize(
                raw.model_copy(update=dict(shell_data=data)), manifest, model=model, plan=plan
            )


@pytest.mark.parametrize(
    "problem",
    (
        "offset_equal",
        "noncoplanar",
        "missing_master",
        "duplicate",
        "conflict",
        "consumed_span",
        "coordinate",
        "node_budget",
        "old_policy",
    ),
)
def test_invalid_connections_fail_closed(problem):
    doc = floor_benchmark()
    settings = POLICY
    if problem == "offset_equal":
        doc["constraints"] = [dict(id="tie", kind="Equal", node_ids=["t0", "t1"], dofs=["UX"])]
    if problem == "noncoplanar":
        doc["nodes"][1]["coordinates"][2] += 0.1
    if problem == "missing_master":
        doc["constraints"][0]["diaphragm"]["reference_node_id"] = "b1"
    if problem == "duplicate":
        doc["constraints"].append({**deepcopy(doc["constraints"][0]), "id": "duplicate"})
    if problem == "conflict":
        doc["supports"].append(dict(node_id="t1", fixed_dofs=["UX", "UY", "RZ"]))
        doc["supports"].append(dict(node_id="t0", fixed_dofs=["UX"]))
        settings = CompileSettings.model_validate(
            {
                **POLICY.model_dump(),
                "prescribed_displacements": [dict(node_id="t0", dof="UX", value=0.1)],
            }
        )
    if problem in {"consumed_span", "coordinate", "node_budget", "old_policy"}:
        doc = rigid_benchmark()
        if problem == "consumed_span":
            doc["elements"][0]["end_geometry"]["rigid_length_i"] = 3
        if problem == "coordinate":
            doc["elements"][0]["end_geometry"]["offset_i"] = [1e308, 1e308, 1e308]
        if problem == "node_budget":
            settings = POLICY.model_copy(update=dict(max_nodes=2))
        if problem == "old_policy":
            settings = CompileSettings()
    model = CanonicalModel.model_validate(doc)
    from uuid import UUID

    result = compile_model(
        model,
        CompileRequest(
            revision_id=UUID(int=1), revision_hash=content_hash(model), settings=settings
        ),
    )
    assert result.model is None and not result.report.compilation_ready


def test_mass_congruence_is_same_kinematic_map():
    model = compiled(floor_benchmark())
    T, A = matrices(model.spatial_reduction)
    masses = diags(np.arange(1, len(model.dof_map.entries) + 1, dtype=float))
    q = np.arange(1, T.shape[1] + 1, dtype=float) / 100
    reduced = congruent(masses, model.spatial_reduction)
    assert q @ reduced @ q == pytest.approx((T @ q) @ masses @ (T @ q))
    assert np.max(abs((A @ T).toarray())) < 1e-12


def test_slave_support_nonzero_settlement_and_chained_groups(registry):
    doc = floor_benchmark()
    doc["supports"].append(dict(node_id="t0", fixed_dofs=["UX"]))
    doc["constraints"].append(
        dict(
            id="rotation-patch",
            kind="Body",
            node_ids=["t0", "t2"],
            dofs=["RY"],
            body=dict(reference_node_id="t0"),
        )
    )
    settings = CompileSettings.model_validate(
        {
            **POLICY.model_dump(),
            "prescribed_displacements": [dict(node_id="t0", dof="UX", value=0.002)],
        }
    )
    raw, _, model, _, bundle = run(registry, doc, settings)
    for e in model.dof_map.entries:
        if e.node_id.startswith("t") and e.dof == "UX":
            assert raw.shell_data.cases[0].displacements[e.index] == pytest.approx(0.002)
    reaction = next(r for r in bundle.fields if r.field == "support_force" and r.entity_id == "t0")
    assert reaction.components[0] == pytest.approx(9 * 200e9 * 4e-6 / 27 * 0.002 - 1000)


def test_old_engines_reject_spatial_model():
    from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter
    from fea_backend.solvers.native.shell.adapter import NativeShellAdapter

    model = compiled(rigid_benchmark())
    assert Native3DAdapter().validate(model, ())
    assert NativeShellAdapter().validate(model, ())


@pytest.mark.parametrize("release", ("RY", "RZ"))
def test_releases_act_at_elastic_faces(registry, release):
    doc = rigid_benchmark(distributed=True)
    doc["supports"].append(dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"]))
    doc["elements"][0].update(releases_i=[release], releases_j=[release])
    if release == "RY":
        doc["loads"][0]["value"] = [0, 0, -1000]
    raw, _, _, _, _ = run(registry, doc)
    case = raw.shell_data.submembers[0].cases[0]
    component = 4 if release == "RY" else 5
    assert case.end_actions[component] == pytest.approx(0, abs=1e-8)
    assert case.end_actions[6 + component] == pytest.approx(0, abs=1e-8)
    assert case.local_joint_displacements == pytest.approx((0.0,) * 12, abs=1e-12)
    assert any(abs(v) > 1e-6 for sample in case.samples for v in sample.local_translation)


@pytest.mark.parametrize("behavior", ("Membrane", "CST", "Plate-Thin", "Shell-Thin"))
def test_other_surface_formulations_with_body_patch(registry, behavior):
    doc = wall_benchmark()
    membrane = behavior in {"Membrane", "CST"}
    actual = "Membrane" if membrane else behavior
    doc["sections"][1]["behavior"] = actual
    doc["elements"][0]["formulation"] = actual
    doc["constraints"][0]["dofs"] = (
        ["UX", "UZ"]
        if membrane
        else ["UY", "RX", "RZ"]
        if behavior == "Plate-Thin"
        else ["UX", "UY", "UZ", "RX"]
    )
    if membrane:
        doc["supports"] = [dict(node_id=n, fixed_dofs=["UX", "UZ"]) for n in ("w0", "w1")]
        doc["supports"].append(dict(node_id="master", fixed_dofs=["UY", "RX", "RZ"]))
    elif behavior == "Plate-Thin":
        doc["supports"] = [dict(node_id=n, fixed_dofs=["UY", "RX", "RZ"]) for n in ("w0", "w1")]
        doc["supports"].append(dict(node_id="master", fixed_dofs=["UX", "UZ", "RY"]))
        doc["loads"][0]["force"] = [0, -1000, 0]
    if behavior == "CST":
        shell = doc["elements"].pop(0)
        doc["elements"][:0] = [
            {**shell, "id": "tri0", "node_ids": ["w0", "w1", "w2"]},
            {**shell, "id": "tri1", "node_ids": ["w0", "w2", "w3"]},
        ]
    fields = (
        OUTPUTS
        + ("shell_surface_stress",)
        + (
            ("shell_membrane_force",)
            if membrane
            else ("shell_bending_moment", "shell_shear_force")
            if behavior == "Plate-Thin"
            else ("shell_membrane_force", "shell_bending_moment", "shell_shear_force")
        )
    )
    raw, manifest, model, plan = planned(
        registry, doc, engine=ENGINE, compile_settings=POLICY, outputs=fields
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.normalization.quality


@pytest.mark.parametrize("coordinates", ([2.0, 2.0, 0.0], [2.0, 2.0, 2.0], [-1.0, 2.0, 3.0]))
@pytest.mark.parametrize("coordinate_system", ("global", "local", "selfweight"))
def test_oblique_rigid_end_uniform_load_source_resultants(registry, coordinates, coordinate_system):
    doc = rigid_benchmark(distributed=True)
    doc["nodes"][1]["coordinates"] = coordinates
    doc["elements"][0]["end_geometry"].update(offset_i=[0.2, -0.1, 0.3], offset_j=[0.2, -0.1, 0.3])
    doc["loads"][0]["coordinate_system"] = coordinate_system
    if coordinate_system == "selfweight":
        doc["loads"] = []
        doc["gravity"] = [0, -10, 0]
        doc["load_patterns"][0]["self_weight_multiplier"] = 1
    raw, _, model, _, bundle = run(registry, doc)
    element = model.elements[0]
    q = (
        np.array([0, -785.0, 0])
        if coordinate_system == "selfweight"
        else np.array(doc["loads"][0]["value"], dtype=float)
    )
    if coordinate_system == "local":
        q = np.array(element.local_axes).T @ q
    reaction = next(
        r for r in bundle.fields if r.field == "support_force" and r.entity_id == "node:i"
    )
    assert reaction.components == pytest.approx(
        -q * np.linalg.norm(coordinates), rel=1e-10, abs=1e-8
    )
