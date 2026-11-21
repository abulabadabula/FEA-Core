"""Real frozen mesh solves, external-source integrity and distinct FE envelopes."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from fea_backend.application.analysis_plans.planner import (
    Planner,
    plan_hash,
    require_frozen_adapter,
)
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import AnalysisPlan, ResultManifest
from fea_backend.domain.mesh import AnalysisMesh
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.processor import normalize
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.mesh_execution import mesh_elements, resolve_mesh
from fea_backend.preprocessing.meshing import build_mesh, encoded
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from fea_backend.solvers.native.plane_verification import benchmark_model
from fea_backend.solvers.registry import production_registry
from tests.numerical.meshing.test_explicit import request as explicit_request
from tests.numerical.meshing.test_generation import request, source
from tests.numerical.plane2d.test_production import plan_input


@pytest.fixture(scope="module")
def registry():
    value = production_registry(("native-plane-2d",))
    assert len(value.available()) == 1, value.excluded
    return value


def binding_for(mesh):
    model = mesh.generation.generated_model if mesh.generation else None
    return FrozenMeshBinding(
        artifact_id=UUID(int=215),
        checksum=digest(mesh.model_dump_json().encode()),
        byte_length=len(mesh.model_dump_json().encode()),
        mesh_hash=mesh.mesh_hash,
        cache_key=mesh.cache_key,
        source_revision_hash=mesh.revision_hash,
        analysis_model_hash=content_hash(model) if model else mesh.revision_hash,
        implementation_hash=mesh.implementation_hash,
        generator_version=mesh.generator_version,
        elements=mesh_elements(mesh),
    )


def planned(registry, req, post=None, cases=("case:1",), outputs=("plane_stress",)):
    mesh = build_mesh(req).mesh
    assert mesh is not None
    binding = binding_for(mesh)
    actual = resolve_mesh(req.model, req.revision_id, mesh.revision_hash, mesh, binding)
    selected = plan_input(
        dict(
            mesh=dict(artifact_id=str(binding.artifact_id), mesh_hash=mesh.mesh_hash),
            compiler=mesh.compiler_settings.model_dump(mode="json"),
            postprocessing=post or {},
        ),
        outputs,
        cases=cases,
    )
    preview = Planner(registry).preview(
        actual,
        req.revision_id,
        mesh.revision_hash,
        selected,
        ResourceLimits(),
        mesh_binding=binding,
    )
    assert preview.plan is not None, preview
    plan = preview.plan
    model = compile_model(
        actual,
        CompileRequest(
            revision_id=plan.revision_id,
            revision_hash=binding.analysis_model_hash,
            settings=plan.execution.settings.compiler,
        ),
    ).model
    assert model is not None
    adapter = require_frozen_adapter(plan, model, registry).adapter
    raw = adapter.solve(adapter.prepare(model, plan), UUID(int=216))
    bundle = normalize(
        raw,
        ResultManifest(
            result_id=UUID(int=217),
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=plan.solver.engine,
            engine_version=plan.solver.engine_version,
            adapter_version=plan.solver.adapter_version,
            artifacts=(),
        ),
        model=model,
        plan=plan,
    )
    return mesh, plan, model, raw, bundle


@pytest.mark.parametrize("topology", ["plane3", "plane4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_generated_plan_keeps_source_identity_and_derived_compilation(registry, topology, mode):
    req = request(source(mode), topology)
    before = req.model.model_dump_json()
    mesh, plan, model, raw, bundle = planned(registry, req)
    assert plan.revision_hash == mesh.revision_hash == content_hash(req.model)
    assert (
        model.revision_hash
        == raw.plane_data.result.revision_hash
        == mesh.generation.generated_model_hash
    )
    assert model.revision_hash != plan.revision_hash
    assert plan.execution.compiled_hash == model.compiled_hash == mesh.compiled_hash
    assert plan.execution.mesh_strategy == "frozen_mesh_artifact"
    assert bundle.normalization.mesh == plan.execution.mesh
    assert bundle.normalization.revision_hash == plan.revision_hash and bundle.quality == "passed"
    assert {r.entity_id for r in bundle.fields} == {"e:0"}
    assert {r.mesh_cell_id for r in bundle.fields} == {
        e.id for e in mesh.generation.generated_model.elements
    }
    assert all(r.components[0] == pytest.approx(1200, abs=2e-7) for r in bundle.fields)
    assert req.model.model_dump_json() == before


@pytest.mark.parametrize(
    "topology,mode,kind",
    [
        ("cst", "plane-stress", ""),
        ("q4", "plane-strain", ""),
        ("q4", "plane-stress", "frame2d"),
        ("q4", "plane-strain", "truss2d"),
    ],
)
def test_explicit_mesh_reuses_verified_pure_and_mixed_rules(registry, topology, mode, kind):
    value = benchmark_mixed(topology, mode, kind) if kind else benchmark_model(topology, mode)
    mesh, plan, model, _, bundle = planned(registry, explicit_request(value))
    assert model.revision_hash == plan.revision_hash and model.compiled_hash == mesh.compiled_hash
    assert bundle.quality == "passed" and all(r.mesh_cell_id == r.entity_id for r in bundle.fields)
    assert ("mixed" in plan.execution.rule_id) == bool(kind)


def test_source_region_envelopes_keep_each_generated_cell_and_point(registry):
    value = source()
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    post = dict(
        combinations=[
            dict(
                id="signed",
                terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
            )
        ],
        envelopes=[dict(id="env", case_ids=["case:1", "case:2", "signed"])],
    )
    mesh, _, _, _, bundle = planned(registry, request(value), post, cases=("case:1", "case:2"))
    env = bundle.normalization.envelopes
    assert len(env) == len(mesh.elements) * 4 * 4
    assert len({(e.mesh_cell_id, e.point_index, e.component) for e in env}) == len(env)
    assert {e.entity_id for e in env} == {"e:0"}
    for row in env:
        assert row.minimum.mesh_cell_id == row.maximum.mesh_cell_id == row.mesh_cell_id
        if row.component == "SXX":
            assert row.minimum.value == pytest.approx(-600, abs=2e-7)
            assert row.maximum.value == pytest.approx(3000, abs=2e-7)
    extrema = next(e for e in bundle.normalization.summary.extrema if e.component == "SXX")
    assert extrema.maximum.mesh_cell_id in {e.id for e in mesh.generation.generated_model.elements}


@pytest.mark.parametrize(
    "name",
    [
        "checksum",
        "byte_length",
        "mesh_hash",
        "cache_key",
        "source_revision_hash",
        "analysis_model_hash",
        "implementation_hash",
        "generator_version",
        "elements",
    ],
)
def test_resolver_rejects_altered_frozen_binding(name):
    req = request()
    mesh = build_mesh(req).mesh
    binding = binding_for(mesh)
    changed = (
        ()
        if name == "elements"
        else (
            1
            if name == "byte_length"
            else ("different" if name == "generator_version" else "sha256:" + "a" * 64)
        )
    )
    with pytest.raises(BackendError) as exc:
        resolve_mesh(
            req.model,
            req.revision_id,
            mesh.revision_hash,
            mesh,
            binding.model_copy(update={name: changed}),
        )
    assert exc.value.code == "MESH_INTEGRITY_INVALID"


@pytest.mark.parametrize("variant", ["revision", "source", "pin", "rehash"])
def test_resolver_checks_external_source_and_replays_self_hashed_mesh(variant):
    req = request()
    mesh = build_mesh(req).mesh
    revision = req.revision_id
    document = req.model
    expected = "MESH_INTEGRITY_INVALID"
    if variant == "revision":
        revision = UUID(int=999)
        expected = "MESH_REVISION_MISMATCH"
    elif variant == "source":
        data = document.model_dump(mode="json")
        data["materials"][0]["E"] *= 2
        document = document.model_validate(data)
        expected = "MESH_REVISION_MISMATCH"
    elif variant == "pin":
        mesh = mesh.model_copy(update=dict(implementation_hash="sha256:" + "a" * 64))
        expected = "PINNED_MESH_UNAVAILABLE"
    else:
        data = mesh.model_dump(mode="json")
        data["generation"]["generated_model"]["loads"][0]["value"][0] *= 2
        data["generation"]["generated_model_hash"] = content_hash(
            document.model_validate(data["generation"]["generated_model"])
        )
        data["mesh_hash"] = digest(encoded({k: v for k, v in data.items() if k != "mesh_hash"}))
        mesh = AnalysisMesh.model_validate(data)
    with pytest.raises(BackendError) as exc:
        resolve_mesh(document, revision, content_hash(req.model), mesh)
    assert exc.value.code == expected


def test_mesh_selection_cannot_fall_back_to_source_model(registry):
    req = request()
    mesh = build_mesh(req).mesh
    selected = plan_input(
        dict(mesh=dict(artifact_id=str(UUID(int=1)), mesh_hash=mesh.mesh_hash), postprocessing={}),
        cases=("case:1",),
    )
    with pytest.raises(BackendError) as exc:
        Planner(registry).preview(
            req.model, req.revision_id, mesh.revision_hash, selected, ResourceLimits()
        )
    assert exc.value.code == "MESH_BINDING_REQUIRED"


def test_mesh_strategy_and_selection_must_match(registry):
    _, plan, _, _, _ = planned(registry, request())
    data = plan.model_dump(mode="json")
    data["execution"]["mesh_strategy"] = "preserve_explicit_elements"
    with pytest.raises(ValidationError):
        AnalysisPlan.model_validate(data)


def test_historical_plan_hash_omits_empty_mesh_extensions():
    root = Path(__file__).resolve().parents[3]
    value = json.loads(
        (root / "examples/plans/TEST-ONLY-cantilever-plan.json").read_text(encoding="utf-8")
    )
    plan = AnalysisPlan.model_validate(value)
    assert plan_hash(plan) == plan.plan_hash
    assert "mesh" not in plan.execution.model_dump(mode="json")
    assert "mesh" not in plan.execution.settings.model_dump(mode="json")
