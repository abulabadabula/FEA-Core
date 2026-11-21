"""Explicit empty-database local bootstrap. No existing data, roles or files overwritten."""

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.identity.admin import (
    IdentityAdministrator,
    restrict_private_path,
    write_credential_file,
    write_private_file,
)
from fea_backend.infrastructure.identity.provisioning import provision_roles, write_runtime_config
from fea_backend.solvers.registry import production_registry


def initialize(
    directory: Path, operator_url: str, engines: tuple[str, ...], *, port: int = 8000
) -> dict[str, object]:
    parsed = make_url(operator_url)
    if (
        parsed.drivername not in {"postgresql", "postgresql+psycopg"}
        or parsed.host not in {"localhost", "127.0.0.1", "::1"}
        or not parsed.database
    ):
        raise BackendError(
            "INIT_LOCAL_DATABASE_REQUIRED", "Explicit empty loopback PostgreSQL database required"
        )
    directory = directory.absolute()
    if directory.exists() or directory.is_symlink() or directory.is_junction():
        raise BackendError("INIT_DIRECTORY_EXISTS", "Choose a new private installation directory")
    for part in (*directory.parents, directory):
        if part.is_symlink() or part.is_junction():
            raise BackendError(
                "INIT_DIRECTORY_UNSAFE", "Symlink/reparse install paths are forbidden"
            )
    settings = Settings(port=port, solver_allowlist=engines, data_dir=directory / "data")
    if len(production_registry(engines).available()) != len(set(engines)):
        raise BackendError(
            "INIT_ENGINE_UNAVAILABLE", "Requested engines must be installed and verified"
        )
    operator = make_engine(operator_url)
    try:
        with operator.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(4218917001)"))
            if conn.scalar(
                text("""
                SELECT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname NOT IN ('pg_catalog','information_schema')
                  AND n.nspname NOT LIKE 'pg_toast%'
                  AND c.relkind IN ('r','p','v','m','S','f'))
            """)
            ):
                raise BackendError(
                    "INIT_DATABASE_NOT_EMPTY", "Existing data is never initialized over"
                )
            directory.mkdir(parents=False, mode=0o700)
            restrict_private_path(directory)
            # Prove secret-file permissions before database changes.
            write_private_file(directory / "initializing.json", '{"status":"initializing"}')
            from alembic import command

            from fea_backend.infrastructure.db.migrate import migration_config

            config = migration_config()
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            roles = provision_roles(conn, parsed)
        # Roles/schema are committed before an isolated identity-administration transaction.
        issued = IdentityAdministrator(operator).bootstrap_local(
            deliver=lambda value: write_credential_file(directory / "credential.json", value)
        )
        write_runtime_config(directory, settings, engines, roles, issued.tenant_id)
        (directory / "initializing.json").unlink()
        return {
            "status": "initialized",
            "env_file": str(directory / ".env"),
            "credential_file": str(directory / "credential.json"),
            "tenant_id": str(issued.tenant_id),
        }
    finally:
        operator.dispose()
