"""Direct snapshots and consolidated plans on an isolated loopback PostgreSQL database."""

import copy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from fea_backend.api.app import create_app
from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.config import Settings
from fea_backend.domain.planning import ResourceLimits
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import DraftRow, JobRow, PlanRow, RevisionRow
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.policy import bounded_request
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


def save(models, identity, project, binding, source):
    return models.save_snapshot(
        identity,
        project,
        binding.branch.branch_id,
        source,
        "canonical-si/1",
        binding.branch.head_revision_id,
        if_match=binding.etag,
    )


def count(engine, row, model):
    with engine.connect() as connection:
        query = select(func.count()).select_from(row)
        if row is JobRow:
            query = query.where(
                row.revision_id.in_(select(RevisionRow.id).where(RevisionRow.model_id == model))
            )
        else:
            query = query.where(row.model_id == model)
        return connection.scalar(query)


def test_direct_save_replays_acknowledgement_and_preserves_immutable_history(
    pipeline, cantilever, admin_engine
):
    models, _, identities, scopes, _ = pipeline
    identity, project = identities[0], scopes[0].project_id
    binding = models.create(identity, project, "Snapshot flow", 2)
    source = json.dumps(cantilever, indent=2).encode()
    first = save(models, identity, project, binding, source)
    replay = save(models, identity, project, binding, source)
    assert replay.reused and replay.binding == first.binding
    assert replay.revision == first.revision
    assert count(admin_engine, RevisionRow, binding.model.model_id) == 1
    assert count(admin_engine, DraftRow, binding.model.model_id) == 0
    changed = source + b"\n"
    second = save(models, identity, project, first.binding, changed)
    assert second.revision.metadata.revision_id != first.revision.metadata.revision_id
    assert second.revision.source_document.encode() == changed
    assert (
        models.get_revision(
            identity, project, first.revision.metadata.revision_id
        ).source_document.encode()
        == source
    )
    with pytest.raises(BackendError) as failure:
        save(models, identity, project, binding, source)
    assert failure.value.code == "PRECONDITION_FAILED"


def test_snapshot_does_not_replace_a_legacy_draft_or_overwrite_another_devices_head(
    pipeline, cantilever, admin_engine
):
    models, _, identities, scopes, _ = pipeline
    identity, project = identities[0], scopes[0].project_id
    binding = models.create(identity, project, "Existing draft", 2)
    source = json.dumps(cantilever).encode()
    draft = models.save_draft(
        identity, project, binding.branch.branch_id, source, "canonical-si/1", None
    )
    first = save(models, identity, project, binding, source + b"\n")
    assert count(admin_engine, DraftRow, binding.model.model_id) == 1
    assert models.get_draft(identity, project, draft.draft.draft_id).draft == draft.draft
    with pytest.raises(BackendError) as failure:
        save(models, identity, project, binding, source + b" ")
    assert failure.value.code == "PRECONDITION_FAILED"
    assert (
        models.get_revision(identity, project, first.revision.metadata.revision_id)
        == first.revision
    )


def test_direct_snapshot_rechecks_authorization_and_size_without_writing(
    pipeline, cantilever, admin_engine
):
    models, _, identities, scopes, _ = pipeline
    binding = models.create(identities[0], scopes[0].project_id, "Protected", 2)
    for identity, source in [
        (identities[2], json.dumps(cantilever).encode()),
        (identities[0], b" " * 1_048_577),
    ]:
        with pytest.raises(BackendError):
            save(models, identity, scopes[0].project_id, binding, source)
    assert count(admin_engine, RevisionRow, binding.model.model_id) == 0


@pytest.fixture(scope="module")
def native_registry():
    # Actual qualification runs locally, before prohibiting solver execution in HTTP.
    return production_registry(("native-2d",))


@pytest.fixture(scope="module")
def mixed_registry():
    return production_registry(("native-2d", "native-modal-3d"))


@pytest.mark.parametrize("mode", ["mixed", "modal-only", "too-many-modes", "wrong-saved-input"])
def test_one_prepare_saves_static_and_modal_together_without_solving(
    pipeline, admin_engine, mixed_registry, monkeypatch, mode
):
    from fea_backend.solvers.native.modal.adapter import NativeModalAdapter
    from fea_backend.solvers.native.verification import benchmark_model
    from tests.contracts.test_planar_modal import request as modal_input

    models, _, identities, scopes, _ = pipeline
    identity, project = identities[0], scopes[0].project_id
    binding = models.create(identity, project, "Mixed analysis", 2)
    from fea_backend.domain.models import CanonicalModel

    document = CanonicalModel.model_validate(benchmark_model()).model_dump(mode="json")
    document["load_cases"].append({**document["load_cases"][0], "id": "case:2"})
    modal = modal_input().settings.modal.model_dump(mode="json")
    modal["mass"] = {"nodal": [{"node_id": "node:j", "mass_kg": 1000}]}
    from fea_backend.domain.modal import ModalInput

    if mode == "too-many-modes":
        modal["settings"]["modes"] = 7
    modal = ModalInput.model_validate(modal).model_dump(mode="json")
    document["metadata"] = {"modal_analysis": copy.deepcopy(modal)}
    ids = ["case:1", "case:2"]
    if mode == "modal-only":
        ids = []
        document["load_cases"] = []
    if mode == "wrong-saved-input":
        modal["settings"]["modes"] = 1
    planner = AnalysisPlanService(
        models.authorization,
        models.work,
        mixed_registry,
        lambda _: ResourceLimits(wall_time_seconds=30, memory_mib=512, max_dofs=6000),
        request_policy=bounded_request,
    )
    app = create_app(Settings(), model_service=models, analysis_plan_service=planner)
    app.dependency_overrides[current_identity] = lambda: identity

    def forbidden(*args, **kwargs):
        raise AssertionError("Preparation must not solve, submit or create a VM")

    for adapter in (NativeAdapter, NativeModalAdapter):
        monkeypatch.setattr(adapter, "prepare", forbidden)
        monkeypatch.setattr(adapter, "solve", forbidden)
    with TestClient(app, base_url="http://127.0.0.1") as http:
        response = http.post(
            f"/api/v1/projects/{project}/branches/{binding.branch.branch_id}/analysis-preparation",
            headers={"If-Match": binding.etag},
            json={
                "source_document": json.dumps(document),
                "source_profile": "canonical-si/1",
                "base_revision_id": None,
                "case_ids": ids,
                "modal": modal,
            },
        )
    assert response.status_code == 200, response.text
    value = response.json()
    failed = mode in ("too-many-modes", "wrong-saved-input")
    assert bool(value["error_code"]) == failed, value
    assert count(admin_engine, RevisionRow, binding.model.model_id) == 1
    assert count(admin_engine, DraftRow, binding.model.model_id) == 0
    assert count(admin_engine, JobRow, binding.model.model_id) == 0
    assert count(admin_engine, PlanRow, binding.model.model_id) == (0 if failed else len(ids) + 1)
    if not failed:
        assert [p["plan"]["request"]["kind"] for p in value["plans"]] == ["linear_static"] * len(
            ids
        ) + ["modal"]
        assert len({p["plan"]["revision_id"] for p in value["plans"]}) == 1
        assert value["plans"][-1]["plan"]["execution"]["settings"].get("postprocessing") is None


@pytest.mark.parametrize("bad_case", [False, True])
def test_one_prepare_request_saves_and_checks_all_cases_without_creating_jobs(
    pipeline,
    cantilever,
    admin_engine,
    native_registry,
    monkeypatch,
    bad_case,
):
    models, _, identities, scopes, _ = pipeline
    identity, project = identities[0], scopes[0].project_id
    binding = models.create(identity, project, "Prepared cases", 2)
    document = copy.deepcopy(cantilever)
    document["load_cases"].append({**document["load_cases"][0], "id": "case:2"})
    planner = AnalysisPlanService(
        models.authorization,
        models.work,
        native_registry,
        lambda _: ResourceLimits(wall_time_seconds=30, memory_mib=512, max_dofs=300),
        request_policy=bounded_request,
    )
    app = create_app(Settings(), model_service=models, analysis_plan_service=planner)
    app.dependency_overrides[current_identity] = lambda: identity

    def forbidden(*args, **kwargs):
        raise AssertionError("Preparation must never execute a solver")

    monkeypatch.setattr(NativeAdapter, "prepare", forbidden)
    monkeypatch.setattr(NativeAdapter, "solve", forbidden)
    import fea_backend.application.analysis_plans.planner as planning

    compile_calls = []
    original = planning.compile_model

    def compile_once(*args, **kwargs):
        compile_calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(planning, "compile_model", compile_once)
    with TestClient(app, base_url="http://127.0.0.1") as http:
        result = http.post(
            f"/api/v1/projects/{project}/branches/{binding.branch.branch_id}/analysis-preparation",
            headers={"If-Match": binding.etag},
            json={
                "source_document": json.dumps(document),
                "source_profile": "canonical-si/1",
                "base_revision_id": None,
                "case_ids": ["case:1", "case:missing" if bad_case else "case:2"],
            },
        )
    assert result.status_code == 200, result.text
    value = result.json()
    assert value["snapshot"]["revision"]["source_document"] == json.dumps(document)
    assert value["timings_ms"]["snapshot"] >= 0
    if bad_case:
        assert value["error_code"] and not value["plans"]
    else:
        assert value["error_code"] is None and len(value["plans"]) == 2
        for n, plan in enumerate(value["plans"], 1):
            assert plan["plan"]["request"]["case_ids"] == [f"case:{n}"]
            assert plan["plan"]["execution"]["budgets"]["wall_time_seconds"] == 30
    assert count(admin_engine, DraftRow, binding.model.model_id) == 0
    assert count(admin_engine, RevisionRow, binding.model.model_id) == 1
    assert count(admin_engine, PlanRow, binding.model.model_id) == (0 if bad_case else 2)
    assert count(admin_engine, JobRow, binding.model.model_id) == 0
    assert len(compile_calls) == 1


def test_one_preparation_generates_and_freezes_mesh_without_draft_http_roundtrips(
    http, pipeline, monkeypatch
):
    from fea_backend.domain.models import CanonicalModel
    from tests.numerical.meshing.test_generation import source

    client, headers, _, app = http
    identity, project = pipeline[2][0], pipeline[3][0].project_id
    binding = app.state.models.create(identity, project, "Generated mesh", 2)
    document = CanonicalModel.model_validate(source()).model_dump(mode="json")
    document["load_cases"].append({**document["load_cases"][0], "id": "case:2"})
    mesh_reads = []
    original = app.state.analysis_plans.mesh_inputs.load

    def read_once(*args, **kwargs):
        mesh_reads.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(app.state.analysis_plans.mesh_inputs, "load", read_once)
    document.setdefault("metadata", {})["mesh_settings"] = {
        "generator": "generate",
        "generator_version": "structured-rectangle/1",
        "target_size_m": 0.5,
    }
    result = client.post(
        f"/api/v1/projects/{project}/branches/{binding.branch.branch_id}/analysis-preparation",
        headers={**headers[0], "If-Match": binding.etag},
        json={
            "source_document": json.dumps(document),
            "source_profile": "canonical-si/1",
            "base_revision_id": None,
            "case_ids": [document["load_cases"][0]["id"], "case:2"],
        },
    )
    assert result.status_code == 200, result.text
    value = result.json()
    assert value["error_code"] is None, value
    assert value["mesh"]["quality"]["passed"] and len(value["plans"]) == 2
    assert len(mesh_reads) == 1
    assert value["plans"][0]["plan"]["execution"]["mesh"]["mesh_hash"] == value["mesh"]["mesh_hash"]
