"""Bounded maintenance locks, private files and credential-safe PostgreSQL tools."""

import hashlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError

from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
from fea_backend.infrastructure.identity.admin import restrict_private_path

LOCK = 4218917036
HEAD = "0027_material_static_diagnostics"


def local_url(value: str) -> URL:
    parsed = make_url(value)
    if (
        parsed.drivername not in {"postgresql", "postgresql+psycopg"}
        or parsed.host not in {"127.0.0.1", "localhost", "::1"}
        or not parsed.database
        or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,62}", parsed.database) is None
        or parsed.query
    ):
        raise BackendError(
            "MAINTENANCE_LOCAL_REQUIRED", "Explicit loopback PostgreSQL target required"
        )
    return parsed


def new_private_directory(path: Path) -> Path:
    path = path.absolute()
    LocalArtifactStore._safe(path)
    if path.exists():
        raise BackendError("MAINTENANCE_TARGET_EXISTS", "Choose a new private destination")
    path.mkdir(mode=0o700, parents=False)
    restrict_private_path(path)
    return path.resolve()


def checksum(path: Path, maximum: int = 17179869184) -> tuple[str, int]:
    LocalArtifactStore._safe(path)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise BackendError("BACKUP_PATH_UNSAFE", "Regular unlinked backup files required")
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as source:
        while data := source.read(1048576):
            size += len(data)
            if size > maximum:
                raise BackendError("BACKUP_TOO_LARGE", "Backup exceeds local size bound")
            digest.update(data)
    return "sha256:" + digest.hexdigest(), size


def pg_tool(
    name: str,
    arguments: list[str],
    url: str,
    binary_dir: Path | None,
    *,
    output: Path | None = None,
    maximum: int = 17179869184,
) -> None:
    parsed = local_url(url)
    candidate = binary_dir / (name + (".exe" if os.name == "nt" else "")) if binary_dir else None
    executable = str(candidate) if candidate and candidate.is_file() else shutil.which(name)
    if executable is None:
        raise BackendError("POSTGRES_TOOLS_REQUIRED", "Matching PostgreSQL tools required")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}
    env.update(
        PGHOST=str(parsed.host),
        PGPORT=str(parsed.port or 5432),
        PGDATABASE=str(parsed.database),
        PGUSER=parsed.username or "",
        PGPASSWORD=parsed.password or "",
        PGCONNECT_TIMEOUT="5",
    )
    try:
        if output is not None:
            LocalArtifactStore._safe(output)
            with subprocess.Popen(
                [executable, *arguments],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                timer = Timer(300, process.kill)
                timer.daemon = True
                timer.start()
                try:
                    assert process.stdout is not None
                    size = 0
                    with output.open("xb") as destination:
                        while chunk := process.stdout.read(1048576):
                            size += len(chunk)
                            if size > maximum:
                                raise BackendError(
                                    "BACKUP_TOO_LARGE", "Backup exceeds local byte budget"
                                )
                            destination.write(chunk)
                        destination.flush()
                        os.fsync(destination.fileno())
                    if process.wait(timeout=5):
                        raise BackendError("POSTGRES_TOOL_FAILED", "PostgreSQL export failed")
                finally:
                    timer.cancel()
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)
            return
        completed = subprocess.run(
            [executable, *arguments],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=300,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        raise BackendError("POSTGRES_TOOL_FAILED", "PostgreSQL tool failed") from None
    if completed.returncode:
        raise BackendError("POSTGRES_TOOL_FAILED", "PostgreSQL tool rejected this operation")


def audit(
    conn: Connection,
    action: str,
    details: dict[str, Any],
    tenant: UUID | None = None,
    project: UUID | None = None,
) -> None:
    conn.execute(
        text("""INSERT INTO fea.maintenance_audit(id,action,tenant_id,project_id,details)
        VALUES(:id,:action,:tenant,:project,CAST(:details AS jsonb))"""),
        dict(
            id=uuid4(), action=action, tenant=tenant, project=project, details=json.dumps(details)
        ),
    )


@contextmanager
def maintenance(
    engine: Engine, *, require_quiet: bool = True, allowed_revisions: tuple[str, ...] = (HEAD,)
) -> Iterator[Connection]:
    try:
        with engine.connect() as conn:
            if not conn.scalar(
                text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ):
                raise BackendError(
                    "MAINTENANCE_OPERATOR_REQUIRED", "Separate privileged operator required"
                )
            tables = list(
                conn.scalars(
                    text(
                        "SELECT tablename FROM pg_tables WHERE schemaname='fea' ORDER BY tablename"
                    )
                )
            )
            if not tables or any(not str(name).replace("_", "").isalnum() for name in tables):
                raise BackendError("MAINTENANCE_SCHEMA_INVALID", "FEA schema unavailable")
            if not conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), dict(key=LOCK)):
                raise BackendError("MAINTENANCE_BUSY", "Another maintenance operation is active")
            conn.commit()
            try:
                conn.execution_options(isolation_level="REPEATABLE READ")
                with conn.begin():
                    conn.execute(text("SET LOCAL lock_timeout='2000ms'"))
                    conn.execute(text("SET LOCAL statement_timeout='30000ms'"))
                    # Utility LOCK precedes the first snapshot SELECT. No write may commit
                    # between the consistency checks, exported snapshot and file copy.
                    conn.execute(
                        text(
                            "LOCK TABLE "
                            + ",".join('fea."' + name + '"' for name in tables)
                            + " IN SHARE MODE"
                        )
                    )
                    if (
                        conn.scalar(text("SELECT version_num FROM fea.alembic_version"))
                        not in allowed_revisions
                    ):
                        raise BackendError(
                            "MAINTENANCE_SCHEMA_INVALID", "Upgrade schema before maintenance"
                        )
                    if require_quiet and conn.scalar(
                        text(
                            "SELECT EXISTS(SELECT 1 FROM fea.analysis_jobs "
                            "WHERE state IN ('running','cancel_requested')) "
                            "OR EXISTS(SELECT 1 FROM fea.artifacts "
                            "WHERE state IN ('uploading','deleting'))"
                        )
                    ):
                        raise BackendError(
                            "MAINTENANCE_NOT_QUIESCENT", "Stop writers and settle active operations"
                        )
                    yield conn
            finally:
                conn.rollback()
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), dict(key=LOCK))
                conn.commit()
    except DBAPIError:
        raise BackendError(
            "MAINTENANCE_DATABASE_BUSY", "Database could not provide a safe maintenance window"
        ) from None
