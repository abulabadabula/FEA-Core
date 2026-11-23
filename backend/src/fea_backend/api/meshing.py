"""Bounded explicit revision mesh validation and private input-artifact publication."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from fea_backend.api.jobs import Identity
from fea_backend.application.models.meshing import RevisionMesher
from fea_backend.domain.mesh import (
    MESH_PROFILES,
    MeshBuildResult,
    MeshCapabilities,
    MeshSettings,
    PublishedMesh,
)
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1/projects/{project_id}/revisions/{revision_id}")


def meshing(request: Request) -> RevisionMesher:
    service = request.app.state.meshing
    if not isinstance(service, RevisionMesher):
        raise BackendError("DATABASE_UNAVAILABLE", "Revision mesher is not configured")
    return service


Service = Annotated[RevisionMesher, Depends(meshing)]


def bounded_settings(settings: MeshSettings, request: Request) -> MeshSettings:
    if request.app.state.settings.execution_mode != "vercel":
        return settings
    from fea_backend.workers.cloud.policy import MAX_ELEMENTS, MAX_NODES

    return settings.model_copy(
        update={
            "max_nodes": min(settings.max_nodes, MAX_NODES),
            "max_elements": min(settings.max_elements, MAX_ELEMENTS),
        }
    )


@router.post("/mesh-validation", response_model=MeshBuildResult)
def validate_mesh(
    request: Request,
    project_id: UUID,
    revision_id: UUID,
    settings: MeshSettings,
    identity: Identity,
    service: Service,
) -> JSONResponse:
    value = service.validate(identity, project_id, revision_id, bounded_settings(settings, request))
    return JSONResponse(
        value.model_dump(mode="json"),
        status_code=200,
        headers={"Cache-Control": "private, no-store"},
    )


@router.post("/meshes", status_code=201)
def publish_mesh(
    request: Request,
    project_id: UUID,
    revision_id: UUID,
    settings: MeshSettings,
    identity: Identity,
    service: Service,
    response: Response,
) -> PublishedMesh:
    response.headers["Cache-Control"] = "private, no-store"
    return service.publish(identity, project_id, revision_id, bounded_settings(settings, request))


@router.get("/mesh-capabilities")
def mesh_capabilities(
    project_id: UUID, revision_id: UUID, identity: Identity, service: Service, response: Response
) -> MeshCapabilities:
    response.headers["Cache-Control"] = "private, no-store"
    service.preprocessing._load(identity, project_id, revision_id)
    from fea_backend.preprocessing.meshing import implementation_hash

    return MeshCapabilities(implementation_hash=implementation_hash(), profiles=MESH_PROFILES)
