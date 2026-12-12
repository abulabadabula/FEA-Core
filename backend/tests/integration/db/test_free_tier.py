"""Free-tier SQL runs only in the runner's disposable loopback PostgreSQL cluster."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from fea_backend.domain.tool_checks import ToolCheckInput
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.free_tier import FreeTierGuard
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from tests.integration.db.test_preprocessing import pipeline as pipeline

pytestmark = pytest.mark.postgres
DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
ZERO = UUID(int=0)


@pytest.fixture
def free_schema(admin_engine, app_url):
    role = make_url(app_url).username
    assert role.startswith("fea_test_app_")
    sql = (DEPLOY / "free-tier.sql").read_text(encoding="utf-8")
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE SCHEMA storage; CREATE TABLE storage.objects(bucket_id text,metadata jsonb)"
        )
        for _ in range(2):
            connection.exec_driver_sql(sql, execution_options={"no_parameters": True})
        connection.exec_driver_sql(
            'GRANT EXECUTE ON FUNCTION fea.free_tier_api(uuid,text),fea.free_tier_storage(text,bigint) TO "'
            + role
            + '"'
        )
    yield sql
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            (DEPLOY / "free-tier-rollback.sql").read_text(encoding="utf-8"),
            execution_options={"no_parameters": True},
        )
        connection.exec_driver_sql("DROP TABLE storage.objects; DROP SCHEMA storage")


def test_api_limits_are_shared_atomic_and_roll_over(free_schema, admin_engine, app_engine, scopes):
    guard, other = FreeTierGuard(app_engine), FreeTierGuard(app_engine)
    who = scopes[0].principal_id
    for i in range(30):
        (guard if i % 2 else other).request(who, "read")
    with pytest.raises(BackendError) as error:
        guard.request(who, "read")
    assert error.value.code == "FREE_TIER_QUOTA_EXHAUSTED"
    with admin_engine.begin() as connection:
        assert (
            connection.scalar(
                text("SELECT used FROM fea.free_tier_usage WHERE category='api_month'")
            )
            == 30
        )
        connection.execute(
            text(
                "UPDATE fea.free_tier_usage SET window_start=window_start-interval '2 minutes' WHERE category IN ('api_minute','identity_read')"
            )
        )
    other.request(who, "read")
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT used FROM fea.free_tier_usage WHERE category='identity_read'")
            )
            == 1
        )
    with app_engine.begin() as connection:
        with pytest.raises(DBAPIError):
            connection.execute(text("SELECT * FROM fea.free_tier_usage"))


def test_concurrent_admissions_cannot_exceed_global_daily_limit(
    free_schema, admin_engine, app_engine, scopes
):
    who = scopes[0].principal_id
    guard = FreeTierGuard(app_engine)
    guard.request(who, "read")
    with admin_engine.begin() as connection:
        connection.execute(
            text("UPDATE fea.free_tier_usage SET used=2998 WHERE category='api_day'")
        )

    def attempt(_):
        try:
            FreeTierGuard(app_engine).request(who, "read")
            return True
        except BackendError:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(attempt, range(8))) == 2
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT used FROM fea.free_tier_usage WHERE category='api_day'"))
            == 3000
        )


def test_write_and_heavy_have_separate_lower_rate_limits(free_schema, app_engine, scopes):
    guard = FreeTierGuard(app_engine)
    for operation in ("write", "heavy"):
        for _ in range(6):
            guard.request(scopes[0].principal_id, operation)
        with pytest.raises(BackendError) as error:
            guard.request(scopes[0].principal_id, operation)
        assert error.value.code == "FREE_TIER_QUOTA_EXHAUSTED"


def test_storage_reservations_prevent_over_capacity_and_egress(
    free_schema, admin_engine, app_engine
):
    guard = FreeTierGuard(app_engine)
    guard.storage("read", 1048576)
    with admin_engine.begin() as connection:
        connection.execute(
            text("UPDATE fea.free_tier_usage SET used=1500000000 WHERE category='object_egress'")
        )
        connection.exec_driver_sql(
            "INSERT INTO storage.objects VALUES('fea-core-artifacts','{\"size\":209715199}')"
        )
    with pytest.raises(BackendError) as error:
        guard.storage("read", 1)
    assert error.value.code == "FREE_TIER_QUOTA_EXHAUSTED"
    guard.storage("upload", 1)
    with pytest.raises(BackendError) as error:
        guard.storage("upload", 1)
    assert error.value.code == "FREE_TIER_CAPACITY_REACHED"


def test_project_capacity_and_local_compatibility(free_schema, admin_engine, app_engine, scopes):
    scope = scopes[0]
    for _ in range(10):
        # New project IDs but one real FEA principal; cloud UoW opts into the guard.
        fresh = scope.model_copy(update={"project_id": uuid4()})
        with PostgresUnitOfWork(app_engine, fresh, allow_job_submission=False) as uow:
            uow.projects.create("Cloud quota test")
            uow.commit()
    fresh = scope.model_copy(update={"project_id": uuid4()})
    with pytest.raises(BackendError) as error:
        with PostgresUnitOfWork(app_engine, fresh, allow_job_submission=False) as uow:
            uow.projects.create("Over limit")
            uow.commit()
    assert error.value.code == "FREE_TIER_CAPACITY_REACHED"
    # Ordinary local UoW remains compatible and does not opt into cloud quotas.
    with PostgresUnitOfWork(app_engine, fresh) as uow:
        uow.projects.create("Local project")
        uow.commit()


def test_database_size_guard_fails_before_business_write(
    free_schema, admin_engine, app_engine, scopes, make_graph
):
    make_graph(scopes[1])
    with admin_engine.begin() as connection:
        connection.exec_driver_sql(
            free_schema.replace("157286400", "1"), execution_options={"no_parameters": True}
        )
    with pytest.raises(BackendError) as error:
        with PostgresUnitOfWork(app_engine, scopes[0], allow_job_submission=False) as uow:
            uow.projects.create("No space")
            uow.commit()
    assert error.value.code == "FREE_TIER_CAPACITY_REACHED"
    with pytest.raises(BackendError) as check_error:
        with PostgresUnitOfWork(app_engine, scopes[1], allow_job_submission=False) as uow:
            uow.tool_checks.create(
                ToolCheckInput(
                    tool_id="section-properties", target_kind="component", target_reference="B-1",
                    input_version=1, inputs={"width": "200"},
                ),
                uuid4(),
            )
            uow.commit()
    assert check_error.value.code == "FREE_TIER_CAPACITY_REACHED"
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fea.projects WHERE id=:id"), {"id": scopes[0].project_id}
            )
            == 0
        )


@pytest.mark.parametrize("category", ["revision_identity", "revision_global"])
def test_revision_monthly_limits_are_atomic(
    free_schema, pipeline, cantilever, app_engine, admin_engine, category
):
    models, _, identities, scopes, publish = pipeline
    models.work = lambda scope: PostgresUnitOfWork(app_engine, scope, allow_job_submission=False)
    who = scopes[0].principal_id if category == "revision_identity" else ZERO
    with admin_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO fea.free_tier_usage VALUES(:category,:who,date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC',:used)"
            ),
            {
                "category": category,
                "who": who,
                "used": 200 if category == "revision_identity" else 500,
            },
        )
    with pytest.raises(BackendError) as error:
        publish(cantilever)
    assert error.value.code == "FREE_TIER_QUOTA_EXHAUSTED"
    with admin_engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM fea.model_revisions WHERE project_id=:project"),
                {"project": scopes[0].project_id},
            )
            == 0
        )


def test_database_guard_rejects_background_insert(free_schema, admin_engine):
    with admin_engine.begin() as connection:
        connection.execute(text("SET LOCAL fea.free_tier_guard='on'"))
        with pytest.raises(DBAPIError) as error:
            connection.execute(text("INSERT INTO fea.analysis_jobs DEFAULT VALUES"))
        assert error.value.orig.sqlstate == "FQ104"


def test_missing_quota_store_fails_closed(app_engine, scopes):
    with pytest.raises(BackendError) as error:
        FreeTierGuard(app_engine).request(scopes[0].principal_id, "read")
    assert error.value.code == "FREE_TIER_GUARD_UNAVAILABLE"


def test_real_cloud_http_dependency_uses_shared_quota(free_schema, app_engine, scopes):
    from fastapi.testclient import TestClient
    from fea_backend.api.app import create_app
    from tests.contracts.test_cloud_runtime import cloud_settings
    from datetime import UTC, datetime, timedelta
    from fea_backend.domain.security import AuthenticatedIdentity

    who = scopes[0].principal_id
    identity = AuthenticatedIdentity(
        principal_id=who,
        credential_id=uuid4(),
        kind="oidc",
        identity_binding_id=uuid4(),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )

    class Provider:
        def authenticate(self, token):
            return identity

    app = create_app(cloud_settings(), identity_provider=Provider())
    app.state.free_tier_guard = FreeTierGuard(app_engine)
    with TestClient(app, base_url="https://backend.invalid") as client:
        for _ in range(30):
            assert (
                client.get(
                    "/api/v1/auth/me", headers={"Authorization": "Bearer LOCAL_TEST"}
                ).status_code
                == 200
            )
        response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer LOCAL_TEST"})
    assert response.status_code == 429
    assert response.json()["code"] == "FREE_TIER_QUOTA_EXHAUSTED"
    assert response.headers["Retry-After"] == "60"
