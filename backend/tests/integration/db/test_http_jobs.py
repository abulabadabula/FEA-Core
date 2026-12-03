"""Actual HTTP + RLS + PostgreSQL + Windows numerical child + private local files."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.execution import PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.db.mappings import (
    ArtifactRow,
    CredentialRow,
    JobRow,
    MembershipRow,
    PlanRow,
)
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest
from fea_backend.solvers.native.frame3d.verification import benchmark_model as spatial_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_native_plans import native_request
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


def test_http_invalid_analysis_schema_and_oversized_envelope(http, pipeline, cantilever):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    request = native_request().model_dump(mode="json")
    request["analysis"]["kind"] = "modal"
    unsupported = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json={"revision_id": revision, "request": request},
    )
    assert unsupported.status_code == 422 and unsupported.json()["code"] == "PLAN_CASE_INVALID"
    invalid = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json={
            "revision_id": "TEST_ONLY_PRIVATE_INPUT",
            "request": native_request().model_dump(mode="json"),
        },
    )
    assert invalid.status_code == 422 and "TEST_ONLY_PRIVATE_INPUT" not in invalid.text
    assert invalid.json()["trace_id"] == invalid.headers["X-Request-ID"]
    assert invalid.json()["issues"][0]["pointer"] == "/body/revision_id"
    large = client.post(
        prefix + "/analysis-plans",
        headers={**headers[0], "Content-Type": "application/json"},
        content=b"[" + b"0" * 12_582_912,
    )
    assert large.status_code == 413 and large.json()["code"] == "INPUT_TOO_LARGE"


def test_http_budget_rejection_is_429_without_job(http, pipeline, cantilever):
    client, headers, _, app = http
    prefix, revision = save(http, pipeline, cantilever)
    frozen = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json={"revision_id": revision, "request": native_request().model_dump(mode="json")},
    )
    assert frozen.status_code == 201
    plan = frozen.json()["plan"]
    app.state.jobs.policy = app.state.jobs.policy.model_copy(
        update={"tenant_budget_ms": 1, "project_budget_ms": 1}
    )
    rejected = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "quota-rejected-request"},
        json={"plan_id": plan["plan_id"], "expected_plan_hash": plan["plan_hash"]},
    )
    assert rejected.status_code == 429 and rejected.headers["Retry-After"] == "5"
    assert rejected.json()["code"] == "QUEUE_BUDGET_EXCEEDED"
    assert client.get(prefix + "/analysis-jobs", headers=headers[0]).json()["items"] == []


@pytest.fixture
def completed(http, pipeline, cantilever):
    prefix, revision = save(http, pipeline, cantilever)
    submitted, _ = plan_and_submit(http, prefix, revision)
    result = http[2].tick()
    assert isinstance(result, PublishedResult), result
    return prefix, submitted, result


@pytest.mark.windows_process
def test_bounded_result_presentations_use_result_scope_and_tombstones(http, completed):
    client, headers, _, _ = http
    prefix, _, result = completed
    endpoint = prefix + "/analysis-result-presentations"
    params = [("revision_id", str(result.revision_id)), ("job_id", str(result.job_id)), ("job_id", str(uuid4()))]
    response = client.get(endpoint, params=params, headers=headers[0])
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    [presentation] = response.json()
    paths = prefix + f"/results/{result.result_id}"
    assert presentation["overview"] == client.get(paths + "/summary", headers=headers[0]).json()
    assert presentation["manifest"] == client.get(paths + "/manifest", headers=headers[0]).json()
    assert client.get(endpoint, params=params, headers=headers[2]).status_code == 404
    assert client.get(endpoint, params=[("revision_id", str(uuid4())), params[1]], headers=headers[0]).json() == []
    too_many = params + [("job_id", str(uuid4())) for _ in range(4)]
    assert client.get(endpoint, params=too_many, headers=headers[0]).status_code == 422

    assert client.delete(paths, headers=headers[0]).status_code == 204
    assert client.get(endpoint, params=params, headers=headers[0]).json() == []


@pytest.mark.windows_process
def test_result_query_pagination_masks_and_filter_errors(http, completed, pipeline):
    client, headers, _, _ = http
    prefix, _, result = completed
    descriptor = client.get(
        prefix + f"/analysis-jobs/{result.job_id}/result-descriptor", headers=headers[0]
    )
    assert descriptor.status_code == 200
    assert descriptor.json()["analysis"] == "linear_static"
    assert descriptor.json()["result_id"] == str(result.result_id)
    endpoint = prefix + f"/results/{result.result_id}/queries"
    query = {"field": "nodal_translation", "components": ["UZ"], "limit": 1}
    first = client.post(endpoint, headers=headers[0], json=query)
    assert first.status_code == 200, first.text
    assert first.json()["rows"][0]["components"] == [None]
    assert first.json()["rows"][0]["availability"] == [False]
    cursor = first.json()["next_cursor"]
    assert cursor
    second = client.post(endpoint, headers=headers[0], json={**query, "cursor": cursor})
    assert second.status_code == 200, second.text
    assert second.json()["rows"][0]["entity_id"] != first.json()["rows"][0]["entity_id"]
    for invalid in (
        {"field": "member_force", "cursor": cursor},
        {**query, "limit": 1001},
        {**query, "components": ["does_not_exist"]},
        {**query, "station_min": 0},
        {**query, "expression": "arbitrary()"},
        {**query, "cursor": "not-a-cursor"},
    ):
        assert client.post(endpoint, headers=headers[0], json=invalid).status_code == 422
    for index in (1, 2):
        other = endpoint.replace(str(pipeline[3][0].project_id), str(pipeline[3][index].project_id))
        assert client.post(other, headers=headers[index], json=query).status_code == 404


@pytest.mark.windows_process
def test_sparse_match_query_pages_advance_under_scan_budget(http, completed, monkeypatch):
    import fea_backend.application.result_queries.service as queries

    monkeypatch.setattr(queries, "MAX_SCAN_ROWS", 1)
    client, headers, _, _ = http
    prefix, _, result = completed
    endpoint = prefix + f"/results/{result.result_id}/queries"
    first = client.post(endpoint, headers=headers[0], json={"field": "member_force"})
    assert first.status_code == 200 and first.json()["scanned_rows"] == 1
    assert first.json()["rows"] == [] and first.json()["next_cursor"]
    second = client.post(
        endpoint,
        headers=headers[0],
        json={"field": "member_force", "cursor": first.json()["next_cursor"]},
    )
    assert second.status_code == 200 and second.json()["scanned_rows"] == 1
    assert second.json()["next_cursor"] != first.json()["next_cursor"]


@pytest.mark.windows_process
def test_download_ranges_head_conditional_and_cross_scope(http, completed, pipeline):
    client, headers, _, app = http
    prefix, _, result = completed
    path = prefix + f"/artifacts/{result.fields_artifact.artifact_id}/download"
    whole = client.get(path, headers=headers[0])
    assert whole.status_code == 200
    head = client.head(path, headers=headers[0])
    assert head.status_code == 200 and head.content == b""
    assert head.headers["Content-Length"] == str(len(whole.content))
    assert (
        "private" in head.headers["Cache-Control"]
        and head.headers["X-Content-Type-Options"] == "nosniff"
    )
    suffix = client.get(path, headers={**headers[0], "Range": "bytes=-2"})
    assert suffix.status_code == 206 and suffix.content == whole.content[-2:]
    full = client.get(path, headers={**headers[0], "Range": "bytes=1-2", "If-Range": '"other"'})
    assert full.status_code == 200 and full.content == whole.content
    for value in ("bytes=99999999-", "bytes=2-1", "bytes=1-2,4-5", "bytes=-0"):
        bad = client.get(path, headers={**headers[0], "Range": value})
        assert (
            bad.status_code == 416
            and bad.headers["Content-Range"] == f"bytes */{len(whole.content)}"
        )
    for index in (1, 2):
        other = path.replace(str(pipeline[3][0].project_id), str(pipeline[3][index].project_id))
        assert (
            client.get(
                other, headers={**headers[index], "If-None-Match": whole.headers["ETag"]}
            ).status_code
            == 404
        )
    metadata = client.get(path.removesuffix("/download"), headers=headers[0])
    assert "storage_key" not in metadata.json() and "store_id" not in metadata.json()
    exported = client.post(
        prefix + f"/results/{result.result_id}/exports",
        headers={**headers[0], "Idempotency-Key": "http-export-regression"},
        json={"format": "csv", "query": {"field": "nodal_translation"}},
    )
    assert exported.status_code == 202 and exported.json()["job"]["kind"] == "result_export"
    assert app.state.stream_gate.active == 0


@pytest.mark.windows_process
def test_corrupt_published_file_fails_before_download_headers(http, completed, admin_engine):
    client, headers, worker, app = http
    prefix, _, result = completed
    with admin_engine.connect() as conn:
        key = conn.scalar(
            select(ArtifactRow.storage_key).where(
                ArtifactRow.id == result.fields_artifact.artifact_id
            )
        )
    (worker.artifacts.store.root / key).write_bytes(b"corrupt synthetic content")
    path = prefix + f"/artifacts/{result.fields_artifact.artifact_id}/download"
    response = client.get(path, headers=headers[0])
    assert response.status_code == 503 and response.json()["code"] == "ARTIFACT_CORRUPT"
    query = client.post(
        prefix + f"/results/{result.result_id}/queries",
        headers=headers[0],
        json={"field": "nodal_translation"},
    )
    assert query.status_code == 503 and query.json()["code"] == "ARTIFACT_CORRUPT"
    assert app.state.stream_gate.active == 0


@pytest.mark.windows_process
def test_current_token_revocation_prevents_reconnect_and_conditional_download(
    http, completed, admin_engine
):
    client, headers, _, _ = http
    prefix, submitted, result = completed
    path = prefix + f"/artifacts/{result.fields_artifact.artifact_id}/download"
    etag = client.head(path, headers=headers[0]).headers["ETag"]
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.token_hash == token_digest(token))
            .values(revoked_at=datetime.now(UTC))
        )
    assert client.get(path, headers={**headers[0], "If-None-Match": etag}).status_code == 401
    assert (
        client.get(submitted.headers["Location"] + "/events", headers=headers[0]).status_code == 401
    )


def test_concurrent_http_idempotency_and_conflict(http, pipeline, cantilever, admin_engine):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, body = plan_and_submit(http, prefix, revision)

    def submit_again():
        return client.post(
            prefix + "/analysis-jobs",
            headers={**headers[0], "Idempotency-Key": "http-job-request-0001"},
            json=body,
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        values = [f.result(timeout=20) for f in [pool.submit(submit_again) for _ in range(6)]]
    assert {r.status_code for r in values} == {202}
    assert {r.json()["job_id"] for r in values} == {submitted.json()["job_id"]}
    conflict = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "http-job-request-0001"},
        json={**body, "options": {"max_attempts": 1}},
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
    with admin_engine.connect() as conn:
        assert (
            len(list(conn.scalars(select(JobRow.id).where(JobRow.revision_id == UUID(revision)))))
            == 1
        )


def test_plan_hash_identity_injection_and_scope_checks(http, pipeline, cantilever):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    _, body = plan_and_submit(http, prefix, revision)
    endpoint = prefix + "/analysis-jobs"
    key = {**headers[0], "Idempotency-Key": "different-submit-key"}
    bad = client.post(
        endpoint, headers=key, json={**body, "expected_plan_hash": "sha256:" + "0" * 64}
    )
    assert bad.status_code == 409 and bad.json()["code"] == "PLAN_HASH_CONFLICT"
    for injection in ({"tenant_id": str(pipeline[3][2].tenant_id)}, {"user_id": str(uuid4())}):
        assert client.post(endpoint, headers=key, json={**body, **injection}).status_code == 422
    assert client.post(endpoint, headers=headers[0], json=body).status_code == 422
    for index in (1, 2):
        other = f"/api/v1/projects/{pipeline[3][index].project_id}"
        assert (
            client.get(
                other + f"/analysis-plans/{body['plan_id']}", headers=headers[index]
            ).status_code
            == 404
        )
        assert (
            client.post(
                other + "/analysis-jobs",
                headers={**headers[index], "Idempotency-Key": "foreign-plan-request"},
                json=body,
            ).status_code
            == 404
        )


def test_real_plan_expiry_and_committed_replay(http, pipeline, cantilever, monkeypatch):
    import fea_backend.infrastructure.db.jobs as repository

    # Reduced server TTL, with actual wall and DB clocks; no mocked expiry outcome.
    monkeypatch.setattr(repository, "PLAN_VALIDITY_SECONDS", 2)
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, body = plan_and_submit(http, prefix, revision)
    time.sleep(2.1)
    replay = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "http-job-request-0001"},
        json=body,
    )
    assert replay.status_code == 202 and replay.json()["job_id"] == submitted.json()["job_id"]
    expired = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "expired-plan-new-request"},
        json=body,
    )
    assert expired.status_code == 409 and expired.json()["code"] == "PLAN_EXPIRED"


def test_http_job_keyset_pages_and_scoped_cursor(http, pipeline, cantilever):
    client, headers, _, _ = http
    prefix, revision = save(http, pipeline, cantilever)
    first, body = plan_and_submit(http, prefix, revision)
    expected = {first.json()["job_id"]}
    for index in range(3):
        response = client.post(
            prefix + "/analysis-jobs",
            headers={**headers[0], "Idempotency-Key": f"page-job-request-{index}"},
            json=body,
        )
        assert response.status_code == 202, response.text
        expected.add(response.json()["job_id"])
    cursor, seen, original_cursor = None, [], None
    for _ in range(5):
        page = client.get(
            prefix + "/analysis-jobs",
            headers=headers[0],
            params={"limit": 1, **({"cursor": cursor} if cursor else {})},
        )
        assert page.status_code == 200
        seen.extend(row["job_id"] for row in page.json()["items"])
        cursor = page.json()["next_cursor"]
        original_cursor = original_cursor or cursor
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 4 and set(seen) == expected
    other = f"/api/v1/projects/{pipeline[3][1].project_id}/analysis-jobs"
    assert (
        client.get(other, headers=headers[1], params={"cursor": original_cursor}).status_code == 422
    )
    assert (
        client.get(
            prefix + "/analysis-jobs",
            headers=headers[0],
            params={"state": "failed", "cursor": original_cursor},
        ).status_code
        == 422
    )


def test_event_history_page_does_not_stall_when_commit_follows_event_read(
    http, pipeline, cantilever, monkeypatch
):
    client, headers, _, app = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, _ = plan_and_submit(http, prefix, revision)
    path = submitted.headers["Location"]
    service = app.state.jobs
    original = service.events
    committed = False

    def read_then_commit(identity, project_id, job_id, *, after=0, limit=100):
        nonlocal committed
        values = original(identity, project_id, job_id, after=after, limit=limit)
        if not committed:
            committed = True
            # Real separate transaction: publish a new durable event after the page read.
            service.cancel(identity, project_id, job_id)
        return values

    monkeypatch.setattr(service, "events", read_then_commit)
    first = client.get(path + "/event-history?after=1", headers=headers[0])
    assert first.status_code == 200 and committed
    assert first.json() == {"items": [], "next_after": 1, "has_more": False}
    assert client.get(path, headers=headers[0]).json()["state"] == "cancelled"
    later = client.get(path + "/event-history?after=1", headers=headers[0]).json()
    assert [item["sequence"] for item in later["items"]] == [2]
    assert later["next_after"] == 2 and not later["has_more"]
    bounded = client.get(path + "/event-history?limit=1", headers=headers[0]).json()
    assert [item["sequence"] for item in bounded["items"]] == [1]
    assert bounded["next_after"] == 1 and bounded["has_more"]
    end = client.get(path + "/event-history?after=1&limit=1", headers=headers[0]).json()
    assert [item["sequence"] for item in end["items"]] == [2] and not end["has_more"]


def test_sse_persistent_replay_reset_polling_and_scope(http, pipeline, cantilever):
    client, headers, _, app = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, _ = plan_and_submit(http, prefix, revision)
    path = submitted.headers["Location"]
    events = client.get(path + "/events?follow=false", headers=headers[0])
    assert events.status_code == 200 and "id: 1\n" in events.text
    client.post(path + "/cancel", headers=headers[0])
    replay = client.get(path + "/events", headers={**headers[0], "Last-Event-ID": "1"})
    assert "id: 2\n" in replay.text and "id: 1\n" not in replay.text
    history = client.get(path + "/event-history?after=1", headers=headers[0])
    assert history.status_code == 200 and [r["sequence"] for r in history.json()["items"]] == [2]
    assert not history.json()["has_more"]
    reset = client.get(path + "/events", headers={**headers[0], "Last-Event-ID": "999"})
    assert reset.status_code == 200 and "event: reset" in reset.text and "id: 2\n" in reset.text
    for malformed in ("-1", "abc", "9223372036854775808"):
        assert (
            client.get(
                path + "/events", headers={**headers[0], "Last-Event-ID": malformed}
            ).status_code
            == 400
        )
    foreign = path.replace(str(pipeline[3][0].project_id), str(pipeline[3][2].project_id))
    assert client.get(foreign + "/events", headers=headers[2]).status_code == 404
    assert app.state.stream_gate.active == 0


def hold_event_poll(app, monkeypatch):
    ready, release = Event(), Event()
    original = app.state.jobs.events

    def held_events(*args, **kwargs):
        values = original(*args, **kwargs)  # real scoped database/authentication read
        # Hold only the stream's 100-event poll, not the other request's preflight.
        if kwargs.get("limit") == 100 and not release.is_set():
            ready.set()
            assert release.wait(timeout=10), "Concurrent request did not release the test barrier"
        return values

    monkeypatch.setattr(app.state.jobs, "events", held_events)
    app.state.settings = app.state.settings.model_copy(update={"sse_max_seconds": 30.0})
    return ready, release


def test_sse_limit_heartbeat_deadline_and_slot_release(http, pipeline, cantilever, monkeypatch):
    client, headers, _, app = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, body = plan_and_submit(http, prefix, revision)
    path = submitted.headers["Location"]
    ready, release = hold_event_poll(app, monkeypatch)
    # A scheduling barrier guarantees actual overlap, independent of database latency.
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.get, path + "/events", headers=headers[0])
        try:
            assert ready.wait(timeout=10), "First real stream did not reach the test barrier"
            blocked = client.get(path + "/events", headers=headers[0])
            assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "5"
            assert client.get(path, headers=headers[0]).status_code == 200
        finally:
            try:
                client.post(path + "/cancel", headers=headers[0])
            finally:
                release.set()
        completed = future.result(timeout=10)
    assert "event: complete" in completed.text
    assert app.state.stream_gate.active == 0
    # Independently verify real timed heartbeat/deadline without racing quota admission.
    app.state.settings = app.state.settings.model_copy(update={"sse_max_seconds": 2.0})
    fresh = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "heartbeat-deadline-request"},
        json=body,
    )
    assert fresh.status_code == 202
    path = fresh.headers["Location"]
    completed = client.get(path + "/events", headers=headers[0])
    assert ": heartbeat" in completed.text and "event: reconnect" in completed.text
    assert app.state.stream_gate.active == 0
    assert client.get(path + "/events?follow=false", headers=headers[0]).status_code == 200


def test_sse_current_membership_revocation_closes_stream(
    http, pipeline, cantilever, admin_engine, monkeypatch
):
    client, headers, _, app = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, _ = plan_and_submit(http, prefix, revision)
    path = submitted.headers["Location"]
    ready, release = hold_event_poll(app, monkeypatch)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.get, path + "/events", headers=headers[0])
        try:
            assert ready.wait(timeout=10), "First real stream did not reach the test barrier"
            with admin_engine.begin() as conn:
                conn.execute(
                    update(MembershipRow)
                    .where(
                        MembershipRow.tenant_id == pipeline[3][0].tenant_id,
                        MembershipRow.user_id == pipeline[3][0].principal_id,
                    )
                    .values(active=False)
                )
        finally:
            release.set()
        response = future.result(timeout=10)
    assert "event: error" in response.text and "event: reconnect" not in response.text
    assert client.get(path + "/events", headers=headers[0]).status_code in {401, 404}
    assert app.state.stream_gate.active == 0


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d", "native-3d"))


@pytest.fixture
def http(jobs, pipeline, app_url, admin_engine, tmp_path, registry):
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
            solver_allowlist=tuple(item.capabilities.engine for item in registry.available()),
            queue_policy=jobs[0].policy,
            data_dir=tmp_path / "server",
            sse_poll_seconds=0.05,
            sse_heartbeat_seconds=0.1,
            sse_max_seconds=0.3,
            api_max_streams=2,
            api_streams_per_identity=1,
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


def save(http, pipeline, document):
    client, headers, _, _ = http
    prefix = f"/api/v1/projects/{pipeline[3][0].project_id}"
    created = client.post(
        prefix + "/models",
        headers=headers[0],
        json={"name": "Synthetic HTTP model", "dimension": document["dimension"]},
    )
    assert created.status_code == 201, created.text
    branch = created.json()["branch"]["branch_id"]
    source = {
        "source_document": json.dumps(document),
        "source_profile": "canonical-si/1",
        "base_revision_id": None,
    }
    draft = client.post(prefix + f"/branches/{branch}/drafts", headers=headers[0], json=source)
    assert draft.status_code == 201, draft.text
    published = client.post(
        prefix + f"/branches/{branch}/revisions",
        headers={**headers[0], "If-Match": created.headers["ETag"]},
        json={
            **source,
            "draft_id": draft.json()["draft"]["draft_id"],
            "draft_etag": draft.headers["ETag"],
        },
    )
    assert published.status_code == 201, published.text
    assert published.headers["ETag"]
    return prefix, published.json()["revision"]["revision_id"]


def plan_and_submit(http, prefix, revision, key="http-job-request-0001"):
    client, headers, _, _ = http
    created = client.post(
        prefix + "/analysis-plans",
        headers=headers[0],
        json={"revision_id": revision, "request": native_request().model_dump(mode="json")},
    )
    assert created.status_code == 201, created.text
    frozen = created.json()
    assert client.get(created.headers["Location"], headers=headers[0]).json() == frozen
    body = {"plan_id": frozen["plan"]["plan_id"], "expected_plan_hash": frozen["plan"]["plan_hash"]}
    submitted = client.post(
        prefix + "/analysis-jobs", headers={**headers[0], "Idempotency-Key": key}, json=body
    )
    assert submitted.status_code == 202, submitted.text
    return submitted, body


@pytest.mark.windows_process
@pytest.mark.parametrize("dimension", [2, 3])
def test_real_http_save_plan_submit_sse_summary_slice_and_download(
    http, pipeline, cantilever, admin_engine, dimension
):
    client, headers, worker, app = http
    document = (
        cantilever
        if dimension == 2
        else CanonicalModel.model_validate(spatial_model()).model_dump(mode="json")
    )
    prefix, revision = save(http, pipeline, document)
    submitted, body = plan_and_submit(http, prefix, revision)
    status_url = submitted.headers["Location"]
    replay = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "http-job-request-0001"},
        json=body,
    )
    assert replay.status_code == 202 and replay.json()["job_id"] == submitted.json()["job_id"]
    with admin_engine.connect() as conn:
        assert (
            len(list(conn.scalars(select(JobRow.id).where(JobRow.revision_id == UUID(revision)))))
            == 1
        )
        assert (
            len(list(conn.scalars(select(PlanRow.id).where(PlanRow.revision_id == UUID(revision)))))
            == 1
        )
    before = client.get(status_url + "/events?follow=false", headers=headers[0])
    assert before.status_code == 200 and "id: 1\n" in before.text
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    status = client.get(status_url, headers=headers[0])
    assert status.json()["state"] == "succeeded" and "fields" not in status.json()
    events = client.get(status_url + "/events", headers={**headers[0], "Last-Event-ID": "1"})
    assert events.status_code == 200 and "SUCCEEDED" in events.text and "id: 1\n" not in events.text
    assert events.headers["X-Accel-Buffering"] == "no"
    overview = client.get(status_url + "/result", headers=headers[0])
    assert overview.status_code == 200, overview.text
    rid = overview.json()["result_id"]
    assert overview.json()["quality"] == "passed" and overview.json()["revision_id"] == revision
    base = prefix + f"/results/{rid}"
    manifest = client.get(base + "/manifest", headers=headers[0])
    assert manifest.status_code == 200 and len(manifest.json()["artifacts"]) == 2
    sliced = client.post(
        base + "/queries",
        headers=headers[0],
        json={
            "field": "nodal_translation",
            "entity_ids": ["node:2" if dimension == 2 else "node:j"],
            "components": ["UY"],
            "limit": 1,
        },
    )
    assert sliced.status_code == 200, sliced.text
    row = sliced.json()["rows"][0]
    assert row["unit"] == "m" and row["component_names"] == ["UY"]
    inertia = 8.33e-6 if dimension == 2 else 8e-6
    assert row["components"][0] == pytest.approx(-1000 * 3**3 / (3 * 200e9 * inertia), rel=2e-11)
    ref = result.fields_artifact
    path = prefix + f"/artifacts/{ref.artifact_id}/download"
    whole = client.get(path, headers=headers[0])
    assert whole.status_code == 200 and len(whole.content) == ref.byte_length
    partial = client.get(path, headers={**headers[0], "Range": "bytes=3-14"})
    assert partial.status_code == 206 and partial.content == whole.content[3:15]
    assert partial.headers["Content-Range"] == f"bytes 3-14/{ref.byte_length}"
    assert (
        client.get(path, headers={**headers[0], "If-None-Match": whole.headers["ETag"]}).status_code
        == 304
    )
    assert app.state.stream_gate.active == 0


def test_http_queued_listing_and_cancel_without_inline_solver(http, pipeline, cantilever):
    client, headers, _, app = http
    prefix, revision = save(http, pipeline, cantilever)
    submitted, _ = plan_and_submit(http, prefix, revision)
    listed = client.get(prefix + "/analysis-jobs?state=queued", headers=headers[0])
    assert (
        listed.status_code == 200
        and listed.json()["items"][0]["job_id"] == submitted.json()["job_id"]
    )
    assert client.get(submitted.headers["Location"], headers=headers[0]).json()["state"] == "queued"
    cancelled = client.post(submitted.headers["Location"] + "/cancel", headers=headers[0])
    assert cancelled.status_code == 200 and cancelled.json()["state"] == "cancelled"
    events = client.get(submitted.headers["Location"] + "/events", headers=headers[0])
    assert events.status_code == 200 and "CANCELLED_BEFORE_START" in events.text
    assert app.state.stream_gate.active == 0
