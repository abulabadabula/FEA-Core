"""Real disposable loopback PostgreSQL only; no hosted queries or VM calls."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.contracts import PlanInput
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.cloud.policy import CLOUD_ENGINES
from tests.contracts.test_free_modal import modal_context
from tests.contracts.test_free_spatial import static_context
from tests.integration.db.test_free_spatial import spatial_cloud as spatial_cloud
from tests.integration.db.test_free_spatial import spatial_schema as spatial_schema
from tests.integration.db.test_free_spatial import free_cloud as free_cloud
from tests.integration.db.test_free_spatial import free_compute_schema as free_compute_schema
from tests.integration.db.test_free_spatial import cloud as cloud
from tests.integration.db.test_free_spatial import cloud_schema as cloud_schema
from tests.integration.db.test_free_spatial import jobs as jobs
from tests.integration.db.test_free_spatial import pipeline as pipeline
from tests.integration.db.test_free_spatial import registry as registry

pytestmark = pytest.mark.postgres
DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
RUNTIME = "a" * 64
NEW_SHA = json.loads((DEPLOY.parent / "runtime/release.json").read_text())["sha256"]


def release_sql(name):
    return (
        (DEPLOY / name)
        .read_text()
        .replace("snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7", "snap_local")
        .replace(NEW_SHA, RUNTIME)
        .replace("2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e", RUNTIME)
        .replace("6a636dd7f2171aff4e52d9853ead5c623fae5654ad1dc5bff90bb6530743cf19", RUNTIME)
    )


@pytest.fixture
def modal_cloud(spatial_cloud, admin_engine):
    with admin_engine.begin() as c:
        c.execute(text("UPDATE fea.cloud_control SET accepting=false"))
        for _ in range(2):
            c.exec_driver_sql(
                release_sql("cloud-modal.sql"), execution_options={"no_parameters": True}
            )
        c.execute(text("UPDATE fea.cloud_control SET accepting=true"))
    service, queue = spatial_cloud
    service.plans.registry = production_registry(CLOUD_ENGINES, offline_receipt=True)
    yield service, queue
    with admin_engine.begin() as c:
        c.execute(text("UPDATE fea.cloud_control SET accepting=false"))
        c.exec_driver_sql(
            release_sql("cloud-modal-rollback.sql"), execution_options={"no_parameters": True}
        )


def valid(connection, payload):
    return connection.scalar(
        text("SELECT fea.free_static_plan_valid(CAST(:p AS jsonb))"), {"p": json.dumps(payload)}
    )


def test_planar_release_and_rollback_keep_quotas_and_expiries(modal_cloud, admin_engine):
    baseline = "2c1595cacebe19abdfa1826de68556570b935a8e164a8a68e95c923ec4e48a6e"
    future = "b" * 64

    def planar_sql(suffix):
        return (
            (DEPLOY / ("cloud-planar-modal" + suffix))
            .read_text()
            .replace("snap_nVYeomt7fjUZ1mLNr1f7bxskS6W7", "snap_local")
            .replace(NEW_SHA, future)
            .replace(baseline, RUNTIME)
        )

    with admin_engine.begin() as c:
        columns = "daily_limit,monthly_limit,account_daily_limit,free_approved_at,free_approval_expires_at,snapshot_expires_at"
        before = c.execute(text("SELECT " + columns + " FROM fea.cloud_control")).one()
        c.execute(text("UPDATE fea.cloud_control SET accepting=false"))
        for _ in range(2):
            for suffix in (".sql", "-runtime.sql"):
                c.exec_driver_sql(planar_sql(suffix), execution_options={"no_parameters": True})
        assert c.scalar(text("SELECT approved_runtime_sha256 FROM fea.cloud_control")) == future
        assert valid(c, modal_context(2).plan.model_dump(mode="json"))
        assert valid(c, modal_context(3).plan.model_dump(mode="json"))
        assert valid(c, static_context().plan.model_dump(mode="json"))
        for _ in range(2):
            c.exec_driver_sql(
                planar_sql("-rollback.sql"), execution_options={"no_parameters": True}
            )
        assert c.scalar(text("SELECT approved_runtime_sha256 FROM fea.cloud_control")) == RUNTIME
        assert not c.scalar(text("SELECT accepting FROM fea.cloud_control"))
        assert c.execute(text("SELECT " + columns + " FROM fea.cloud_control")).one() == before


def test_database_modal_bounds_and_static_compatibility(modal_cloud, admin_engine):
    payload = modal_context().plan.model_dump(mode="json")
    changes = [
        ("mode_count", 7),
        ("reduced", 601),
        ("physical", 6001),
        ("method", "reciprocal_sparse_coordinate/1"),
        ("verification", "sparse_inertia/1"),
        ("engine", "native-3d"),
        ("wall", 31),
        ("memory", 513),
    ]
    with admin_engine.connect() as c:
        assert valid(c, payload)
        for kind, value in changes:
            altered = copy.deepcopy(payload)
            if kind == "mode_count":
                altered["execution"]["modal"]["analysis"]["settings"]["modes"] = value
            if kind == "reduced":
                altered["execution"]["modal"]["reduced_dofs"] = value
            if kind == "physical":
                altered["execution"]["modal"]["physical_dofs"] = value
            if kind in ("method", "verification"):
                altered["execution"]["modal"]["analysis"]["settings"][kind] = value
            if kind == "engine":
                altered["solver"]["engine"] = value
            if kind == "wall":
                altered["execution"]["budgets"]["wall_time_seconds"] = value
            if kind == "memory":
                altered["execution"]["budgets"]["memory_mib"] = value
            assert not valid(c, altered), kind
        for engine in CLOUD_ENGINES[:-1]:
            assert valid(c, static_context(engine).plan.model_dump(mode="json"))


def test_wrong_runtime_and_missing_mass_or_output_fail_closed(modal_cloud, admin_engine):
    payload = modal_context().plan.model_dump(mode="json")
    with admin_engine.begin() as c:
        for kind in ("mass", "output"):
            altered = copy.deepcopy(payload)
            if kind == "mass":
                altered["execution"]["modal"]["analysis"]["mass"] = {}
                altered["execution"]["settings"]["modal"]["mass"] = {}
            else:
                altered["request"]["output_fields"] = ["modal_summary"]
            assert not valid(c, altered)
        c.execute(
            text("UPDATE fea.cloud_control SET approved_runtime_sha256=:sha"), {"sha": "b" * 64}
        )
        assert not valid(c, payload)
        c.execute(
            text("UPDATE fea.cloud_control SET approved_runtime_sha256=:sha"), {"sha": RUNTIME}
        )


def test_modal_submission_and_attempt_reservation_are_one_use(
    modal_cloud, pipeline, admin_engine, queue_engine
):
    service, queue = modal_cloud
    model_service = pipeline[0]
    identity = pipeline[2][0]
    scope = pipeline[3][0]
    context = modal_context()
    source = context.model.model_dump_json().encode()
    created = model_service.create(identity, scope.project_id, "Local modal fixture", 3)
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
    request = PlanInput(analysis=context.plan.request, settings=context.plan.execution.settings)
    key = "local-modal-" + uuid4().hex
    job = service.submit(identity, scope.project_id, publication.revision.revision_id, request, key)
    assert (
        service.submit(
            identity, scope.project_id, publication.revision.revision_id, request, key
        ).job_id
        == job.job_id
    )
    lease = queue.claim_notified(uuid4(), service.check_execution, job.job_id, 1)
    assert lease

    def allocate(_):
        try:
            with queue_engine.begin() as c:
                c.execute(
                    text("SELECT fea.free_cloud_reserve_runtime_attempt(:id,'snap_local',:sha)"),
                    {"id": lease.token.attempt_id, "sha": RUNTIME},
                )
            return True
        except DBAPIError:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(allocate, range(8))) == 1
    with admin_engine.connect() as c:
        assert tuple(
            c.execute(
                text(
                    "SELECT creations,cpu_seconds,memory_gb_seconds,builds FROM fea.free_cloud_usage"
                )
            ).one()
        ) == (1, 75, 240, 0)
        assert (
            c.scalar(
                text("SELECT count(*) FROM fea.cloud_outbox WHERE job_id=:id"), {"id": job.job_id}
            )
            == 1
        )
    queue.fail(lease.token, "MODEL_INVALID")


def test_rollback_removes_only_modal_scope_preserving_limits(modal_cloud, admin_engine):
    with admin_engine.begin() as c:
        before = c.execute(
            text(
                "SELECT daily_limit,monthly_limit,account_daily_limit,free_approved_at,free_approval_expires_at,snapshot_expires_at FROM fea.cloud_control"
            )
        ).one()
        c.execute(text("UPDATE fea.cloud_control SET accepting=false"))
        for _ in range(2):
            c.exec_driver_sql(
                release_sql("cloud-modal-rollback.sql"), execution_options={"no_parameters": True}
            )
        assert not valid(c, modal_context().plan.model_dump(mode="json"))
        assert valid(c, static_context().plan.model_dump(mode="json"))
        assert (
            c.execute(
                text(
                    "SELECT daily_limit,monthly_limit,account_daily_limit,free_approved_at,free_approval_expires_at,snapshot_expires_at FROM fea.cloud_control"
                )
            ).one()
            == before
        )


@pytest.mark.parametrize("runtime", [None, "c" * 64])
def test_release_guards_refuse_missing_or_unexpected_runtime(modal_cloud, admin_engine, runtime):
    with admin_engine.begin() as c:
        c.execute(
            text("UPDATE fea.cloud_control SET accepting=false,approved_runtime_sha256=:sha"),
            {"sha": runtime},
        )
        with pytest.raises(DBAPIError):
            with c.begin_nested():
                c.exec_driver_sql(
                    release_sql("cloud-modal-runtime.sql"),
                    execution_options={"no_parameters": True},
                )
        assert c.scalar(text("SELECT approved_runtime_sha256 FROM fea.cloud_control")) == runtime
        c.execute(
            text("UPDATE fea.cloud_control SET approved_runtime_sha256=:sha"), {"sha": RUNTIME}
        )
