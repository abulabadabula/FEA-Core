import pytest

from fea_backend.domain.results import PostprocessSettings
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.solvers.native.frame3d.verification import benchmark_model as spatial_benchmark
from fea_backend.solvers.native.verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.postprocessing.helpers import planned, point


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-2d", "native-3d"))
    assert len(value.available()) == 2, value.excluded
    return value


def two_cases():
    value = benchmark_model()
    value["loads"][0]["force"] = [1000, -1000, 0]
    value["load_patterns"].append(dict(id="pattern:2", name="other", self_weight_multiplier=0))
    value["loads"].append(
        dict(
            id="load:2",
            kind="nodal",
            target_id="node:j",
            pattern_id="pattern:2",
            force=[-2000, -2000, 0],
            moment=[0, 0, 0],
        )
    )
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="pattern:2", factor=1)])
    )
    value["load_combinations"] = [
        dict(
            id="combo:engine",
            kind="linear_add",
            cases=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
        )
    ]
    return value


def test_shared_linear_add_matches_independent_engine_case_and_component_envelope(registry):
    settings = PostprocessSettings.model_validate(
        dict(
            combinations=[
                dict(
                    id="combo:shared",
                    terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
                )
            ],
            envelopes=[dict(id="env:1", case_ids=["case:1", "case:2"])],
        )
    )
    raw, manifest, model, plan = planned(registry, two_cases(), policy=settings)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.issues
    for field in ("nodal_translation", "member_force", "member_moment", "member_displacement"):
        first = point(
            bundle,
            field,
            case="combo:engine",
            entity="node:j" if field == "nodal_translation" else "member:1",
        )
        other = point(
            bundle, field, case="combo:shared", entity=first.entity_id, station=first.station
        )
        assert first.availability == other.availability
        for a, b in zip(first.components, other.components, strict=True):
            if a is not None:
                assert a == pytest.approx(b, rel=2e-10, abs=1e-9)
    rows = [
        r
        for r in bundle.normalization.envelopes
        if r.field == "nodal_translation" and r.entity_id == "node:j"
    ]
    ux, uy, uz = rows
    assert ux.maximum.case_id == "case:1" and uy.minimum.case_id == "case:2"
    assert ux.maximum.value == pytest.approx(1000 * 3 / (200e9 * 0.01), rel=2e-11)
    assert not uz.available and uz.minimum is None and uz.maximum is None
    assert all(not r.co_occurring_vector for r in rows)


@pytest.mark.parametrize(
    "settings,code",
    [
        (
            dict(combinations=[dict(id="combo:bad", terms=[dict(case_id="missing", factor=1)])]),
            "RESULT_COMBINATION_INVALID",
        ),
        (dict(envelopes=[dict(id="env:bad", case_ids=["missing"])]), "RESULT_ENVELOPE_INVALID"),
    ],
)
def test_unknown_and_incompatible_result_references_are_rejected(registry, settings, code):
    raw, manifest, model, plan = planned(
        registry, policy=PostprocessSettings.model_validate(settings)
    )
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code == code


@pytest.mark.parametrize(
    "damage", ["reaction", "displacement", "load", "sample_sign", "member_joint", "missing_samples"]
)
def test_corrupted_numerical_data_produces_failed_quality_not_succeeded(registry, damage):
    raw, manifest, model, plan = planned(registry)
    data = raw.native_data
    case = data.cases[0]
    if damage in {"reaction", "displacement", "load"}:
        name, index = {
            "reaction": ("reactions", 1),
            "displacement": ("displacements", 4),
            "load": ("applied_loads", 4),
        }[damage]
        values = list(getattr(case, name))
        values[index] += 10
        data = data.model_copy(update={"cases": (case.model_copy(update={name: tuple(values)}),)})
    else:
        member = data.members[0]
        member_case = member.cases[0]
        if damage == "sample_sign":
            samples = list(member_case.samples)
            samples[0] = samples[0].model_copy(
                update={"bending_moment": -samples[0].bending_moment}
            )
            member_case = member_case.model_copy(update={"samples": tuple(samples)})
        elif damage == "member_joint":
            values = list(member_case.local_displacements)
            values[4] += 0.001
            member_case = member_case.model_copy(update={"local_displacements": tuple(values)})
        else:
            member_case = member_case.model_copy(update={"samples": ()})
        data = data.model_copy(
            update={"members": (member.model_copy(update={"cases": (member_case,)}),)}
        )
    bundle = normalize(
        raw.model_copy(update={"native_data": data}), manifest, model=model, plan=plan
    )
    assert bundle.quality == "failed"
    assert bundle.normalization.quality.status == "failed" and bundle.issues
    assert any(m.status == "failed" for m in bundle.normalization.quality.metrics)


def test_consistently_zeroed_global_results_cannot_hide_compiled_external_load(registry):
    raw, manifest, model, plan = planned(registry)
    case = raw.native_data.cases[0]
    zero = (0.0,) * len(case.displacements)
    case = case.model_copy(update=dict(displacements=zero, applied_loads=zero, reactions=zero))
    data = raw.native_data.model_copy(update={"cases": (case,)})
    bundle = normalize(
        raw.model_copy(update={"native_data": data}), manifest, model=model, plan=plan
    )
    assert bundle.quality == "failed"
    assert (
        next(
            m for m in bundle.normalization.quality.metrics if m.name == "equivalent_load_force"
        ).status
        == "failed"
    )


def test_moment_errors_are_not_hidden_by_large_axial_force_norm(registry):
    value = benchmark_model()
    value["loads"][0]["force"] = [1e12, 0, 0]
    raw, manifest, model, plan = planned(registry, value)
    case = raw.native_data.cases[0]
    r = list(case.reactions)
    r[2] += 0.01
    data = raw.native_data.model_copy(
        update={"cases": (case.model_copy(update={"reactions": tuple(r)}),)}
    )
    bundle = normalize(
        raw.model_copy(update={"native_data": data}), manifest, model=model, plan=plan
    )
    metric = next(
        m for m in bundle.normalization.quality.metrics if m.name == "reported_reaction_moment"
    )
    assert metric.unit == "N*m" and metric.status == "failed"
    assert metric.failure_limit < 0.01


def test_soft_error_yields_warning_and_diagnostic_report(registry):
    raw, manifest, model, plan = planned(registry)
    case = raw.native_data.cases[0]
    r = list(case.reactions)
    r[2] += 5e-6
    data = raw.native_data.model_copy(
        update={"cases": (case.model_copy(update={"reactions": tuple(r)}),)}
    )
    bundle = normalize(
        raw.model_copy(update={"native_data": data}), manifest, model=model, plan=plan
    )
    assert bundle.quality == "warning" and bundle.issues
    assert all(m.status != "failed" for m in bundle.normalization.quality.metrics)


@pytest.mark.parametrize("damage", ["manifest", "nonfinite", "model", "child_station"])
def test_unsafe_or_foreign_payloads_cannot_normalize(registry, damage):
    document = spatial_benchmark() if damage == "child_station" else None
    raw, manifest, model, plan = planned(
        registry, document, engine="native-3d" if document else "native-2d"
    )
    if damage == "manifest":
        manifest = manifest.model_copy(update={"engine": "foreign"})
    elif damage == "nonfinite":
        case = raw.native_data.cases[0]
        values = list(case.displacements)
        values[0] = float("nan")
        raw = raw.model_copy(
            update={
                "native_data": raw.native_data.model_copy(
                    update={"cases": (case.model_copy(update={"displacements": tuple(values)}),)}
                )
            }
        )
    elif damage == "model":
        model = model.model_copy(update={"loads": ()})
    else:
        member = raw.spatial_data.submembers[0].model_copy(update={"station_start": 0.2})
        raw = raw.model_copy(
            update={"spatial_data": raw.spatial_data.model_copy(update={"submembers": (member,)})}
        )
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code in {
        "RESULT_BINDING_INVALID",
        "RESULT_INPUT_INVALID",
        "PLAN_MODEL_MISMATCH",
        "RESULT_MAPPING_INVALID",
    }


def test_general_rotated_spatial_beam_and_true_internal_release_rotation(registry):
    value = spatial_benchmark()
    value["elements"][0]["rotation"] = 0.4
    value["loads"][0].update(force=[1000, -800, 600], moment=[200, 50, -70])
    raw, manifest, model, plan = planned(registry, value, engine="native-3d")
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed", bundle.issues
    assert point(bundle, "member_force", station=3).availability == (True, True, True)


def test_field_row_budget_and_policy_freeze_are_enforced(registry):
    settings = PostprocessSettings(max_field_rows=1)
    raw, manifest, model, plan = planned(registry, policy=settings)
    with pytest.raises(BackendError) as error:
        normalize(raw, manifest, model=model, plan=plan)
    assert error.value.code == "POSTPROCESSING_RESOURCE_LIMIT"
