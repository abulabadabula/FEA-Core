"""M06 HTTP adapter. Services own authorization, normalization and transactions."""

from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import Field

from fea_backend.api.dependencies.security import current_identity
from fea_backend.application.models.service import ModelService, etag
from fea_backend.application.projects.service import ProjectService
from fea_backend.domain.compilation import CompileSettings, PrescribedDisplacement
from fea_backend.domain.mesh import MeshSettings, PublishedMesh
from fea_backend.domain.mesh_binding import MeshSelection
from fea_backend.domain.modal import ModalInput
from fea_backend.domain.models import Contract, Issue
from fea_backend.domain.persistence import Branch, Project, StoredModel
from fea_backend.domain.publication import (
    CreatedModel,
    ProjectPage,
    Publication,
    RevisionComparison,
    RevisionDetail,
    RevisionPage,
    SavedDraft,
    SavedSnapshot,
)
from fea_backend.domain.queries import FrozenPlan
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

router = APIRouter(prefix="/api/v1")
Identity = Annotated[AuthenticatedIdentity, Depends(current_identity)]
Match = Annotated[str | None, Header(alias="If-Match")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class ProjectInput(Contract):
    tenant_id: UUID
    name: str = Field(min_length=1, max_length=200)
    project_id: UUID | None = None


class NameInput(Contract):
    name: str = Field(min_length=1, max_length=200)


class ModelInput(NameInput):
    dimension: Literal[2, 3]


class BranchInput(NameInput):
    base_revision_id: UUID | None = None


class SourceInput(Contract):
    source_profile: str = Field(min_length=1, max_length=100)
    # A string preserves exact source whitespace/number spelling, unlike a parsed JSON field.
    source_document: str = Field(max_length=10_485_760)
    base_revision_id: UUID | None

    def source(self) -> bytes:
        try:
            return self.source_document.encode("utf-8")
        except UnicodeError:
            raise BackendError("SOURCE_JSON_INVALID", "UTF-8 source required") from None


class PublishInput(SourceInput):
    draft_id: UUID
    draft_etag: str


class HeadInput(Contract):
    revision_id: UUID
    base_revision_id: UUID | None


class PreparationInput(SourceInput):
    case_ids: tuple[str, ...] = Field(min_length=0, max_length=5)
    modal: ModalInput | None = None
    engine: str = Field(default="", max_length=200)
    prescribed: tuple[PrescribedDisplacement, ...] = Field(default=(), max_length=6000)


class PreparedAnalysis(Contract):
    snapshot: SavedSnapshot
    plans: tuple[FrozenPlan, ...] = ()
    mesh: PublishedMesh | None = None
    error_code: str | None = None
    trace_id: str | None = None
    issues: tuple[Issue, ...] = ()
    timings_ms: dict[str, float]


def models(request: Request) -> ModelService:
    service = request.app.state.models
    if not isinstance(service, ModelService):
        raise BackendError("DATABASE_UNAVAILABLE", "Model service is not configured")
    return service


def projects(request: Request) -> ProjectService:
    service = request.app.state.projects
    if not isinstance(service, ProjectService):
        raise BackendError("DATABASE_UNAVAILABLE", "Project service is not configured")
    return service


Models = Annotated[ModelService, Depends(models)]
Projects = Annotated[ProjectService, Depends(projects)]


@router.post("/projects", status_code=201)
def create_project(body: ProjectInput, identity: Identity, service: Projects) -> Project:
    return service.create(identity, body.tenant_id, body.name, body.project_id)


@router.get("/projects")
def list_projects(
    identity: Identity, service: Projects, tenant_id: UUID, limit: Limit = 25, offset: Offset = 0
) -> ProjectPage:
    return service.list(identity, tenant_id, limit, offset)


@router.get("/projects/{project_id}")
def get_project(project_id: UUID, identity: Identity, service: Projects) -> Project:
    return service.get(identity, project_id)


@router.patch("/projects/{project_id}")
def rename_project(
    project_id: UUID, body: NameInput, identity: Identity, service: Projects
) -> Project:
    return service.rename(identity, project_id, body.name)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: UUID, identity: Identity, service: Projects) -> Response:
    service.delete(identity, project_id)
    return Response(status_code=204)


@router.post("/projects/{project_id}/models", status_code=201)
def create_model(
    project_id: UUID, body: ModelInput, identity: Identity, service: Models, response: Response
) -> CreatedModel:
    result = service.create(identity, project_id, body.name, body.dimension)
    response.headers["ETag"] = result.etag
    return result


@router.get("/projects/{project_id}/models")
def list_models(
    project_id: UUID, identity: Identity, service: Models, limit: Limit = 25, offset: Offset = 0
) -> tuple[StoredModel, ...]:
    return service.list(identity, project_id, limit, offset)


@router.get("/projects/{project_id}/models/{model_id}")
def get_model(project_id: UUID, model_id: UUID, identity: Identity, service: Models) -> StoredModel:
    return service.get(identity, project_id, model_id)


@router.patch("/projects/{project_id}/models/{model_id}")
def rename_model(
    project_id: UUID, model_id: UUID, body: NameInput, identity: Identity, service: Models
) -> StoredModel:
    return service.rename(identity, project_id, model_id, body.name)


@router.delete("/projects/{project_id}/models/{model_id}", status_code=204)
def delete_model(project_id: UUID, model_id: UUID, identity: Identity, service: Models) -> Response:
    service.delete(identity, project_id, model_id)
    return Response(status_code=204)


@router.get("/projects/{project_id}/models/{model_id}/branches")
def list_branches(
    project_id: UUID, model_id: UUID, identity: Identity, service: Models
) -> tuple[Branch, ...]:
    return service.branches(identity, project_id, model_id)


@router.post("/projects/{project_id}/models/{model_id}/branches", status_code=201)
def create_branch(
    project_id: UUID,
    model_id: UUID,
    body: BranchInput,
    identity: Identity,
    service: Models,
    response: Response,
) -> Branch:
    result = service.create_branch(identity, project_id, model_id, body.name, body.base_revision_id)
    response.headers["ETag"] = etag("branch", result.branch_id, result.version)
    return result


@router.put("/projects/{project_id}/branches/{branch_id}/head")
def update_head(
    project_id: UUID,
    branch_id: UUID,
    body: HeadInput,
    identity: Identity,
    service: Models,
    response: Response,
    if_match: Match = None,
) -> Branch:
    result = service.update_head(
        identity, project_id, branch_id, body.revision_id, body.base_revision_id, if_match
    )
    response.headers["ETag"] = etag("branch", result.branch_id, result.version)
    return result


@router.post("/projects/{project_id}/branches/{branch_id}/drafts", status_code=201)
def create_draft(
    project_id: UUID,
    branch_id: UUID,
    body: SourceInput,
    identity: Identity,
    service: Models,
    response: Response,
) -> SavedDraft:
    result = service.save_draft(
        identity, project_id, branch_id, body.source(), body.source_profile, body.base_revision_id
    )
    response.headers["ETag"] = result.etag
    return result


@router.get("/projects/{project_id}/drafts/{draft_id}")
def get_draft(
    project_id: UUID, draft_id: UUID, identity: Identity, service: Models, response: Response
) -> SavedDraft:
    result = service.get_draft(identity, project_id, draft_id)
    response.headers["ETag"] = result.etag
    return result


@router.put("/projects/{project_id}/branches/{branch_id}/drafts/{draft_id}")
def save_draft(
    project_id: UUID,
    branch_id: UUID,
    draft_id: UUID,
    body: SourceInput,
    identity: Identity,
    service: Models,
    response: Response,
    if_match: Match = None,
) -> SavedDraft:
    result = service.save_draft(
        identity,
        project_id,
        branch_id,
        body.source(),
        body.source_profile,
        body.base_revision_id,
        draft_id=draft_id,
        if_match=if_match,
    )
    response.headers["ETag"] = result.etag
    return result


@router.post("/projects/{project_id}/branches/{branch_id}/revisions", status_code=201)
def publish(
    project_id: UUID,
    branch_id: UUID,
    body: PublishInput,
    identity: Identity,
    service: Models,
    response: Response,
    if_match: Match = None,
) -> Publication:
    result = service.publish(
        identity,
        project_id,
        branch_id,
        body.draft_id,
        body.source(),
        body.source_profile,
        body.base_revision_id,
        if_match=if_match,
        draft_etag=body.draft_etag,
    )
    response.headers["ETag"] = result.etag
    return result


@router.get("/projects/{project_id}/revisions/{revision_id}")
def get_revision(
    project_id: UUID, revision_id: UUID, identity: Identity, service: Models
) -> RevisionDetail:
    return service.get_revision(identity, project_id, revision_id)


@router.post("/projects/{project_id}/branches/{branch_id}/snapshots")
def save_snapshot(
    project_id: UUID,
    branch_id: UUID,
    body: SourceInput,
    identity: Identity,
    service: Models,
    response: Response,
    if_match: Match = None,
) -> SavedSnapshot:
    result = service.save_snapshot(
        identity,
        project_id,
        branch_id,
        body.source(),
        body.source_profile,
        body.base_revision_id,
        if_match=if_match,
    )
    response.headers["ETag"] = result.binding.etag
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post("/projects/{project_id}/branches/{branch_id}/analysis-preparation")
def prepare_analysis(
    project_id: UUID,
    branch_id: UUID,
    body: PreparationInput,
    request: Request,
    identity: Identity,
    service: Models,
    response: Response,
    if_match: Match = None,
) -> PreparedAnalysis:
    """Prepare input and all selected cases. Never submits or allocates computation."""
    from fea_backend.api.analysis_plans import plan_service
    from fea_backend.api.meshing import bounded_settings, meshing
    from fea_backend.application.analysis_plans.modal_request import modal_request
    from fea_backend.application.analysis_plans.static_request import static_request

    selected_ids = (*body.case_ids, *((body.modal.case_id,) if body.modal else ()))
    if not 1 <= len(selected_ids) <= 5 or len(set(selected_ids)) != len(selected_ids):
        raise BackendError("PLAN_REQUEST_INVALID", "Select 1-5 distinct static/modal tasks")
    planner = plan_service(request)
    planner.authorization.require(identity, project_id, "analysis:submit")
    start = perf_counter()
    snapshot = service.save_snapshot(
        identity,
        project_id,
        branch_id,
        body.source(),
        body.source_profile,
        body.base_revision_id,
        if_match=if_match,
    )
    timings = {"snapshot": (perf_counter() - start) * 1000}
    mesh = None
    try:
        model = snapshot.revision.canonical_model
        capabilities = tuple(a.capabilities for a in planner.registry.available())
        inputs = [
            static_request(model, capabilities, case_id, body.engine, body.prescribed)
            for case_id in body.case_ids
        ]
        if body.modal is not None:
            if model.metadata.get("modal_analysis") != body.modal.model_dump(mode="json"):
                raise BackendError(
                    "PLAN_INPUT_BINDING_INVALID", "Modal settings differ from saved input"
                )
            inputs.append(
                modal_request(model, capabilities, body.modal, "" if body.case_ids else body.engine)
            )
        if planner.request_policy is not None:
            for value in inputs:
                planner.request_policy(model, value)
        settings = model.metadata.get("mesh_settings")
        openings = any(e.kind == "surface" and e.openings for e in model.elements)
        if settings is not None or openings:
            if settings is None:
                raise BackendError("MESH_SETTINGS_REQUIRED", "Define mesh settings for openings")
            start = perf_counter()
            mesh = meshing(request).publish(
                identity,
                project_id,
                snapshot.revision.metadata.revision_id,
                bounded_settings(MeshSettings.model_validate(settings), request),
            )
            timings["mesh"] = (perf_counter() - start) * 1000
        start = perf_counter()
        requests = []
        for value in inputs:
            if mesh is not None:
                value = value.model_copy(
                    update={
                        "settings": value.settings.model_copy(
                            update={
                                "mesh": MeshSelection(
                                    artifact_id=mesh.artifact.artifact_id, mesh_hash=mesh.mesh_hash
                                ),
                                "compiler": value.settings.compiler
                                if value.analysis.kind == "modal"
                                else CompileSettings(prescribed_displacements=body.prescribed),
                            }
                        )
                    }
                )
            requests.append(value)
        plans = planner.create_many(identity, project_id, snapshot.revision, tuple(requests))
        timings["plans"] = (perf_counter() - start) * 1000
        result = PreparedAnalysis(snapshot=snapshot, plans=plans, mesh=mesh, timings_ms=timings)
    except BackendError as exc:
        # The model save succeeded even if a solver/mesh check failed. Return that
        # acknowledgement so edits never lose their current branch binding.
        result = PreparedAnalysis(
            snapshot=snapshot,
            mesh=mesh,
            error_code=exc.code,
            issues=exc.issues[:32],
            trace_id=getattr(request.state, "trace_id", None),
            timings_ms=timings,
        )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["ETag"] = snapshot.binding.etag
    return result


@router.get("/projects/{project_id}/models/{model_id}/revisions")
def history(
    project_id: UUID,
    model_id: UUID,
    identity: Identity,
    service: Models,
    limit: Limit = 25,
    before: UUID | None = None,
) -> RevisionPage:
    return service.history(identity, project_id, model_id, limit, before)


@router.get("/projects/{project_id}/revision-comparison")
def compare(
    project_id: UUID, left: UUID, right: UUID, identity: Identity, service: Models
) -> RevisionComparison:
    return service.compare(identity, project_id, left, right)
