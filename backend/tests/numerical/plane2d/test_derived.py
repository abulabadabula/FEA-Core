"""Analytical plane/mixed superposition, quadratic energy, point envelopes and failures."""

import pytest
from pydantic import ValidationError

from fea_backend.domain.contracts import ResultBundle
from fea_backend.domain.results import EnvelopeComponent
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.plane2d.test_mixed_production import OUTPUTS
from tests.numerical.plane2d.test_production import OUTPUTS as PLANE_OUTPUTS
from tests.numerical.plane2d.test_production import planned


def definitions():
    return dict(
        combinations=[
            dict(
                id="post",
                terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
            ),
            dict(id="nested", terms=[dict(case_id="post", factor=0.5)]),
            dict(
                id="zero",
                terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=1)],
            ),
        ],
        envelopes=[dict(id="env", case_ids=["case:1", "case:2", "post"])],
    )


def document(topology="q4", mode="plane-stress", kind="", release=""):
    value = (
        benchmark_mixed(topology, mode, kind or "frame2d", release)
        if kind
        else benchmark_model(topology, mode)
    )
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-2)])
    )
    return value


@pytest.fixture(scope="module")
def registry():
    r = production_registry(("native-plane-2d",))
    assert len(r.available()) == 1, r.excluded
    return r


def run(registry, value=None, post=None, compiler=None):
    value = value or document()
    settings = dict(
        solver_options=[dict(name="member_stations", value=5)],
        postprocessing=definitions() if post is None else post,
    )
    if compiler is not None:
        settings["compiler"] = compiler
    return planned(
        registry,
        document=value,
        settings=settings,
        cases=("case:1", "case:2"),
        outputs=OUTPUTS
        if any(e["kind"] != "surface" for e in value["elements"])
        else PLANE_OUTPUTS,
    )


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
@pytest.mark.parametrize("kind", ["", "frame2d", "truss2d"])
def test_signed_nested_zero_cases_and_distinct_point_envelopes(registry, topology, mode, kind):
    raw, manifest, model, plan = run(registry, document(topology, mode, kind))
    original = raw.model_dump_json()
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert raw.model_dump_json() == original
    assert bundle.quality == "passed"
    assert ResultBundle.model_validate_json(bundle.model_dump_json()) == bundle
    assert bundle.normalization.summary.case_ids == ("case:1", "case:2", "post", "nested", "zero")
    scales = {"case:1": 1, "case:2": -2, "post": 4, "nested": 2, "zero": 0}
    for row in bundle.fields:
        if row.field == "plane_stress":
            assert row.components == pytest.approx(
                (
                    1200 * scales[row.case_id],
                    0,
                    0,
                    (360 if mode == "plane-strain" else 0) * scales[row.case_id],
                ),
                abs=1e-7,
            )
            assert row.basis == (
                "raw_integration_points_global_XY"
                if row.case_id.startswith("case:")
                else "linear_combination_at_integration_points_global_XY"
            )
        if row.field == "member_force":
            assert row.components[0] == pytest.approx(
                (10.92 if mode == "plane-strain" else 12) * scales[row.case_id], abs=1e-8
            )
    assert {
        m.case_id for m in bundle.normalization.quality.metrics if m.name == "plane_reported_energy"
    } == set(scales)
    env = [
        e
        for e in bundle.normalization.envelopes
        if e.field == "plane_stress" and e.component == "SXX"
    ]
    assert len(env) == (2 if topology == "cst" else 4)
    assert len({(e.entity_id, e.point_index, e.natural_coordinates) for e in env}) == len(env)
    for e in env:
        assert e.minimum.value == pytest.approx(-2400)
        assert e.maximum.value == pytest.approx(4800)
        assert (e.minimum.case_id, e.maximum.case_id) == ("case:2", "post")
        assert e.minimum.point_index == e.point_index == e.maximum.point_index
        assert e.coordinates is not None and not e.co_occurring_vector


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("release", ["one", "both"])
def test_released_fields_and_quadratic_energy_are_recomputed(registry, topology, release):
    raw, manifest, model, plan = run(registry, document(topology, kind="frame2d", release=release))
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    mid = next(
        r
        for r in bundle.fields
        if r.field == "member_displacement"
        and r.case_id == "post"
        and r.station == pytest.approx(0.5, abs=1e-12)
    )
    expected = -4000 / (200e9 * 1e-5) * (5 / 384 if release == "both" else 1 / 192)
    assert mid.components[1] == pytest.approx(expected)
    slopes = [
        r
        for r in bundle.fields
        if r.field == "member_rotation" and r.case_id == "post" and r.station == 1
    ]
    assert abs(slopes[0].components[2]) > 1e-12
    assert all(
        r.components[2] == 0
        for r in bundle.fields
        if r.field == "nodal_rotation" and r.availability[2]
    )


def test_energy_is_not_linearly_combined_and_numerical_core_is_not_called(registry, monkeypatch):
    from fea_backend.postprocessing.plane_combinations import derive_response
    from fea_backend.solvers.native import kernel, plane

    raw, manifest, model, plan = run(registry)
    derived, _ = derive_response(
        model, raw.plane_data.result, plan.execution.settings.postprocessing
    )
    base = raw.plane_data.result.cases[0].measurements.discrete_strain_energy
    assert derived.cases[0].measurements.discrete_strain_energy == pytest.approx(16 * base)
    assert derived.cases[1].measurements.discrete_strain_energy == pytest.approx(4 * base)

    def forbidden(*args, **kwargs):
        raise AssertionError("normalization must not call a solver")

    monkeypatch.setattr(kernel, "solve", forbidden)
    monkeypatch.setattr(plane, "solve_plane", forbidden)
    assert normalize(raw, manifest, model=model, plan=plan).quality == "passed"


@pytest.mark.parametrize("damage", ["point", "member", "energy"])
def test_derived_responses_are_independently_checked(registry, monkeypatch, damage):
    import fea_backend.postprocessing.plane_bundle as module

    original = module.derive_response
    raw, manifest, model, plan = run(registry, document(kind="frame2d"))

    def corrupt(*args):
        response, factors = original(*args)
        if damage == "point":
            e = response.plane_elements[0]
            p = e.points[0]
            response = response.model_copy(
                update={
                    "plane_elements": (
                        e.model_copy(
                            update={
                                "points": (
                                    p.model_copy(
                                        update={"stress": (p.stress[0] + 100, *p.stress[1:])}
                                    ),
                                    *e.points[1:],
                                )
                            }
                        ),
                        *response.plane_elements[1:],
                    )
                }
            )
        elif damage == "member":
            m = response.members[0]
            c = m.cases[0]
            response = response.model_copy(
                update={
                    "members": (
                        m.model_copy(
                            update={
                                "cases": (
                                    c.model_copy(
                                        update={
                                            "end_actions": (
                                                c.end_actions[0] + 1,
                                                *c.end_actions[1:],
                                            )
                                        }
                                    ),
                                    *m.cases[1:],
                                )
                            }
                        ),
                    )
                }
            )
        else:
            c = response.cases[0]
            response = response.model_copy(
                update={
                    "cases": (
                        c.model_copy(
                            update={
                                "measurements": c.measurements.model_copy(
                                    update={
                                        "discrete_strain_energy": (
                                            c.measurements.discrete_strain_energy / 4
                                        )
                                    }
                                )
                            }
                        ),
                        *response.cases[1:],
                    )
                }
            )
        return response, factors

    monkeypatch.setattr(module, "derive_response", corrupt)
    assert normalize(raw, manifest, model=model, plan=plan).quality == "failed"


@pytest.mark.parametrize(
    "post,code",
    [
        (
            dict(combinations=[dict(id="bad", terms=[dict(case_id="unknown", factor=1)])]),
            "RESULT_COMBINATION_INVALID",
        ),
        (
            dict(combinations=[dict(id="case:1", terms=[dict(case_id="case:2", factor=1)])]),
            "RESULT_COMBINATION_INVALID",
        ),
        (
            dict(
                combinations=[
                    dict(id="first", terms=[dict(case_id="later", factor=1)]),
                    dict(id="later", terms=[dict(case_id="case:1", factor=1)]),
                ]
            ),
            "RESULT_COMBINATION_INVALID",
        ),
        (dict(envelopes=[dict(id="bad", case_ids=["unknown"])]), "RESULT_ENVELOPE_INVALID"),
        (
            dict(envelopes=[dict(id="bad", case_ids=["case:1", "case:1"])]),
            "RESULT_ENVELOPE_INVALID",
        ),
        (dict(envelopes=[dict(id="case:2", case_ids=["case:1"])]), "RESULT_COMBINATION_INVALID"),
        (
            dict(combinations=[dict(id="overflow", terms=[dict(case_id="case:1", factor=1e308)])]),
            "NONFINITE_RESULT",
        ),
        (dict(max_field_rows=1, **definitions()), "POSTPROCESSING_RESOURCE_LIMIT"),
    ],
)
def test_invalid_references_overflow_and_row_budget(registry, post, code):
    raw, manifest, model, plan = run(registry, post=post)
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code == code


def test_plane_envelope_metadata_rejects_wrong_point_control(registry):
    raw, manifest, model, plan = run(registry)
    envelope = next(
        e
        for e in normalize(raw, manifest, model=model, plan=plan).normalization.envelopes
        if e.point_index is not None
    )
    data = envelope.model_dump(mode="json")
    data["maximum"]["point_index"] = (data["point_index"] + 1) % 4
    with pytest.raises(ValidationError):
        EnvelopeComponent.model_validate(data)


def test_nonzero_prescribed_boundary_combination_affine_weights(registry):
    value = document()
    value["load_cases"][1]["patterns"][0]["factor"] = 1
    value["supports"] = [dict(node_id=n["id"], fixed_dofs=["UX", "UY"]) for n in value["nodes"]]
    value["loads"] = []
    prescribed = [
        dict(node_id=n["id"], dof=d, value=1e-4 if d == "UX" else 0)
        for n in value["nodes"]
        for d in ("UX", "UY")
    ]
    post = dict(
        combinations=[
            dict(
                id="mean",
                terms=[dict(case_id="case:1", factor=0.5), dict(case_id="case:2", factor=0.5)],
            )
        ]
    )
    raw, manifest, model, plan = run(
        registry, value, post, dict(prescribed_displacements=prescribed)
    )
    assert normalize(raw, manifest, model=model, plan=plan).quality == "passed"
    post["combinations"][0]["terms"][0]["factor"] = 1
    raw, manifest, model, plan = run(
        registry, value, post, dict(prescribed_displacements=prescribed)
    )
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code == "RESULT_COMBINATION_INVALID"


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_zero_strain_prescribed_translation_roundoff_is_not_a_physical_imbalance(
    registry, topology
):
    import numpy as np
    from scipy.sparse import csr_matrix

    from fea_backend.solvers.native.kernel import _diagnostics

    value = document(topology)
    value["loads"] = []
    value["load_cases"][1]["patterns"][0]["factor"] = 1
    value["supports"] = [dict(node_id=n["id"], fixed_dofs=["UX", "UY"]) for n in value["nodes"]]
    prescribed = [
        dict(node_id=n["id"], dof=d, value=1e-4 if d == "UX" else 0)
        for n in value["nodes"]
        for d in ("UX", "UY")
    ]
    raw, manifest, model, plan = run(
        registry,
        value,
        dict(
            combinations=[
                dict(
                    id="same",
                    terms=[dict(case_id="case:1", factor=0.5), dict(case_id="case:2", factor=0.5)],
                )
            ]
        ),
        dict(prescribed_displacements=prescribed),
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    assert all(
        r.components == pytest.approx((0, 0, 0, 0), abs=1e-7)
        for r in bundle.fields
        if r.field == "plane_stress"
    )
    data = raw.plane_data.result
    matrix = data.system.stiffness
    k = csr_matrix((matrix.data, matrix.indices, matrix.indptr), shape=(matrix.size, matrix.size))
    f = np.array([c.applied_loads for c in data.cases]).T
    u = np.array([c.displacements for c in data.cases]).T
    r = np.array([c.reactions for c in data.cases]).T
    r[0, 0] += 0.01
    with pytest.raises(BackendError) as error:
        _diagnostics(
            model, k, f, u, r, model.dof_map.free_indices, model.dof_map.constrained_indices, 1e-8
        )
    assert error.value.code == "NUMERICAL_RESIDUAL_FAILED"


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_independent_biaxial_patterns_preserve_component_controls(registry, topology):
    value = document(topology)
    value["supports"].append(dict(node_id="b", fixed_dofs=["UY"]))
    value["load_patterns"].append(
        dict(id="q", name="Independent vertical stress", self_weight_multiplier=0)
    )
    value["load_cases"][1]["patterns"] = [dict(pattern_id="q", factor=1)]
    value["loads"].append(
        dict(
            id="vertical",
            kind="edge_traction",
            pattern_id="q",
            target_id="e:0" if topology == "q4" else "e:1",
            edge=2 if topology == "q4" else 1,
            coordinate_system="global",
            value=[0, -600, 0],
        )
    )
    raw, manifest, model, plan = run(registry, value)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    for row in bundle.fields:
        if row.field == "plane_stress" and row.case_id == "post":
            assert row.components == pytest.approx((2400, 600, 0, 0), abs=1e-7)
    yy = [
        e
        for e in bundle.normalization.envelopes
        if e.field == "plane_stress" and e.component == "SYY"
    ]
    assert all(e.minimum.case_id == "case:2" and e.maximum.case_id == "post" for e in yy)
    assert all(
        e.minimum.value == pytest.approx(-600) and e.maximum.value == pytest.approx(600) for e in yy
    )


def test_zero_combination_cannot_hide_failed_base_quality(registry):
    raw, manifest, model, plan = run(
        registry,
        post=dict(combinations=[dict(id="zero", terms=[dict(case_id="case:1", factor=0)])]),
    )
    data = raw.model_dump(mode="json")
    data["plane_data"]["result"]["plane_elements"][0]["points"][0]["stress"][0] += 100
    from fea_backend.domain.contracts import RawResult

    assert (
        normalize(RawResult.model_validate(data), manifest, model=model, plan=plan).quality
        == "failed"
    )


def test_envelope_component_budget_is_bounded(registry):
    raw, manifest, model, plan = run(
        registry,
        post=dict(envelopes=[dict(id="env", case_ids=["case:1", "case:2"])], max_field_rows=35),
    )
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code == "POSTPROCESSING_RESOURCE_LIMIT"


def test_postprocessor_acceptance_failure_prevents_advertisement(monkeypatch):
    import fea_backend.solvers.native.plane_post_verification as module

    def broken(*args, **kwargs):
        raise AssertionError("actual post acceptance failed")

    monkeypatch.setattr(module, "post_observations", broken)
    assert production_registry(("native-plane-2d",)).available() == ()


@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
@pytest.mark.parametrize("kind", ["", "frame2d", "truss2d"])
def test_shared_q4_cst_interface_and_derived_patch_field(registry, mode, kind):
    value = document("q4", mode, kind)
    value["nodes"].extend(
        [dict(id="e", coordinates=[2, 0, 0]), dict(id="f", coordinates=[2, 1, 0])]
    )
    value["elements"].extend(
        [
            dict(
                id="tri:1",
                kind="surface",
                formulation=mode,
                node_ids=["b", "e", "f"],
                section_id="s",
            ),
            dict(
                id="tri:2",
                kind="surface",
                formulation=mode,
                node_ids=["b", "f", "c"],
                section_id="s",
            ),
        ]
    )
    value["loads"][0]["target_id"] = "tri:1"
    raw, manifest, model, plan = run(registry, value)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    tensors = [r for r in bundle.fields if r.field == "plane_stress" and r.case_id == "post"]
    assert len(tensors) == 6
    assert {r.topology for r in tensors} == {"plane3", "plane4"}
    assert all(
        r.components == pytest.approx((4800, 0, 0, 1440 if mode == "plane-strain" else 0), abs=1e-7)
        for r in tensors
    )
    env = [
        r
        for r in bundle.normalization.envelopes
        if r.field == "plane_stress" and r.component == "SXX"
    ]
    assert len(env) == 6 and len({(r.entity_id, r.point_index) for r in env}) == 6
