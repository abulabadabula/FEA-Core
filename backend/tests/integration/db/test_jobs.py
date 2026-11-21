"""Real queue transactions, distinct runtime/worker roles and concurrent ownership."""

import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text, update

from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.service import JobService
from fea_backend.application.models.service import etag
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.jobs import JobOptions, LeaseToken, QueuePolicy
from fea_backend.domain.planning import ResourceLimits
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.db.jobs import event, server_now
from fea_backend.infrastructure.db.mappings import (
    AttemptRow,
    CredentialRow,
    JobRow,
    LedgerRow,
    MembershipRow,
    ModelRow,
    PlanRow,
    ProjectMembershipRow,
    ProjectRow,
    TenantBudgetRow,
)
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.solvers.registry import production_registry
from tests.integration.db.test_native_plans import credential, native_request
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-2d",))


@pytest.fixture
def jobs(app_engine, queue_engine, pipeline, registry, admin_engine):
    def work(scope):
        return PostgresUnitOfWork(app_engine, scope)

    auth = AuthorizationService(PostgresIdentityStore(app_engine))
    policy = QueuePolicy(
        tenant_concurrency=4,
        project_concurrency=4,
        tenant_memory_mib=8192,
        project_memory_mib=8192,
        lease_seconds=10,
    )
    service = JobService(
        auth, work, AnalysisPlanService(auth, work, registry, lambda _: ResourceLimits()), policy
    )
    queue = PostgresWorkerQueue(queue_engine, policy)
    yield service, queue
    # Restore only this fixture's synthetic principals/parents so every test leaves its jobs
    # terminal through actual queue commands. No table truncation or production state is used.
    scopes, identities = pipeline[3], pipeline[2]
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(MembershipRow.tenant_id.in_({s.tenant_id for s in scopes}))
            .values(active=True, role="owner")
        )
        conn.execute(
            update(ModelRow)
            .where(ModelRow.project_id.in_([s.project_id for s in scopes]))
            .values(deleted_at=None)
        )
        conn.execute(
            update(ProjectRow)
            .where(ProjectRow.id.in_([s.project_id for s in scopes]))
            .values(deleted_at=None)
        )
    queue.reap()
    for identity, scope in zip(identities, scopes, strict=True):
        with admin_engine.connect() as conn:
            pending = tuple(
                conn.execute(
                    select(JobRow.id).where(
                        JobRow.project_id == scope.project_id,
                        JobRow.state.not_in(("failed", "cancelled", "succeeded")),
                    )
                ).scalars()
            )
        for job_id in pending:
            job = service.cancel(identity, scope.project_id, job_id)
            if job.active_attempt_id:
                with admin_engine.connect() as conn:
                    row = conn.execute(
                        select(AttemptRow.worker_id, AttemptRow.fencing_token).where(
                            AttemptRow.id == job.active_attempt_id
                        )
                    ).one()
                token = LeaseToken(
                    tenant_id=scope.tenant_id,
                    project_id=scope.project_id,
                    job_id=job.job_id,
                    attempt_id=job.active_attempt_id,
                    worker_id=row[0],
                    fencing_token=row[1],
                )
                queue.acknowledge_cancel(token)


def submit(jobs, pipeline, cantilever, key="test-request-0001", **kwargs):
    publication, _ = pipeline[4](cantilever)
    return jobs[0].submit(
        pipeline[2][0],
        pipeline[3][0].project_id,
        publication.revision.revision_id,
        native_request(),
        key,
        **kwargs,
    )


def test_real_frozen_submission_replay_events_and_budget(jobs, pipeline, cantilever):
    service, _ = jobs
    job = submit(jobs, pipeline, cantilever)
    replay = service.submit(
        pipeline[2][0],
        pipeline[3][0].project_id,
        job.revision_id,
        native_request(),
        "test-request-0001",
    )
    assert replay == job and job.state == "queued" and job.reserved_ms == 90000
    plan = service.plan(pipeline[2][0], job.project_id, job.job_id)
    assert plan.plan_hash == job.plan_hash and plan.execution.settings.postprocessing is not None
    assert [e.code for e in service.events(pipeline[2][0], job.project_id, job.job_id)] == [
        "SUBMITTED"
    ]
    with service.work(pipeline[3][0]) as uow:
        tenant, project = uow.jobs.budgets()
    assert tenant.reserved_ms == project.reserved_ms == 90000
    assert tenant.open_count == project.open_count == 1
    assert "identity" not in job.model_dump() and "key_hash" not in job.model_dump()


def test_real_concurrent_workers_have_one_owner(jobs, pipeline, cantilever):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    with ThreadPoolExecutor(max_workers=6) as pool:
        claims = tuple(pool.map(lambda _: queue.claim(uuid4(), service.check_execution), range(6)))
    active = [lease for lease in claims if lease is not None]
    assert len(active) == 1 and active[0].job.job_id == job.job_id
    lease = queue.heartbeat(active[0].token, service.check_execution, "solving")
    assert lease.job.phase == "solving" and lease.token.fencing_token == 1
    failed = queue.fail(lease.token, "SINGULAR_MATRIX")
    assert failed.state == "failed" and failed.attempt_count == 1 and failed.reserved_ms == 0
    with pytest.raises(BackendError) as error:
        queue.heartbeat(lease.token, service.check_execution)
    assert error.value.code == "JOB_OWNERSHIP_LOST"


def test_real_queued_cancel_refunds_exactly_once(jobs, pipeline, cantilever):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    for _ in range(2):
        assert service.cancel(pipeline[2][0], job.project_id, job.job_id).state == "cancelled"
    assert queue.claim(uuid4(), service.check_execution) is None
    with service.work(pipeline[3][0]) as uow:
        budgets = uow.jobs.budgets()
    assert all(b.reserved_ms == b.open_count == b.active_count == 0 for b in budgets)
    assert len(service.events(pipeline[2][0], job.project_id, job.job_id)) == 2


def test_runtime_database_role_cannot_use_global_worker_queue(app_engine):
    with pytest.raises(BackendError) as error:
        PostgresWorkerQueue(app_engine).claim(uuid4(), lambda _: None)
    assert error.value.code == "QUEUE_WORKER_ROLE_REQUIRED"


def test_queue_worker_database_role_cannot_serve_scoped_api_requests(queue_engine, pipeline):
    with pytest.raises(BackendError) as error:
        with PostgresUnitOfWork(queue_engine, pipeline[3][0]):
            raise AssertionError("Worker database role accepted as application identity")
    assert error.value.code == "UNSAFE_DATABASE_ROLE"


def ready_retry(queue, job_id):
    # Test-only due-time fault injection; retry delay is asserted before advancing it.
    with queue.transaction() as session:
        row = session.get(JobRow, job_id)
        row.available_at = server_now(session) - timedelta(seconds=1)


def expire_attempt(admin_engine, attempt_id):
    with admin_engine.begin() as conn:
        conn.execute(
            update(AttemptRow)
            .where(AttemptRow.id == attempt_id)
            .values(lease_expires_at=func.clock_timestamp() - timedelta(seconds=1))
        )


def publish_other(service, pipeline, document, index):
    identity, scope = pipeline[2][index], pipeline[3][index]
    with service.work(scope) as uow:
        model = uow.models.list(1, 0)[0]
        branch = uow.branches.list(model.model_id)[0]
    source = json.dumps(document).encode()
    draft = pipeline[0].save_draft(
        identity, scope.project_id, branch.branch_id, source, "canonical-si/1", None
    )
    return (
        pipeline[0]
        .publish(
            identity,
            scope.project_id,
            branch.branch_id,
            draft.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=etag("branch", branch.branch_id, 0),
            draft_etag=draft.etag,
        )
        .revision.revision_id
    )


def test_real_concurrent_duplicate_submission_has_one_reservation(
    jobs, pipeline, cantilever, admin_engine
):
    service, _ = jobs
    publication, _ = pipeline[4](cantilever)

    def send(_):
        return service.submit(
            pipeline[2][0],
            pipeline[3][0].project_id,
            publication.revision.revision_id,
            native_request(),
            "concurrent-key-001",
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = tuple(pool.map(send, range(6)))
    assert len({r.job_id for r in results}) == 1
    with service.work(pipeline[3][0]) as uow:
        assert uow.jobs.budgets()[0].reserved_ms == 90000
    with admin_engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(PlanRow)
                .where(PlanRow.project_id == pipeline[3][0].project_id)
            )
            == 1
        )
        assert (
            conn.scalar(
                select(func.count())
                .select_from(LedgerRow)
                .where(LedgerRow.job_id == results[0].job_id)
            )
            == 1
        )


def test_real_same_key_changed_request_conflicts_before_planning(jobs, pipeline, cantilever):
    service, _ = jobs
    job = submit(jobs, pipeline, cantilever)
    with pytest.raises(BackendError) as error:
        service.submit(
            pipeline[2][0],
            job.project_id,
            job.revision_id,
            native_request("case:missing"),
            "test-request-0001",
        )
    assert error.value.code == "IDEMPOTENCY_CONFLICT"


def test_real_expiry_retry_fence_and_strict_attempt_limit(jobs, pipeline, cantilever, admin_engine):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    first = queue.claim(uuid4(), service.check_execution)
    expire_attempt(admin_engine, first.token.attempt_id)
    with pytest.raises(BackendError) as error:
        queue.heartbeat(first.token, service.check_execution)
    assert error.value.code == "JOB_OWNERSHIP_LOST"
    assert queue.reap() == (job.job_id,) and queue.reap() == ()
    waiting = service.get(pipeline[2][0], job.project_id, job.job_id)
    assert waiting.state == "retry_wait" and waiting.spent_ms == 30000
    assert waiting.available_at > datetime.now(UTC)
    assert queue.claim(uuid4(), service.check_execution) is None
    ready_retry(queue, job.job_id)
    second = queue.claim(uuid4(), service.check_execution)
    assert second.token.fencing_token == 2 and second.token.attempt_id != first.token.attempt_id
    # The exact transaction-bound publication fence also rejects a superseded token.
    with pytest.raises(BackendError) as error:
        with queue.transaction() as session:
            queue.live(session, first.token)
    assert error.value.code == "JOB_OWNERSHIP_LOST"
    assert queue.fail(second.token, "NETWORK_FAILURE").state == "retry_wait"
    ready_retry(queue, job.job_id)
    third = queue.claim(uuid4(), service.check_execution)
    final = queue.fail(third.token, "NETWORK_FAILURE")
    assert final.state == "failed" and final.attempt_count == 3 and final.reserved_ms == 0
    with service.work(pipeline[3][0]) as uow:
        tenant, project = uow.jobs.budgets()
    assert tenant.spent_ms == project.spent_ms == final.spent_ms <= job.reserved_ms
    assert tenant.active_count == project.active_count == tenant.open_count == 0
    sequences = [e.sequence for e in service.events(pipeline[2][0], job.project_id, job.job_id)]
    assert sequences == list(range(1, len(sequences) + 1))


@pytest.mark.parametrize(
    "code",
    ["MODEL_INVALID", "SINGULAR_MATRIX", "NON_CONVERGENCE", "OUT_OF_MEMORY", "WALL_TIME_LIMIT"],
)
def test_real_model_and_resource_failures_do_not_blindly_retry(jobs, pipeline, cantilever, code):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    final = queue.fail(lease.token, code)
    assert final.state == "failed" and final.error_code == code and final.attempt_count == 1
    assert final.reserved_ms == 0 and final.spent_ms <= job.reserved_ms


def test_real_heartbeat_cancel_race_has_one_terminal_outcome(jobs, pipeline, cantilever):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    with ThreadPoolExecutor(max_workers=2) as pool:
        heartbeat = pool.submit(queue.heartbeat, lease.token, service.check_execution, "solving")
        cancel = pool.submit(service.cancel, pipeline[2][0], job.project_id, job.job_id)
        heartbeat.result()
        assert cancel.result().state == "cancel_requested"
    assert queue.acknowledge_cancel(lease.token).state == "cancelled"
    assert service.cancel(pipeline[2][0], job.project_id, job.job_id).state == "cancelled"
    with pytest.raises(BackendError):
        queue.fail(lease.token, "NETWORK_FAILURE")
    assert service.get(pipeline[2][0], job.project_id, job.job_id).state == "cancelled"


def test_real_current_credential_revocation_blocks_queued_execution(
    jobs, pipeline, cantilever, admin_engine, app_engine
):
    service, queue = jobs
    revision, _ = pipeline[4](cantilever)
    scope = pipeline[3][0]
    credential_id, headers = credential(admin_engine, scope)
    identity = PostgresIdentityStore(app_engine).authenticate_opaque(
        headers["Authorization"].removeprefix("Bearer "), allow_local=True
    )
    job = service.submit(
        identity,
        scope.project_id,
        revision.revision.revision_id,
        native_request(),
        "credential-bound-001",
    )
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.id == credential_id)
            .values(revoked_at=datetime.now(UTC))
        )
    assert queue.claim(uuid4(), service.check_execution) is None
    assert service.get(pipeline[2][0], job.project_id, job.job_id).state == "cancelled"


def test_real_membership_revocation_during_execution_requests_stop(
    jobs, pipeline, cantilever, admin_engine
):
    service, queue = jobs
    submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    with admin_engine.begin() as conn:
        conn.execute(
            update(MembershipRow)
            .where(MembershipRow.tenant_id == lease.token.tenant_id)
            .values(active=False)
        )
    heartbeat = queue.heartbeat(lease.token, service.check_execution)
    assert heartbeat.job.state == "cancel_requested"
    assert queue.acknowledge_cancel(lease.token).state == "cancelled"


@pytest.mark.parametrize("part", ["worker_id", "fencing_token", "attempt_id"])
def test_real_forged_or_stale_ownership_cannot_mutate_job(jobs, pipeline, cantilever, part):
    service, queue = jobs
    submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    token = lease.token.model_copy(update={part: 99 if part == "fencing_token" else uuid4()})
    with pytest.raises(BackendError) as error:
        queue.fail(token, "NETWORK_FAILURE")
    assert error.value.code == "JOB_OWNERSHIP_LOST"


def test_real_budget_reservations_are_atomic_under_concurrent_candidates(
    jobs, pipeline, cantilever
):
    service, _ = jobs
    service.policy = service.policy.model_copy(
        update={"tenant_budget_ms": 100000, "project_budget_ms": 100000}
    )
    publication, _ = pipeline[4](cantilever)

    def candidate(i):
        try:
            return service.submit(
                pipeline[2][0],
                pipeline[3][0].project_id,
                publication.revision.revision_id,
                native_request(),
                f"candidate-{i:04d}",
            )
        except BackendError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = tuple(pool.map(candidate, range(4)))
    assert sum(not isinstance(value, str) for value in outcomes) == 1
    assert outcomes.count("QUEUE_BUDGET_EXCEEDED") == 3
    with service.work(pipeline[3][0]) as uow:
        tenant, project = uow.jobs.budgets()
    assert tenant.reserved_ms == project.reserved_ms == 90000


def test_real_tenant_fairness_and_interactive_priority(jobs, pipeline, cantilever):
    service, queue = jobs
    publication, _ = pipeline[4](cantilever)
    revision_a = publication.revision.revision_id
    revision_b = publish_other(service, pipeline, cantilever, 2)
    for i in range(4):
        service.submit(
            pipeline[2][0],
            pipeline[3][0].project_id,
            revision_a,
            native_request(),
            f"large-study-{i:04d}",
            JobOptions(resource_class="batch"),
        )
    small = service.submit(
        pipeline[2][2],
        pipeline[3][2].project_id,
        revision_b,
        native_request(),
        "small-other-tenant",
    )
    claims = [queue.claim(uuid4(), service.check_execution) for _ in range(2)]
    assert len({lease.token.tenant_id for lease in claims}) == 2
    assert small.job_id in {lease.job.job_id for lease in claims}
    # Within the first tenant, a new interactive task runs ahead of fresh batch work.
    interactive = service.submit(
        pipeline[2][0],
        pipeline[3][0].project_id,
        revision_a,
        native_request(),
        "interactive-priority",
    )
    next_lease = queue.claim(uuid4(), service.check_execution)
    assert next_lease.job.job_id == interactive.job_id


def test_real_aging_prevents_new_interactive_work_starving_batch(jobs, pipeline, cantilever):
    service, queue = jobs
    queue.policy = queue.policy.model_copy(update={"aging_seconds": 1})
    first = submit(jobs, pipeline, cantilever, options=JobOptions(resource_class="batch"))
    time.sleep(1.1)
    service.submit(
        pipeline[2][0], first.project_id, first.revision_id, native_request(), "fresh-interactive"
    )
    assert queue.claim(uuid4(), service.check_execution).job.job_id == first.job_id


def test_real_job_event_and_plan_cross_scope_visibility(jobs, pipeline, cantilever, queue_engine):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    for index in (1, 2):
        identity, scope = pipeline[2][index], pipeline[3][index]
        for reader in (service.get, service.plan, service.events):
            with pytest.raises(BackendError) as error:
                reader(identity, scope.project_id, job.job_id)
            assert error.value.code == "RESOURCE_NOT_FOUND"
    with queue_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(ModelRow)) == 0
        assert conn.scalar(select(func.count()).select_from(ProjectRow)) == 0
    lease = queue.claim(uuid4(), service.check_execution)
    with pytest.raises(BackendError):
        with queue.transaction() as session:
            session.execute(update(PlanRow).where(PlanRow.id == job.plan_id).values(plan_hash="x"))
    with pytest.raises(BackendError):
        with queue.transaction() as session:
            session.execute(update(JobRow).where(JobRow.id == job.job_id).values(state="succeeded"))
    assert queue.heartbeat(lease.token, service.check_execution).job.state == "running"


def test_real_artifact_job_and_attempt_ownership_is_enforced(jobs, pipeline, cantilever, tmp_path):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    store = LocalArtifactStore(tmp_path / "private")
    artifacts = ArtifactService(service.authorization, service.work, lambda: store)
    fields = dict(job_id=job.job_id, revision_id=job.revision_id, attempt_id=lease.token.attempt_id)
    artifact = artifacts.stage(pipeline[2][0], job.project_id, io.BytesIO(b"diagnostic"), **fields)
    assert artifact.job_id == job.job_id and artifact.state == "staged"
    queue.fail(lease.token, "MODEL_INVALID")
    with pytest.raises(BackendError) as error:
        artifacts.stage(pipeline[2][0], job.project_id, io.BytesIO(b"late"), **fields)
    assert error.value.code == "JOB_OWNERSHIP_LOST"


def test_real_slow_authorization_cannot_revive_an_expired_heartbeat(jobs, pipeline, cantilever):
    service, queue = jobs
    queue.policy = queue.policy.model_copy(update={"lease_seconds": 1})
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)

    def slow_check(authorization):
        service.check_execution(authorization)
        time.sleep(1.1)

    with pytest.raises(BackendError) as error:
        queue.heartbeat(lease.token, slow_check, "solving")
    assert error.value.code == "JOB_OWNERSHIP_LOST"
    assert queue.reap() == (job.job_id,)


def test_real_wall_deadline_exhaustion_is_terminal(jobs, pipeline, cantilever):
    service, queue = jobs
    publication, _ = pipeline[4](cantilever)
    request = native_request()
    request = request.model_copy(
        update={"analysis": request.analysis.model_copy(update={"wall_time_seconds": 0.2})}
    )
    job = service.submit(
        pipeline[2][0],
        pipeline[3][0].project_id,
        publication.revision.revision_id,
        request,
        "small-time-budget",
    )
    queue.claim(uuid4(), service.check_execution)
    time.sleep(0.3)
    assert queue.reap() == (job.job_id,)
    final = service.get(pipeline[2][0], job.project_id, job.job_id)
    assert final.state == "failed" and final.error_code == "WALL_TIME_LIMIT"
    assert final.attempt_count == 1 and final.spent_ms == 200


def test_real_concurrent_claims_obey_memory_and_slot_reservations(jobs, pipeline, cantilever):
    service, queue = jobs
    service.policy = service.policy.model_copy(
        update={
            "tenant_concurrency": 2,
            "project_concurrency": 2,
            "tenant_memory_mib": 512,
            "project_memory_mib": 512,
        }
    )
    publication, _ = pipeline[4](cantilever)
    for i in range(5):
        service.submit(
            pipeline[2][0],
            pipeline[3][0].project_id,
            publication.revision.revision_id,
            native_request(),
            f"capacity-{i:04d}",
        )
    leases = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        leases.extend(
            r
            for r in pool.map(lambda _: queue.claim(uuid4(), service.check_execution), range(5))
            if r is not None
        )
    # SKIP LOCKED can return no work while a peer holds the tenant; poll remaining capacity.
    while next_lease := queue.claim(uuid4(), service.check_execution):
        leases.append(next_lease)
    assert len(leases) == 2
    with service.work(pipeline[3][0]) as uow:
        tenant, project = uow.jobs.budgets()
    assert tenant.active_count == project.active_count == 2
    assert tenant.active_memory_mib == project.active_memory_mib == 512
    queue.fail(leases[0].token, "MODEL_INVALID")
    assert queue.claim(uuid4(), service.check_execution) is not None


def test_real_budget_policy_is_immutable_and_ledger_reconciles(
    jobs, pipeline, cantilever, admin_engine
):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    with pytest.raises(BackendError):
        with queue.transaction() as session:
            session.execute(
                update(TenantBudgetRow)
                .where(TenantBudgetRow.tenant_id == job.tenant_id)
                .values(budget_ms=999999999)
            )
    lease = queue.claim(uuid4(), service.check_execution)
    final = queue.fail(lease.token, "MODEL_INVALID")
    with admin_engine.connect() as conn:
        sums = conn.execute(
            select(func.sum(LedgerRow.reserved_delta_ms), func.sum(LedgerRow.spent_delta_ms)).where(
                LedgerRow.job_id == job.job_id
            )
        ).one()
    assert sums == (0, final.spent_ms)
    with pytest.raises(BackendError):
        with queue.transaction() as session:
            session.execute(
                update(LedgerRow).where(LedgerRow.job_id == job.job_id).values(spent_delta_ms=0)
            )


def test_real_nonowner_cannot_cancel_and_keys_are_principal_bound(
    jobs, pipeline, cantilever, admin_engine
):
    service, _ = jobs
    job = submit(jobs, pipeline, cantilever)
    other = pipeline[2][2]
    with admin_engine.begin() as conn:
        conn.execute(
            MembershipRow.__table__.insert().values(
                tenant_id=job.tenant_id, user_id=other.principal_id, role="analyst"
            )
        )
        conn.execute(
            ProjectMembershipRow.__table__.insert().values(
                tenant_id=job.tenant_id,
                project_id=job.project_id,
                user_id=other.principal_id,
                role="analyst",
            )
        )
    with pytest.raises(BackendError) as error:
        service.cancel(other, job.project_id, job.job_id)
    assert error.value.code == "ACTION_FORBIDDEN"
    second = service.submit(
        other, job.project_id, job.revision_id, native_request(), "test-request-0001"
    )
    assert second.job_id != job.job_id and second.created_by == other.principal_id


def test_real_events_resume_and_parent_delete_visibility(jobs, pipeline, cantilever, admin_engine):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    queue.heartbeat(lease.token, service.check_execution, "solving")
    first = service.events(pipeline[2][0], job.project_id, job.job_id, limit=2)
    rest = service.events(pipeline[2][0], job.project_id, job.job_id, after=first[-1].sequence)
    assert [e.sequence for e in (*first, *rest)] == [1, 2, 3]
    with pytest.raises(BackendError):
        service.events(pipeline[2][0], job.project_id, job.job_id, after=-1)
    with admin_engine.begin() as conn:
        conn.execute(
            update(ModelRow)
            .where(ModelRow.project_id == job.project_id)
            .values(deleted_at=datetime.now(UTC))
        )
    for reader in (service.get, service.plan, service.events):
        with pytest.raises(BackendError) as error:
            reader(pipeline[2][0], job.project_id, job.job_id)
        assert error.value.code == "RESOURCE_NOT_FOUND"
    assert queue.heartbeat(lease.token, service.check_execution).job.state == "cancel_requested"
    queue.acknowledge_cancel(lease.token)


def test_real_projects_share_tenant_capacity_without_project_starvation(jobs, pipeline, cantilever):
    service, queue = jobs
    first = submit(jobs, pipeline, cantilever, options=JobOptions(resource_class="batch"))
    other_revision = publish_other(service, pipeline, cantilever, 1)
    service.submit(
        pipeline[2][0],
        first.project_id,
        first.revision_id,
        native_request(),
        "batch-same-project",
        JobOptions(resource_class="batch"),
    )
    second = service.submit(
        pipeline[2][1],
        pipeline[3][1].project_id,
        other_revision,
        native_request(),
        "other-project-interactive",
    )
    leases = [queue.claim(uuid4(), service.check_execution) for _ in range(2)]
    assert {lease.job.project_id for lease in leases} == {first.project_id, second.project_id}
    assert len({lease.token.tenant_id for lease in leases}) == 1


def test_real_dropped_worker_connection_rolls_back_partial_state(
    jobs, pipeline, cantilever, admin_engine
):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    with pytest.raises(BackendError) as error:
        with queue.transaction() as session:
            row, attempt, _, now = queue.live(session, lease.token)
            row.phase = "solving"
            event(session, row, "PHASE_CHANGED", now, attempt.id)
            session.flush()  # Real uncommitted state/event, not an injected Python exception.
            worker_pid = session.scalar(text("SELECT pg_backend_pid()"))
            with admin_engine.begin() as conn:
                assert conn.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": worker_pid})
    assert error.value.code == "DB_UNAVAILABLE"
    unchanged = service.get(pipeline[2][0], job.project_id, job.job_id)
    assert unchanged.phase == "loading" and unchanged.event_sequence == 2
    resumed = queue.heartbeat(lease.token, service.check_execution, "solving")
    assert resumed.job.event_sequence == 3 and resumed.token == lease.token


def test_real_concurrent_reapers_charge_an_expired_attempt_once(
    jobs, pipeline, cantilever, admin_engine
):
    service, queue = jobs
    job = submit(jobs, pipeline, cantilever)
    lease = queue.claim(uuid4(), service.check_execution)
    expire_attempt(admin_engine, lease.token.attempt_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        recovered = tuple(pool.map(lambda _: queue.reap(), range(2)))
    assert sum(result.count(job.job_id) for result in recovered) == 1
    with admin_engine.connect() as conn:
        charges = conn.scalar(
            select(func.count())
            .select_from(LedgerRow)
            .where(LedgerRow.job_id == job.job_id, LedgerRow.code == "CHARGE")
        )
    assert charges == 1
    assert service.get(pipeline[2][0], job.project_id, job.job_id).spent_ms == 30000
