"""Real source-revision mesh plans, private inputs and fenced installed Worker output."""

import json
from contextlib import contextmanager
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, update

from fea_backend.domain.contracts import RawResult
from fea_backend.domain.execution import ProcessLimits, PublishedResult, SolveContext
from fea_backend.domain.mesh import AnalysisMesh, MeshSettings
from fea_backend.domain.models import CanonicalModel
from fea_backend.infrastructure.db.mappings import (
    CredentialRow,
    JobRow,
    MembershipRow,
    PlanRow,
    RevisionRow,
)
from fea_backend.infrastructure.db.result_mappings import ResultSetRow
from fea_backend.sdk import FEAClient
from fea_backend.solvers.native.plane_mixed_verification import benchmark_mixed
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_production import http as http
from tests.integration.db.test_plane_production import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.meshing.test_generation import source
from tests.numerical.plane2d.test_production import plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def sdk_transport(client):
    # Use TestClient's public API: its private stream protocol can belong to a
    # different httpx compatibility implementation than the SDK's httpx version.
    def send(request):
        response = client.request(
            request.method, str(request.url), headers=request.headers, content=request.content
        )
        return httpx.Response(
            response.status_code, headers=response.headers, content=response.content
        )

    return httpx.MockTransport(send)


def publish(http, pipeline, value=None, settings=None):
    client, headers, _, _ = http
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value or source()).model_dump(mode="json")
    )
    response = client.post(
        prefix + f"/revisions/{revision}/meshes",
        headers=headers[0],
        json=settings
        or dict(
            generator="generate", generator_version="structured-rectangle/1", target_size_m=0.5
        ),
    )
    assert response.status_code == 201, response.text
    return prefix, revision, response.json()


def requested(published, post=None, cases=("case:1",)):
    return plan_input(
        dict(
            mesh=dict(
                artifact_id=published["artifact"]["artifact_id"], mesh_hash=published["mesh_hash"]
            ),
            postprocessing=post or {},
        ),
        ("plane_stress",),
        cases=cases,
    )


def count(engine, table, project):
    with engine.connect() as conn:
        return conn.scalar(
            select(func.count()).select_from(table).where(table.project_id == project)
        )


@pytest.mark.parametrize(
    "topology,mode,kind",
    [
        ("plane3", "plane-stress", ""),
        ("plane4", "plane-stress", ""),
        ("plane3", "plane-strain", ""),
        ("plane4", "plane-strain", ""),
        ("plane4", "plane-stress", "frame2d"),
        ("plane3", "plane-strain", "truss2d"),
    ],
)
def test_real_sdk_mesh_plan_consumes_original_revision_and_frozen_input(
    http, pipeline, admin_engine, tmp_path, topology, mode, kind
):
    client, headers, worker, app = http
    value = (
        benchmark_mixed("cst" if topology == "plane3" else "q4", mode, kind)
        if kind
        else source(mode)
    )
    derived = not kind and topology == "plane4" and mode == "plane-stress"
    if derived:
        value["load_cases"].append(
            dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
        )
    settings = (
        {}
        if kind
        else dict(
            generator="generate",
            generator_version="structured-rectangle/1",
            target_size_m=0.5,
            generation=dict(output_topology=topology),
        )
    )
    # Empty explicit settings must not be replaced by this helper's generation default.
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    project = pipeline[3][0].project_id
    before = revision_bytes(admin_engine, revision)
    revision_count = count(admin_engine, RevisionRow, project)
    post = (
        dict(
            combinations=[
                dict(
                    id="signed",
                    terms=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
                )
            ],
            envelopes=[dict(id="env", case_ids=["case:1", "case:2", "signed"])],
        )
        if derived
        else {}
    )
    with FEAClient(
        "http://127.0.0.1",
        headers[0]["Authorization"].split(" ", 1)[1],
        transport=sdk_transport(client),
    ) as sdk:
        published = sdk.publish_mesh(project, UUID(revision), MeshSettings.model_validate(settings))
        body = dict(
            mesh_hash=published.mesh_hash,
            artifact=dict(artifact_id=str(published.artifact.artifact_id)),
        )
        frozen = sdk.create_plan(
            project,
            UUID(revision),
            requested(body, post, cases=("case:1", "case:2") if derived else ("case:1",)),
        )
        job = sdk.submit(
            project, frozen, idempotency_key=f"mesh-plan-{topology}-{mode}-{kind or 'pure'}"
        )
    plan = frozen.plan
    assert plan.revision_id == UUID(revision) and plan.revision_hash == published.revision_hash
    assert plan.execution.mesh.artifact_id == published.artifact.artifact_id
    assert plan.execution.mesh_strategy == "frozen_mesh_artifact"
    response = client.get(
        prefix + f"/artifacts/{published.artifact.artifact_id}/download", headers=headers[0]
    )
    assert response.status_code == 200
    mesh = AnalysisMesh.model_validate_json(response.content)
    assert plan.execution.compiled_hash == mesh.compiled_hash
    if derived:
        newer = client.post(
            prefix + f"/revisions/{revision}/meshes",
            headers=headers[0],
            json=dict(
                generator="generate", generator_version="structured-rectangle/1", target_size_m=0.25
            ),
        )
        assert newer.status_code == 201 and newer.json()["mesh_hash"] != mesh.mesh_hash
    numeric = worker.tick()
    assert isinstance(numeric, PublishedResult), numeric
    assert numeric.quality == "passed" and numeric.measurements.exit_code == 0
    assert (
        numeric.revision_id == UUID(revision)
        and numeric.header.normalization.mesh == plan.execution.mesh
    )
    assert numeric.header.normalization.revision_hash == plan.revision_hash
    assert count(admin_engine, RevisionRow, project) == revision_count
    query = dict(
        field="plane_stress",
        entity_ids=[e["id"] for e in value["elements"] if e["kind"] == "surface"],
        case_ids=["case:1"],
        components=["SXX", "SZZ"],
        limit=1000,
    )
    response = client.post(
        prefix + f"/results/{numeric.result_id}/queries", headers=headers[0], json=query
    )
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    cells = [e for e in mesh.elements if e.kind in {"plane3", "plane4"}]
    assert len(rows) == sum(1 if e.kind == "plane3" else 4 for e in cells)
    assert {r["mesh_cell_id"] for r in rows} == {e.source_id for e in cells}
    assert all(
        r["components"] == pytest.approx([1200, 360 if mode == "plane-strain" else 0], abs=2e-7)
        for r in rows
    )
    assert (
        client.post(
            prefix + f"/results/{numeric.result_id}/queries", headers=headers[2], json=query
        ).status_code
        == 404
    )
    envelope_count = 0
    if derived:
        env = client.post(
            prefix + f"/results/{numeric.result_id}/envelope-queries",
            headers=headers[0],
            json=dict(
                envelope_id="env",
                field="plane_stress",
                components=["SXX"],
                entity_ids=["e:0"],
                limit=500,
            ),
        )
        assert env.status_code == 200, env.text
        envelope_rows = env.json()["rows"]
        envelope_count = len(envelope_rows)
        assert envelope_count == len(rows)
        assert len({(r["mesh_cell_id"], r["point_index"]) for r in envelope_rows}) == len(rows)
        assert all(
            r["minimum"]["value"] == pytest.approx(-600, abs=2e-7)
            and r["maximum"]["value"] == pytest.approx(3000, abs=2e-7)
            for r in envelope_rows
        )
    raw_response = client.get(
        prefix + f"/artifacts/{numeric.raw_artifact.artifact_id}/download", headers=headers[0]
    )
    assert raw_response.status_code == 200
    raw = RawResult.model_validate_json(raw_response.content)
    assert raw.plane_data.result.revision_hash == plan.execution.mesh.analysis_model_hash
    assert revision_bytes(admin_engine, revision) == before
    label = f"{topology}-{mode}-{kind or 'pure'}"
    context = SolveContext(
        model=CanonicalModel.model_validate(value),
        mesh=mesh,
        plan=plan,
        attempt_id=numeric.attempt_id,
        result_id=numeric.result_id,
        limits=ProcessLimits(wall_seconds=60, cpu_seconds=60, memory_mib=256),
    )
    (tmp_path / f"mesh-plan-{label}.context.json").write_text(
        context.model_dump_json(), encoding="utf-8"
    )
    (tmp_path / f"mesh-plan-{label}.observation.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                mode=mode,
                kind=kind,
                revision_id=revision,
                plan_id=str(plan.plan_id),
                result_id=str(numeric.result_id),
                job_id=str(job.job_id),
                artifact_id=str(published.artifact.artifact_id),
                artifact_checksum=published.artifact.checksum,
                mesh_hash=mesh.mesh_hash,
                source_revision_hash=plan.revision_hash,
                analysis_model_hash=plan.execution.mesh.analysis_model_hash,
                compiled_hash=mesh.compiled_hash,
                fields=len(rows),
                envelopes=envelope_count,
                quality=numeric.quality,
                child_exit_code=numeric.measurements.exit_code,
                mesh_consumed_by_plan=True,
                new_revision_created=False,
                source_revision_unchanged=True,
                sdk_asgi=True,
                foreign_tenant_rejected=True,
                newer_mesh_did_not_replace_frozen_input=derived,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("kind", ["frame2d", "truss2d"])
@pytest.mark.parametrize("topology", ["plane3", "plane4"])
def test_boundary_mesh_installed_worker_original_member_queries(
    http, pipeline, admin_engine, tmp_path, kind, topology
):
    from tests.numerical.meshing.test_boundary import source as boundary_source

    client, headers, worker, _ = http
    value = boundary_source(kind)
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="p", factor=-0.5)])
    )
    prefix, revision = save(
        http, pipeline, CanonicalModel.model_validate(value).model_dump(mode="json")
    )
    project = pipeline[3][0].project_id
    before = revision_bytes(admin_engine, revision)
    number = count(admin_engine, RevisionRow, project)
    settings = MeshSettings(
        generator="generate",
        generator_version="structured-boundary/1",
        target_size_m=0.4,
        generation=dict(output_topology=topology),
    )
    with FEAClient(
        "http://127.0.0.1",
        headers[0]["Authorization"].split(" ", 1)[1],
        transport=sdk_transport(client),
    ) as sdk:
        published = sdk.publish_mesh(project, UUID(revision), settings)
        selected = plan_input(
            dict(
                mesh=dict(
                    artifact_id=str(published.artifact.artifact_id), mesh_hash=published.mesh_hash
                ),
                postprocessing=dict(envelopes=[dict(id="env", case_ids=["case:1", "case:2"])]),
            ),
            outputs=("plane_stress", "member_force"),
            cases=("case:1", "case:2"),
        )
        frozen = sdk.create_plan(project, UUID(revision), selected)
        job = sdk.submit(project, frozen, idempotency_key=f"boundary-{kind}-{topology}")
    numeric = worker.tick()
    assert isinstance(numeric, PublishedResult), numeric
    assert numeric.quality == "passed" and numeric.measurements.exit_code == 0
    assert numeric.revision_id == UUID(revision)
    assert numeric.header.normalization.mesh == frozen.plan.execution.mesh
    rows_response = client.post(
        prefix + f"/results/{numeric.result_id}/queries",
        headers=headers[0],
        json=dict(
            field="member_force",
            entity_ids=["member"],
            case_ids=["case:1"],
            components=["N"],
            limit=500,
        ),
    )
    assert rows_response.status_code == 200, rows_response.text
    rows = rows_response.json()["rows"]
    assert rows and all(r["components"][0] == pytest.approx(12, abs=2e-8) for r in rows)
    assert {r["side"] for r in rows if r["station"] == 0.3} == {"left", "right"}
    assert min(r["station"] for r in rows) == 0 and max(r["station"] for r in rows) == 1
    assert len({r["subelement_id"] for r in rows if r["station"] == 0.3}) == 2
    from fea_backend.application.result_queries.codec import BINARY_MEDIA, decode_rows

    bounded = dict(
        field="member_force",
        entity_ids=["member"],
        case_ids=["case:1"],
        components=["N"],
        station_min=0.3,
        station_max=0.3,
        mesh_hash=published.mesh_hash,
        limit=500,
    )
    binary = client.post(
        prefix + f"/results/{numeric.result_id}/queries",
        headers={**headers[0], "Accept": BINARY_MEDIA},
        json=bounded,
    )
    assert binary.status_code == 200, binary.text
    sliced, _ = decode_rows(binary.content, maximum=524288, max_rows=1000)
    assert [row.model_dump(mode="json") for row in sliced] == [
        row for row in rows if row["station"] == 0.3
    ]
    assert len({row.subelement_id for row in sliced}) == 2
    assert all(row.entity_id == "member" and row.analysis_entity_id != "member" for row in sliced)
    assert (
        client.post(
            prefix + f"/results/{numeric.result_id}/queries",
            headers=headers[0],
            json={**bounded, "mesh_hash": "sha256:" + "0" * 64},
        ).status_code
        == 422
    )
    env_response = client.post(
        prefix + f"/results/{numeric.result_id}/envelope-queries",
        headers=headers[0],
        json=dict(
            envelope_id="env",
            field="member_force",
            entity_ids=["member"],
            components=["N"],
            limit=500,
        ),
    )
    assert env_response.status_code == 200, env_response.text
    envelopes = env_response.json()["rows"]
    assert len(envelopes) == len(rows)
    assert all(
        r["minimum"]["value"] == pytest.approx(-6, abs=2e-8)
        and r["maximum"]["value"] == pytest.approx(12, abs=2e-8)
        for r in envelopes
    )
    assert (
        client.post(
            prefix + f"/results/{numeric.result_id}/queries",
            headers=headers[2],
            json=dict(field="member_force", entity_ids=["member"], components=["N"]),
        ).status_code
        == 404
    )
    assert count(admin_engine, RevisionRow, project) == number
    assert revision_bytes(admin_engine, revision) == before
    observation = dict(
        kind=kind,
        topology=topology,
        job_id=str(job.job_id),
        plan=frozen.plan.model_dump(mode="json"),
        fields=rows,
        envelopes=envelopes,
        quality=numeric.quality,
        measurements=numeric.measurements.model_dump(mode="json"),
        original_revision_unchanged=True,
        foreign_tenant_rejected=True,
    )
    (tmp_path / f"boundary-observed-{kind}-{topology}.json").write_text(
        json.dumps(observation, indent=2), encoding="utf-8"
    )


@pytest.mark.parametrize("failure", ["hash", "other-revision", "missing", "compiler", "stale"])
def test_invalid_mesh_selection_never_persists_a_plan(
    http, pipeline, admin_engine, monkeypatch, failure
):
    client, headers, _, _ = http
    prefix, revision, published = publish(http, pipeline)
    body = requested(published).model_dump(mode="json")
    if failure == "hash":
        body["settings"]["mesh"]["mesh_hash"] = "sha256:" + "a" * 64
    elif failure == "missing":
        body["settings"]["mesh"]["artifact_id"] = str(uuid4())
    elif failure == "other-revision":
        _, revision = save(
            http, pipeline, CanonicalModel.model_validate(source()).model_dump(mode="json")
        )
    elif failure == "compiler":
        body["settings"]["compiler"]["length_tolerance"] = 0.001
    else:
        monkeypatch.setattr(
            "fea_backend.preprocessing.mesh_execution.implementation_hash",
            lambda: "sha256:" + "a" * 64,
        )
    before = count(admin_engine, PlanRow, pipeline[3][0].project_id)
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=body),
    )
    expected = {
        "hash": (409, "MESH_HASH_CONFLICT"),
        "missing": (404, "RESOURCE_NOT_FOUND"),
        "other-revision": (422, "MESH_ARTIFACT_INVALID"),
        "compiler": (409, "MESH_COMPILER_CONFLICT"),
        "stale": (503, "PINNED_MESH_UNAVAILABLE"),
    }[failure]
    assert (response.status_code, response.json()["code"]) == expected, response.text
    assert count(admin_engine, PlanRow, pipeline[3][0].project_id) == before


@pytest.mark.parametrize("when", ["preview", "execute"])
def test_input_blob_tampering_cannot_produce_a_result(http, pipeline, admin_engine, when):
    client, headers, worker, app = http
    prefix, revision, published = publish(http, pipeline)
    if when == "execute":
        plan = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=requested(published).model_dump(mode="json")),
        )
        assert plan.status_code == 201, plan.text
        payload = plan.json()["plan"]
        response = client.post(
            prefix + "/analysis-jobs",
            headers={**headers[0], "Idempotency-Key": "tampered-mesh-plan"},
            json=dict(plan_id=payload["plan_id"], expected_plan_hash=payload["plan_hash"]),
        )
        assert response.status_code == 202, response.text
    with app.state.artifacts.work(pipeline[3][0]) as uow:
        record = uow.artifacts.get(UUID(published["artifact"]["artifact_id"]))
    path = app.state.artifacts.store.root / record.storage_key
    path.write_bytes(path.read_bytes() + b"\n")
    if when == "preview":
        response = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=requested(published).model_dump(mode="json")),
        )
        assert response.status_code == 503 and response.json()["code"] == "ARTIFACT_CORRUPT"
    else:
        result = worker.tick()
        assert result.state == "failed" and result.error_code == "ARTIFACT_CORRUPT"
    assert count(admin_engine, ResultSetRow, pipeline[3][0].project_id) == 0


def test_revocation_during_mesh_read_cannot_freeze_plan(http, pipeline, admin_engine, monkeypatch):
    client, headers, _, app = http
    prefix, revision, published = publish(http, pipeline)
    before = count(admin_engine, PlanRow, pipeline[3][0].project_id)
    original = app.state.artifacts.open_range

    @contextmanager
    def revoke(*args, **kwargs):
        with original(*args, **kwargs) as value:
            yield value
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(active=False)
            )

    monkeypatch.setattr(app.state.artifacts, "open_range", revoke)
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=requested(published).model_dump(mode="json")),
    )
    assert response.status_code == 404 and response.json()["code"] == "RESOURCE_NOT_FOUND", (
        response.text
    )
    assert count(admin_engine, PlanRow, pipeline[3][0].project_id) == before


def test_mesh_read_permission_is_rechecked_between_review_and_submission(
    http, pipeline, admin_engine
):
    client, headers, _, _ = http
    prefix, revision, published = publish(http, pipeline)
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=requested(published).model_dump(mode="json")),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    before = count(admin_engine, JobRow, pipeline[3][0].project_id)
    with admin_engine.begin() as conn:
        rows = conn.execute(
            select(CredentialRow.id, CredentialRow.scopes).where(
                CredentialRow.tenant_id == pipeline[3][0].tenant_id
            )
        ).all()
        for credential, scopes in rows:
            conn.execute(
                update(CredentialRow)
                .where(CredentialRow.id == credential)
                .values(scopes=[s for s in scopes if s != "results:read"])
            )
    response = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "mesh-read-revoked"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert response.status_code == 403 and response.json()["code"] == "ACTION_FORBIDDEN", (
        response.text
    )
    assert count(admin_engine, JobRow, pipeline[3][0].project_id) == before


def test_mesh_read_revocation_at_publication_fence_cannot_publish_result(
    http, pipeline, admin_engine, monkeypatch
):
    client, headers, worker, _ = http
    prefix, revision, published = publish(http, pipeline)
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=requested(published).model_dump(mode="json")),
    )
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    response = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "mesh-final-read-revoked"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert response.status_code == 202, response.text
    original = worker.publisher.publish
    reached = []

    def revoke(*args, **kwargs):
        reached.append(True)
        with admin_engine.begin() as conn:
            rows = conn.execute(
                select(CredentialRow.id, CredentialRow.scopes).where(
                    CredentialRow.tenant_id == pipeline[3][0].tenant_id
                )
            ).all()
            for credential, scopes in rows:
                conn.execute(
                    update(CredentialRow)
                    .where(CredentialRow.id == credential)
                    .values(scopes=[s for s in scopes if s != "results:read"])
                )
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.publisher, "publish", revoke)
    result = worker.tick()
    assert reached
    # The heartbeat may commit cancel_requested before the publication callback
    # rejects access; both documented settlement orders must publish no result.
    assert (result.state, result.error_code) in {
        ("failed", "ACTION_FORBIDDEN"),
        ("cancelled", "CANCELLED"),
    }
    assert count(admin_engine, ResultSetRow, pipeline[3][0].project_id) == 0
