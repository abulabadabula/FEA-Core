"""Real registration and frozen Equal execution, independent references and hostile raw data."""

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
from fea_backend.solvers.native.equal_adapter import ENGINE, OUTPUTS, NativeEqualAdapter
from fea_backend.solvers.native.equal_verification import benchmark_model, verify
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
                compiler=compiler or dict(constraint_policy="equal_2d"),
                postprocessing=post or {},
                solver_options=options,
            ),
        )
    )


def document(kind):
    value = benchmark_model(kind)
    compiler = dict(constraint_policy="equal_2d")
    if kind == "settlement":
        compiler["prescribed_displacements"] = [dict(node_id="a0", dof="UX", value=0.2)]
        value["load_cases"].append(
            dict(id="reverse", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
        )
    elif kind == "prescribed":
        value["supports"][1]["fixed_dofs"].append("UX")
        compiler["prescribed_displacements"] = [dict(node_id="b0", dof="UX", value=0.05)]
    return value, compiler


@pytest.fixture(scope="module")
def registry():
    value = production_registry((ENGINE,))
    assert len(value.available()) == 1, value.excluded
    return value


def planned(registry, kind="axial", post=None, options=()):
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


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("axial", 0.1),
        ("settlement", 1 / 6),
        ("prescribed", 0.05),
        ("frame", -0.1),
        ("hinge", -0.095),
        ("mixed", 0.1),
        ("uniform-local", -0.1125),
        ("uniform-global", -0.1125),
        ("self-weight", -0.225),
    ],
)
def test_frozen_adapter_shared_fields_and_independent_quality(registry, kind, expected):
    raw, manifest, model, plan = planned(registry, kind)
    before = model.canonical_snapshot
    raw = RawResult.model_validate_json(raw.model_dump_json())
    assert raw.equal_data is not None and not raw.fields
    assert (
        not raw.equal_data.result.quality_certified and not raw.equal_data.result.publication_ready
    )
    assert raw.equal_data.result.reduction.application == "native_transform_once"
    assert plan.execution.result_schema_version == "fea-equal-execution/1.0"
    bundle = normalize(raw, manifest, model=model, plan=plan)
    assert ResultBundle.model_validate_json(bundle.model_dump_json()) == bundle
    assert bundle.quality == "passed" and not bundle.normalization.quality.design_code_checked
    assert bundle.manifest.raw_checksum == checksum(raw.model_dump(mode="json"))
    assert bundle.normalization.policy_hash == checksum(
        plan.execution.settings.postprocessing.model_dump(mode="json")
    )
    assert bundle.normalization.compiled_hash == model.compiled_hash
    row = next(
        r
        for r in bundle.fields
        if r.field == "nodal_translation" and r.entity_id == "b0" and r.case_id == "c"
    )
    beam = kind in {"frame", "hinge", "uniform-local", "uniform-global", "self-weight"}
    assert row.components[1 if beam else 0] == pytest.approx(expected, rel=1e-11)
    if kind == "settlement":
        row = next(
            r
            for r in bundle.fields
            if r.field == "nodal_translation" and r.entity_id == "b0" and r.case_id == "reverse"
        )
        assert row.components[0] == pytest.approx(1 / 60)
    assert model.canonical_snapshot == before
    assert bundle.normalization.summary.field_rows == len(bundle.fields)


def test_constraint_actions_and_physical_supports_have_separate_masks(registry):
    raw, manifest, model, plan = planned(registry)
    bundle = normalize(raw, manifest, model=model, plan=plan)
    for node, expected in (("b0", -200), ("b1", 200)):
        action = next(
            r for r in bundle.fields if r.entity_id == node and r.field == "constraint_force"
        )
        support = next(
            r for r in bundle.fields if r.entity_id == node and r.field == "support_force"
        )
        assert action.components == (pytest.approx(expected), None, None)
        assert action.availability == (True, False, False)
        assert support.components[0] is None and not support.availability[0]
        assert action.location == "node" and support.location == "support"
    assert ResultQuery(field="constraint_force", components=("FX",)).field == "constraint_force"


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
        data["equal_data"]["plan_id"] = str(uuid4())
    elif target == "plan-hash":
        data["equal_data"]["plan_hash"] = "sha256:" + "0" * 64
    else:
        key = {"revision": "revision_hash", "compiled": "compiled_hash", "request": "request_hash"}[
            target
        ]
        data["equal_data"]["result"][key] = "sha256:" + "0" * 64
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
    result = data["equal_data"]["result"]
    if field in {"stiffness", "reduced_stiffness"}:
        result[field]["data"][0] += 10
    else:
        result["cases"][0][field][0] += 10
    bundle = normalize(RawResult.model_validate(data), manifest, model=model, plan=plan)
    assert bundle.quality == "failed"


@pytest.mark.parametrize("policy", ["reject", "equal_2d_offline"])
def test_production_requires_its_explicit_policy(registry, policy):
    canonical = CanonicalModel.model_validate(benchmark_model())
    requested = plan_input(dict(constraint_policy=policy))
    preview = Planner(registry).preview(
        canonical, UUID(int=220), content_hash(canonical), requested, ResourceLimits()
    )
    assert preview.plan is None


@pytest.mark.parametrize(
    "damage",
    [
        "body",
        "diaphragm",
        "source-combination",
        "derived-combination",
        "envelope",
        "output",
        "option",
        "no-constraint",
    ],
)
def test_unverified_combinations_or_features_never_get_an_equal_plan(registry, damage):
    source = benchmark_model()
    request = plan_input().model_dump(mode="json")
    if damage in {"body", "diaphragm"}:
        source["constraints"][0]["kind"] = "Body" if damage == "body" else "Diaphragm"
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
    adapter = NativeEqualAdapter()
    prepared = adapter.prepare(model, plan)
    with pytest.raises(BackendError, match="Prepared Equal"):
        adapter.solve(prepared.model_copy(update=dict(payload=b"{}")), UUID(int=222))
    changed_offsets = list(model.equal_reduction.offsets)
    changed_offsets[0] = 0.2
    wrong_reduction = model.equal_reduction.model_copy(update=dict(offsets=tuple(changed_offsets)))
    with pytest.raises(BackendError):
        adapter.prepare(model.model_copy(update=dict(equal_reduction=wrong_reduction)), plan)
    with pytest.raises(BackendError):
        adapter.prepare(model.model_copy(update=dict(compiled_hash="sha256:" + "0" * 64)), plan)
    with pytest.raises(BackendError, match="row budget"):
        raw, manifest, model, plan = planned(registry, post=dict(max_field_rows=1))
        normalize(raw, manifest, model=model, plan=plan)


def test_verification_is_stable_and_opt_in(registry):
    assert not production_registry().available()
    assert verify(NativeEqualAdapter()) == registry.available()[0].verification


def test_failed_independent_calibration_cannot_advertise_the_engine(monkeypatch):
    from fea_backend.solvers.native import equal_verification

    monkeypatch.setattr(
        equal_verification,
        "check_equal",
        lambda *a, **kw: SimpleNamespace(quality=SimpleNamespace(status="failed")),
    )
    value = production_registry((ENGINE,))
    assert not value.available() and value.excluded


def test_declared_case_budget_is_rejected_even_for_one_requested_case(registry):
    source = benchmark_model()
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
def test_generic_solve_cli_selects_equal_explicitly(tmp_path, capsys, normalized):
    from fea_backend.cli import main

    model, compiler = document("axial")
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
        assert data["equal_data"]["schema_version"] == "fea-equal-execution/1.0"
