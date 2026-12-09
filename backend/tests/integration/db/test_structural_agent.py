from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from fea_backend.application.agent.contracts import AgentEvent, AgentSessionCreate
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.agent import PostgresAgentJournal

pytestmark = pytest.mark.postgres


def test_hosted_agent_uses_durable_private_journal(
    admin_engine, app_url, app_engine, scopes, make_graph
):
    owner, other_project, other_tenant = scopes
    for scope in scopes:
        make_graph(scope)
    journal = PostgresAgentJournal(app_engine)
    request = uuid4()
    with pytest.raises(BackendError) as unavailable:
        journal.create(owner, request)
    assert unavailable.value.code == "AGENT_STORAGE_UNAVAILABLE"

    role = make_url(app_url).username
    script = Path(__file__).resolve().parents[3] / "deploy" / "structural-agent.sql"
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(
            text("SELECT set_config('fea.agent_runtime_role', :role, false)"), {"role": role}
        )
        db.connection.driver_connection.execute(script.read_text(encoding="utf-8"))

    session = journal.create(owner, request)
    assert journal.create(owner, request) == session
    assert not journal.list(other_project, 2**63 - 1).items

    def write_with_same_id() -> bool:
        with journal.transaction(owner, write=True) as db:
            journal.require(db, owner, session.sessionId)
            journal.lock(db, session.sessionId)
            body = AgentSessionCreate(clientRequestId=request)
            if not journal.reserve(db, session.sessionId, request, body, turn=request):
                return False
            journal.append(
                db,
                session.sessionId,
                AgentEvent(cursor=0, turnId=request, kind="answer", text="Local fixture"),
            )
            return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: write_with_same_id(), range(2)))
    assert sorted(outcomes) == [False, True]

    reopened = PostgresAgentJournal(app_engine)
    page = reopened.timeline(owner, session.sessionId, 0, turn=request)
    assert len(page.events) == 1 and page.events[0].text == "Local fixture"
    assert not reopened.timeline(owner, session.sessionId, page.cursor).events
    for scope in (other_project, other_tenant):
        with reopened.transaction(scope) as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM events WHERE session=?", (str(session.sessionId),)
                ).fetchone()[0]
                == 0
            )
        with pytest.raises(BackendError) as denied:
            reopened.timeline(scope, session.sessionId, 0)
        assert denied.value.code == "RESOURCE_NOT_FOUND"
