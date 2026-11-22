"""Free compute add-on: all SQL and tasks below use disposable loopback Postgres only."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from fea_backend.errors import BackendError
from tests.integration.db.test_cloud_outbox import cloud as cloud
from tests.integration.db.test_cloud_outbox import cloud_schema as cloud_schema
from tests.integration.db.test_jobs import (
    expire_attempt,
    submit,
)
from tests.integration.db.test_jobs import (
    jobs as jobs,
)
from tests.integration.db.test_jobs import (
    pipeline as pipeline,
)
from tests.integration.db.test_jobs import (
    registry as registry,
)
from tests.integration.db.test_native_plans import native_request

pytestmark = pytest.mark.postgres
DEPLOY = Path(__file__).resolve().parents[3] / "deploy"


@pytest.fixture(scope="module")
def free_compute_schema(cloud_schema, admin_engine, app_url, queue_engine):
    api = make_url(app_url).username
    with queue_engine.connect() as c:
        worker = c.scalar(text("SELECT current_user"))
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "CREATE SCHEMA storage; CREATE TABLE storage.objects(bucket_id text,metadata jsonb)"
        )
        for name in ("free-tier.sql", "free-compute.sql", "free-compute.sql"):
            c.exec_driver_sql(
                (DEPLOY / name).read_text(), execution_options={"no_parameters": True}
            )
        c.exec_driver_sql(
            f'GRANT EXECUTE ON FUNCTION fea.free_cloud_delivery(uuid),fea.free_cloud_status() TO "{api}"'  # noqa: E501
        )
        c.exec_driver_sql(
            f'GRANT EXECUTE ON FUNCTION fea.free_cloud_reserve_attempt(uuid,text),fea.free_cloud_consume(uuid,integer,text) TO "{worker}"'  # noqa: E501
        )
    yield
    with admin_engine.begin() as c:
        c.exec_driver_sql("DROP TRIGGER fea_free_cloud_submission_v1 ON fea.analysis_jobs")
        for signature in (
            "free_cloud_status()",
            "free_cloud_delivery(uuid)",
            "free_cloud_submission_guard()",
            "free_cloud_consume(uuid,integer,text)",
            "free_cloud_reserve_attempt(uuid,text)",
            "free_cloud_reserve_build(text)",
            "free_cloud_allocate(text,text,uuid)",
            "free_cloud_profile_valid(text)",
        ):
            c.exec_driver_sql("DROP FUNCTION fea." + signature)
        c.exec_driver_sql("DROP TABLE fea.free_cloud_allocations,fea.free_cloud_usage")
        c.exec_driver_sql(
            (DEPLOY / "free-tier-rollback.sql").read_text(),
            execution_options={"no_parameters": True},
        )
        c.exec_driver_sql("DROP TABLE storage.objects; DROP SCHEMA storage")


@pytest.fixture
def free_cloud(free_compute_schema, cloud, admin_engine):
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "DELETE FROM fea.free_cloud_allocations; DELETE FROM fea.free_cloud_usage; DELETE FROM fea.free_tier_usage"  # noqa: E501
        )
        c.exec_driver_sql(
            "UPDATE fea.cloud_control SET free_profile='native2d-free-v1',approved_snapshot='snap_local',snapshot_expires_at=NULL,free_approved_at=clock_timestamp(),free_approval_expires_at=clock_timestamp()+interval '29 days'"  # noqa: E501
        )
    yield cloud
    with admin_engine.begin() as c:
        c.exec_driver_sql("DELETE FROM fea.free_cloud_allocations")


def test_local_cloud_submit_requires_approved_atomic_admission(
    free_cloud, pipeline, cantilever, admin_engine
):
    service, queue = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-approved-001")
    with service.work(pipeline[3][0]) as uow:
        assert uow.jobs.compute_status()["remaining"]["account_day"] == 1
        assert uow.jobs.prepare_delivery(job.job_id) == (1, 1)
        uow.commit()
    with service.work(pipeline[3][0]) as uow:
        assert uow.jobs.prepare_delivery(job.job_id) is None
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "UPDATE fea.cloud_control SET free_approval_expires_at=clock_timestamp()-interval '1 second'"  # noqa: E501
        )
    with pytest.raises(BackendError) as e:
        service.submit(
            pipeline[2][0],
            job.project_id,
            job.revision_id,
            native_request(),
            "free-expired-0002",
        )
    assert e.value.code == "CLOUD_ANALYSIS_PAUSED"


def test_attempt_allocation_is_one_use_and_fenced(free_cloud, pipeline, cantilever, admin_engine):
    service, queue = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-one-use-001")
    assert queue.admit_consumer(job.job_id, 1, "snap_local")
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    assert lease
    assert not queue.admit_consumer(job.job_id, 1, "snap_local")
    queue.reserve_sandbox(lease.token.attempt_id, "snap_local")
    with pytest.raises(BackendError) as e:
        queue.reserve_sandbox(lease.token.attempt_id, "snap_local")
    assert e.value.code == "CLOUD_ALLOCATION_DENIED"
    with admin_engine.connect() as c:
        row = c.execute(
            text("SELECT creations,cpu_seconds,memory_gb_seconds FROM fea.free_cloud_usage")
        ).one()
        assert tuple(row) == (1, 75, 240)
    queue.fail(lease.token, "MODEL_INVALID")
    with pytest.raises(BackendError) as e:
        queue.reserve_sandbox(lease.token.attempt_id, "snap_local")
    assert e.value.code == "CLOUD_ALLOCATION_DENIED"


def test_attempt_limit_is_atomic_across_workers(free_cloud, pipeline, cantilever, admin_engine):
    service, queue = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-concurrent-001")
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO fea.free_cloud_usage(period,creations) VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,89)"  # noqa: E501
        )

    def reserve(_):
        try:
            queue.reserve_sandbox(lease.token.attempt_id, "snap_local")
            return True
        except BackendError:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(8))) == 1
    with admin_engine.connect() as c:
        assert c.scalar(text("SELECT creations FROM fea.free_cloud_usage")) == 90
    queue.fail(lease.token, "MODEL_INVALID")


@pytest.mark.parametrize(
    "column,value", [("creations", 90), ("cpu_seconds", 7200), ("memory_gb_seconds", 108000)]
)
def test_resource_exhaustion_refuses_allocation_before_provider(
    free_cloud, pipeline, cantilever, admin_engine, column, value
):
    service, queue = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-exhaustion-001")
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            f"INSERT INTO fea.free_cloud_usage(period,{column}) "
            f"VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,{value})"
        )
    with pytest.raises(BackendError) as e:
        queue.reserve_sandbox(lease.token.attempt_id, "snap_local")
    assert e.value.code == "CLOUD_RESOURCE_QUOTA_EXHAUSTED"
    queue.fail(lease.token, "MODEL_INVALID")


def test_consumer_cap_and_snapshot_approval_fail_closed(
    free_cloud, pipeline, cantilever, admin_engine
):
    service, queue = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-consumer-001")
    with pytest.raises(BackendError) as e:
        queue.admit_consumer(job.job_id, 1, "snap_other")
    assert e.value.code == "CLOUD_PROFILE_MISMATCH"
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO fea.free_cloud_usage(period,consumers) VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,600)"  # noqa: E501
        )
    with pytest.raises(BackendError) as e:
        queue.admit_consumer(job.job_id, 1, "snap_local")
    assert e.value.code == "CLOUD_RESOURCE_QUOTA_EXHAUSTED"
    queue.fail_waiting(job.job_id, e.value.code)
    assert service.get(pipeline[2][0], job.project_id, job.job_id).state == "failed"


def test_image_build_budget_counts_deleted_images_and_no_runtime_grant(
    free_cloud, admin_engine, app_engine, queue_engine
):
    for engine in (app_engine, queue_engine):
        with engine.begin() as c, pytest.raises(DBAPIError):
            c.execute(text("SELECT fea.free_cloud_reserve_build(:key)"), {"key": "a" * 64})
    for key in ("a", "b"):
        with admin_engine.begin() as c:
            c.execute(text("SELECT fea.free_cloud_reserve_build(:key)"), {"key": key * 64})
    with admin_engine.begin() as c, pytest.raises(DBAPIError) as e:
        c.execute(text("SELECT fea.free_cloud_reserve_build(:key)"), {"key": "c" * 64})
    assert e.value.orig.sqlstate == "FQ201"


def test_manual_delivery_is_scoped_and_bounded(free_cloud, pipeline, cantilever, admin_engine):
    service, _ = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-delivery-001")
    with pytest.raises(BackendError):
        with service.work(pipeline[3][2]) as uow:
            uow.jobs.prepare_delivery(job.job_id)
    for expected in range(1, 9):
        with service.work(pipeline[3][0]) as uow:
            assert uow.jobs.prepare_delivery(job.job_id) == (1, expected)
            uow.commit()
        with admin_engine.begin() as c:
            c.exec_driver_sql(
                "UPDATE fea.cloud_outbox SET next_send_at=clock_timestamp()-interval '1 second'"
            )
    with service.work(pipeline[3][0]) as uow:
        assert uow.jobs.prepare_delivery(job.job_id) is None


def test_recovered_attempt_cannot_overlap_orphan_vm(free_cloud, pipeline, cantilever, admin_engine):
    service, queue = free_cloud
    job = submit(free_cloud, pipeline, cantilever, key="free-recovery-001")
    first = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    queue.reserve_sandbox(first.token.attempt_id, "snap_local")
    expire_attempt(admin_engine, first.token.attempt_id)
    queue.reap(limit=1, job_ids=(job.job_id,))
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "UPDATE fea.analysis_jobs SET available_at=clock_timestamp()-interval '1 second' WHERE state='retry_wait'"  # noqa: E501
        )
    with service.work(pipeline[3][0]) as uow:
        assert uow.jobs.prepare_delivery(job.job_id) == (2, 1)
        uow.commit()
    with pytest.raises(BackendError) as e:
        queue.claim_notified(uuid4(), service.check_execution, job.job_id, 2)
    assert e.value.code == "CLOUD_BUSY"
    with admin_engine.begin() as c:
        c.exec_driver_sql(
            "UPDATE fea.cloud_observations SET sandbox_hold_until=clock_timestamp()-interval '1 second'"  # noqa: E501
        )
    second = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 2)
    assert second and second.token.attempt_id != first.token.attempt_id
    with pytest.raises(BackendError):
        queue.reserve_sandbox(first.token.attempt_id, "snap_local")
    queue.reserve_sandbox(second.token.attempt_id, "snap_local")
    queue.fail(second.token, "MODEL_INVALID")


def test_marker_without_same_transaction_admission_cannot_commit(
    free_cloud, pipeline, cantilever, monkeypatch, admin_engine
):
    from fea_backend.infrastructure.db.jobs import PostgresJobRepository
    from fea_backend.workers.cloud.database import CloudJobRepository

    monkeypatch.setattr(CloudJobRepository, "submit", PostgresJobRepository.submit)
    with pytest.raises(BackendError) as e:
        submit(free_cloud, pipeline, cantilever, key="free-no-admission-001")
    assert e.value.code == "CLOUD_ANALYSIS_PAUSED"
    with admin_engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM fea.cloud_outbox")) == 0


def test_runtime_cannot_access_budget_ledger_directly(free_cloud, app_engine, queue_engine):
    for engine in (app_engine, queue_engine):
        for table in ("free_cloud_usage", "free_cloud_allocations"):
            with engine.begin() as c, pytest.raises(DBAPIError):
                c.execute(text("SELECT * FROM fea." + table))


def test_burst_limits_preserve_usage_and_resource_caps(
    free_cloud, pipeline, cantilever, admin_engine, app_url
):
    service, queue = free_cloud
    first = submit(free_cloud, pipeline, cantilever, key="burst-first-001")
    with admin_engine.begin() as c:
        before = c.execute(
            text(
                "SELECT period,scope,principal_id,count FROM fea.cloud_admissions "
                "ORDER BY period,scope,principal_id"
            )
        ).all()
        burst = (
            (DEPLOY / "cloud-burst.sql")
            .read_text()
            .replace("TO fea_core_api;", 'TO "' + make_url(app_url).username + '";')
        )
        c.exec_driver_sql(burst, execution_options={"no_parameters": True})
        c.exec_driver_sql(burst, execution_options={"no_parameters": True})
        assert (
            c.execute(
                text(
                    "SELECT period,scope,principal_id,count FROM fea.cloud_admissions "
                    "ORDER BY period,scope,principal_id"
                )
            ).all()
            == before
        )
    with service.work(pipeline[3][0]) as uow:
        value = uow.jobs.compute_status()
        assert value["limits"]["account_day"] == 20
        assert value["limits"]["global_day"] == 30
        assert value["limits"]["global_month"] == 80
        assert value["remaining"]["account_day"] == 19
    for number in range(2, 21):
        service.submit(
            pipeline[2][0],
            first.project_id,
            first.revision_id,
            native_request(),
            f"burst-submit-{number:03}",
        )
    with pytest.raises(BackendError) as caught:
        service.submit(
            pipeline[2][0],
            first.project_id,
            first.revision_id,
            native_request(),
            "burst-submit-021",
        )
    assert caught.value.code == "CLOUD_QUOTA_EXHAUSTED"
    with admin_engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM fea.cloud_outbox")) == 20
    with service.work(pipeline[3][0]) as uow:
        assert uow.jobs.compute_status()["remaining"]["account_day"] == 0


def test_burst_monthly_boundary_does_not_purchase_capacity(
    free_cloud, pipeline, cantilever, admin_engine, app_url
):
    service, _ = free_cloud
    first = submit(free_cloud, pipeline, cantilever, key="burst-month-001")
    with admin_engine.begin() as c:
        burst = (
            (DEPLOY / "cloud-burst.sql")
            .read_text()
            .replace("TO fea_core_api;", 'TO "' + make_url(app_url).username + '";')
        )
        c.exec_driver_sql(burst, execution_options={"no_parameters": True})
        c.exec_driver_sql("UPDATE fea.cloud_admissions SET count=80 WHERE scope='month'")
    with pytest.raises(BackendError) as caught:
        service.submit(
            pipeline[2][0], first.project_id, first.revision_id, native_request(), "burst-month-002"
        )
    assert caught.value.code == "CLOUD_QUOTA_EXHAUSTED"
    with admin_engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM fea.cloud_outbox")) == 1
