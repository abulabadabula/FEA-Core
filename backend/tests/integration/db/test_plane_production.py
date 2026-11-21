"""HTTP + real PostgreSQL RLS + installed numerical child + private plane publication."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.contracts import RawResult
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import revision_bytes
from tests.integration.db.test_plane_loads import canonical
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.numerical.plane2d.test_production import plan_input

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    value = production_registry(("native-plane-2d",))
    assert len(value.available()) == 1, value.excluded
    return value


@pytest.fixture
def http(jobs, pipeline, app_url, admin_engine, tmp_path):
    headers = []
    for scope in pipeline[3]:
        token = issue_token()
        with admin_engine.begin() as conn:
            conn.execute(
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
            solver_allowlist=("native-plane-2d",),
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


@pytest.mark.parametrize("topology", ["cst", "q4"])
@pytest.mark.parametrize("mode", ["plane-stress", "plane-strain"])
def test_real_plane_plan_worker_publication_and_authorized_point_queries(
    http, pipeline, admin_engine, tmp_path, monkeypatch, topology, mode
):
    client, headers, worker, _ = http
    prefix, revision = save(http, pipeline, canonical(topology, mode))
    before = revision_bytes(admin_engine, revision)
    advertised = client.get(prefix + "/capabilities", headers=headers[0])
    assert advertised.status_code == 200 and advertised.json()[0]["engine"] == "native-plane-2d"

    def no_inline(*args, **kwargs):
        raise AssertionError("HTTP planning must not prepare or solve plane elements")

    request = plan_input().model_dump(mode="json")
    with monkeypatch.context() as guard:
        guard.setattr(NativePlaneAdapter, "prepare", no_inline)
        guard.setattr(NativePlaneAdapter, "solve", no_inline)
        preview = client.post(
            prefix + f"/revisions/{revision}/analysis-plan-preview",
            headers=headers[0],
            json=request,
        )
        assert preview.status_code == 200 and preview.json()["code"] == "PLAN_PREVIEW_READY", (
            preview.text
        )
        created = client.post(
            prefix + "/analysis-plans",
            headers=headers[0],
            json=dict(revision_id=revision, request=request),
        )
        assert created.status_code == 201, created.text
    plan = created.json()["plan"]
    assert plan["execution"]["result_schema_version"] == "fea-plane-execution/1.0"
    submitted = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": f"plane-{topology}-{mode}"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert submitted.status_code == 202, submitted.text
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.plan_id == result.manifest.plan_id
    assert result.manifest.engine == "native-plane-2d"
    assert result.measurements.exit_code == 0
    job_path = submitted.headers["Location"]
    assert client.get(job_path, headers=headers[0]).json()["state"] == "succeeded"
    overview = client.get(job_path + "/result", headers=headers[0])
    assert overview.status_code == 200, overview.text
    summary = overview.json()
    assert summary["quality"] == "passed" and not summary["quality_report"]["design_code_checked"]
    assert summary["summary"]["extrema_basis"] == "raw_integration_points"
    base = prefix + f"/results/{result.result_id}"
    all_rows, cursor = [], None
    for _ in range(8):
        query = dict(field="plane_stress", components=["SXX", "SZZ"], limit=1)
        if cursor is not None:
            query["cursor"] = cursor
        response = client.post(base + "/queries", headers=headers[0], json=query)
        assert response.status_code == 200, response.text
        payload = response.json()
        all_rows.extend(payload["rows"])
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert cursor is None and len(all_rows) == (2 if topology == "cst" else 4)
    assert len({(r["entity_id"], r["point_index"]) for r in all_rows}) == len(all_rows)
    for row in all_rows:
        assert row["component_names"] == ["SXX", "SZZ"] and row["availability"] == [True, True]
        assert row["components"] == pytest.approx(
            [1200, 360 if mode == "plane-strain" else 0], abs=1e-8
        )
        assert row["integration_measure"] > 0 and len(row["natural_coordinates"]) == 2
    strain = client.post(
        base + "/queries",
        headers=headers[0],
        json=dict(field="plane_strain", components=["EXX", "EZZ"]),
    )
    assert strain.status_code == 200 and strain.json()["rows"][0]["unit"] == "1", strain.text
    assert client.post(base + "/queries", json=dict(field="plane_stress")).status_code == 401
    foreign = base.replace(str(pipeline[3][0].project_id), str(pipeline[3][1].project_id))
    assert (
        client.post(
            foreign + "/queries", headers=headers[1], json=dict(field="plane_stress")
        ).status_code
        == 404
    )
    # scopes[1] is the same tenant owner in another project; scopes[2] is another tenant.
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    raw_response = client.get(
        prefix + f"/artifacts/{result.raw_artifact.artifact_id}/download", headers=headers[0]
    )
    assert raw_response.status_code == 200, raw_response.text
    raw = RawResult.model_validate_json(raw_response.content)
    assert raw.attempt_id == result.attempt_id and raw.plane_data.plan_id == result.plan_id
    assert raw.plane_data.result.compiled_hash == summary["provenance"]["compiled_hash"]
    assert revision_bytes(admin_engine, revision) == before
    (tmp_path / f"plane-production-{topology}-{mode}.json").write_text(
        json.dumps(
            dict(
                topology=topology,
                formulation=mode,
                quality=result.quality,
                engine=result.manifest.engine,
                revision_id=str(result.revision_id),
                plan_id=str(result.plan_id),
                attempt_id=str(result.attempt_id),
                provenance=summary["provenance"],
                field_rows=result.header.field_rows,
                point_rows=len(all_rows),
                child_exit_code=result.measurements.exit_code,
                component_projection=True,
                pagination=True,
                foreign_project_rejected=True,
                unauthorized_rejected=True,
                immutable_revision_unchanged=True,
                raw_artifact_checksum=result.raw_artifact.checksum,
                fields_artifact_checksum=result.fields_artifact.checksum,
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("feature", ["rotation"])
def test_plane_http_preflight_rejects_unimplemented_features_without_a_job(http, pipeline, feature):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, canonical())
    request = plan_input().model_dump(mode="json")
    if feature == "rotation":
        request["analysis"]["output_fields"].append("nodal_rotation")
    elif feature == "combination":
        request["settings"]["postprocessing"]["combinations"] = [
            dict(id="extra", terms=[dict(case_id="c", factor=2)])
        ]
    else:
        request["settings"]["postprocessing"]["envelopes"] = [dict(id="env", case_ids=["c"])]
    response = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=request),
    )
    assert (
        response.status_code == 422 and response.json()["code"] == "SOLVER_CAPABILITY_UNSUPPORTED"
    ), response.text
    assert client.get(prefix + "/analysis-jobs", headers=headers[0]).json()["items"] == []
