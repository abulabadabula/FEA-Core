"""Source-bound connection reports through actual HTTP authorization and PostgreSQL."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import update

from fea_backend.domain.connections import ConnectionCheckResult
from fea_backend.infrastructure.db.mappings import (
    ArtifactRow,
    CredentialRow,
    JobRow,
    MembershipRow,
    PlanRow,
)
from fea_backend.infrastructure.db.result_mappings import ResultSetRow
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.sdk.client import FEAClient
from scripts.connection_references import frame_truss, member_plane, spatial, unsupported_surface
from tests.integration.db.test_equal import count
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_http_jobs import save
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import native_request, revision_bytes
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("kind", ["frame-truss", "frame-plane", "spatial", "shell-unknown"])
def test_connections_real_revision_report_is_read_only(
    http, pipeline, admin_engine, tmp_path, monkeypatch, kind
):
    import fea_backend.solvers.native.adapter as native
    import fea_backend.solvers.native.frame3d.adapter as spatial_adapter

    source = {
        "frame-truss": frame_truss,
        "frame-plane": member_plane,
        "spatial": spatial,
        "shell-unknown": unsupported_surface,
    }[kind]()
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, source)
    before = revision_bytes(admin_engine, revision)

    def no_numerics(*args, **kwargs):
        raise AssertionError("Connection discovery must not prepare or solve a numerical model")

    for adapter in (native.NativeAdapter, spatial_adapter.Native3DAdapter):
        monkeypatch.setattr(adapter, "prepare", no_numerics)
        monkeypatch.setattr(adapter, "solve", no_numerics)
    endpoint = prefix + f"/revisions/{revision}/connection-check"
    response = client.post(endpoint, headers=headers[0], json={})
    assert response.status_code == 200, response.text
    report = ConnectionCheckResult.model_validate(response.json())
    assert report.revision_id == UUID(revision) and report.complete
    assert response.headers["ETag"] == '"' + report.report_hash + '"'
    assert response.headers["Cache-Control"] == "private, no-store"
    assert not report.analysis_ready and not report.stability_checked
    if kind == "shell-unknown":
        assert any(n.active_dofs is None for n in report.node_connections)
        assert not report.validation.compilation_ready
    assert revision_bytes(admin_engine, revision) == before
    assert all(
        count(admin_engine, table, pipeline[3][0].project_id) == 0
        for table in (ArtifactRow, JobRow, PlanRow, ResultSetRow)
    )
    (tmp_path / f"connections-{kind}.api.json").write_text(
        json.dumps(
            dict(
                report=report.model_dump(mode="json"),
                http_status=response.status_code,
                etag=response.headers["ETag"],
                source_unchanged=True,
                no_plan_job_artifact_result=True,
                no_inline_numerics=True,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def test_connections_scope_missing_auth_and_strict_settings(http, pipeline):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, frame_truss())
    endpoint = prefix + f"/revisions/{revision}/connection-check"
    assert client.post(endpoint, json={}).status_code == 401
    assert client.post(endpoint, headers=headers[2], json={}).status_code == 404
    other = endpoint.replace(str(pipeline[3][0].project_id), str(pipeline[3][1].project_id))
    assert client.post(other, headers=headers[1], json={}).status_code == 404
    missing = endpoint.replace(revision, str(uuid4()))
    assert client.post(missing, headers=headers[0], json={}).status_code == 404
    for body in (dict(model=frame_truss()), dict(identity="synthetic"), dict(maximum_work=True)):
        assert client.post(endpoint, headers=headers[0], json=body).status_code == 422


@pytest.mark.parametrize("budget", [dict(maximum_items=1), dict(maximum_work=1)])
def test_connections_limits_are_explicit_without_publication(http, pipeline, admin_engine, budget):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, frame_truss())
    response = client.post(
        prefix + f"/revisions/{revision}/connection-check", headers=headers[0], json=budget
    )
    assert response.status_code == 422 and response.json()["code"] == "CONNECTION_RESOURCE_LIMIT"
    assert all(
        count(admin_engine, table, pipeline[3][0].project_id) == 0
        for table in (ArtifactRow, JobRow, PlanRow, ResultSetRow)
    )


def test_connections_read_scope_and_sdk_against_real_http_database(http, pipeline, admin_engine):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, frame_truss())
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    with admin_engine.begin() as connection:
        connection.execute(
            update(CredentialRow)
            .where(CredentialRow.token_hash == token_digest(token))
            .values(scopes=["model:read"])
        )

    def bridge(request):
        response = client.request(
            request.method, str(request.url), headers=dict(request.headers), content=request.content
        )
        return httpx.Response(
            response.status_code, headers=response.headers, content=response.content
        )

    with FEAClient("http://127.0.0.1", token, transport=httpx.MockTransport(bridge)) as sdk:
        report = sdk.check_connections(pipeline[3][0].project_id, UUID(revision))
    assert report.complete and report.revision_id == UUID(revision)
    denied = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json=dict(revision_id=revision, request=native_request().model_dump(mode="json")),
    )
    assert denied.status_code == 403, denied.text


@pytest.mark.parametrize("target", ["credential", "membership"])
def test_connections_revalidate_authorization_after_inspection(
    http, pipeline, admin_engine, monkeypatch, target
):
    import fea_backend.application.models.preprocessing as service

    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, frame_truss())
    original = service.inspect_connections

    def revoke(request):
        result = original(request)
        with admin_engine.begin() as connection:
            if target == "credential":
                token = headers[0]["Authorization"].removeprefix("Bearer ")
                connection.execute(
                    update(CredentialRow)
                    .where(CredentialRow.token_hash == token_digest(token))
                    .values(revoked_at=datetime.now(UTC))
                )
            else:
                connection.execute(
                    update(MembershipRow)
                    .where(
                        MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                        MembershipRow.user_id == pipeline[3][0].principal_id,
                    )
                    .values(active=False)
                )
        return result

    monkeypatch.setattr(service, "inspect_connections", revoke)
    response = client.post(
        prefix + f"/revisions/{revision}/connection-check", headers=headers[0], json={}
    )
    assert response.status_code in {401, 404}, response.text
    assert "node_connections" not in response.json() and "report_hash" not in response.json()
