"""Local pilot journal. Its transactions never span a model provider request."""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel

from fea_backend.application.agent.contracts import (
    AgentEvent,
    AgentSession,
    AgentSessionPage,
    AgentTimeline,
)
from fea_backend.application.agent.query_scope import QueryContext
from fea_backend.domain.contracts import ProjectScope
from fea_backend.errors import BackendError

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    cursor INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
    tenant TEXT NOT NULL, project TEXT NOT NULL, owner TEXT NOT NULL, request TEXT NOT NULL,
    UNIQUE(tenant, project, owner, request)
);
CREATE INDEX IF NOT EXISTS sessions_scope ON sessions(tenant, project, owner, cursor);
CREATE TABLE IF NOT EXISTS requests (
    session TEXT NOT NULL REFERENCES sessions(id), id TEXT NOT NULL, digest TEXT NOT NULL,
    turn TEXT, PRIMARY KEY(session, id), UNIQUE(session, turn)
);
CREATE TABLE IF NOT EXISTS events (
    cursor INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id),
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_session ON events(session, cursor);
"""


class JournalConnection(Protocol):
    def execute(self, query: str, values: tuple[Any, ...]) -> Any: ...


class AgentJournal:
    body_sql = "body"
    request_limit = 200

    @contextmanager
    def transaction(
        self,
        scope: ProjectScope,
        *,
        write: bool = False,
    ) -> Iterator[JournalConnection]:
        with self.connect(write=write) as db:
            yield db

    def lock(self, db: JournalConnection, session: UUID) -> None:
        """SQLite already locks writes when the transaction begins."""

    def admit_session(self, db: JournalConnection, scope: ProjectScope, request: UUID) -> None:
        """SQLite sessions are bounded per conversation."""

    def has_reply(self, db: JournalConnection, session: UUID, action: UUID) -> bool:
        row = db.execute(
            f"SELECT 1 FROM events WHERE session=? AND {self.body_sql} ->> 'replyTo'=?",
            (str(session), str(action)),
        ).fetchone()
        return row is not None

    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        db = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, timeout=3, isolation_level=None)
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except (sqlite3.Error, OSError):
            raise BackendError(
                "AGENT_STORAGE_UNAVAILABLE", "Local agent journal is unavailable"
            ) from None
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def scope(scope: ProjectScope) -> tuple[str, str, str]:
        return str(scope.tenant_id), str(scope.project_id), str(scope.principal_id)

    def create(self, scope: ProjectScope, request: UUID) -> AgentSession:
        with self.transaction(scope, write=True) as db:
            self.admit_session(db, scope, request)
            values = (*self.scope(scope), str(request))
            db.execute(
                """INSERT INTO sessions(id,tenant,project,owner,request)
                   VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                (str(uuid4()), *values),
            )
            row = db.execute(
                """SELECT id,cursor FROM sessions
                   WHERE tenant=? AND project=? AND owner=? AND request=?""",
                values,
            ).fetchone()
            return AgentSession(sessionId=UUID(row[0]), cursor=row[1])

    def list(self, scope: ProjectScope, before: int) -> AgentSessionPage:
        with self.transaction(scope) as db:
            rows = db.execute(
                """SELECT id,cursor FROM sessions WHERE tenant=? AND project=? AND owner=?
                   AND cursor<? ORDER BY cursor DESC LIMIT 26""",
                (*self.scope(scope), before),
            ).fetchall()
        items = tuple(AgentSession(sessionId=UUID(row[0]), cursor=row[1]) for row in rows[:25])
        return AgentSessionPage(
            items=items, nextCursor=items[-1].cursor if len(rows) > 25 else None
        )

    def require(self, db: JournalConnection, scope: ProjectScope, session: UUID) -> None:
        if not db.execute(
            "SELECT 1 FROM sessions WHERE tenant=? AND project=? AND owner=? AND id=?",
            (*self.scope(scope), str(session)),
        ).fetchone():
            raise BackendError("RESOURCE_NOT_FOUND", "Agent session is unavailable")

    def timeline(
        self,
        scope: ProjectScope,
        session: UUID,
        after: int,
        *,
        turn: UUID | None = None,
        receipt: UUID | None = None,
    ) -> AgentTimeline:
        with self.transaction(scope) as db:
            self.require(db, scope, session)
            query = "SELECT cursor,body FROM events WHERE session=? AND cursor>?"
            params: list[str | int] = [str(session), after]
            if turn:
                query += (
                    f" AND {self.body_sql} ->> 'turnId'=? AND {self.body_sql} ->> 'kind'<>'receipt'"
                )
                params.append(str(turn))
            if receipt:
                query += f" AND {self.body_sql} ->> 'clientRequestId'=?"
                params.append(str(receipt))
            rows = db.execute(query + " ORDER BY cursor LIMIT 21", tuple(params)).fetchall()
        events = tuple(
            AgentEvent.model_validate({**json.loads(body), "cursor": cursor})
            for cursor, body in rows[:20]
        )
        return AgentTimeline(
            sessionId=session,
            cursor=events[-1].cursor if events else after,
            events=events,
            hasMore=len(rows) > 20,
        )

    @staticmethod
    def append(db: JournalConnection, session: UUID, event: AgentEvent) -> None:
        body = event.model_dump(mode="json")
        if event.queryContext is not None:
            body["queryContext"] = event.queryContext.model_dump(mode="json")
        db.execute(
            "INSERT INTO events(session,body) VALUES(?,?)",
            (str(session), json.dumps(body, ensure_ascii=False, separators=(",", ":"))),
        )

    def latest_query(self, db: JournalConnection, session: UUID) -> QueryContext | None:
        answer = self.body_sql.replace("body", "answer.body")
        message = self.body_sql.replace("body", "message.body")
        row = db.execute(
            f"""SELECT {answer} ->> 'queryContext'
                FROM events AS answer JOIN events AS message
                  ON message.session=answer.session
                 AND {message} ->> 'kind'='message'
                 AND {message} ->> 'turnId'={answer} ->> 'turnId'
                WHERE answer.session=? AND {answer} ->> 'queryContext' IS NOT NULL
                ORDER BY message.cursor DESC LIMIT 1""",
            (str(session),),
        ).fetchone()
        return QueryContext.model_validate_json(row[0]) if row else None

    def action(self, db: JournalConnection, session: UUID, action: UUID, kind: str) -> AgentEvent:
        row = db.execute(
            f"""SELECT body FROM events WHERE session=? AND {self.body_sql} ->> 'actionId'=?
               AND {self.body_sql} ->> 'kind'=?""",
            (str(session), str(action), kind),
        ).fetchone()
        if row is None:
            raise BackendError("RESOURCE_NOT_FOUND", "Agent action is unavailable")
        return AgentEvent.model_validate_json(row[0])

    def message(self, db: JournalConnection, session: UUID, turn: UUID) -> AgentEvent:
        row = db.execute(
            f"""SELECT body FROM events WHERE session=? AND {self.body_sql} ->> 'turnId'=?
               AND {self.body_sql} ->> 'kind'='message'""",
            (str(session), str(turn)),
        ).fetchone()
        if row is None:
            raise BackendError("RESOURCE_NOT_FOUND", "Original Agent message is unavailable")
        return AgentEvent.model_validate_json(row[0])

    def latest_frames(self, db: JournalConnection, session: UUID) -> AgentEvent | None:
        row = db.execute(
            f"""SELECT body FROM events WHERE session=? AND {self.body_sql} ->> 'kind'='frames'
               AND {self.body_sql} ->> 'frames'<>'[]' ORDER BY cursor DESC LIMIT 1""",
            (str(session),),
        ).fetchone()
        return AgentEvent.model_validate_json(row[0]) if row else None

    def reserve(
        self,
        db: JournalConnection,
        session: UUID,
        request: UUID,
        body: BaseModel,
        *,
        turn: UUID | None = None,
    ) -> bool:
        digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
        rows = db.execute(
            "SELECT id,digest FROM requests WHERE session=? AND (id=? OR turn=?)",
            (str(session), str(request), str(turn) if turn else None),
        ).fetchall()
        if rows:
            if len(rows) == 1 and rows[0] == (str(request), digest):
                return False
            raise BackendError(
                "IDEMPOTENCY_CONFLICT", "This Agent request key already has different input"
            )
        if (
            db.execute("SELECT count(*) FROM requests WHERE session=?", (str(session),)).fetchone()[
                0
            ]
            >= self.request_limit
        ):
            raise BackendError("AGENT_SESSION_LIMIT", "Start a new Agent session to continue")
        db.execute(
            "INSERT INTO requests VALUES(?,?,?,?)",
            (str(session), str(request), digest, str(turn) if turn else None),
        )
        return True
