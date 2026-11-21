"""Real frozen revision -> installed isolated Body child -> authorized atomic result."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, update

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.contracts import RawResult
from fea_backend.domain.execution import PublishedResult, SolveContext
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.db.mappings import CredentialRow, MembershipRow
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.solvers.native.body_adapter import ENGINE, NativeBodyAdapter
from fea_backend.solvers.native.body_verification import references
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner import worker as worker_module
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.integration.db.test_workers import assert_absent
from tests.numerical.test_body_execution import document, plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    value = production_registry((ENGINE,))
    assert len(value.available()) == 1, value.excluded
    return value


@pytest.fixture
def http(jobs, pipeline, app_url, admin_engine, tmp_path):
    headers = []
    for scope in pipeline[3]:
        token = issue_token()
        with admin_engine.begin() as connection:
            connection.execute(
                insert(CredentialRow).values(
                    id=uuid4(),
                    user_id=scope.principal_id,
                    tenant_id=scope.tenant_id,
                    kind="local",
                    token_hash=token_digest(token),
                    scopes=sorted(ACTIONS),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
        headers.append({"Authorization": "Bearer " + token})
    app = create_app(
        Settings(
            database_url=app_url,
            solver_allowlist=(ENGINE,),
            queue_policy=jobs[0].policy,
            data_dir=tmp_path / "server",
        )
    )
    worker = Worker(
        jobs[1],
        app.state.jobs,
        app.state.artifacts,
        PostgresResultPublisher(jobs[1]),
        tmp_path / "work",
        heartbeat_seconds=0.1,
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, headers, worker, app


def submit(http, pipeline, value, compiler, key):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, value)
    request = plan_input(compiler, cases=tuple(c["id"] for c in value["load_cases"])).model_dump(
        mode="json"
    )
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    response = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": key},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert response.status_code == 202, response.text
    return prefix, revision, plan, response


@pytest.mark.parametrize(
    "kind",
    [
        "eccentric",
        "settlement",
        "rotation",
        "fully-prescribed",
        "released",
        "mixed",
        "groups",
        "self-weight",
        "uniform-global",
        "coincident-weld",
    ],
)
def test_real_body_worker_publication_queries_masks_and_frozen_identity(
    http, pipeline, admin_engine, tmp_path, monkeypatch, kind
):
    client, headers, worker, _ = http
    source, compiler = document(kind)
    original_execute = worker_module.execute
    saved_context = tmp_path / f"body-{kind}.context.json"

    def capture(context, directory, *args, **kwargs):
        saved_context.write_text(context.model_dump_json(), encoding="utf-8")
        outcome = original_execute(context, directory, *args, **kwargs)
        for filename in ("raw.json", "fields.bin", "header.json"):
            shutil.copyfile(directory / "output" / filename, tmp_path / f"body-{kind}.{filename}")
        return outcome

    monkeypatch.setattr(worker_module, "execute", capture)

    def no_inline(*args, **kwargs):
        raise AssertionError("HTTP planning cannot execute Body numerics")

    with monkeypatch.context() as patch:
        patch.setattr(NativeBodyAdapter, "prepare", no_inline)
        patch.setattr(NativeBodyAdapter, "solve", no_inline)
        prefix, revision, plan, submitted = submit(http, pipeline, source, compiler, "body-" + kind)
    before = revision_bytes(admin_engine, revision)
    assert plan["solver"]["engine"] == ENGINE
    assert plan["execution"]["result_schema_version"] == "fea-body-execution/1.0"
    assert plan["execution"]["mesh_provenance"][0]["kind"] == "mpc"
    duplicate = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "body-" + kind},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert duplicate.status_code == 202 and duplicate.json()["job_id"] == submitted.json()["job_id"]
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    assert str(result.revision_id) == revision and str(result.plan_id) == plan["plan_id"]
    job_path = submitted.headers["Location"]
    assert client.get(job_path, headers=headers[0]).json()["state"] == "succeeded"
    overview = client.get(job_path + "/result", headers=headers[0])
    assert overview.status_code == 200 and overview.json()["quality"] == "passed", overview.text
    assert not overview.json()["quality_report"]["design_code_checked"]
    base = prefix + f"/results/{result.result_id}"
    field = "constraint_moment"
    component = "MZ" if field == "constraint_moment" else "FX"
    cursor, rows = None, []
    for _ in range(20):
        response = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field=field, components=[component], limit=2, cursor=cursor),
        )
        assert response.status_code == 200, response.text
        rows.extend(response.json()["rows"])
        cursor = response.json()["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and len(rows) == len(source["nodes"]) * len(source["load_cases"])
    assert len({(r["entity_id"], r["case_id"]) for r in rows}) == len(rows)
    if kind == "eccentric":
        for node, expected in (("r", -75), ("s", -125 / 7)):
            row = next(r for r in rows if r["entity_id"] == node)
            assert row["components"] == ([None] if expected is None else pytest.approx([expected]))
            assert row["availability"] == [expected is not None]
        reaction = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(field="support_moment", entity_ids=["r"], components=["MZ"]),
        )
        assert reaction.json()["rows"][0]["components"] == [None]
        assert reaction.json()["rows"][0]["availability"] == [False]
    for case, node, dof, expected in references(kind):
        projected = client.post(
            base + "/queries",
            headers=headers[0],
            json=dict(
                field="nodal_rotation" if dof == "RZ" else "nodal_translation", entity_ids=[node]
            ),
        )
        assert projected.status_code == 200, projected.text
        row = next(r for r in projected.json()["rows"] if r["case_id"] == case)
        assert row["components"][2 if dof == "RZ" else 0 if dof == "UX" else 1] == pytest.approx(
            expected, rel=1e-11, abs=1e-13
        )
    assert client.post(base + "/queries", json=dict(field=field)).status_code == 401
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    foreign = base.replace(str(pipeline[3][0].project_id), str(pipeline[3][1].project_id))
    assert (
        client.post(foreign + "/queries", headers=headers[1], json=dict(field=field)).status_code
        == 404
    )
    raw_response = client.get(
        prefix + f"/artifacts/{result.raw_artifact.artifact_id}/download", headers=headers[0]
    )
    assert raw_response.status_code == 200, raw_response.text
    raw = RawResult.model_validate_json(raw_response.content)
    assert raw.body_data.plan_id == result.plan_id and raw.attempt_id == result.attempt_id
    assert not raw.body_data.result.quality_certified and not raw.body_data.result.publication_ready
    assert raw.body_data.result.compiled_hash == overview.json()["provenance"]["compiled_hash"]
    assert raw.body_data.result.factorizations == (0 if kind == "fully-prescribed" else 1)
    assert revision_bytes(admin_engine, revision) == before
    context = SolveContext.model_validate_json(saved_context.read_bytes())
    assert context.plan.plan_hash == plan["plan_hash"] and context.model.constraints
    (tmp_path / f"body-production-{kind}.json").write_text(
        json.dumps(
            dict(
                kind=kind,
                quality=result.quality,
                engine=ENGINE,
                revision_id=revision,
                plan_id=str(result.plan_id),
                attempt_id=str(result.attempt_id),
                source_revision_unchanged=True,
                production_context=True,
                child_exit_code=result.measurements.exit_code,
                constraint_rows=len(rows),
                component_projection=True,
                pagination=True,
                unauthorized_rejected=True,
                foreign_project_rejected=True,
                provenance=overview.json()["provenance"],
                raw_artifact_checksum=result.raw_artifact.checksum,
                fields_artifact_checksum=result.fields_artifact.checksum,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


def test_real_body_mechanism_fails_in_child_and_publishes_nothing(http, pipeline, admin_engine):
    client, headers, worker, _ = http
    source, compiler = document("eccentric")
    for support in source["supports"]:
        support["fixed_dofs"] = ["UX", "RZ"]
    _, _, _, submitted = submit(http, pipeline, source, compiler, "body-mechanism")
    result = worker.tick()
    assert result.state == "failed" and result.error_code == "NUMERICAL_INSTABILITY"
    assert_absent(admin_engine, result)
    assert (
        client.get(submitted.headers["Location"] + "/result", headers=headers[0]).status_code == 404
    )


def test_real_body_revocation_at_final_publication_fence(http, pipeline, admin_engine, monkeypatch):
    _, _, worker, _ = http
    source, compiler = document("eccentric")
    submit(http, pipeline, source, compiler, "body-revoke")
    original = worker.publisher.publish
    reached = []

    def revoke(*args, **kwargs):
        reached.append(True)
        with admin_engine.begin() as connection:
            connection.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                    MembershipRow.user_id == pipeline[3][0].principal_id,
                )
                .values(active=False)
            )
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.publisher, "publish", revoke)
    result = worker.tick()
    assert reached and (result.state, result.error_code) in {
        ("failed", "RESOURCE_NOT_FOUND"),
        ("cancelled", "CANCELLED"),
    }
    assert_absent(admin_engine, result)


@pytest.mark.parametrize("damage", ["offline", "body", "conflict", "combination"])
def test_body_http_rejects_unverified_scope_without_creating_job(http, pipeline, damage):
    client, headers, _, _ = http
    source, compiler = document("eccentric")
    if damage == "offline":
        compiler["constraint_policy"] = "body_rigid_offline"
    elif damage == "body":
        source["constraints"][0].pop("body")
        source["constraints"][0]["kind"] = "Body"
    elif damage == "conflict":
        source["supports"] += [
            dict(node_id="r", fixed_dofs=["UX", "UY", "RZ"]),
            dict(node_id="s", fixed_dofs=["UX"]),
        ]
        compiler["prescribed_displacements"] = [dict(node_id="s", dof="UX", value=0.1)]
    prefix, revision = save(http, pipeline, source)
    request = plan_input(compiler).model_dump(mode="json")
    if damage == "combination":
        request["settings"]["postprocessing"]["combinations"] = [
            dict(id="sum", terms=[dict(case_id="c", factor=2)])
        ]
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 422, response.text
    assert client.get(prefix + "/analysis-jobs", headers=headers[0]).json()["items"] == []


def test_real_spatial_body_production_policy_is_rejected(http, pipeline, admin_engine):
    from fea_backend.infrastructure.db.mappings import ArtifactRow, JobRow, PlanRow
    from fea_backend.infrastructure.db.result_mappings import ResultSetRow
    from tests.integration.db.test_equal import count
    from tests.numerical.test_body_rigid import spatial_source

    client, headers, _, _ = http
    source = spatial_source()
    prefix, revision = save(http, pipeline, source)
    before = revision_bytes(admin_engine, revision)
    request = plan_input(cases=tuple(c["id"] for c in source["load_cases"])).model_dump(mode="json")
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert response.status_code == 422 and response.json()["code"] == "PLAN_MODEL_INVALID"
    assert revision_bytes(admin_engine, revision) == before
    assert all(
        count(admin_engine, table, pipeline[3][0].project_id) == 0
        for table in (PlanRow, JobRow, ArtifactRow, ResultSetRow)
    )
