"""Shared operator provisioning for fresh local installations and isolated restores."""

import json
import secrets
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import Connection, text
from sqlalchemy.engine import URL

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.infrastructure.identity.admin import write_private_file

API_GRANTS = (
    "SELECT,INSERT ON fea.project_tool_checks",
    "SELECT,INSERT,UPDATE ON fea.analysis_runs",
    "SELECT,INSERT ON fea.model_proposals,fea.proposal_applications",
    "SELECT,INSERT ON fea.result_tombstones",
    "USAGE ON SCHEMA fea",
    "SELECT ON fea.users,fea.tenants,fea.memberships,fea.project_memberships",
    "SELECT,INSERT,UPDATE,DELETE ON fea.projects,fea.models,fea.model_branches,fea.model_drafts",
    "SELECT,INSERT ON fea.model_revisions,fea.analysis_plans,"
    "fea.job_events,fea.queue_budget_ledger",
    "SELECT,INSERT,UPDATE ON fea.artifacts,fea.analysis_jobs,"
    "fea.tenant_queue_budgets,fea.project_queue_budgets",
    "SELECT ON fea.result_sets,fea.job_attempts,fea.runtime_services,fea.alembic_version",
    "EXECUTE ON FUNCTION fea.authenticate_token(text),fea.resolve_identity(text,text)",
)
WORKER_GRANTS = (
    "SELECT,UPDATE ON fea.analysis_runs",
    "SELECT ON fea.result_tombstones",
    "USAGE ON SCHEMA fea",
    "SELECT ON fea.projects,fea.models,fea.memberships,fea.project_memberships,fea.alembic_version",
    "SELECT,INSERT,UPDATE ON fea.analysis_plans,fea.analysis_jobs,fea.job_attempts,"
    "fea.job_events,fea.queue_budget_ledger,fea.tenant_queue_budgets,fea.project_queue_budgets",
    "SELECT,INSERT ON fea.result_sets",
    "SELECT,UPDATE ON fea.artifacts",
    "SELECT,INSERT,UPDATE,DELETE ON fea.runtime_services",
)


def provision_roles(conn: Connection, parsed: URL) -> tuple[str, str, str, str]:
    if not parsed.database:
        raise BackendError("CONFIG_DATABASE", "Explicit target database required")
    suffix = uuid4().hex[:12]
    api_name, worker_name = "fea_api_" + suffix, "fea_worker_" + suffix
    api_password, worker_password = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    # Generated identifiers/passwords contain only internal ASCII alphanumerics/_/-.
    # SQLAlchemy does not support bind parameters in role DDL; quote via the driver.
    from psycopg import sql

    raw = conn.connection.driver_connection
    assert raw is not None
    # This is the explicitly empty target database, never an existing user's database.
    raw.execute(
        sql.SQL("REVOKE CONNECT,TEMPORARY ON DATABASE {} FROM PUBLIC").format(
            sql.Identifier(parsed.database)
        )
    )
    for name, password, grants in (
        (api_name, api_password, API_GRANTS),
        (worker_name, worker_password, WORKER_GRANTS),
    ):
        raw.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS "
                "NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(sql.Identifier(name), sql.Literal(password))
        )
        raw.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(parsed.database), sql.Identifier(name)
            )
        )
        for grant in grants:
            raw.execute(sql.SQL("GRANT " + grant + " TO {}").format(sql.Identifier(name)))
    if not conn.scalar(
        text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='fea_queue_worker')")
    ):
        raw.execute(
            "CREATE ROLE fea_queue_worker NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
        )
    if conn.scalar(
        text(
            "SELECT rolsuper OR rolbypassrls OR rolcanlogin "
            "OR rolcreatedb OR rolcreaterole OR EXISTS "
            "(SELECT 1 FROM pg_auth_members WHERE member=pg_roles.oid) "
            "FROM pg_roles WHERE rolname='fea_queue_worker'"
        )
    ):
        raise BackendError("UNSAFE_DATABASE_ROLE", "Existing worker group is privileged")
    raw.execute(sql.SQL("GRANT fea_queue_worker TO {}").format(sql.Identifier(worker_name)))
    api_url = parsed.set(username=api_name, password=api_password).render_as_string(
        hide_password=False
    )
    worker_url = parsed.set(username=worker_name, password=worker_password).render_as_string(
        hide_password=False
    )
    return api_name, worker_name, api_url, worker_url


def write_runtime_config(
    directory: Path,
    settings: Settings,
    engines: tuple[str, ...],
    roles: tuple[str, str, str, str],
    tenant_id: UUID,
) -> None:
    api_name, worker_name, api_url, worker_url = roles
    port = settings.port
    env = {
        "FEA_PROFILE": "local",
        "FEA_HOST": "127.0.0.1",
        "FEA_PORT": str(port),
        "FEA_DATABASE_URL": api_url,
        "FEA_WORKER_DATABASE_URL": worker_url,
        "FEA_DATA_DIR": str(settings.data_dir),
        "FEA_SOLVER_ALLOWLIST": json.dumps(engines),
        "FEA_ALLOWED_ORIGINS": json.dumps(
            [
                f"http://127.0.0.1:{port}",
                f"http://localhost:{port}",
                "http://127.0.0.1:5173",
                "http://localhost:5173",
            ]
        ),
    }
    # dotenv double-quoted JSON strings escape Windows paths and embedded JSON reliably.
    write_private_file(
        directory / ".env",
        "\n".join(k + "=" + json.dumps(v, ensure_ascii=False) for k, v in env.items()) + "\n",
    )
    write_private_file(
        directory / "installation.json",
        json.dumps(
            {
                "version": 1,
                "profile": "local",
                "tenant_id": str(tenant_id),
                "api_role": api_name,
                "worker_role": worker_name,
                "schema": "0029_project_tool_checks",
                "backup_scope": [
                    "PostgreSQL logical dump by separate operator",
                    "data/artifacts",
                    "private configuration",
                ],
            },
            indent=2,
        ),
    )
