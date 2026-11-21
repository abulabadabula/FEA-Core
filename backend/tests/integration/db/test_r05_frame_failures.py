from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import select, update

from fea_backend.domain.execution import PublishedResult
from fea_backend.infrastructure.db.mappings import CredentialRow, JobRow, MembershipRow
from fea_backend.infrastructure.identity.tokens import token_digest
from tests.integration.db.r05_support import review, save_source, submit
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_http_jobs import registry as registry
from tests.integration.db.test_workers import assert_absent

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.mark.parametrize("dimension", [2, 3])
def test_r05_real_released_mechanism_never_publishes(http, pipeline, admin_engine, dimension):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, dimension, scenario="mechanism")
    created = review(http, prefix, frozen, dimension)
    assert created.status_code == 201, created.text
    submitted, _ = submit(http, prefix, created.json()["plan"], f"r05-mechanism-{dimension}")
    result = worker.tick()
    assert not isinstance(result, PublishedResult)
    job = client.get(submitted.headers["Location"], headers=headers[0]).json()
    assert job["state"] == "failed" and job["error_code"] == "NUMERICAL_INSTABILITY"
    assert job["attempt_count"] == 1
    assert (
        client.get(submitted.headers["Location"] + "/result", headers=headers[0]).status_code == 404
    )
    assert_absent(admin_engine, SimpleNamespace(job_id=UUID(job["job_id"])))


def test_r05_real_queue_and_dof_budgets_reject_without_job(http, pipeline):
    client, headers, _, app = http
    prefix, frozen = save_source(http, pipeline, 3)
    limited = review(http, prefix, frozen, 3, settings=dict(max_dofs=1))
    assert limited.status_code == 422 and limited.json()["code"] == "PLAN_BUDGET_EXCEEDED"
    created = review(http, prefix, frozen, 3)
    assert created.status_code == 201
    plan = created.json()["plan"]
    app.state.jobs.policy = app.state.jobs.policy.model_copy(
        update={"tenant_budget_ms": 1, "project_budget_ms": 1}
    )
    response = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r05-budget"},
        json=dict(plan_id=plan["plan_id"], expected_plan_hash=plan["plan_hash"]),
    )
    assert response.status_code == 429 and response.json()["code"] == "QUEUE_BUDGET_EXCEEDED"
    assert client.get(prefix + "/analysis-jobs", headers=headers[0]).json()["items"] == []


def test_r05_real_cancelled_queue_does_not_run_or_publish(http, pipeline, admin_engine):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, 2)
    created = review(http, prefix, frozen, 2)
    assert created.status_code == 201
    submitted, _ = submit(http, prefix, created.json()["plan"], "r05-cancel")
    path = submitted.headers["Location"]
    cancelled = client.post(path + "/cancel", headers=headers[0], json={})
    assert cancelled.status_code == 200 and cancelled.json()["state"] == "cancelled"
    assert worker.tick() is None
    assert client.get(path + "/result", headers=headers[0]).status_code == 404
    assert_absent(admin_engine, SimpleNamespace(job_id=UUID(submitted.json()["job_id"])))


def test_r05_real_credential_revocation_before_claim_cancels_job(http, pipeline, admin_engine):
    from datetime import UTC, datetime

    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, 2)
    created = review(http, prefix, frozen, 2)
    assert created.status_code == 201
    submitted, _ = submit(http, prefix, created.json()["plan"], "r05-revoked-credential")
    job_id = UUID(submitted.json()["job_id"])
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(
                CredentialRow.token_hash
                == token_digest(headers[0]["Authorization"].removeprefix("Bearer "))
            )
            .values(revoked_at=datetime.now(UTC))
        )
    assert worker.tick() is None
    assert client.get(submitted.headers["Location"], headers=headers[0]).status_code == 401
    with admin_engine.connect() as conn:
        assert conn.scalar(select(JobRow.state).where(JobRow.id == job_id)) == "cancelled"
    assert_absent(admin_engine, SimpleNamespace(job_id=job_id))


def test_r05_real_membership_revoked_after_child_upload_prevents_publication(
    http, pipeline, admin_engine, monkeypatch
):
    client, _, worker, _ = http
    prefix, frozen = save_source(http, pipeline, 3)
    created = review(http, prefix, frozen, 3)
    assert created.status_code == 201
    submitted, _ = submit(http, prefix, created.json()["plan"], "r05-revoked-at-publication")
    original, reached = worker.publisher.publish, []

    def revoke(*args, **kwargs):
        reached.append(True)
        scope = pipeline[3][0]
        with admin_engine.begin() as conn:
            conn.execute(
                update(MembershipRow)
                .where(
                    MembershipRow.tenant_id == scope.tenant_id,
                    MembershipRow.user_id == scope.principal_id,
                )
                .values(active=False)
            )
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.publisher, "publish", revoke)
    assert not isinstance(worker.tick(), PublishedResult)
    assert reached == [True]  # Actual native child/recovery/upload reached the final transaction.
    assert_absent(admin_engine, SimpleNamespace(job_id=UUID(submitted.json()["job_id"])))


def test_r05_real_running_cancel_at_publication_wins_without_result(
    http, pipeline, admin_engine, monkeypatch
):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, 3)
    created = review(http, prefix, frozen, 3)
    assert created.status_code == 201
    submitted, _ = submit(http, prefix, created.json()["plan"], "r05-running-cancel")
    path = submitted.headers["Location"]
    original, reached = worker.publisher.publish, []

    def cancel(*args, **kwargs):
        reached.append(True)
        response = client.post(path + "/cancel", headers=headers[0], json={})
        assert response.status_code == 200 and response.json()["state"] == "cancel_requested"
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.publisher, "publish", cancel)
    assert not isinstance(worker.tick(), PublishedResult)
    assert reached == [True]
    status = client.get(path, headers=headers[0]).json()
    assert status["state"] == "cancelled"
    assert client.get(path + "/result", headers=headers[0]).status_code == 404
    assert_absent(admin_engine, SimpleNamespace(job_id=UUID(submitted.json()["job_id"])))
