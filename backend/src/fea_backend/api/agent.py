"""Local project sessions and read-only structural tool actions."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.agent.contracts import (
    AgentDecision,
    AgentEgressPolicy,
    AgentReceipt,
    AgentSession,
    AgentSessionCreate,
    AgentSessionPage,
    AgentTimeline,
    AgentTurn,
)
from fea_backend.application.agent.service import StructuralAgent
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}/agent", tags=["structural-agent"])
Identity = Annotated[AuthenticatedIdentity, Depends(current_identity)]
Cursor = Annotated[int, Query(ge=0, le=2**63 - 1)]


def service(request: Request, response: Response) -> StructuralAgent:
    agent = request.app.state.agent
    if not isinstance(agent, StructuralAgent):
        raise BackendError(
            "AGENT_UNAVAILABLE", "Agent conversations are unavailable for this installation"
        )
    response.headers["Cache-Control"] = "private, no-store"
    return agent


Agent = Annotated[StructuralAgent, Depends(service)]


@router.get("/egress")
def read_agent_egress(project_id: UUID, identity: Identity, agent: Agent) -> AgentEgressPolicy:
    return agent.egress(identity, project_id)


@router.post("/sessions", status_code=201)
def create_agent_session(
    project_id: UUID, body: AgentSessionCreate, identity: Identity, agent: Agent
) -> AgentSession:
    return agent.journal.create(agent.scope(identity, project_id), body.clientRequestId)


@router.get("/sessions")
def list_agent_sessions(
    project_id: UUID, identity: Identity, agent: Agent, before: Cursor = 2**63 - 1
) -> AgentSessionPage:
    return agent.journal.list(agent.scope(identity, project_id), before)


@router.get("/sessions/{session_id}")
def read_agent_session(
    project_id: UUID, session_id: UUID, identity: Identity, agent: Agent, after: Cursor = 0
) -> AgentTimeline:
    return agent.timeline(identity, project_id, session_id, after)


@router.post("/sessions/{session_id}/turns")
def send_agent_turn(
    project_id: UUID, session_id: UUID, body: AgentTurn, identity: Identity, agent: Agent
) -> AgentTimeline:
    return agent.send(identity, project_id, session_id, body)


@router.post("/sessions/{session_id}/decisions")
def reply_to_agent(
    project_id: UUID, session_id: UUID, body: AgentDecision, identity: Identity, agent: Agent
) -> AgentTimeline:
    return agent.send(identity, project_id, session_id, body.turn, body)


@router.post("/sessions/{session_id}/receipts")
def record_agent_receipt(
    project_id: UUID, session_id: UUID, body: AgentReceipt, identity: Identity, agent: Agent
) -> AgentTimeline:
    return agent.receipt(identity, project_id, session_id, body)
