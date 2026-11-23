"""Lazy PostgreSQL engine construction, with credential-safe error behavior."""

from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, DBAPIError, OperationalError
from sqlalchemy.orm import Session

from fea_backend.errors import BackendError


def ensure_runtime_role(
    executor: Connection | Session, *, allow_queue_worker: bool = False
) -> None:
    unsafe = executor.scalar(
        text("""
        SELECT rolsuper OR rolbypassrls OR EXISTS (
            SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='fea' AND c.relkind='r'
            AND pg_has_role(current_user,c.relowner,'USAGE')
        ) FROM pg_roles WHERE rolname=current_user
    """)
    )
    if unsafe:
        raise BackendError("UNSAFE_DATABASE_ROLE", "Application role must not bypass RLS")
    if not allow_queue_worker and executor.scalar(
        text("""
        SELECT EXISTS(SELECT 1 FROM pg_roles r WHERE r.rolname='fea_queue_worker'
            AND pg_has_role(current_user,r.oid,'MEMBER'))
    """)
    ):
        raise BackendError(
            "UNSAFE_DATABASE_ROLE", "Queue worker role cannot serve application requests"
        )


def make_engine(url: str, *, pool_size: int = 5, max_overflow: int = 5) -> Engine:
    try:
        parsed = make_url(url)
        if parsed.drivername not in {"postgresql", "postgresql+psycopg"}:
            raise BackendError("CONFIG_DATABASE", "PostgreSQL psycopg URL required")
        parsed = parsed.set(drivername="postgresql+psycopg")
        return create_engine(
            parsed,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_pre_ping=True,
            pool_timeout=5,
            pool_reset_on_return="rollback",
            hide_parameters=True,
            echo=False,
            connect_args={"connect_timeout": 5},
        )
    except (ArgumentError, ValueError):
        raise BackendError("CONFIG_DATABASE", "Invalid PostgreSQL URL") from None


def database_error(exc: DBAPIError) -> BackendError:
    state = str(getattr(exc.orig, "sqlstate", "") or "")
    code = {
        "FQ201": "CLOUD_RESOURCE_QUOTA_EXHAUSTED",
        "FQ202": "CLOUD_PROFILE_MISMATCH",
        "FQ203": "CLOUD_ALLOCATION_DENIED",
        "FQ204": "PINNED_RUNTIME_UNAVAILABLE",
        "FQ101": "FREE_TIER_QUOTA_EXHAUSTED",
        "FQ102": "FREE_TIER_CAPACITY_REACHED",
        "FQ104": "CLOUD_ANALYSIS_PAUSED",
        "FQ001": "CLOUD_QUOTA_EXHAUSTED",
        "FQ002": "CLOUD_ANALYSIS_PAUSED",
        "FQ003": "CLOUD_PLAN_UNSUPPORTED",
        "23505": "RESOURCE_CONFLICT",
        "23503": "DB_REFERENCE_INVALID",
        "23514": "DB_CONSTRAINT_VIOLATION",
        "23502": "DB_CONSTRAINT_VIOLATION",
        "42501": "DB_ACCESS_DENIED",
        "55000": "IMMUTABLE_REVISION",
        "57014": "DB_TIMEOUT",
        "55P03": "DB_TIMEOUT",
        "40001": "DB_RETRY_REQUIRED",
        "40P01": "DB_RETRY_REQUIRED",
    }.get(state, "DATABASE_ERROR")
    if code == "DATABASE_ERROR" and isinstance(exc, OperationalError):
        code = "DB_UNAVAILABLE"
    # Do not expose SQL statements, parameters, DSNs or server DETAIL.
    return BackendError(code, "Database operation failed")
