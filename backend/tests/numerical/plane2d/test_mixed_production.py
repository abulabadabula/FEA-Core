"""Mixed whole rules, frozen member/point normalization and adversarial boundaries."""

from uuid import UUID

import pytest

from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.domain.contracts import RawResult, ResultBundle
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import checksum, normalize
from fea_backend.solvers.registry import production_registry
from tests.numerical.plane2d.test_frozen_loads import frozen_request
from tests.numerical.plane2d.test_mixed_quality import cantilever, parallel
from tests.numerical.plane2d.test_production import plan_input, planned

OUTPUTS = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "member_force",
    "member_displacement",
    "plane_stress",
    "plane_strain",
)
SETTINGS = dict(solver_options=[dict(name="member_stations", value=5)], postprocessing={})


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-plane-2d",))
    assert len(value.available()) == 1, value.excluded
    return value


def mixed(registry, value=None, settings=None, cases=("c",), outputs=OUTPUTS):
    return planned(
        registry,
        document=(value or parallel())["model"],
        settings=settings or SETTINGS,
        cases=cases,
        outputs=outputs,
    )


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
def test_shared_member_and_point_rows_have_independent_quality_and_true_masks(
    registry, topology, mode, kind
):
    raw, manifest, model, plan = mixed(registry, parallel(topology, mode, kind))
    assert plan.execution.rule_id == "native-mixed-plane-linear/1"
    assert len(raw.plane_data.result.members[0].cases[0].samples) == 5
    bundle = normalize(
        RawResult.model_validate_json(raw.model_dump_json()), manifest, model=model, plan=plan
    )
    assert ResultBundle.model_validate_json(bundle.model_dump_json()) == bundle
    assert bundle.quality == "passed"
    info = bundle.normalization
    assert info.policy_hash == checksum(
        plan.execution.settings.postprocessing.model_dump(mode="json")
    )
    assert info.axes == ("static_case", "entity", "station", "integration_point", "component")
    assert info.summary.extrema_basis == "member_polynomial_candidates_and_raw_integration_points"
    assert info.summary.stress_scope == "member_axial_only_and_plane_tensor_including_sigma_zz"
    axial = [r for r in bundle.fields if r.field == "member_force"]
    assert len(axial) >= 5
    for row in axial:
        assert row.components[0] == pytest.approx(10.92 if mode == "plane-strain" else 12)
        assert row.availability == (True, kind == "frame2d", False)
        assert row.station is not None and row.subelement_id is not None
    for row in bundle.fields:
        if row.field == "plane_stress":
            assert row.components == pytest.approx(
                (1200, 0, 0, 360 if mode == "plane-strain" else 0), abs=1e-8
            )
            assert row.point_index is not None and row.station is None
        if row.field in {"nodal_rotation", "support_moment"}:
            expected = kind == "frame2d" and row.entity_id in {"n:0:0", "n:1:0"}
            assert row.availability == (False, False, expected)
    controls = info.summary.extrema
    assert (
        next(
            e for e in controls if e.field == "plane_stress" and e.component == "SXX"
        ).maximum.point_index
        is not None
    )
    assert (
        next(
            e for e in controls if e.field == "member_force" and e.component == "N"
        ).maximum.station
        is not None
    )


@pytest.mark.parametrize("both", [False, True])
@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_release_polynomial_summary_preserves_internal_slope_without_joint_rotation(
    registry, both, topology
):
    raw, manifest, model, plan = mixed(registry, cantilever(topology, released=True, both=both))
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    # Single hinge has its deflection maximum away from the regular sample midpoint.
    expected_x = 0.5 if both else (15 - 33**0.5) / 16
    control = next(
        e
        for e in bundle.normalization.summary.extrema
        if e.field == "member_displacement" and e.component == "dy"
    ).minimum
    if both:
        assert control.station == pytest.approx(0.5)
        assert control.value == pytest.approx(-5 * 1000 / (384 * 200e9 * 1e-5))
    else:
        assert control.station == pytest.approx(expected_x)
        expected_v = (
            -1000 / (48 * 200e9 * 1e-5) * expected_x**2 * (3 - 5 * expected_x + 2 * expected_x**2)
        )
        assert control.value == pytest.approx(expected_v)
    slope = [r for r in bundle.fields if r.field == "member_rotation" and r.station == 1]
    assert abs(slope[0].components[2]) > 1e-12
    assert all(
        r.components[2] == 0
        for r in bundle.fields
        if r.field == "nodal_rotation" and r.availability[2]
    )


@pytest.mark.parametrize(
    "change",
    ["actions", "sample", "rotation", "point", "request_hash", "missing_member", "wrong_member"],
)
def test_tampering_cannot_obtain_passed_shared_quality(registry, change):
    raw, manifest, model, plan = mixed(registry)
    data = raw.model_dump(mode="json")
    result = data["plane_data"]["result"]
    if change == "actions":
        result["members"][0]["cases"][0]["end_actions"][0] += 1
    elif change == "sample":
        result["members"][0]["cases"][0]["samples"][0]["axial_force"] += 1
    elif change == "rotation":
        d = next(e.index for e in model.dof_map.entries if e.dof == "RZ")
        result["cases"][0]["displacements"][d] += 0.001
    elif change == "point":
        result["plane_elements"][0]["points"][0]["stress"][0] += 100
    elif change == "request_hash":
        result["request_hash"] = "sha256:" + "0" * 64
    elif change == "missing_member":
        result["members"] = []
    else:
        result["members"][0]["entity_id"] = "unknown"
    try:
        bundle = normalize(RawResult.model_validate(data), manifest, model=model, plan=plan)
    except BackendError as exc:
        assert exc.code in {"RESULT_BINDING_INVALID", "RESULT_MAPPING_INVALID"}
    else:
        assert bundle.quality == "failed"


def test_member_rows_count_against_full_frozen_row_budget(registry):
    raw, manifest, model, plan = mixed(registry)
    count = len(normalize(raw, manifest, model=model, plan=plan).fields)
    settings = {**SETTINGS, "postprocessing": dict(max_field_rows=count - 1)}
    raw, manifest, model, plan = mixed(registry, settings=settings)
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code == "POSTPROCESSING_RESOURCE_LIMIT"


@pytest.mark.parametrize("feature", ["pure_rotation"])
def test_unverified_features_still_rejected_before_plan(registry, feature):
    value = parallel()["model"]
    settings = dict(postprocessing={})
    if feature in {"envelope", "linear_add"}:
        settings["postprocessing"]["envelopes" if feature == "envelope" else "combinations"] = [
            dict(id="extra", case_ids=["c"])
            if feature == "envelope"
            else dict(id="extra", terms=[dict(case_id="c", factor=2)])
        ]
    else:
        value = frozen_request()["model"]
    canonical = CanonicalModel.model_validate(value)
    preview = Planner(registry).preview(
        canonical,
        UUID(int=20),
        content_hash(canonical),
        plan_input(settings, OUTPUTS),
        ResourceLimits(),
    )
    assert preview.plan is None and preview.code == "SOLVER_CAPABILITY_UNSUPPORTED"


def test_mixed_verification_failure_closes_engine(monkeypatch):
    import fea_backend.solvers.native.plane_mixed_verification as acceptance

    def fail(*args, **kwargs):
        raise AssertionError("analytical receipt failed")

    monkeypatch.setattr(acceptance, "solve_plane", fail)
    assert production_registry(("native-plane-2d",)).available() == ()


def test_real_model_combination_and_oblique_free_plane_anchor(registry):
    value = cantilever(angle=0.37)
    value["model"]["load_combinations"] = [
        dict(id="combo", kind="linear_add", cases=[dict(case_id="c", factor=2)])
    ]
    raw, manifest, model, plan = mixed(registry, value, cases=("c", "combo"))
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    root_u = {
        r.case_id: r.components
        for r in bundle.fields
        if r.field == "member_displacement" and r.station == 0
    }
    tip_u = {
        r.case_id: r.components
        for r in bundle.fields
        if r.field == "member_displacement" and r.station == 1
    }
    assert tip_u["c"][1] - root_u["c"][1] == pytest.approx(-1000 / (3 * 200e9 * 1e-5))
    assert tip_u["combo"][1] == pytest.approx(2 * tip_u["c"][1])


def test_real_mechanism_is_not_repaired_by_the_production_adapter(registry):
    value = cantilever()
    value["model"]["supports"] = [
        s for s in value["model"]["supports"] if s["fixed_dofs"] != ["RZ"]
    ]
    with pytest.raises(BackendError) as error:
        mixed(registry, value)
    assert error.value.code == "NUMERICAL_INSTABILITY"
