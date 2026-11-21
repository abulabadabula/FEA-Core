"""Real frozen plans and shared plane rows, with adversarial publication boundaries."""

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import (
    PlanInput,
    RawResult,
    ResultBundle,
    ResultField,
    ResultManifest,
)
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import checksum, normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.native.plane_verification import verification_report
from fea_backend.solvers.registry import production_registry
from tests.numerical.plane2d.test_frozen_loads import frozen_request

OUTPUTS = ("nodal_translation", "support_force", "plane_stress", "plane_strain")


def plan_input(settings=None, outputs=OUTPUTS, cases=("c",)):
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=cases,
                output_fields=outputs,
                wall_time_seconds=60,
                memory_mib=256,
            ),
            solver=dict(allowed_engines=["native-plane-2d"]),
            settings=settings or dict(postprocessing={}),
        )
    )


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-plane-2d",))
    assert len(value.available()) == 1, value.excluded
    return value


def planned(
    registry,
    *,
    document=None,
    topology="q4",
    mode="plane-stress",
    settings=None,
    cases=("c",),
    outputs=OUTPUTS,
):
    value = frozen_request(topology=topology, n=2, mode=mode)
    canonical = CanonicalModel.model_validate(document or value["model"])
    preview = Planner(registry).preview(
        canonical,
        UUID(int=20),
        content_hash(canonical),
        plan_input(settings, outputs=outputs, cases=cases),
        ResourceLimits(),
    )
    assert preview.plan is not None, preview
    plan = preview.plan
    model = compile_model(
        canonical,
        CompileRequest(
            revision_id=plan.revision_id,
            revision_hash=plan.revision_hash,
            settings=plan.execution.settings.compiler,
        ),
    ).model
    assert model is not None
    adapter = require_frozen_adapter(plan, model, registry).adapter
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=111))
    manifest = ResultManifest(
        result_id=UUID(int=211),
        revision_id=plan.revision_id,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=plan.solver.engine,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    return raw, manifest, model, plan


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_shared_rows_preserve_raw_points_physical_masks_and_sigma_zz(registry, topology, mode):
    raw, manifest, model, plan = planned(registry, topology=topology, mode=mode)
    raw = RawResult.model_validate_json(raw.model_dump_json())
    assert not raw.fields and raw.plane_data is not None
    assert plan.execution.result_schema_version == "fea-plane-execution/1.0"
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert ResultBundle.model_validate_json(bundle.model_dump_json()) == bundle
    assert bundle.quality == "passed"
    info = bundle.normalization
    assert info.policy_hash == checksum(
        plan.execution.settings.postprocessing.model_dump(mode="json")
    )
    assert info.axes == ("static_case", "entity", "integration_point", "component")
    assert info.member_signs == "not_applicable_plane_tensor"
    assert info.summary.extrema_basis == "raw_integration_points"
    assert not info.quality.design_code_checked
    points = [r for r in bundle.fields if r.field == "plane_stress"]
    assert len(points) == (8 if topology == "cst" else 16)
    for row in points:
        assert row.unit == "Pa" and row.component_names == ("SXX", "SYY", "TXY", "SZZ")
        assert row.components == pytest.approx(
            (1200, 0, 0, 360 if mode == "plane-strain" else 0), abs=1e-8
        )
        assert row.station is None and row.local_axes is None and row.integration_measure > 0
        assert (
            row.natural_coordinates is not None and row.basis == "raw_integration_points_global_XY"
        )
    strains = [r for r in bundle.fields if r.field == "plane_strain"]
    assert all(r.unit == "1" and r.component_names == ("EXX", "EYY", "GXY", "EZZ") for r in strains)
    for row in bundle.fields:
        if row.field == "nodal_translation":
            assert row.components[2] is None and row.availability == (True, True, False)
    control = next(
        e.maximum
        for e in info.summary.extrema
        if e.field == "plane_stress" and e.component == "SXX"
    )
    assert (
        control.point_index is not None
        and control.coordinates is not None
        and control.natural_coordinates is not None
    )
    assert (
        bundle.manifest.attempt_id == raw.attempt_id
        and bundle.manifest.raw_checksum == info.raw_checksum
    )


@pytest.mark.parametrize(
    "target", ["plan", "revision", "attempt", "engine", "recovery", "mixed_payload", "raw_fields"]
)
def test_cross_plan_attempt_engine_and_payload_rejected(registry, target):
    raw, manifest, model, plan = planned(registry)
    if target in {"plan", "revision"}:
        raw = raw.model_copy(
            update={"plane_data": raw.plane_data.model_copy(update={target + "_id": uuid4()})}
        )
    elif target == "attempt":
        manifest = manifest.model_copy(update={"attempt_id": uuid4()})
    elif target == "engine":
        raw = raw.model_copy(
            update={"plane_data": raw.plane_data.model_copy(update={"engine_version": "other"})}
        )
    elif target == "recovery":
        raw = raw.model_copy(
            update={"plane_data": raw.plane_data.model_copy(update={"recovery_version": "other"})}
        )
    elif target == "mixed_payload":
        # A second incompatible payload cannot be silently preferred over the plane one.
        from tests.numerical.postprocessing.helpers import planned as beam_planned

        beam, _, _, _ = beam_planned(production_registry(("native-2d",)))
        raw = raw.model_copy(update={"native_data": beam.native_data})
    else:
        bundle = normalize(raw, manifest, model=model, plan=plan)
        raw = raw.model_copy(update={"fields": bundle.fields[:1]})
    with pytest.raises(BackendError) as caught:
        normalize(raw, manifest, model=model, plan=plan)
    assert caught.value.code in {"RESULT_BINDING_INVALID", "RESULT_INPUT_INVALID"}


def test_independent_failure_reaches_shared_quality_gate(registry):
    raw, manifest, model, plan = planned(registry)
    data = raw.model_dump(mode="json")
    data["plane_data"]["result"]["plane_elements"][0]["points"][0]["sigma_zz"] += 100
    bundle = normalize(RawResult.model_validate(data), manifest, model=model, plan=plan)
    assert bundle.quality == "failed" and any(
        m.status == "failed" for m in bundle.normalization.quality.metrics
    )


@pytest.mark.parametrize(
    "change",
    [
        "point_index",
        "natural_coordinates",
        "integration_measure",
        "basis",
        "names",
        "mask",
        "station",
        "local",
        "topology",
    ],
)
def test_plane_field_requires_full_physical_metadata(registry, change):
    raw, manifest, model, plan = planned(registry, topology="cst")
    row = next(
        r
        for r in normalize(raw, manifest, model=model, plan=plan).fields
        if r.field == "plane_stress"
    )
    value = row.model_dump(mode="json")
    if change in {"point_index", "natural_coordinates", "integration_measure", "basis"}:
        del value[change]
    elif change == "names":
        value["component_names"] = ["x", "y", "z", "zz"]
    elif change == "mask":
        value["availability"][3], value["components"][3] = False, None
    elif change == "station":
        value["station"] = 0.0
    elif change == "local":
        value["coordinate_system"] = "local"
    else:
        value["point_index"] = 1
    with pytest.raises(ValidationError):
        ResultField.model_validate(value)


@pytest.mark.parametrize("feature", ["rotation", "unsupported_output"])
def test_unsupported_features_rejected_by_whole_rule_before_plan(registry, feature):
    value = frozen_request()["model"]
    settings = dict(postprocessing={})
    outputs = OUTPUTS
    if feature == "rotation":
        outputs += ("nodal_rotation",)
    elif feature == "member":
        value["sections"].append(dict(id="beam", kind="truss2d", material_id="m", A=0.01))
        value["elements"].append(
            dict(id="beam:element", kind="truss2d", node_ids=["n:0:0", "n:1:0"], section_id="beam")
        )
    elif feature == "unsupported_output":
        outputs += ("modal_mass",)
    elif feature == "extra_combination":
        settings["postprocessing"]["combinations"] = [
            dict(id="extra", terms=[dict(case_id="c", factor=2)])
        ]
    else:
        settings["postprocessing"]["envelopes"] = [dict(id="env", case_ids=["c"])]
    canonical = CanonicalModel.model_validate(value)
    preview = Planner(registry).preview(
        canonical,
        UUID(int=20),
        content_hash(canonical),
        plan_input(settings, outputs),
        ResourceLimits(),
    )
    assert preview.plan is None and preview.code == "SOLVER_CAPABILITY_UNSUPPORTED"
    assert preview.candidates[0].code == "CAPABILITY_MISMATCH"


def test_model_linear_combination_is_checked_and_normalized(registry):
    value = frozen_request()["model"]
    value["load_combinations"] = [
        dict(id="combo", kind="linear_add", cases=[dict(case_id="c", factor=2)])
    ]
    raw, manifest, model, plan = planned(registry, document=value, cases=("c", "combo"))
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    assert {r.case_id for r in bundle.fields} == {"c", "combo"}
    assert all(
        r.components[0] == pytest.approx(2400)
        for r in bundle.fields
        if r.field == "plane_stress" and r.case_id == "combo"
    )


def test_row_budget_fails_before_large_output(registry):
    raw, manifest, model, plan = planned(
        registry, settings=dict(postprocessing=dict(max_field_rows=1))
    )
    with pytest.raises(BackendError, match="row limit") as caught:
        normalize(raw, manifest, model=model, plan=plan)
    assert caught.value.code == "POSTPROCESSING_RESOURCE_LIMIT"


def test_plane_engine_requires_explicit_allowlist_and_real_analytic_receipt(registry):
    assert production_registry().available() == ()
    assert production_registry(("native-2d",)).available()[0].capabilities.engine == "native-2d"
    report = verification_report(NativePlaneAdapter())
    assert len(report["observations"]) >= 50
    assert (
        registry.available()[0].verification.suite_version == "native-plane-analytic-acceptance/3"
    )


@pytest.mark.parametrize("topology", ["cst", "q4"])
def test_production_prescribed_shear_uses_engineering_gamma_and_checks_free_node(
    registry, topology
):
    value = frozen_request(topology=topology, n=2)["model"]
    value["loads"], value["supports"] = [], []
    prescribed = []
    for node in value["nodes"]:
        x, y, _ = node["coordinates"]
        if x == y == 0.5:
            node["coordinates"] = [0.39, 0.57, 0]
        else:
            value["supports"].append(dict(node_id=node["id"], fixed_dofs=["UX", "UY"]))
            prescribed.extend(
                [
                    dict(node_id=node["id"], dof="UX", value=0.001 * y),
                    dict(node_id=node["id"], dof="UY", value=0.001 * x),
                ]
            )
    raw, manifest, model, plan = planned(
        registry,
        document=value,
        settings=dict(compiler=dict(prescribed_displacements=prescribed), postprocessing={}),
    )
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert bundle.quality == "passed"
    for row in bundle.fields:
        if row.field == "plane_strain":
            assert row.components[2] == pytest.approx(0.002, rel=1e-12)
        if row.field == "plane_stress":
            assert row.components[2] == pytest.approx(200e9 / 2.6 * 0.002, rel=1e-12)


def test_plane_verification_failure_prevents_advertisement(monkeypatch):
    import fea_backend.solvers.native.plane_verification as acceptance

    def fail(*args, **kwargs):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Injected failed acceptance")

    monkeypatch.setattr(acceptance, "solve_plane", fail)
    unavailable = production_registry(("native-plane-2d",))
    assert unavailable.available() == ()
    assert unavailable.excluded[0].code == "ENGINE_INITIALIZATION_FAILED"
