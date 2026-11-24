"""Real disposable loopback DB only; no hosted queries, jobs or VM calls."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.solvers.native.connected3d.verification import floor_benchmark
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.policy import STATIC_ENGINES, bounded_request
from tests.contracts.test_free_spatial import static_context
from tests.integration.db.test_free_compute import cloud as cloud
from tests.integration.db.test_free_compute import cloud_schema as cloud_schema
from tests.integration.db.test_free_compute import free_cloud as free_cloud
from tests.integration.db.test_free_compute import free_compute_schema as free_compute_schema
from tests.integration.db.test_free_compute import jobs as jobs
from tests.integration.db.test_free_compute import pipeline as pipeline
from tests.integration.db.test_free_compute import registry as registry

pytestmark = pytest.mark.postgres
DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
RUNTIME = "a" * 64


@pytest.fixture(scope="module")
def spatial_schema(free_compute_schema, admin_engine, app_url, queue_engine):
    api = make_url(app_url).username
    with queue_engine.connect() as connection:
        worker = connection.scalar(text("SELECT current_user"))

    def script(name):
        value = (
            (DEPLOY / name)
            .read_text()
            .replace("fea_core_api", api)
            .replace("fea_core_worker", worker)
        )
        return value.replace("snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7", "snap_local").replace(
            "fa38465f7d4b30550922c4c1571189b287c9fa811de6d2fe411151340eab851d", RUNTIME
        )

    with admin_engine.begin() as connection:
        for _ in range(2):
            connection.exec_driver_sql(
                script("cloud-static-v2.sql"), execution_options={"no_parameters": True}
            )
    yield script, worker
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            script("cloud-static-v2-rollback.sql"), execution_options={"no_parameters": True}
        )


@pytest.fixture
def spatial_cloud(spatial_schema, free_cloud, admin_engine):
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE fea.cloud_control SET free_profile='native-static-free-v2',"
                "approved_runtime_sha256=:sha"
            ),
            {"sha": RUNTIME},
        )
        connection.exec_driver_sql(
            'REVOKE ALL ON FUNCTION fea.free_cloud_reserve_attempt(uuid,text) FROM "'
            + spatial_schema[1]
            + '"'
        )
    service, queue = free_cloud
    service.plans.registry = production_registry(STATIC_ENGINES, offline_receipt=True)
    service.plans.limits = lambda _: ResourceLimits(
        wall_time_seconds=30, memory_mib=512, max_dofs=6000
    )
    service.plans.request_policy = bounded_request
    return service, queue


def submit_floor(spatial_cloud, pipeline):
    model_service = pipeline[0]
    identity, scope = pipeline[2][0], pipeline[3][0]
    created = model_service.create(identity, scope.project_id, "Local spatial fixture", 3)
    source = CanonicalModel.model_validate(floor_benchmark()).model_dump_json().encode()
    draft = model_service.save_draft(
        identity, scope.project_id, created.branch.branch_id, source, "canonical-si/1", None
    )
    publication = model_service.publish(
        identity,
        scope.project_id,
        created.branch.branch_id,
        draft.draft.draft_id,
        source,
        "canonical-si/1",
        None,
        if_match=created.etag,
        draft_etag=draft.etag,
    )
    frozen = static_context("native-connected-3d")
    request = PlanInput(analysis=frozen.plan.request, settings=frozen.plan.execution.settings)
    return spatial_cloud[0].submit(
        identity,
        scope.project_id,
        publication.revision.revision_id,
        request,
        "local-spatial-" + uuid4().hex,
    )


def reserve(queue_engine, attempt, sha=RUNTIME):
    with queue_engine.begin() as connection:
        connection.execute(
            text("SELECT fea.free_cloud_reserve_runtime_attempt(:attempt,'snap_local',:sha)"),
            {"attempt": attempt, "sha": sha},
        )


@pytest.mark.parametrize("engine", STATIC_ENGINES)
def test_frozen_engine_scope_and_budgets_are_enforced_in_db(spatial_cloud, admin_engine, engine):
    payload = static_context(engine).plan.model_dump(mode="json")
    with admin_engine.connect() as connection:
        assert connection.scalar(
            text("SELECT fea.free_static_plan_valid(CAST(:payload AS jsonb))"),
            {"payload": json.dumps(payload)},
        )
        payload["execution"]["budgets"]["max_dofs"] = 6001
        assert not connection.scalar(
            text("SELECT fea.free_static_plan_valid(CAST(:payload AS jsonb))"),
            {"payload": json.dumps(payload)},
        )


def test_real_floor_job_has_shared_admission_and_exact_runtime_one_use_reservation(
    spatial_cloud, pipeline, admin_engine, queue_engine
):
    service, queue = spatial_cloud
    job = submit_floor(spatial_cloud, pipeline)
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    assert lease
    with pytest.raises(DBAPIError) as caught:
        reserve(queue_engine, lease.token.attempt_id, "b" * 64)
    assert caught.value.orig.sqlstate == "FQ204"

    def allocate(_):
        try:
            reserve(queue_engine, lease.token.attempt_id)
            return True
        except DBAPIError:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(allocate, range(8))) == 1
    with admin_engine.connect() as connection:
        assert tuple(
            connection.execute(
                text(
                    "SELECT creations,cpu_seconds,memory_gb_seconds,builds "
                    "FROM fea.free_cloud_usage"
                )
            ).one()
        ) == (1, 75, 240, 0)
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fea.cloud_outbox WHERE job_id=:job"), {"job": job.job_id}
            )
            == 1
        )
    with queue_engine.begin() as connection, pytest.raises(DBAPIError) as caught:
        connection.execute(
            text("SELECT fea.free_cloud_reserve_attempt(:attempt,'snap_local')"),
            {"attempt": lease.token.attempt_id},
        )
    assert caught.value.orig.sqlstate == "42501"
    queue.fail(lease.token, "MODEL_INVALID")


@pytest.mark.parametrize(
    "column,value", [("creations", 90), ("cpu_seconds", 7200), ("memory_gb_seconds", 108000)]
)
def test_spatial_allocation_cannot_bypass_existing_monthly_caps(
    spatial_cloud, pipeline, admin_engine, queue_engine, column, value
):
    service, queue = spatial_cloud
    job = submit_floor(spatial_cloud, pipeline)
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            f"INSERT INTO fea.free_cloud_usage(period,{column}) "
            f"VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,{value})"
        )
    with pytest.raises(DBAPIError) as caught:
        reserve(queue_engine, lease.token.attempt_id)
    assert caught.value.orig.sqlstate == "FQ201"
    queue.fail(lease.token, "MODEL_INVALID")


def test_migration_and_rollback_preserve_counts_and_do_not_expose_helpers(
    spatial_cloud, spatial_schema, admin_engine, app_engine
):
    script, _ = spatial_schema
    with app_engine.begin() as connection, pytest.raises(DBAPIError):
        connection.execute(text("SELECT fea.free_static_plan_valid('{}'::jsonb)"))
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO fea.free_cloud_usage(period,creations,cpu_seconds,builds) "
            "VALUES(date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,4,750,2)"
        )
        connection.exec_driver_sql(
            script("cloud-static-v2.sql"), execution_options={"no_parameters": True}
        )
        assert connection.scalar(text("SELECT accepting FROM fea.cloud_control")) is True
        assert (
            connection.scalar(text("SELECT free_profile FROM fea.cloud_control"))
            == "native-static-free-v2"
        )
        connection.exec_driver_sql(
            script("cloud-static-v2-rollback.sql"), execution_options={"no_parameters": True}
        )
        assert tuple(
            connection.execute(
                text("SELECT creations,cpu_seconds,builds FROM fea.free_cloud_usage")
            ).one()
        ) == (4, 750, 2)
        assert connection.scalar(text("SELECT accepting FROM fea.cloud_control")) is False
        assert (
            connection.scalar(text("SELECT free_profile FROM fea.cloud_control"))
            == "native2d-free-v1"
        )
        connection.exec_driver_sql(
            script("cloud-static-v2.sql"), execution_options={"no_parameters": True}
        )


def test_release_activation_preserves_existing_approval_and_all_resource_counters(
    spatial_cloud,
    spatial_schema,
    admin_engine,
):
    script, _ = spatial_schema
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE fea.cloud_control SET snapshot_expires_at=free_approval_expires_at"
        )
        before = connection.execute(
            text(
                "SELECT approved_snapshot,free_approved_at,"
                "free_approval_expires_at,snapshot_expires_at "
                "FROM fea.cloud_control"
            )
        ).one()
        connection.exec_driver_sql(
            script("cloud-static-v2-activate.sql"), execution_options={"no_parameters": True}
        )
        assert connection.scalar(text("SELECT accepting FROM fea.cloud_control")) is False
        assert (
            connection.execute(
                text(
                    "SELECT approved_snapshot,free_approved_at,"
                    "free_approval_expires_at,snapshot_expires_at "
                    "FROM fea.cloud_control"
                )
            ).one()
            == before
        )
        assert connection.scalar(text("SELECT count(*) FROM fea.free_cloud_usage")) == 0
        connection.exec_driver_sql(
            script("cloud-static-v2-resume.sql"), execution_options={"no_parameters": True}
        )
        assert connection.scalar(text("SELECT accepting FROM fea.cloud_control")) is True


def test_release_activation_refuses_pending_user_job_without_changing_it(
    spatial_cloud,
    spatial_schema,
    pipeline,
    admin_engine,
):
    job = submit_floor(spatial_cloud, pipeline)
    with (
        admin_engine.begin() as connection,
        pytest.raises(DBAPIError, match="requires existing tasks"),
    ):
        connection.exec_driver_sql(
            spatial_schema[0]("cloud-static-v2-activate.sql"),
            execution_options={"no_parameters": True},
        )
    with admin_engine.connect() as connection:
        assert connection.scalar(text("SELECT accepting FROM fea.cloud_control")) is True
        assert (
            connection.scalar(
                text("SELECT state FROM fea.analysis_jobs WHERE id=:job"), {"job": job.job_id}
            )
            == "queued"
        )
