import copy
import math
from uuid import UUID

import pytest
from pydantic import ValidationError

from fea_backend.domain.compilation import CompileRequest, CompileSettings, PrescribedDisplacement
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.serialization import canonical_bytes, content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.geometry import plane_jacobians
from fea_backend.preprocessing.validation import case_order

REVISION = UUID("00000000-0000-0000-0000-000000000007")


def test_generated_self_weight_also_obeys_load_budget(cantilever):
    cantilever["load_patterns"][0]["self_weight_multiplier"] = 1.0
    result = compile_input(cantilever, max_loads=1)
    assert result.model is None and "MODEL_LIMIT_EXCEEDED" in codes(result)


def test_inactive_plane_rotation_support_is_explained_without_creating_rz(plane):
    plane["supports"][0]["fixed_dofs"].append("RZ")
    result = compile_input(plane)
    assert result.report.compilation_ready
    assert "INACTIVE_SUPPORT_DOF" in codes(result)
    assert len(result.model.dofs) == 6 and all(dof != "RZ" for _, dof in result.model.dofs)


def test_missing_reference_does_not_invent_a_dependency_cycle(cantilever):
    cantilever["load_combinations"] = [
        {
            "id": "combo:a",
            "kind": "linear_add",
            "cases": [{"case_id": "case:missing", "factor": 1.0}],
        },
        {"id": "combo:b", "kind": "linear_add", "cases": [{"case_id": "combo:a", "factor": 1.0}]},
    ]
    result = compile_input(cantilever)
    assert "REFERENCE_NOT_FOUND" in codes(result) and "CASE_DEPENDENCY_CYCLE" not in codes(result)


def test_conflicting_prescribed_values_do_not_overwrite(cantilever):
    result = compile_input(
        cantilever,
        prescribed_displacements=(
            PrescribedDisplacement(node_id="node:1", dof="UY", value=0.01),
            PrescribedDisplacement(node_id="node:1", dof="UY", value=0.02),
        ),
    )
    assert result.model is None and "DUPLICATE_PRESCRIBED_DOF" in codes(result)


def test_plane_measure_and_jacobian_survive_large_global_offset(plane):
    plane["nodes"][2]["coordinates"] = [2, 1, 0]
    plane["nodes"].append({"id": "node:4", "coordinates": [0, 1, 0]})
    plane["elements"][0]["node_ids"].append("node:4")
    for node in plane["nodes"]:
        node["coordinates"][0] += 2**30
        node["coordinates"][1] += 2**30
    result = compile_input(plane)
    assert result.report.compilation_ready
    assert result.model.elements[0].measure == 2.0
    assert result.model.elements[0].jacobians == pytest.approx((0.5,) * 9, rel=2e-15)


def compile_input(value, **settings):
    model = CanonicalModel.model_validate(value)
    request = CompileRequest(
        revision_id=REVISION,
        revision_hash=content_hash(model),
        settings=CompileSettings(**settings),
    )
    return compile_model(model, request)


def codes(result):
    return {issue.code for issue in result.report.issues}


@pytest.fixture
def plane(cantilever):
    value = copy.deepcopy(cantilever)
    value["nodes"] = [
        {"id": "node:1", "coordinates": [0, 0, 0]},
        {"id": "node:2", "coordinates": [2, 0, 0]},
        {"id": "node:3", "coordinates": [0, 1, 0]},
    ]
    value["sections"] = [
        {
            "id": "sec:plane",
            "kind": "surface",
            "material_id": "mat:steel",
            "thickness": 0.2,
            "behavior": "plane-stress",
        }
    ]
    value["elements"] = [
        {
            "id": "plane:1",
            "kind": "surface",
            "formulation": "plane-stress",
            "node_ids": ["node:1", "node:2", "node:3"],
            "section_id": "sec:plane",
        }
    ]
    value["supports"] = [
        {"node_id": "node:1", "fixed_dofs": ["UX", "UY"]},
        {"node_id": "node:2", "fixed_dofs": ["UY"]},
    ]
    value["loads"][0]["target_id"] = "node:3"
    return value


@pytest.fixture
def spatial(cantilever):
    value = copy.deepcopy(cantilever)
    value["dimension"] = 3
    value["coordinate_system"] = {"plane": "XYZ", "up_axis": "Z", "handedness": "right"}
    value["gravity"] = [0, 0, -9.80665]
    value["sections"] = [
        {
            "id": "sec:1",
            "kind": "frame3d",
            "material_id": "mat:steel",
            "A": 0.01,
            "Iy": 8.33e-6,
            "Iz": 4e-6,
            "J": 1e-5,
        }
    ]
    value["elements"][0]["kind"] = "frame3d"
    value["elements"][0]["rotation"] = math.pi / 2
    value["supports"][0]["fixed_dofs"] = ["UX", "UY", "UZ", "RX", "RY", "RZ"]
    return value


def test_hand_derived_cantilever_indices_load_axes_and_constraints(cantilever):
    result = compile_input(cantilever)
    assert result.report.compilation_ready
    assert not result.report.analysis_ready and not result.report.stability_checked
    model = result.model
    assert model.dofs == (
        ("node:1", "UX"),
        ("node:1", "UY"),
        ("node:1", "RZ"),
        ("node:2", "UX"),
        ("node:2", "UY"),
        ("node:2", "RZ"),
    )
    assert model.dof_map.free_indices == (3, 4, 5)
    assert model.dof_map.constrained_indices == (0, 1, 2)
    assert model.elements[0].dof_indices == (0, 1, 2, 3, 4, 5)
    assert model.elements[0].node_indices == (0, 1)
    assert model.elements[0].local_axes == ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    assert model.elements[0].measure == 3.0
    assert model.loads[0].nodal_values == ((4, -1000.0),)
    assert [
        (m.analysis_entity_id, m.source_entity_id, m.solver_index) for m in model.entity_map
    ] == [("an:node:0", "node:1", 0), ("an:node:1", "node:2", 1), ("an:element:0", "frame:1", 0)]


def test_pure_plane_no_rz_and_hand_jacobian(plane):
    result = compile_input(plane)
    assert result.report.compilation_ready, result.report.issues
    assert tuple(d for _, d in result.model.dofs) == ("UX", "UY", "UX", "UY", "UX", "UY")
    assert result.model.dof_map.constrained_indices == (0, 1, 3)
    assert result.model.dof_map.free_indices == (2, 4, 5)
    assert result.model.elements[0].jacobians == (2.0,)
    assert result.model.elements[0].measure == 1.0
    assert result.model.loads[0].nodal_values == ((5, -1000.0),)


def test_mixed_frame_plane_joint_shares_only_translations(plane):
    plane["nodes"].append({"id": "node:4", "coordinates": [3, 1, 0]})
    plane["sections"].append(
        {"id": "sec:beam", "kind": "frame2d", "material_id": "mat:steel", "A": 0.01, "Iz": 8e-6}
    )
    plane["elements"].append(
        {
            "id": "frame:2",
            "kind": "frame2d",
            "node_ids": ["node:2", "node:4"],
            "section_id": "sec:beam",
        }
    )
    result = compile_input(plane)
    assert result.report.compilation_ready
    elements = {e.source_id: e for e in result.model.elements}
    assert elements["plane:1"].dof_indices == (0, 1, 2, 3, 5, 6)
    assert elements["frame:2"].dof_indices == (2, 3, 4, 7, 8, 9)
    assert ("node:1", "RZ") not in result.model.dofs
    assert ("node:2", "RZ") in result.model.dofs
    for entry in result.model.dof_map.entries:
        assert result.model.dofs[entry.index] == (entry.node_id, entry.dof)


def test_nonzero_settlement_and_rotation_are_frozen_settings(cantilever):
    before = canonical_bytes(CanonicalModel.model_validate(cantilever))
    result = compile_input(
        cantilever,
        prescribed_displacements=(
            PrescribedDisplacement(node_id="node:1", dof="UY", value=-0.002),
            PrescribedDisplacement(node_id="node:1", dof="RZ", value=0.01),
        ),
    )
    assert result.report.compilation_ready
    assert [e.prescribed_value for e in result.model.dof_map.entries] == [
        0.0,
        -0.002,
        0.01,
        None,
        None,
        None,
    ]
    assert canonical_bytes(CanonicalModel.model_validate(cantilever)) == before
    assert result.model.settings_hash != compile_input(cantilever).model.settings_hash


def test_prescribed_free_or_inactive_dof_rejected(cantilever):
    result = compile_input(
        cantilever,
        prescribed_displacements=(PrescribedDisplacement(node_id="node:2", dof="UY", value=0.01),),
    )
    assert result.model is None and "PRESCRIBED_DOF_NOT_SUPPORTED" in codes(result)


def test_determinism_reordered_entities_and_source_bytes_unchanged(cantilever):
    model = CanonicalModel.model_validate(cantilever)
    before = canonical_bytes(model)
    request = CompileRequest(revision_id=REVISION, revision_hash=content_hash(model))
    first, second = compile_model(model, request), compile_model(model, request)
    assert first.model.model_dump_json() == second.model.model_dump_json()
    assert canonical_bytes(model) == before == first.model.canonical_snapshot
    cantilever["nodes"].reverse()
    assert compile_input(cantilever).model.compiled_hash == first.model.compiled_hash
    changed = compile_input(cantilever, length_tolerance=1e-8)
    assert changed.model.compiled_hash != first.model.compiled_hash


def test_wrong_revision_hash_never_compiles(cantilever):
    model = CanonicalModel.model_validate(cantilever)
    result = compile_model(
        model, CompileRequest(revision_id=REVISION, revision_hash="sha256:" + "0" * 64)
    )
    assert result.model is None and "REVISION_HASH_MISMATCH" in codes(result)


@pytest.mark.parametrize(
    "problem,code,pointer",
    [
        ("zero", "ZERO_LENGTH_ELEMENT", "/elements/0/node_ids"),
        ("reference", "REFERENCE_NOT_FOUND", "/elements/0/node_ids/1"),
        ("section", "REFERENCE_NOT_FOUND", "/elements/0/section_id"),
        ("rigid", "RIGID_BODY_MODE", "/supports"),
        ("inactive_load", "LOAD_ON_INACTIVE_DOF", "/loads/0"),
    ],
)
def test_independent_failure_diagnostics(cantilever, problem, code, pointer):
    if problem == "zero":
        cantilever["nodes"][1]["coordinates"] = [0, 0, 0]
    elif problem == "reference":
        cantilever["elements"][0]["node_ids"][1] = "node:missing"
    elif problem == "section":
        cantilever["elements"][0]["section_id"] = "sec:missing"
    elif problem == "rigid":
        cantilever["supports"][0]["fixed_dofs"] = ["UX", "UY"]
    else:
        cantilever["loads"][0]["moment"] = [1, 0, 0]
    result = compile_input(cantilever)
    assert result.model is None
    assert any(
        i.code == code and i.pointer == pointer and i.entity_ids for i in result.report.issues
    )


def test_unused_node_not_a_fake_zero_stiffness_dof(cantilever):
    cantilever["nodes"].append({"id": "node:3", "coordinates": [1.5, 0, 0]})
    result = compile_input(cantilever)
    assert result.report.compilation_ready
    assert {"UNUSED_NODE", "NODE_ON_MEMBER_INTERIOR"} <= codes(result)
    assert len(result.model.dofs) == 6 and len(result.model.nodes) == 3
    assert result.model.nodes[2].dof_indices == ()


def test_duplicate_nodes_are_reported_not_merged(cantilever):
    cantilever["nodes"].append({"id": "node:3", "coordinates": [3, 0, 0]})
    result = compile_input(cantilever)
    assert "COINCIDENT_NODES" in codes(result)
    assert len(result.model.nodes) == 3


def test_crossing_members_have_explicit_split_suggestion(cantilever):
    cantilever["nodes"] = [
        {"id": f"node:{i + 1}", "coordinates": [x, y, 0]}
        for i, (x, y) in enumerate([(0, 0), (2, 2), (0, 2), (2, 0)])
    ]
    cantilever["elements"].append(
        {**cantilever["elements"][0], "id": "frame:2", "node_ids": ["node:3", "node:4"]}
    )
    cantilever["supports"].append({"node_id": "node:3", "fixed_dofs": ["UX", "UY", "RZ"]})
    result = compile_input(cantilever)
    assert result.report.compilation_ready
    assert "UNCONNECTED_MEMBER_INTERSECTION" in codes(result)
    assert len(result.model.elements) == 2


def test_quad4_corner_gauss_center_jacobians_are_hand_derived(plane):
    plane["nodes"][2]["coordinates"] = [2, 1, 0]
    plane["nodes"].append({"id": "node:4", "coordinates": [0, 1, 0]})
    plane["elements"][0]["node_ids"].append("node:4")
    result = compile_input(plane)
    assert result.report.compilation_ready
    assert result.model.elements[0].kind == "plane4"
    assert result.model.elements[0].measure == 2.0
    assert result.model.elements[0].jacobians == pytest.approx((0.5,) * 9, rel=2e-15)


@pytest.mark.parametrize(
    "points",
    [
        ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (2.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.0), (2.0, 1.0, 0.0), (0.0, 1.0, 0.0), (2.0, 0.0, 0.0)),
        ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.2, 0.2, 0.0), (0.0, 1.0, 0.0)),
    ],
)
def test_degenerate_clockwise_folded_and_concave_plane_geometry(points):
    assert min(plane_jacobians(points)) <= 0


def test_3d_axes_rotation_right_hand_and_global_to_local_load(spatial):
    spatial["loads"].append(
        {
            "id": "load:uniform",
            "kind": "uniform_frame",
            "pattern_id": "pattern:1",
            "target_id": "frame:1",
            "coordinate_system": "global",
            "value": [0, -2, 0],
        }
    )
    result = compile_input(spatial)
    assert result.report.compilation_ready
    axes = result.model.elements[0].local_axes
    for actual, expected in zip(
        axes, ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)), strict=True
    ):
        assert actual == pytest.approx(expected, abs=2e-15)
    for a, row in enumerate(axes):
        for b, other in enumerate(axes):
            assert sum(x * y for x, y in zip(row, other, strict=True)) == pytest.approx(
                float(a == b), abs=2e-15
            )
    assert len(result.model.dofs) == 12
    assert result.model.loads[1].values == pytest.approx((0.0, 0.0, 2.0), abs=2e-15)


def test_parallel_reference_axis_uses_recorded_deterministic_fallback(spatial):
    spatial["nodes"][1]["coordinates"] = [0, 3, 0]
    result = compile_input(spatial)
    assert result.report.compilation_ready
    assert "LOCAL_AXIS_REFERENCE_FALLBACK" in codes(result)
    assert result.model.elements[0].local_axes[0] == (0.0, 1.0, 0.0)


def test_both_end_release_singular_member_not_hidden(spatial):
    spatial["elements"][0]["releases_i"] = ["RX"]
    spatial["elements"][0]["releases_j"] = ["RX"]
    result = compile_input(spatial)
    assert result.model is None and "MEMBER_RELEASE_MECHANISM" in codes(result)


def test_single_release_retains_all_dofs_and_uncertainty(spatial):
    spatial["elements"][0]["releases_j"] = ["RY", "RZ"]
    result = compile_input(spatial)
    assert result.report.compilation_ready
    assert "RELEASE_STABILITY_UNCHECKED" in codes(result)
    assert len(result.model.dofs) == 12
    assert result.model.elements[0].releases_j == ("RY", "RZ")


@pytest.mark.parametrize("feature", ["mpc", "shell", "polygon", "dynamic"])
def test_unsupported_inputs_fail_without_partial_analysis_model(plane, feature):
    if feature == "mpc":
        plane["constraints"] = [
            {
                "id": "constraint:1",
                "kind": "Equal",
                "node_ids": ["node:1", "node:2"],
                "dofs": ["UX"],
            }
        ]
    elif feature == "shell":
        plane["elements"][0]["formulation"] = "Shell-Thin"
        plane["sections"][0]["behavior"] = "Shell-Thin"
    elif feature == "polygon":
        plane["nodes"].extend(
            [
                {"id": "node:4", "coordinates": [-1, 1, 0]},
                {"id": "node:5", "coordinates": [-1, 0, 0]},
            ]
        )
        plane["elements"][0]["node_ids"].extend(["node:4", "node:5"])
    else:
        plane["mass_sources"] = [
            {
                "id": "mass:1",
                "element_self_mass": True,
                "from_loads": False,
                "gravity": 9.80665,
                "patterns": [],
            }
        ]
        plane["load_cases"].append(
            {
                "id": "case:modal",
                "kind": "modal",
                "mass_source_id": "mass:1",
                "modes": 1,
                "method": "Eigen",
            }
        )
    result = compile_input(plane)
    assert result.model is None and "UNSUPPORTED_FEATURE" in codes(result)


def test_case_dependency_cycle_is_located(cantilever):
    cantilever["load_combinations"] = [
        {"id": "combo:a", "kind": "linear_add", "cases": [{"case_id": "combo:b", "factor": 1}]},
        {"id": "combo:b", "kind": "envelope", "cases": [{"case_id": "combo:a", "factor": 1}]},
    ]
    result = compile_input(cantilever)
    assert result.model is None
    assert any(
        i.code == "CASE_DEPENDENCY_CYCLE" and i.pointer == "/load_combinations/0"
        for i in result.report.issues
    )


def test_nested_case_order_is_deterministic_and_not_recursive(cantilever):
    cantilever["load_combinations"] = [
        {
            "id": f"combo:{i:04}",
            "kind": "linear_add",
            "cases": [{"case_id": f"combo:{i - 1:04}" if i else "case:1", "factor": 1.0}],
        }
        for i in range(1100)
    ]
    model = CanonicalModel.model_validate(cantilever)
    ordered = case_order(model)
    assert ordered[0] == "case:1" and ordered[-1] == "combo:1099" and len(ordered) == 1101
    result = compile_input(cantilever, max_cases=2000)
    assert result.report.compilation_ready
    assert result.model.cases[-1].dependencies == ("combo:1098",)


def test_self_weight_is_explicit_n_per_m_without_nodal_guess(cantilever):
    cantilever["gravity"] = [0, -10, 0]
    cantilever["load_patterns"][0]["self_weight_multiplier"] = 2.0
    result = compile_input(cantilever)
    assert result.report.compilation_ready
    generated = [v for v in result.model.loads if v.origin == "self_weight"]
    assert len(generated) == 1
    assert generated[0].values == (0.0, -1570.0, 0.0)  # 7850 kg/m³ * .01 m² * 10 m/s² * 2
    assert generated[0].kind == "uniform_frame" and generated[0].coordinate_system == "local"


def test_plane_body_force_preserves_density_not_surface_traction(plane):
    plane["loads"].append(
        {
            "id": "load:body",
            "kind": "body_force",
            "pattern_id": "pattern:1",
            "target_id": "plane:1",
            "coordinate_system": "global",
            "value": [0, -120, 0],
        }
    )
    result = compile_input(plane)
    assert result.report.compilation_ready
    load = next(v for v in result.model.loads if v.kind == "body_force")
    assert load.values == (0.0, -120.0, 0.0) and result.model.elements[0].section.thickness == 0.2


@pytest.mark.parametrize("bad", ["density", "gravity", "overflow"])
def test_invalid_self_weight_blocks_compile(cantilever, bad):
    cantilever["load_patterns"][0]["self_weight_multiplier"] = 1.0
    if bad == "density":
        cantilever["materials"][0].pop("mass_density")
    elif bad == "gravity":
        cantilever["gravity"] = None
    else:
        cantilever["materials"][0]["mass_density"] = 1e308
    result = compile_input(cantilever)
    assert result.model is None
    assert {"MASS_DENSITY_REQUIRED", "GRAVITY_REQUIRED", "LOAD_RANGE_INVALID"} & codes(result)


def test_bounded_topology_scan_reports_incomplete_review(cantilever):
    result = compile_input(cantilever, topology_check_budget=1)
    assert result.report.compilation_ready
    assert "TOPOLOGY_CHECK_LIMIT" in codes(result)


@pytest.mark.parametrize(
    "settings", [{"length_tolerance": 1e-320}, {"max_nodes": 0}, {"unknown_plugin": "fake"}]
)
def test_unsafe_settings_rejected(settings):
    with pytest.raises(ValidationError):
        CompileSettings(**settings)


def test_input_limits_and_reference_axis_fail_with_diagnostics(cantilever):
    assert "MODEL_LIMIT_EXCEEDED" in codes(compile_input(cantilever, max_nodes=1))
    assert "LOCAL_AXIS_REFERENCE_INVALID" in codes(
        compile_input(cantilever, reference_axis=(0.0, 0.0, 0.0))
    )
