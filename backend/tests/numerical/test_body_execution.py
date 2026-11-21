"""Real registration and frozen Body execution, independent references and hostile raw data."""

import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, RawResult, ResultBundle, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.queries import ResultQuery
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import checksum, normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.body_adapter import ENGINE, OUTPUTS, NativeBodyAdapter
from fea_backend.solvers.native.body_verification import (
    KINDS,
    benchmark_request,
    references,
    verify,
)
from fea_backend.solvers.registry import production_registry


def plan_input(compiler=None, cases=("c",), post=None, options=(), outputs=OUTPUTS):
    return PlanInput.model_validate(
        dict(
            analysis=dict(
                kind="linear_static",
                case_ids=cases,
                output_fields=outputs,
                wall_time_seconds=60,
                memory_mib=256,
            ),
            solver=dict(allowed_engines=[ENGINE]),
            settings=dict(
                compiler=compiler or dict(constraint_policy="body_rigid_2d"),
                postprocessing=post or {},
                solver_options=options,
            ),
        )
    )


def document(kind):
    request = benchmark_request(kind)
    return request.model.model_dump(mode="json"), request.compiler.model_dump(mode="json")


@pytest.fixture(scope="module")
def registry():
    value = production_registry((ENGINE,))
    assert len(value.available()) == 1, value.excluded
    return value


def planned(registry, kind="eccentric", post=None, options=()):
    value, compiler = document(kind)
    canonical = CanonicalModel.model_validate(value)
    requested = plan_input(
        compiler, cases=tuple(c.id for c in canonical.load_cases), post=post, options=options
    )
    preview = Planner(registry).preview(
        canonical, UUID(int=220), content_hash(canonical), requested, ResourceLimits()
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
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=221))
    manifest = ResultManifest(
        result_id=UUID(int=222),
        revision_id=plan.revision_id,
        plan_id=plan.plan_id,
        attempt_id=raw.attempt_id,
        engine=ENGINE,
        engine_version=plan.solver.engine_version,
        adapter_version=plan.solver.adapter_version,
        artifacts=(),
    )
    return raw, manifest, model, plan


@pytest.mark.parametrize("kind", KINDS)
def test_frozen_adapter_shared_fields_and_independent_quality(registry, kind):
    raw, manifest, model, plan = planned(registry, kind)
    before = model.canonical_snapshot
    raw = RawResult.model_validate_json(raw.model_dump_json())
    assert raw.body_data is not None and not raw.fields
    assert not raw.body_data.result.quality_certified
    assert not raw.body_data.result.publication_ready
    assert raw.body_data.result.reduction.application == "native_transform_once"
    assert raw.body_data.result.factorizations == (0 if kind == "fully-prescribed" else 1)
    assert plan.execution.result_schema_version == "fea-body-execution/1.0"
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert ResultBundle.model_validate_json(bundle.model_dump_json()) == bundle
    assert bundle.quality == "passed" and not bundle.normalization.quality.design_code_checked
    assert bundle.manifest.raw_checksum == checksum(raw.model_dump(mode="json"))
    assert bundle.normalization.compiled_hash == model.compiled_hash
    for case, node, dof, expected in references(kind):
        field = "nodal_rotation" if dof == "RZ" else "nodal_translation"
        row = next(
            r
            for r in bundle.fields
            if r.field == field and r.entity_id == node and r.case_id == case
        )
        assert row.components[2 if dof == "RZ" else 0 if dof == "UX" else 1] == pytest.approx(
            expected, rel=1e-11, abs=1e-13
        )
    assert model.canonical_snapshot == before
    assert bundle.normalization.summary.field_rows == len(bundle.fields)


def test_constraint_actions_and_physical_supports_have_separate_masks(registry):
    raw, manifest, model, plan = planned(registry)
    bundle = normalize(raw, manifest, model=model, plan=plan)

    def row(node, field):
        return next(r for r in bundle.fields if r.entity_id == node and r.field == field)

    assert row("r", "constraint_moment").components == (None, None, pytest.approx(-75))
    assert row("s", "constraint_moment").components == (None, None, pytest.approx(-125 / 7))
    assert row("s", "constraint_moment").availability == (False, False, True)
    assert row("s", "nodal_rotation").components[2] == pytest.approx(1 / 280)
    assert row("s", "constraint_force").components[:2] == pytest.approx((-300 / 7, 25 / 7))
    assert not any(row("s", "support_moment").availability)
    assert row("a0", "support_moment").availability[2]
    assert ResultQuery(field="constraint_moment", components=("MZ",)).field == "constraint_moment"


@pytest.mark.parametrize(
    "target",
    [
        "manifest-attempt",
        "manifest-engine",
        "plan-id",
        "plan-hash",
        "revision",
        "compiled",
        "request",
    ],
)
def test_raw_and_manifest_binding_cannot_be_reassigned(registry, target):
    raw, manifest, model, plan = planned(registry)
    data = raw.model_dump(mode="json")
    if target == "manifest-attempt":
        manifest = manifest.model_copy(update=dict(attempt_id=uuid4()))
    elif target == "manifest-engine":
        manifest = manifest.model_copy(update=dict(engine="native-2d"))
    elif target == "plan-id":
        data["body_data"]["plan_id"] = str(uuid4())
    elif target == "plan-hash":
        data["body_data"]["plan_hash"] = "sha256:" + "0" * 64
    else:
        key = {"revision": "revision_hash", "compiled": "compiled_hash", "request": "request_hash"}[
            target
        ]
        data["body_data"]["result"][key] = "sha256:" + "0" * 64
    with pytest.raises(BackendError):
        normalize(RawResult.model_validate(data), manifest, model=model, plan=plan)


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
def test_forged_physical_vectors_or_matrices_fail_shared_quality(registry, field):
    raw, manifest, model, plan = planned(registry)
    data = raw.model_dump(mode="json")
    result = data["body_data"]["result"]
    if field in {"stiffness", "reduced_stiffness"}:
        result[field]["data"][0] += 10
    else:
        result["cases"][0][field][0] += 10
    bundle = normalize(RawResult.model_validate(data), manifest, model=model, plan=plan)
    assert bundle.quality == "failed"


@pytest.mark.parametrize("policy", ["reject", "body_rigid_offline"])
def test_production_requires_its_explicit_policy(registry, policy):
    canonical = CanonicalModel.model_validate(document("eccentric")[0])
    requested = plan_input(dict(constraint_policy=policy))
    preview = Planner(registry).preview(
        canonical, UUID(int=220), content_hash(canonical), requested, ResourceLimits()
    )
    assert preview.plan is None


@pytest.mark.parametrize(
    "damage",
    [
        "diaphragm",
        "equal",
        "source-combination",
        "derived-combination",
        "envelope",
        "output",
        "option",
        "no-constraint",
    ],
)
def test_unverified_combinations_or_features_never_get_an_body_plan(registry, damage):
    source = document("eccentric")[0]
    request = plan_input().model_dump(mode="json")
    if damage in {"diaphragm", "equal"}:
        source["constraints"][0].pop("body")
        source["constraints"][0]["kind"] = "Diaphragm" if damage == "diaphragm" else "Equal"
    elif damage == "no-constraint":
        source["constraints"] = []
    elif damage == "source-combination":
        source["load_combinations"] = [
            dict(id="sum", kind="linear_add", cases=[dict(case_id="c", factor=2)])
        ]
    elif damage == "derived-combination":
        request["settings"]["postprocessing"]["combinations"] = [
            dict(id="sum", terms=[dict(case_id="c", factor=2)])
        ]
    elif damage == "envelope":
        request["settings"]["postprocessing"]["envelopes"] = [dict(id="env", case_ids=["c"])]
    elif damage == "output":
        request["analysis"]["output_fields"] = ["plane_stress"]
    else:
        request["settings"]["solver_options"] = [dict(name="penalty", value=1000)]
    canonical = CanonicalModel.model_validate(source)
    preview = Planner(registry).preview(
        canonical,
        UUID(int=220),
        content_hash(canonical),
        PlanInput.model_validate(request),
        ResourceLimits(),
    )
    assert preview.plan is None


def test_frozen_payload_and_compiler_mapping_are_verified(registry):
    raw, manifest, model, plan = planned(registry)
    adapter = NativeBodyAdapter()
    prepared = adapter.prepare(model, plan)
    with pytest.raises(BackendError, match="Prepared Body"):
        adapter.solve(prepared.model_copy(update=dict(payload=b"{}")), UUID(int=222))
    changed_offsets = list(model.body_reduction.offsets)
    changed_offsets[0] = 0.2
    wrong_reduction = model.body_reduction.model_copy(update=dict(offsets=tuple(changed_offsets)))
    with pytest.raises(BackendError):
        adapter.prepare(model.model_copy(update=dict(body_reduction=wrong_reduction)), plan)
    with pytest.raises(BackendError):
        adapter.prepare(model.model_copy(update=dict(compiled_hash="sha256:" + "0" * 64)), plan)
    with pytest.raises(BackendError, match="row budget"):
        raw, manifest, model, plan = planned(registry, post=dict(max_field_rows=1))
        normalize(raw, manifest, model=model, plan=plan)


def test_verification_is_stable_and_opt_in(registry):
    assert not production_registry().available()
    assert verify(NativeBodyAdapter()) == registry.available()[0].verification


def test_failed_independent_calibration_cannot_advertise_the_engine(monkeypatch):
    from fea_backend.solvers.native import body_verification

    monkeypatch.setattr(
        body_verification,
        "check_body",
        lambda *a, **kw: SimpleNamespace(quality=SimpleNamespace(status="failed")),
    )
    value = production_registry((ENGINE,))
    assert not value.available() and value.excluded


def test_declared_case_budget_is_rejected_even_for_one_requested_case(registry):
    source = document("eccentric")[0]
    source["load_cases"] += [
        dict(id=f"extra{i}", kind="linear_static", patterns=[dict(pattern_id="p", factor=i)])
        for i in range(32)
    ]
    canonical = CanonicalModel.model_validate(source)
    preview = Planner(registry).preview(
        canonical, UUID(int=220), content_hash(canonical), plan_input(), ResourceLimits()
    )
    assert preview.plan is None
    assert any(
        "MPC_RESOURCE_LIMIT" in reason
        for candidate in preview.candidates
        for reason in candidate.reasons
    )


@pytest.mark.parametrize("normalized", [False, True])
def test_generic_solve_cli_selects_body_explicitly(tmp_path, capsys, normalized):
    from fea_backend.cli import main

    model, compiler = document("eccentric")
    source = tmp_path / "model.json"
    source.write_text(json.dumps(model), encoding="utf-8")
    request = tmp_path / "plan-input.json"
    request.write_text(plan_input(compiler).model_dump_json(), encoding="utf-8")
    arguments = [
        "solve-model",
        str(source),
        "--request",
        str(request),
        "--engine",
        ENGINE,
        "--revision-id",
        str(UUID(int=220)),
    ]
    if normalized:
        arguments.append("--normalize")
    assert main(arguments) == 0
    data = json.loads(capsys.readouterr().out)
    if normalized:
        assert (
            data["quality"] == "passed" and data["normalization"]["quality"]["status"] == "passed"
        )
    else:
        assert data["body_data"]["schema_version"] == "fea-body-execution/1.0"


def test_spatial_body_compilation_and_production_are_separate(registry):
    from fea_backend.domain.compilation import CompileSettings
    from tests.numerical.test_body_rigid import spatial_source

    canonical = CanonicalModel.model_validate(spatial_source())
    compiled = compile_model(
        canonical,
        CompileRequest(
            revision_id=UUID(int=2220),
            revision_hash=content_hash(canonical),
            settings=CompileSettings(constraint_policy="body_rigid_2d"),
        ),
    )
    assert compiled.model is None
    assert "UNSUPPORTED_FEATURE" in {i.code for i in compiled.report.issues}
    requested = plan_input(cases=tuple(c.id for c in canonical.load_cases))
    preview = Planner(registry).preview(
        canonical, UUID(int=2220), content_hash(canonical), requested, ResourceLimits()
    )
    assert preview.plan is None and preview.code == "PLAN_MODEL_INVALID"
