"""Real PostgreSQL ownership for a specific notification generation."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.integration.db.test_jobs import jobs as jobs
from tests.integration.db.test_jobs import pipeline as pipeline
from tests.integration.db.test_jobs import registry as registry
from tests.integration.db.test_jobs import submit
from tests.integration.db.test_native_plans import native_request

pytestmark = pytest.mark.postgres


def test_only_notified_job_is_claimed_and_duplicates_are_idle(jobs, pipeline, cantilever):
    service, queue = jobs
    first = submit(jobs, pipeline, cantilever, key="cloud-first-0001")
    second = service.submit(
        pipeline[2][0], first.project_id, first.revision_id, native_request(), "cloud-second-0001"
    )
    lease = queue.claim(uuid4(), service.check_execution, job_id=second.job_id, generation=1)
    assert lease is not None and lease.job.job_id == second.job_id
    assert queue.claim(uuid4(), service.check_execution, job_id=second.job_id, generation=1) is None
    assert service.get(pipeline[2][0], first.project_id, first.job_id).state == "queued"
    queue.fail(lease.token, "MODEL_INVALID")


def test_recovered_generation_is_distinct_from_duplicate_delivery(
    jobs, pipeline, cantilever, admin_engine
):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever, key="cloud-recovery-0001")
    assert queue.claim(uuid4(), service.check_execution, job_id=job.job_id, generation=2) is None
    assert queue.claim(uuid4(), service.check_execution, job_id=uuid4(), generation=1) is None
    first = queue.claim(uuid4(), service.check_execution, job_id=job.job_id, generation=1)
    assert first is not None
    queue.fail(first.token, "NETWORK_FAILURE")
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE fea.analysis_jobs SET available_at=clock_timestamp()-interval '1 second' "
                "WHERE id=:job"
            ),
            {"job": job.job_id},
        )
    assert queue.claim(uuid4(), service.check_execution, job_id=job.job_id, generation=1) is None
    second = queue.claim(uuid4(), service.check_execution, job_id=job.job_id, generation=2)
    assert second is not None and second.token.fencing_token == 2
    assert second.token.attempt_id != first.token.attempt_id
    queue.fail(second.token, "MODEL_INVALID")


def test_duplicate_concurrent_notifications_have_one_owner(jobs, pipeline, cantilever):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever, key="cloud-concurrent-0001")

    def claim(_):
        return queue.claim(uuid4(), service.check_execution, job_id=job.job_id, generation=1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        leases = [value for value in pool.map(claim, range(2)) if value is not None]
    assert len(leases) == 1
    queue.fail(leases[0].token, "MODEL_INVALID")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"job_id": uuid4()},
        {"generation": 1},
        {"job_id": uuid4(), "generation": 0},
        {"job_id": uuid4(), "generation": 4},
    ],
)
def test_partial_or_invalid_notification_is_rejected(jobs, kwargs):
    service, queue = jobs
    with pytest.raises(ValueError):
        queue.claim(uuid4(), service.check_execution, **kwargs)
