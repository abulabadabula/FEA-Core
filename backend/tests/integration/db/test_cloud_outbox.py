"""Cloud-only admission and notification transactions in a disposable PostgreSQL DB."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from fea_backend.domain.planning import ResourceLimits
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.workers.cloud.database import CloudQueue, CloudUnitOfWork
from tests.integration.db.test_jobs import expire_attempt, submit
from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_jobs import pipeline as pipeline
from tests.integration.db.test_jobs import registry as registry
from tests.integration.db.test_native_plans import native_request

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def cloud_schema(admin_engine, app_url, queue_engine):
    sql = (Path(__file__).resolve().parents[3] / "deploy/cloud-queue.sql").read_text()
    api_role = make_url(app_url).username
    with queue_engine.connect() as connection:
        worker_role = connection.scalar(text("SELECT current_user"))
    with admin_engine.begin() as connection:
        assert connection.scalar(text("SELECT to_regclass('fea.cloud_control')")) is None
        connection.exec_driver_sql(sql, execution_options={"no_parameters": True})
        # Repeat initialization is deliberate. No job-table trigger is installed.
        connection.exec_driver_sql(sql, execution_options={"no_parameters": True})
        connection.exec_driver_sql(
            'GRANT EXECUTE ON FUNCTION fea.cloud_admit(uuid) TO "' + api_role + '"'
        )
        connection.exec_driver_sql('GRANT SELECT ON fea.cloud_control TO "' + worker_role + '"')
        connection.exec_driver_sql(
            'GRANT SELECT,INSERT,UPDATE ON fea.cloud_outbox TO "' + worker_role + '"'
        )
        observation_sql = (
            Path(__file__).resolve().parents[3] / "deploy/cloud-observations.sql"
        ).read_text()
        observation_sql = observation_sql.replace("fea_core_api", api_role).replace(
            "fea_core_worker", worker_role
        )
        connection.exec_driver_sql(observation_sql, execution_options={"no_parameters": True})
        connection.exec_driver_sql(observation_sql, execution_options={"no_parameters": True})
    try:
        yield
    finally:
        # These additive objects belong only to this module's disposable database.
        # Restore the ordinary Windows schema for later metadata/schema tests.
        with admin_engine.begin() as connection:
            connection.exec_driver_sql("DROP FUNCTION fea.cloud_readiness()")
            connection.exec_driver_sql("DROP FUNCTION fea.cloud_note_compensation()")
            connection.exec_driver_sql("DROP TABLE fea.cloud_observations")
            connection.exec_driver_sql("DROP FUNCTION fea.cloud_admit(uuid)")
            connection.exec_driver_sql(
                "DROP TABLE fea.cloud_outbox,fea.cloud_admissions,fea.cloud_control"
            )


@pytest.fixture
def cloud(cloud_schema, jobs, app_engine, queue_engine, admin_engine):
    service, old_queue = jobs
    with admin_engine.begin() as connection:
        connection.execute(text("DELETE FROM fea.cloud_outbox"))
        connection.execute(text("DELETE FROM fea.cloud_admissions"))
        connection.execute(
            text("UPDATE fea.cloud_observations SET sandbox_attempt=NULL,sandbox_hold_until=NULL")
        )
        connection.execute(
            text(
                "UPDATE fea.cloud_control SET accepting=true,daily_limit=3,"
                "account_daily_limit=2,monthly_limit=30"
            )
        )
    service.work = lambda scope: CloudUnitOfWork(app_engine, scope)
    service.plans.limits = lambda _: ResourceLimits(
        wall_time_seconds=30, memory_mib=512, max_dofs=300
    )
    return service, CloudQueue(queue_engine, old_queue.policy)


def next_job(service, pipeline, first, key):
    return service.submit(
        pipeline[2][0], first.project_id, first.revision_id, native_request(), key
    )


def test_job_outbox_and_quota_are_atomic_and_idempotent(cloud, pipeline, cantilever, admin_engine):
    service, _ = cloud
    first = submit(cloud, pipeline, cantilever, key="cloud-atomic-0001")
    replay = next_job(service, pipeline, first, "cloud-atomic-0001")
    assert replay.job_id == first.job_id
    with admin_engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM fea.cloud_outbox")) == 1
        assert list(connection.scalars(text("SELECT count FROM fea.cloud_admissions"))) == [1, 1, 1]
    next_job(service, pipeline, first, "cloud-atomic-0002")
    with pytest.raises(BackendError) as caught:
        next_job(service, pipeline, first, "cloud-atomic-0003")
    assert caught.value.code == "CLOUD_QUOTA_EXHAUSTED"
    with admin_engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM fea.cloud_outbox")) == 2
        assert set(connection.scalars(text("SELECT count FROM fea.cloud_admissions"))) == {2}


def test_pausing_cloud_does_not_intercept_ordinary_windows_submission(
    cloud, pipeline, cantilever, admin_engine, app_engine
):
    service, _ = cloud
    with admin_engine.begin() as connection:
        connection.execute(text("UPDATE fea.cloud_control SET accepting=false"))
    with pytest.raises(BackendError) as caught:
        submit(cloud, pipeline, cantilever, key="cloud-paused-0001")
    assert caught.value.code == "CLOUD_ANALYSIS_PAUSED"
    # The failed publication fixture cannot publish a second draft. Reuse its revision.
    scope = pipeline[3][0]
    with admin_engine.connect() as connection:
        revision = connection.scalar(
            text(
                "SELECT id FROM fea.model_revisions "
                "WHERE project_id=:project ORDER BY created_at DESC LIMIT 1"
            ),
            {"project": scope.project_id},
        )
    service.work = lambda s: PostgresUnitOfWork(app_engine, s)
    ordinary = service.submit(
        pipeline[2][0], scope.project_id, revision, native_request(), "windows-unaffected-0001"
    )
    assert ordinary.state == "queued"
    with admin_engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM fea.cloud_outbox")) == 0


def test_explicit_single_cloud_concurrency_and_generation_recovery(
    cloud, pipeline, cantilever, admin_engine
):
    service, queue = cloud
    first = submit(cloud, pipeline, cantilever, key="cloud-slot-0001")
    second = next_job(service, pipeline, first, "cloud-slot-0002")
    lease = queue.claim_notified(uuid4(), service.check_execution, first.job_id, 1)
    assert lease is not None
    with pytest.raises(BackendError) as caught:
        queue.claim_notified(uuid4(), service.check_execution, second.job_id, 1)
    assert caught.value.code == "CLOUD_BUSY"
    queue.fail(lease.token, "NETWORK_FAILURE")
    queue.release_sandbox(lease)
    with admin_engine.begin() as connection:
        connection.execute(
            text("UPDATE fea.analysis_jobs SET available_at=clock_timestamp() WHERE id=:job"),
            {"job": first.job_id},
        )
    due = queue.due()
    assert (first.job_id, 2, 1) in due and (second.job_id, 1, 1) in due
    assert queue.claim_notified(uuid4(), service.check_execution, first.job_id, 1) is None
    replacement = queue.claim_notified(uuid4(), service.check_execution, first.job_id, 2)
    assert replacement is not None and replacement.token.fencing_token == 2
    queue.fail(replacement.token, "MODEL_INVALID")


def test_orphan_vm_guard_survives_terminal_job_and_old_release_is_fenced(
    cloud, pipeline, cantilever, admin_engine
):
    service, queue = cloud
    first = submit(cloud, pipeline, cantilever, key="cloud-orphan-0001")
    second = next_job(service, pipeline, first, "cloud-orphan-0002")
    lease = queue.claim_notified(uuid4(), service.check_execution, first.job_id, 1)
    queue.fail(lease.token, "MODEL_INVALID")
    # Database settlement alone does not prove the independent VM has stopped.
    with pytest.raises(BackendError) as caught:
        queue.claim_notified(uuid4(), service.check_execution, second.job_id, 1)
    assert caught.value.code == "CLOUD_BUSY"
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE fea.cloud_observations SET "
                "sandbox_hold_until=clock_timestamp()-interval '1 second'"
            )
        )
    replacement = queue.claim_notified(uuid4(), service.check_execution, second.job_id, 1)
    queue.release_sandbox(lease)  # A late cleanup cannot clear the new owner's guard.
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT sandbox_attempt FROM fea.cloud_observations"))
            == replacement.token.attempt_id
        )
    queue.release_sandbox(replacement)
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT sandbox_hold_until FROM fea.cloud_observations")) is None
        )
    queue.fail(replacement.token, "MODEL_INVALID")


def test_lost_notifications_resend_with_new_send_round_and_expire(
    cloud, pipeline, cantilever, admin_engine
):
    service, queue = cloud
    job = submit(cloud, pipeline, cantilever, key="cloud-lost-0001")
    assert queue.due() == [(job.job_id, 1, 1)]
    assert queue.due() == []
    with admin_engine.begin() as connection:
        connection.execute(text("UPDATE fea.cloud_outbox SET next_send_at=clock_timestamp()"))
    assert queue.due() == [(job.job_id, 1, 2)]
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE fea.cloud_outbox "
                "SET created_at=clock_timestamp()-interval '16 minutes' "
                "WHERE job_id=:job"
            ),
            {"job": job.job_id},
        )
    assert queue.expire_undelivered() == 1
    assert queue.expire_undelivered() == 0
    final = service.get(pipeline[2][0], job.project_id, job.job_id)
    assert final.state == "failed" and final.reserved_ms == 0


def test_api_cannot_read_global_outbox_or_counters(cloud, app_engine):
    from sqlalchemy.exc import DBAPIError

    for table in ("cloud_outbox", "cloud_admissions", "cloud_control"):
        with app_engine.begin() as connection, pytest.raises(DBAPIError):
            connection.execute(text("SELECT * FROM fea." + table))


def test_cloud_compensation_does_not_reap_ordinary_worker_jobs(
    cloud, pipeline, cantilever, app_engine, queue_engine, admin_engine
):
    from fea_backend.infrastructure.db.queue import PostgresWorkerQueue

    service, cloud_queue = cloud
    first = submit(cloud, pipeline, cantilever, key="cloud-reap-0001")
    service.work = lambda scope: PostgresUnitOfWork(app_engine, scope)
    ordinary = next_job(service, pipeline, first, "windows-reap-0001")
    cloud_lease = cloud_queue.claim_notified(uuid4(), service.check_execution, first.job_id, 1)
    normal_queue = PostgresWorkerQueue(queue_engine, cloud_queue.policy)
    normal_lease = normal_queue.claim(
        uuid4(), service.check_execution, job_id=ordinary.job_id, generation=1
    )
    assert cloud_lease is not None and normal_lease is not None
    expire_attempt(admin_engine, cloud_lease.token.attempt_id)
    expire_attempt(admin_engine, normal_lease.token.attempt_id)
    assert cloud_queue.recover() == (first.job_id,)
    assert service.get(pipeline[2][0], ordinary.project_id, ordinary.job_id).state == "running"
    assert normal_queue.reap() == (ordinary.job_id,)
