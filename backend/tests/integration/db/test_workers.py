"""Real PostgreSQL -> isolated numerical process -> private store -> one visible result."""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, select, text, update

from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.results import ResultService
from fea_backend.application.models.service import etag
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.domain.execution import ProgressEvent, PublishedResult
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ResultQuery
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.db.mappings import (
    ArtifactRow,
    AttemptRow,
    DraftRow,
    JobRow,
    MembershipRow,
    ResultSetRow,
)
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.solvers.native.frame3d.verification import benchmark_model as spatial_model
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.monitor.process import run_process
from fea_backend.workers.runner.worker import Worker
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_jobs import submit
from tests.integration.db.test_native_plans import native_request
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def published_tip(worker, jobs, identity, result, entity):
    queries = ResultQueries(ResultService(jobs[0].authorization, jobs[0].work), worker.artifacts)
    page = queries.query(
        identity,
        result.project_id,
        result.result_id,
        ResultQuery(field="nodal_translation", entity_ids=(entity,), components=("UY",)),
    )
    assert len(page.rows) == 1 and page.rows[0].unit == "m"
    return page.rows[0].components[0]


def test_actual_worker_entry_point_processes_one_job(
    jobs,
    pipeline,
    cantilever,
    app_url,
    queue_engine,
    tmp_path,
):
    job = submit(jobs, pipeline, cantilever)
    environment = {
        **os.environ,
        "FEA_DATABASE_URL": app_url,
        "FEA_WORKER_DATABASE_URL": queue_engine.url.render_as_string(hide_password=False),
        "FEA_SOLVER_ALLOWLIST": '["native-2d"]',
        "FEA_DATA_DIR": str(tmp_path / "entrypoint"),
        "FEA_WORKER_PROCESSES": "1",
        "FEA_BLAS_THREADS": "1",
    }
    result = subprocess.run(
        [sys.executable, "-I", "-m", "fea_backend.workers", "--once"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == {"status": "processed", "job_id": str(job.job_id)}
    published = ResultService(jobs[0].authorization, jobs[0].work).for_job(
        pipeline[2][0], job.project_id, job.job_id
    )
    assert published.quality == "passed"


def test_new_branch_head_does_not_change_claimed_input(
    jobs,
    pipeline,
    cantilever,
    worker,
    monkeypatch,
    admin_engine,
):
    job = submit(jobs, pipeline, cantilever)
    models, _, identities, scopes, _ = pipeline
    original = worker.run

    def change_head_then_execute(lease):
        detail = models.get_revision(identities[0], job.project_id, job.revision_id)
        branch = detail.metadata.branch_id
        value = json.loads(json.dumps(cantilever))
        value["loads"][0]["force"][1] *= 2
        source = json.dumps(value).encode()
        with admin_engine.connect() as conn:
            current = conn.execute(
                select(DraftRow.id, DraftRow.version).where(DraftRow.branch_id == branch)
            ).one()
        draft = models.save_draft(
            identities[0],
            job.project_id,
            branch,
            source,
            "canonical-si/1",
            job.revision_id,
            draft_id=current.id,
            if_match=etag("draft", current.id, current.version),
        )
        published = models.publish(
            identities[0],
            job.project_id,
            branch,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            job.revision_id,
            if_match=etag("branch", branch, 1),
            draft_etag=draft.etag,
        )
        assert published.branch.head_revision_id != job.revision_id
        return original(lease)

    monkeypatch.setattr(worker, "run", change_head_then_execute)
    result = worker.tick()
    assert isinstance(result, PublishedResult) and result.revision_id == job.revision_id
    assert (
        result.header.normalization.revision_hash
        == jobs[0].plan(identities[0], job.project_id, job.job_id).revision_hash
    )
    assert result.fields_encoding == "fea-indexed-npy/1"
    assert published_tip(worker, jobs, identities[0], result, "node:2") == pytest.approx(
        -1000 * 3**3 / (3 * 200e9 * 8.33e-6), rel=2e-11
    )


def test_blocked_numeric_child_keeps_lease_and_cancels_entire_tree(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    import fea_backend.workers.runner.worker as runner
    from tests.reliability.workers.test_process import alive

    jobs[0].policy = jobs[0].policy.model_copy(update={"lease_seconds": 2})
    jobs[1].policy = jobs[0].policy
    job = submit(jobs, pipeline, cantilever)
    descendants = []

    def stalled(context, directory, cancel, progress):
        directory.mkdir()
        progress(ProgressEvent(phase="solving"))
        code = (
            "import subprocess, sys, time; from pathlib import Path; "
            "p=subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(60)']); "
            "Path('grandchild.pid').write_text(str(p.pid)); time.sleep(60)"
        )

        def tick():
            path = directory / "grandchild.pid"
            if path.exists() and not descendants:
                descendants.append(int(path.read_text()))

        result = run_process(
            (sys.executable, "-I", "-c", code), directory, context.limits, cancel, tick
        )
        assert result.error_code == "CANCELLED"
        raise BackendError("CANCELLED", "Test-only stalled numerical process cancelled")

    monkeypatch.setattr(runner, "execute", stalled)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(worker.tick)
        until = time.monotonic() + 10
        while time.monotonic() < until:
            with admin_engine.connect() as conn:
                row = conn.execute(
                    select(
                        AttemptRow.started_at, AttemptRow.heartbeat_at, AttemptRow.lease_expires_at
                    ).where(AttemptRow.job_id == job.job_id)
                ).first()
            if row and (row.heartbeat_at - row.started_at).total_seconds() > 2.5 and descendants:
                assert row.lease_expires_at > datetime.now(UTC)
                break
            time.sleep(0.05)
        else:
            pytest.fail("Actual heartbeat did not outlive the initial lease")
        started = time.monotonic()
        assert (
            jobs[0].cancel(pipeline[2][0], job.project_id, job.job_id).state == "cancel_requested"
        )
        assert time.monotonic() - started < 2
        assert future.result(timeout=10).state == "cancelled"
    assert descendants and not alive(descendants[0])
    assert_absent(admin_engine, job)


def test_application_cannot_publish_job_artifact_without_result(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)

    def hold(*args):
        raise BackendError("STORAGE_UNAVAILABLE", "Injected uncommitted result")

    monkeypatch.setattr(worker.publisher, "publish", hold)
    assert worker.tick().state == "retry_wait"
    with admin_engine.connect() as conn:
        artifact_id = conn.scalar(select(ArtifactRow.id).where(ArtifactRow.job_id == job.job_id))
    with pytest.raises(BackendError) as caught:
        with jobs[0].work(pipeline[3][0]) as uow:
            uow.artifacts.transition(artifact_id, "staged", "published")
            uow.commit()
    assert caught.value.code == "DB_CONSTRAINT_VIOLATION"
    assert_absent(admin_engine, job)


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d", "native-3d"))


@pytest.fixture
def worker(jobs, tmp_path):
    service, queue = jobs
    store = LocalArtifactStore(tmp_path / "artifacts")
    artifacts = ArtifactService(service.authorization, service.work, lambda: store)
    publisher = PostgresResultPublisher(queue)
    return Worker(queue, service, artifacts, publisher, tmp_path / "work", heartbeat_seconds=0.2)


def assert_absent(admin_engine, job):
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(select(ResultSetRow.id).where(ResultSetRow.job_id == job.job_id))
            is None
        )
        assert not list(
            connection.scalars(
                select(ArtifactRow.id).where(
                    ArtifactRow.job_id == job.job_id, ArtifactRow.state == "published"
                )
            )
        )
        assert connection.scalar(select(JobRow.state).where(JobRow.id == job.job_id)) != "succeeded"


def test_real_native_worker_publishes_queryable_atomic_result(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
):
    job = submit(jobs, pipeline, cantilever)
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.revision_id == job.revision_id
    service = ResultService(jobs[0].authorization, jobs[0].work)
    assert service.for_job(pipeline[2][0], job.project_id, job.job_id) == result
    current = jobs[0].get(pipeline[2][0], job.project_id, job.job_id)
    assert current.state == "succeeded" and current.error_code is None
    assert current.reserved_ms == 0 and current.spent_ms > 0
    assert jobs[0].events(pipeline[2][0], job.project_id, job.job_id)[-1].code == "SUCCEEDED"
    with admin_engine.connect() as conn:
        assert (
            len(
                list(
                    conn.scalars(
                        select(ArtifactRow.id).where(
                            ArtifactRow.job_id == job.job_id, ArtifactRow.state == "published"
                        )
                    )
                )
            )
            == 3
        )
    for ref in (result.manifest_artifact, result.fields_artifact, result.raw_artifact):
        assert (
            worker.artifacts.head(pipeline[2][0], job.project_id, ref.artifact_id).reference()
            == ref
        )
    with worker.artifacts.open_range(
        pipeline[2][0], job.project_id, result.manifest_artifact.artifact_id
    ) as (_, chunks):
        assert json.loads(b"".join(chunks)) == result.manifest.model_dump(mode="json")
    assert not list(worker.directory.iterdir())
    for index in (1, 2):
        with pytest.raises(BackendError) as caught:
            service.for_job(pipeline[2][index], pipeline[3][index].project_id, job.job_id)
        assert caught.value.code == "RESOURCE_NOT_FOUND"


def test_real_native3d_worker_from_database_snapshot(jobs, pipeline, worker):
    models, _, identities, scopes, _ = pipeline
    created = models.create(identities[0], scopes[0].project_id, "Synthetic spatial model", 3)
    source = CanonicalModel.model_validate(spatial_model()).model_dump_json().encode()
    draft = models.save_draft(
        identities[0],
        scopes[0].project_id,
        created.branch.branch_id,
        source,
        "canonical-si/1",
        None,
    )
    publication = models.publish(
        identities[0],
        scopes[0].project_id,
        created.branch.branch_id,
        draft.draft.draft_id,
        source,
        "canonical-si/1",
        None,
        if_match=created.etag,
        draft_etag=draft.etag,
    )
    job = jobs[0].submit(
        identities[0],
        scopes[0].project_id,
        publication.revision.revision_id,
        native_request(),
        "spatial-worker-test",
    )
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.job_id == job.job_id
    assert result.manifest.engine == "native-3d" and result.manifest.engine_version == "0.1.0"
    assert result.fields_encoding == "fea-indexed-npy/1"
    assert published_tip(worker, jobs, identities[0], result, "node:j") == pytest.approx(
        -1000 * 3**3 / (3 * 200e9 * 8e-6), rel=2e-11
    )


def test_staged_files_stay_private_when_publisher_fails(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)

    def fail(*args, **kwargs):
        raise BackendError("STORAGE_UNAVAILABLE", "Injected before publication")

    monkeypatch.setattr(worker.publisher, "publish", fail)
    result = worker.tick()
    assert result.state == "retry_wait"
    assert_absent(admin_engine, job)
    with admin_engine.connect() as conn:
        ids = list(conn.scalars(select(ArtifactRow.id).where(ArtifactRow.job_id == job.job_id)))
    assert len(ids) == 3
    for artifact_id in ids:
        with pytest.raises(BackendError) as caught:
            worker.artifacts.head(pipeline[2][0], job.project_id, artifact_id)
        assert caught.value.code == "RESOURCE_NOT_FOUND"


def test_lost_lease_cannot_publish(jobs, pipeline, cantilever, worker, admin_engine, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    job = submit(jobs, pipeline, cantilever)
    original = worker.publisher.publish

    def expire(token, *args):
        with admin_engine.begin() as conn:
            conn.execute(
                update(AttemptRow)
                .where(AttemptRow.id == token.attempt_id)
                .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
        return original(token, *args)

    monkeypatch.setattr(worker.publisher, "publish", expire)
    assert worker.tick() is None
    assert_absent(admin_engine, job)


def test_actual_connection_kill_rolls_back_result_and_artifacts(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
):
    job = submit(jobs, pipeline, cantilever)
    killed = []

    def disconnect(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO fea.result_sets") and not killed:
            pid = connection.connection.driver_connection.info.backend_pid
            with admin_engine.begin() as admin:
                assert admin.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
            killed.append(pid)

    event.listen(jobs[1].engine, "after_cursor_execute", disconnect)
    try:
        result = worker.tick()
    finally:
        event.remove(jobs[1].engine, "after_cursor_execute", disconnect)
    assert killed
    assert result is None or result.state == "retry_wait"
    assert_absent(admin_engine, job)
    with admin_engine.connect() as conn:
        assert (
            list(conn.scalars(select(ArtifactRow.state).where(ArtifactRow.job_id == job.job_id)))
            == ["staged"] * 3
        )


def test_upload_interruption_cannot_publish(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)
    actual = worker.artifacts.store.put_new
    uploaded = []

    def interrupt(key, source):
        if uploaded:
            raise BackendError("STORAGE_UNAVAILABLE", "Injected interrupted second upload")
        stored = actual(key, source)
        uploaded.append(key)
        return stored

    monkeypatch.setattr(worker.artifacts.store, "put_new", interrupt)
    assert worker.tick().state == "retry_wait"
    assert uploaded
    assert_absent(admin_engine, job)


def test_completion_transaction_can_win_late_cancel(
    jobs,
    pipeline,
    cantilever,
    worker,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)
    original = worker.publisher.publish

    def complete_then_cancel(*args):
        # Publication commits first in this ordering; the separate staging test
        # requires cancellation committed before publication to win instead.
        published = original(*args)
        assert jobs[0].cancel(pipeline[2][0], job.project_id, job.job_id).state == "succeeded"
        return published

    monkeypatch.setattr(worker.publisher, "publish", complete_then_cancel)
    result = worker.tick()
    assert isinstance(result, PublishedResult)
    assert jobs[0].cancel(pipeline[2][0], job.project_id, job.job_id).state == "succeeded"


def test_cancellation_during_staging_wins_without_result(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)
    original = worker.artifacts.stage

    def cancel_then_stage(*args, **kwargs):
        jobs[0].cancel(pipeline[2][0], job.project_id, job.job_id)
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.artifacts, "stage", cancel_then_stage)
    assert worker.tick().state == "cancelled"
    assert_absent(admin_engine, job)


def test_revoked_identity_after_upload_cannot_publish(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)
    original = worker.publisher.publish

    def revoke(*args):
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == job.tenant_id,
                    MembershipRow.user_id == job.created_by,
                )
                .values(active=False)
            )
        return original(*args)

    monkeypatch.setattr(worker.publisher, "publish", revoke)
    result = worker.tick()
    assert result is None or result.state in {"failed", "cancelled"}
    assert_absent(admin_engine, job)


def test_commit_replay_has_one_result_and_checks_worker_identity(
    jobs,
    pipeline,
    cantilever,
    worker,
    monkeypatch,
):
    submit(jobs, pipeline, cantilever)
    original, captured = worker.publisher.publish, []

    def capture(*args):
        captured.append(args)
        return original(*args)

    monkeypatch.setattr(worker.publisher, "publish", capture)
    result = worker.tick()
    assert isinstance(result, PublishedResult)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(original, *captured[0]) for _ in range(2)]
        assert [f.result(timeout=20) for f in futures] == [result, result]
    token, *rest = captured[0]
    with pytest.raises(BackendError) as caught:
        original(token.model_copy(update={"worker_id": uuid4()}), *rest)
    assert caught.value.code == "JOB_OWNERSHIP_LOST"


def test_old_attempt_cannot_overwrite_retry_result(
    jobs,
    pipeline,
    cantilever,
    worker,
    admin_engine,
    monkeypatch,
):
    job = submit(jobs, pipeline, cantilever)
    original, captured = worker.publisher.publish, []

    def hold(*args):
        captured.append(args)
        raise BackendError("STORAGE_UNAVAILABLE", "Injected delay after files")

    monkeypatch.setattr(worker.publisher, "publish", hold)
    assert worker.tick().state == "retry_wait"
    with jobs[1].transaction() as session:
        session.execute(
            update(JobRow)
            .where(JobRow.id == job.job_id)
            .values(available_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    monkeypatch.setattr(worker.publisher, "publish", original)
    result = worker.tick()
    assert isinstance(result, PublishedResult) and result.fencing_token == 2
    with pytest.raises(BackendError) as caught:
        original(*captured[0])
    assert caught.value.code == "JOB_OWNERSHIP_LOST"
    assert (
        ResultService(jobs[0].authorization, jobs[0].work).for_job(
            pipeline[2][0], job.project_id, job.job_id
        )
        == result
    )
