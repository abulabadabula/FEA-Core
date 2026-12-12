import os
import secrets
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import insert
from sqlalchemy.engine import make_url

from fea_backend.domain.contracts import ProjectScope
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import MembershipRow, TenantRow, UserRow
from fea_backend.infrastructure.db.migrate import upgrade
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def configured_windows_worker_api(monkeypatch):
    """Exercise existing Worker-backed API contracts on the disposable DB.

    Linux CI tests persistence and HTTP here, not native Windows process isolation.
    Runtime auto-detection has its own uninjected contract suite. Explicit modes
    continue through the real resolver, including future cloud integration tests.
    """
    from fea_backend.runtime.mode import resolve_mode

    monkeypatch.setattr(
        "fea_backend.config.resolve_mode",
        lambda mode: "windows_worker" if mode == "auto" else resolve_mode(mode),
    )


@pytest.fixture(scope="session")
def queue_engine(admin_url, admin_engine):
    # One fixture definition for the entire disposable cluster, shared by M13/M14.
    name, password = "fea_test_queue_" + uuid4().hex[:10], secrets.token_urlsafe(32)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute("CREATE ROLE fea_queue_worker NOLOGIN NOSUPERUSER NOBYPASSRLS")
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS "
                "NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(sql.Identifier(name), sql.Literal(password))
        )
        for statement in (
            "GRANT fea_queue_worker TO {}",
            "GRANT USAGE ON SCHEMA fea TO {}",
            # ACLs of policy subqueries are checked; existing FORCE RLS stays active.
            "GRANT SELECT ON fea.projects,fea.models,fea.memberships,fea.project_memberships TO {}",
            "GRANT SELECT,INSERT,UPDATE ON fea.analysis_plans,fea.analysis_jobs,"
            "fea.job_attempts,fea.job_events,fea.queue_budget_ledger,fea.tenant_queue_budgets,"
            "fea.project_queue_budgets TO {}",
            "GRANT SELECT,INSERT ON fea.result_sets TO {}",
            "GRANT SELECT ON fea.result_tombstones TO {}",
            "GRANT SELECT,UPDATE ON fea.artifacts TO {}",
            "GRANT SELECT,INSERT,UPDATE,DELETE ON fea.runtime_services TO {}",
            "GRANT SELECT,UPDATE ON fea.analysis_runs TO {}",
        ):
            conn.execute(sql.SQL(statement).format(sql.Identifier(name)))
    engine = make_engine(
        make_url(admin_url)
        .set(username=name, password=password)
        .render_as_string(hide_password=False),
        pool_size=8,
        max_overflow=0,
    )
    yield engine
    engine.dispose()
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
        conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))
        conn.execute("DROP ROLE fea_queue_worker")


@pytest.fixture(scope="session")
def admin_url():
    value = os.environ.get("FEA_TEST_ADMIN_URL")
    if not value:
        pytest.fail("FEA_TEST_ADMIN_URL required: integration tests were NOT run")
    url = make_url(value)
    if url.host not in {"127.0.0.1", "localhost", "::1"} or not url.database.startswith(
        "fea_test_"
    ):
        pytest.fail("Only an explicitly named local disposable fea_test_* database is allowed")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def admin_engine(admin_url):
    engine = make_engine(admin_url)
    upgrade(engine)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_url(admin_url, admin_engine):
    name = "fea_test_app_" + uuid4().hex[:12]
    password = secrets.token_urlsafe(32)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOINHERIT NOBYPASSRLS"
            ).format(sql.Identifier(name), sql.Literal(password))
        )
        for statement in (
            "GRANT USAGE ON SCHEMA fea TO {}",
            "GRANT SELECT ON fea.users, fea.tenants, fea.memberships, "
            "fea.project_memberships TO {}",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON fea.projects, fea.models, "
            "fea.model_branches, fea.model_drafts TO {}",
            "GRANT SELECT, INSERT ON fea.model_revisions TO {}",
            "GRANT SELECT, INSERT, UPDATE ON fea.analysis_runs TO {}",
            "GRANT SELECT, INSERT ON fea.project_tool_checks TO {}",
            "GRANT SELECT, INSERT, UPDATE ON fea.artifacts TO {}",
            "GRANT SELECT ON fea.result_sets TO {}",
            "GRANT SELECT,INSERT ON fea.result_tombstones TO {}",
            "GRANT SELECT,INSERT ON fea.model_proposals,fea.proposal_applications TO {}",
            "GRANT SELECT ON fea.runtime_services,fea.alembic_version TO {}",
            "GRANT SELECT, INSERT ON fea.analysis_plans, fea.job_events, "
            "fea.queue_budget_ledger TO {}",
            "GRANT SELECT ON fea.job_attempts TO {}",
            "GRANT SELECT, INSERT, UPDATE ON fea.analysis_jobs, "
            "fea.tenant_queue_budgets, fea.project_queue_budgets TO {}",
            "GRANT EXECUTE ON FUNCTION fea.authenticate_token(text), "
            "fea.resolve_identity(text,text) TO {}",
        ):
            conn.execute(sql.SQL(statement).format(sql.Identifier(name)))
    yield (
        make_url(admin_url)
        .set(username=name, password=password)
        .render_as_string(hide_password=False)
    )
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
        conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))


@pytest.fixture
def app_engine(app_url):
    engine = make_engine(app_url, pool_size=4, max_overflow=0)
    yield engine
    engine.dispose()


@pytest.fixture
def scopes(admin_engine):
    principal_a, principal_b, tenant_a, tenant_b = [uuid4() for _ in range(4)]
    with admin_engine.begin() as connection:
        connection.execute(
            insert(UserRow),
            [
                {"id": principal_a, "external_subject": "synthetic:" + str(principal_a)},
                {"id": principal_b, "external_subject": "synthetic:" + str(principal_b)},
            ],
        )
        connection.execute(
            insert(TenantRow),
            [
                {"id": tenant_a, "name": "Synthetic A"},
                {"id": tenant_b, "name": "Synthetic B"},
            ],
        )
        connection.execute(
            insert(MembershipRow),
            [
                {"tenant_id": tenant_a, "user_id": principal_a, "role": "owner"},
                {"tenant_id": tenant_b, "user_id": principal_b, "role": "owner"},
            ],
        )
    return (
        ProjectScope(tenant_id=tenant_a, project_id=uuid4(), principal_id=principal_a),
        ProjectScope(tenant_id=tenant_a, project_id=uuid4(), principal_id=principal_a),
        ProjectScope(tenant_id=tenant_b, project_id=uuid4(), principal_id=principal_b),
    )


@pytest.fixture
def make_graph(app_engine):
    def create(scope, name="Synthetic project"):
        with PostgresUnitOfWork(app_engine, scope) as uow:
            project = uow.projects.create(name)
            model = uow.models.create("Synthetic model", 2)
            branch = uow.branches.create(model.model_id, "main")
            uow.commit()
        return project, model, branch

    return create
