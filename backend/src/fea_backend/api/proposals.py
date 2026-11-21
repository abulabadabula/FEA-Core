"""Typed proposal review/apply; no arbitrary patch, code execution or automatic solve."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.proposals.service import ProposalService
from fea_backend.domain.proposals import ModelCommandCapabilities, ModelProposal, ProposalRequest
from fea_backend.domain.publication import Publication
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}")
Identity = Annotated[AuthenticatedIdentity, Depends(current_identity)]


def proposals(request: Request) -> ProposalService:
    value = request.app.state.proposals
    if not isinstance(value, ProposalService):
        raise BackendError("DATABASE_UNAVAILABLE", "Proposal service is not configured")
    return value


Proposals = Annotated[ProposalService, Depends(proposals)]


@router.get("/model-command-capabilities")
def capabilities(
    project_id: UUID, identity: Identity, service: Proposals, response: Response
) -> ModelCommandCapabilities:
    service.require_available(identity, project_id)
    response.headers["Cache-Control"] = "private, no-store"
    return ModelCommandCapabilities()


@router.post("/branches/{branch_id}/model-proposals", status_code=201)
def create_proposal(
    project_id: UUID,
    branch_id: UUID,
    body: ProposalRequest,
    identity: Identity,
    service: Proposals,
    response: Response,
) -> ModelProposal:
    response.headers["Cache-Control"] = "private, no-store"
    return service.create(identity, project_id, branch_id, body)


@router.get("/model-proposals/{proposal_id}")
def get_proposal(
    project_id: UUID, proposal_id: UUID, identity: Identity, service: Proposals, response: Response
) -> ModelProposal:
    response.headers["Cache-Control"] = "private, no-store"
    return service.get(identity, project_id, proposal_id)


@router.post("/model-proposals/{proposal_id}/apply")
def apply_proposal(
    project_id: UUID,
    proposal_id: UUID,
    identity: Identity,
    service: Proposals,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
    key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200)] = "",
) -> Publication:
    result = service.apply(identity, project_id, proposal_id, if_match, key)
    response.headers["ETag"] = result.etag
    response.headers["Cache-Control"] = "private, no-store"
    return result
