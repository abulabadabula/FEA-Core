"""Real loopback PostgreSQL: serial admission, idempotency, isolation and saved timings."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError

from fea_backend.application.jobs.runs import RunService
from fea_backend.application.jobs.results import ResultService
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.domain.analysis_runs import LOGIN_CLEANED, RunEntry, RunRequest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import AttemptRow, JobRow
from fea_backend.workers.cloud.database import CloudQueue
from tests.integration.db.test_cloud_outbox import cloud_schema as cloud_schema
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_jobs import registry as registry
from tests.integration.db.test_preprocessing import pipeline as pipeline
from tests.integration.db.test_native_plans import native_request
from tests.integration.db.test_workers import worker as worker

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def register(jobs, pipeline, cantilever):
    service = jobs[0]
    cantilever["load_cases"].append({**cantilever["load_cases"][0], "id": "case:2"})
    publication, _ = pipeline[4](cantilever)
    identity, project = pipeline[2][0], pipeline[3][0].project_id
    plans = [
        service.plans.create(
            identity, project, publication.revision.revision_id, native_request(case)
        )
        for case in ("case:1", "case:2")
    ]
    request = RunRequest(
        run_id=uuid4(),
        revision_id=publication.revision.revision_id,
        entries=tuple(
            RunEntry(
                plan_id=p.plan.plan_id, expected_plan_hash=p.plan.plan_hash, idempotency_key=uuid4()
            )
            for p in plans
        ),
    )
    runs = RunService(service)
    runs.register(identity, project, request)
    return runs, identity, project, request


def test_serial_worker_handoff_needs_no_browser_and_preserves_stage_times(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
):
    runs, identity, project, request = register(jobs, pipeline, cantilever)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = list(pool.map(lambda _: runs.advance(identity, project, request.run_id), range(3)))
    assert len({j.job_id for j in first}) == 1
    with admin_engine.connect() as connection:
        assert (
            len(list(connection.scalars(select(JobRow.id).where(JobRow.project_id == project))))
            == 1
        )
    first_result = worker.tick()  # Local worker admits task two after saving task one's result.
    status = runs.status(identity, project, request.run_id)
    assert [j.state for j in status.jobs] == ["succeeded", "queued"]
    assert runs.advance(identity, project, request.run_id).job_id == status.jobs[1].job_id
    second_lease = worker.queue.claim(worker.worker_id, jobs[0].check_execution)
    assert second_lease is not None
    second_result = worker.run_claimed(second_lease, handoff_ms=175)
    assert runs.status(identity, project, request.run_id).state == "completed"
    assert runs.advance(identity, project, request.run_id) is None
    queries = ResultQueries(ResultService(jobs[0].authorization, jobs[0].work), worker.artifacts)
    for result in (first_result, second_result):
        overview = queries.summary(identity, project, result.result_id)
        assert {
            "imports",
            "assembly",
            "solve",
            "result_encoding",
            "artifact_upload_verify",
        } <= overview.timings_ms.keys()
        assert all(ms >= 0 for ms in overview.timings_ms.values())
        assert overview.timings_ms["process_total"] >= overview.timings_ms["solve"]
        if result is second_result:
            assert overview.timings_ms["run_handoff"] == 175
            assert overview.queue_timing is None
    with pytest.raises(BackendError):
        runs.status(pipeline[2][2], project, request.run_id)


def test_paused_run_and_cancelled_current_task_never_admit_next(
    jobs,
    pipeline,
    cantilever,
    worker,
):
    runs, identity, project, request = register(jobs, pipeline, cantilever)
    first = runs.advance(identity, project, request.run_id)
    runs.pause(identity, project, request.run_id, "RUN_PAUSED")
    worker.tick()
    assert runs.status(identity, project, request.run_id).jobs[1] is None
    runs.pause(identity, project, request.run_id, None)
    second = runs.advance(identity, project, request.run_id)
    assert second.job_id != first.job_id
    jobs[0].cancel(identity, project, second.job_id)
    assert runs.status(identity, project, request.run_id).state == "paused"
    assert runs.advance(identity, project, request.run_id) is None


def test_immutable_run_plan_keys_and_rls(jobs, pipeline, cantilever):
    runs, identity, project, request = register(jobs, pipeline, cantilever)
    runs.register(identity, project, request)
    changed = request.model_copy(update={"entries": request.entries[::-1]})
    with pytest.raises(BackendError, match="Run request differs"):
        runs.register(identity, project, changed)
    scope = pipeline[3][0]
    with jobs[0].work(scope) as work, pytest.raises(DBAPIError) as denied:
        work.runs.session.execute(
            text(
                "UPDATE fea.analysis_runs SET request=jsonb_set(request,'{revision_id}',"
                "to_jsonb(CAST(:other AS text))) "
                "WHERE id=:id"
            ),
            {"id": request.run_id, "other": str(uuid4())},
        )
    assert denied.value.orig.sqlstate == "23514"


def test_next_task_quota_denial_pauses_without_creating_a_job(
    jobs, pipeline, cantilever, worker,
):
    # One first-task reservation fits. Its real execution consumes part of this immutable budget.
    jobs[0].policy = jobs[0].policy.model_copy(update={
        "tenant_budget_ms": 90000, "project_budget_ms": 90000,
    })
    runs, identity, project, request = register(jobs, pipeline, cantilever)
    runs.advance(identity, project, request.run_id)
    runs.pause(identity, project, request.run_id, "RUN_PAUSED")
    result = worker.tick()
    runs.pause(identity, project, request.run_id, None)
    with pytest.raises(BackendError):
        ResultService(jobs[0].authorization, jobs[0].work).delete(
            identity, project, result.result_id
        )
    with pytest.raises(BackendError, match="Queue reservation exceeds limits"):
        runs.advance(identity, project, request.run_id)
    status = runs.status(identity, project, request.run_id)
    assert status.state == "paused"
    assert status.error_code is not None
    assert status.jobs[0].state == "succeeded" and status.jobs[1] is None


def test_http_reads_never_start_next_and_manual_resume_reuses_run(
    jobs, pipeline, cantilever, worker,
):
    from fastapi.testclient import TestClient
    from fea_backend.api.app import create_app
    from fea_backend.api.dependencies.security import current_identity
    from fea_backend.config import Settings

    runs, identity, project, request = register(jobs, pipeline, cantilever)
    app = create_app(Settings(database_url=None, runtime_mode="windows_worker"))
    app.state.jobs = jobs[0]
    app.dependency_overrides[current_identity] = lambda: identity
    root = f"/api/v1/projects/{project}/analysis-runs"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        first = client.post(root, json=request.model_dump(mode="json"))
        assert first.status_code == 202, first.text
        again = client.post(root, json=request.model_dump(mode="json"))
        assert first.json() == again.json()
        assert client.post(f"{root}/{request.run_id}/pause").status_code == 200
        worker.tick()
        for _ in range(3):
            value = client.get(f"{root}/{request.run_id}").json()
            assert value["state"] == "paused" and value["jobs"][1] is None
        resumed = client.post(f"{root}/{request.run_id}/resume").json()
        assert resumed["jobs"][1]["state"] == "queued"
        worker.tick()
        assert client.get(f"{root}/{request.run_id}").json()["state"] == "completed"


def test_login_cleanup_cancels_only_expired_run_and_hides_its_results(
    jobs, pipeline, cantilever, worker, admin_engine, queue_engine,
):
    runs, identity, project, request = register(jobs, pipeline, cantilever)
    runs.advance(identity, project, request.run_id)
    first_result = worker.tick()
    assert first_result is not None
    queue = CloudQueue(queue_engine)
    lease = queue.claim(worker.worker_id, jobs[0].check_execution)
    assert lease is not None
    second_job = lease.token.job_id
    assert queue.login_cleanup_candidates(identity.principal_id) == ()
    assert not queue.stop_login_run(identity.principal_id, project, request.run_id)

    with admin_engine.begin() as connection:
        connection.execute(
            update(AttemptRow).where(AttemptRow.id == lease.token.attempt_id)
            .values(lease_expires_at=func.clock_timestamp() - timedelta(seconds=1))
        )
    assert queue.login_cleanup_candidates(identity.principal_id) == ((project, request.run_id),)
    assert not queue.stop_login_run(uuid4(), project, request.run_id)
    assert queue.stop_login_run(identity.principal_id, project, request.run_id)
    assert [j.state for j in runs.status(identity, project, request.run_id).jobs] == [
        "succeeded", "cancelled"
    ]
    cleaned = runs.clear_stopped_run(identity, project, request.run_id)
    assert cleaned is not None and cleaned.job_ids == (first_result.job_id, second_job)
    with jobs[0].work(pipeline[3][0]) as work:
        assert work.results.descriptors_for_jobs(cleaned.job_ids) == ()
        assert work.revisions.describe(request.revision_id).model_id == cleaned.model_id
    assert runs.status(identity, project, request.run_id).error_code == LOGIN_CLEANED
    assert queue.login_cleanup_candidates(identity.principal_id) == ()
    assert runs.clear_stopped_run(identity, project, request.run_id) == cleaned
    with pytest.raises(BackendError, match="This run was stopped at sign-in"):
        runs.pause(identity, project, request.run_id, None)


def test_redelivered_anchor_checks_the_existing_tail_before_advancing(
    jobs, pipeline, cantilever, worker, admin_engine, queue_engine, cloud_schema,
):
    runs, identity, project, request = register(jobs, pipeline, cantilever)
    first = runs.advance(identity, project, request.run_id)
    worker.tick()
    queue = CloudQueue(queue_engine)
    queue.recover_run_tail(first.job_id)  # A committed queued successor is eligible for inline claim.
    lease = queue.claim(worker.worker_id, jobs[0].check_execution)
    assert lease is not None
    queue.recover_run_tail(uuid4())
    with pytest.raises(BackendError, match="Run tail is being recovered"):
        queue.recover_run_tail(first.job_id)
    with admin_engine.begin() as connection:
        connection.execute(
            update(AttemptRow).where(AttemptRow.id == lease.token.attempt_id)
            .values(lease_expires_at=func.clock_timestamp() - timedelta(seconds=1))
        )
        connection.execute(text("""
            UPDATE fea.cloud_observations SET sandbox_attempt=:attempt,
                sandbox_hold_until=clock_timestamp()+interval '180 seconds'
        """), {"attempt": lease.token.attempt_id})
    with pytest.raises(BackendError) as kept:
        queue.recover_run_tail(first.job_id)
    assert kept.value.code == "CLOUD_HANDOFF_HELD"
    assert runs.status(identity, project, request.run_id).jobs[1].state == "running"
    with admin_engine.begin() as connection:
        connection.execute(text("""
            UPDATE fea.cloud_observations SET sandbox_hold_until=clock_timestamp()-interval '1 second'
        """))
    with pytest.raises(BackendError, match="Run tail is being recovered"):
        queue.recover_run_tail(first.job_id)
    state = runs.status(identity, project, request.run_id)
    assert state.jobs[0].state == "succeeded"
    assert state.jobs[1].job_id == lease.job.job_id
    assert state.jobs[1].state in {"retry_wait", "failed"}
