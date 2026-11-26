"""Load one authorized persisted revision, release transaction, then build a preview."""

import json
from collections.abc import Callable
from uuid import UUID

from fea_backend.application.analysis_plans.mesh_inputs import MeshInputs
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.projects.service import WorkFactory
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.compilation import CompileSettings
from fea_backend.domain.contracts import AnalysisPlan, PlanInput, PlanPreview, SolverCapabilities
from fea_backend.domain.mesh import AnalysisMesh
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.publication import RevisionDetail
from fea_backend.domain.queries import FrozenPlan
from fea_backend.domain.results import PostprocessSettings
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.solvers.registry import SolverRegistry


class AnalysisPlanService:
    def __init__(
        self,
        authorization: AuthorizationService,
        work: WorkFactory,
        registry: SolverRegistry,
        limits: Callable[[UUID], ResourceLimits],
        artifacts: ArtifactService | None = None,
        request_policy: Callable[[CanonicalModel, PlanInput], PlanInput] | None = None,
    ) -> None:
        self.authorization, self.work = authorization, work
        self.registry, self.limits = registry, limits
        self.mesh_inputs = MeshInputs(artifacts) if artifacts is not None else None
        self.request_policy = request_policy

    def require_mesh_available(
        self, identity: AuthenticatedIdentity, project_id: UUID, plan: "AnalysisPlan"
    ) -> None:
        if plan.execution is not None and plan.execution.mesh is not None:
            if self.mesh_inputs is None:
                raise BackendError("MESH_SERVICE_UNAVAILABLE", "Mesh inputs are not configured")
            self.mesh_inputs.available(identity, project_id, plan)

    def create(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        request: PlanInput,
    ) -> FrozenPlan:
        if request.settings.postprocessing is None and request.analysis.kind != "modal":
            request = request.model_copy(
                update={
                    "settings": request.settings.model_copy(
                        update={"postprocessing": PostprocessSettings()}
                    )
                }
            )
        preview = self.preview(identity, project_id, revision_id, request)
        if preview.plan is None:
            raise BackendError(
                preview.code,
                "No verified plan is available for this revision",
                issues=preview.issues,
            )
        scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        self.authorization.revalidate(identity, project_id, "model:read")
        self.require_mesh_available(identity, project_id, preview.plan)
        with self.work(scope) as uow:
            result = uow.plans.persist(preview.plan)
            uow.commit()
            return result

    def get(self, identity: AuthenticatedIdentity, project_id: UUID, plan_id: UUID) -> FrozenPlan:
        scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        self.authorization.revalidate(identity, project_id, "model:read")
        with self.work(scope) as uow:
            return uow.plans.record(plan_id)

    def capabilities(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
    ) -> tuple[SolverCapabilities, ...]:
        self.authorization.require(identity, project_id, "analysis:submit")
        return tuple(a.capabilities for a in self.registry.available())

    def preview(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        request: PlanInput,
    ) -> PlanPreview:
        _, scope = self.authorization.require(identity, project_id, "analysis:submit")
        self.authorization.require(identity, project_id, "model:read")
        with self.work(scope) as uow:
            snapshot = uow.revisions.get(scope, revision_id)
        model = load_canonical(json.loads(snapshot.canonical_json)["model"])
        return self.preview_model(
            identity, project_id, revision_id, snapshot.content_hash, model, request
        )

    def create_many(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision: RevisionDetail,
        requests: tuple[PlanInput, ...],
    ) -> tuple[FrozenPlan, ...]:
        """Validate every selected case before persisting the bounded set together."""
        if not 1 <= len(requests) <= 5:
            raise BackendError("PLAN_REQUEST_INVALID", "Select 1 to 5 independent cases")
        previews = []
        planner = Planner(self.registry, cache_compilation=True)
        mesh_cache: dict[
            tuple[UUID, str], tuple[AnalysisMesh, CanonicalModel, FrozenMeshBinding]
        ] = {}
        for request in requests:
            if request.analysis.kind == "linear_static" and request.settings.postprocessing is None:
                request = request.model_copy(
                    update={
                        "settings": request.settings.model_copy(
                            update={"postprocessing": PostprocessSettings()}
                        )
                    }
                )
            preview = self.preview_model(
                identity,
                project_id,
                revision.metadata.revision_id,
                revision.metadata.content_hash,
                revision.canonical_model,
                request,
                planner=planner,
                mesh_cache=mesh_cache,
            )
            if preview.plan is None:
                raise BackendError(
                    preview.code, "No verified plan is available", issues=preview.issues
                )
            previews.append(preview.plan)
        scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
        self.authorization.revalidate(identity, project_id, "model:read")
        with self.work(scope) as uow:
            plans = tuple(uow.plans.persist(plan) for plan in previews)
            uow.commit()
            return plans

    def preview_model(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        revision_hash: str,
        model: CanonicalModel,
        request: PlanInput,
        *,
        planner: Planner | None = None,
        mesh_cache: dict[tuple[UUID, str], tuple[AnalysisMesh, CanonicalModel, FrozenMeshBinding]]
        | None = None,
    ) -> PlanPreview:
        _, scope = self.authorization.require(identity, project_id, "analysis:submit")
        self.authorization.require(identity, project_id, "model:read")
        if self.request_policy is not None:
            request = self.request_policy(model, request)
        binding = None
        if request.settings.mesh is not None:
            if self.mesh_inputs is None:
                raise BackendError("MESH_SERVICE_UNAVAILABLE", "Mesh inputs are not configured")
            mesh_key = (request.settings.mesh.artifact_id, request.settings.mesh.mesh_hash)
            loaded = mesh_cache.get(mesh_key) if mesh_cache is not None else None
            if loaded is None:
                loaded = self.mesh_inputs.load(
                    identity, project_id, revision_id, revision_hash, model, request.settings.mesh
                )
                if mesh_cache is not None:
                    mesh_cache[mesh_key] = loaded
            mesh, model, binding = loaded
            requested_compiler = request.settings.compiler
            if requested_compiler.model_copy(update=dict(prescribed_displacements=())) not in (
                CompileSettings(),
                mesh.compiler_settings,
            ):
                raise BackendError("MESH_COMPILER_CONFLICT", "Selected mesh owns compiler settings")
            request = request.model_copy(
                update=dict(
                    settings=request.settings.model_copy(
                        update=dict(
                            compiler=mesh.compiler_settings.model_copy(
                                update=dict(
                                    prescribed_displacements=requested_compiler.prescribed_displacements
                                )
                            )
                        )
                    )
                )
            )
        if self.request_policy is not None:
            request = self.request_policy(model, request)
        return (planner or Planner(self.registry)).preview(
            model,
            revision_id,
            revision_hash,
            request,
            self.limits(scope.tenant_id),
            mesh_binding=binding,
        )
