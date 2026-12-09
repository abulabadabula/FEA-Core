"""Production Agent journal using the authenticated PostgreSQL unit of work."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, CursorResult, Engine

from fea_backend.application.agent.store import AgentJournal, JournalConnection
from fea_backend.domain.contracts import ProjectScope
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork


class PostgresJournalConnection:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def execute(self, query: str, values: tuple[Any, ...]) -> CursorResult[Any]:
        # Shared journal SQL uses qmark parameters. Psycopg binds its values with %s.
        return self.connection.exec_driver_sql(query.replace("?", "%s"), values)


class PostgresAgentJournal(AgentJournal):
    body_sql = "CAST(body AS jsonb)"
    request_limit = 50
    session_limit = 5

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @contextmanager
    def transaction(
        self,
        scope: ProjectScope,
        *,
        write: bool = False,
    ) -> Iterator[JournalConnection]:
        with PostgresUnitOfWork(self.engine, scope, allow_job_submission=False) as uow:
            conn = uow.agent_connection()
            if not conn.exec_driver_sql(
                "SELECT to_regclass('fea_agent.sessions') IS NOT NULL"
            ).scalar_one():
                raise BackendError(
                    "AGENT_STORAGE_UNAVAILABLE", "Production Agent storage is unavailable"
                )
            conn.exec_driver_sql("SET LOCAL search_path TO fea_agent, pg_catalog")
            yield PostgresJournalConnection(conn)
            if write:
                uow.commit()

    def lock(self, db: JournalConnection, session: UUID) -> None:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?, 40411))", (str(session),))

    def admit_session(self, db: JournalConnection, scope: ProjectScope, request: UUID) -> None:
        values = self.scope(scope)
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?, 40412))", (":".join(values),))
        count, replay = db.execute(
            """SELECT count(*),coalesce(bool_or(request=?),false)
               FROM sessions WHERE tenant=? AND project=? AND owner=?""",
            (str(request), *values),
        ).fetchone()
        if count >= self.session_limit and not replay:
            raise BackendError("AGENT_SESSION_LIMIT", "Open an existing Production Agent session")
