"""Health, identity and version publication; no analysis runs inside HTTP handlers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fea_backend import __version__
from fea_backend.api.agent import router as agent_router
from fea_backend.api.analysis_plans import router as analysis_plan_router
from fea_backend.api.artifacts import router as artifact_router
from fea_backend.api.body_limit import RequestBodyLimit
from fea_backend.api.dependencies.security import current_identity
from fea_backend.api.direct_history import router as direct_history_router
from fea_backend.api.error_mapping import ErrorResponse, install_errors
from fea_backend.api.events import router as event_router
from fea_backend.api.histories import router as history_router
from fea_backend.api.jobs import router as job_router
from fea_backend.api.limits import RequestAdmission, StreamGate
from fea_backend.api.material_static import router as material_static_router
from fea_backend.api.meshing import router as mesh_router
from fea_backend.api.modal import router as modal_router
from fea_backend.api.models import router as model_router
from fea_backend.api.origin import OriginBoundary
from fea_backend.api.pdelta import router as pdelta_router
from fea_backend.api.preprocessing import router as preprocessing_router
from fea_backend.api.proposals import router as proposal_router
from fea_backend.api.results import router as result_router
from fea_backend.api.spectra import router as spectrum_router
from fea_backend.api.telemetry import RequestTelemetry
from fea_backend.api.tool_checks import router as tool_check_router
from fea_backend.api.unilateral import router as axial_router
from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.results import ResultService
from fea_backend.application.jobs.service import JobService
from fea_backend.application.models.meshing import RevisionMesher
from fea_backend.application.models.preprocessing import RevisionPreprocessor
from fea_backend.application.models.service import ModelService
from fea_backend.application.projects.service import ProjectService
from fea_backend.application.proposals.service import ProposalService
from fea_backend.application.result_queries.exports import ResultExports
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.application.security.service import AuthorizationService, IdentityProvider
from fea_backend.config import Settings
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.runtime import RuntimeReadiness
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.read_scope import ArtifactReadScope
from fea_backend.solvers.registry import production_registry
from fea_backend.telemetry import Metrics


def create_app(
    settings: Settings | None = None,
    *,
    identity_provider: IdentityProvider | None = None,
    authorization: AuthorizationService | None = None,
    model_service: ModelService | None = None,
    project_service: ProjectService | None = None,
    revision_preprocessor: RevisionPreprocessor | None = None,
    analysis_plan_service: AnalysisPlanService | None = None,
    artifact_service: ArtifactService | None = None,
    job_service: JobService | None = None,
    result_service: ResultService | None = None,
    result_queries: ResultQueries | None = None,
) -> FastAPI:
    config = settings if settings is not None else Settings()
    owned_engine = None
    free_tier_guard = None
    if config.database_url is not None and identity_provider is None:
        from fea_backend.infrastructure.db.engine import make_engine
        from fea_backend.infrastructure.identity.oidc import OIDCProvider
        from fea_backend.infrastructure.identity.store import (
            PostgresIdentityStore,
            TokenIdentityProvider,
        )

        owned_engine = make_engine(
            config.database_url.get_secret_value(),
            pool_size=1 if config.execution_mode == "vercel" else config.api_database_pool_size,
            max_overflow=0
            if config.execution_mode == "vercel"
            else config.api_database_max_overflow,
        )
        if config.execution_mode == "vercel":
            from fea_backend.infrastructure.db.free_tier import FreeTierGuard

            free_tier_guard = FreeTierGuard(owned_engine)
        store = PostgresIdentityStore(owned_engine)
        oidc = (
            OIDCProvider(
                config.identity_issuer, config.identity_audience, config.identity_jwks_url, store
            )
            if (config.identity_issuer and config.identity_audience and config.identity_jwks_url)
            else None
        )
        identity_provider = TokenIdentityProvider(
            store, allow_local=config.profile == "local", oidc=oidc
        )
        authorization = AuthorizationService(store)
        from fea_backend.infrastructure.db.project_directory import PostgresProjectDirectory
        from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
        from fea_backend.preprocessing.validation import ModelValidator

        model_service = ModelService(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
            ModelValidator(),
        )
        project_service = ProjectService(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
            PostgresProjectDirectory(owned_engine),
        )
        revision_preprocessor = RevisionPreprocessor(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
        )
        analysis_plan_service = AnalysisPlanService(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
            production_registry(
                config.effective_solver_allowlist, offline_receipt=config.execution_mode == "vercel"
            ),
            lambda tenant_id: ResourceLimits(
                wall_time_seconds=config.analysis_wall_time_seconds,
                memory_mib=config.analysis_memory_mib,
                max_dofs=config.analysis_max_dofs,
            ),
        )
        from fea_backend.infrastructure.artifacts.factory import artifact_store

        artifact_service = ArtifactService(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
            lambda: artifact_store(config, resource_guard=free_tier_guard),
            max_bytes=config.artifact_max_bytes,
        )

        assert analysis_plan_service is not None
        if config.execution_mode == "vercel" and config.cloud_analysis_enabled:
            from fea_backend.workers.cloud.policy import bounded_request

            analysis_plan_service.request_policy = bounded_request
        job_service = JobService(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
            analysis_plan_service,
            config.queue_policy,
        )
        if config.execution_mode == "vercel" and config.cloud_analysis_enabled:
            from fea_backend.workers.cloud.database import CloudUnitOfWork

            job_service.work = lambda scope: CloudUnitOfWork(owned_engine, scope)
        result_service = ResultService(
            authorization,
            lambda scope: PostgresUnitOfWork(
                owned_engine, scope, allow_job_submission=config.execution_mode != "vercel"
            ),
        )

    if result_service is not None and artifact_service is not None and result_queries is None:
        result_queries = ResultQueries(result_service, artifact_service)
    if analysis_plan_service is not None and artifact_service is not None:
        from fea_backend.application.analysis_plans.mesh_inputs import MeshInputs

        analysis_plan_service.mesh_inputs = MeshInputs(artifact_service)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.running = True
        try:
            yield
        finally:
            # Later infrastructure adapters register their own context managers here.
            app.state.running = False
            app.state.telemetry.emit()
            if owned_engine is not None:
                owned_engine.dispose()

    app = FastAPI(
        title="FEA Backend",
        version=__version__,
        lifespan=lifespan,
        responses={
            status: {"model": ErrorResponse}
            for status in (400, 401, 403, 404, 409, 412, 413, 416, 422, 428, 429, 500, 501, 503)
        },
    )
    app.state.settings = config
    app.state.free_tier_guard = free_tier_guard
    app.state.running = False
    app.state.identity_provider = identity_provider
    app.state.authorization = authorization
    app.state.models, app.state.projects = model_service, project_service
    app.state.agent = None
    hosted_agent = config.execution_mode == "vercel"
    local_agent = config.profile == "local" and not hosted_agent
    if authorization and model_service and (
        local_agent or (hosted_agent and owned_engine is not None and config.gemini_api_key)
    ):
        from fea_backend.application.agent.gemini import Gemini
        from fea_backend.application.agent.provider import RoutingProvider
        from fea_backend.application.agent.service import StructuralAgent
        from fea_backend.application.agent.store import AgentJournal

        if hosted_agent:
            from fea_backend.infrastructure.db.agent import PostgresAgentJournal

            assert owned_engine is not None
            journal: AgentJournal = PostgresAgentJournal(owned_engine)
        else:
            journal = AgentJournal(config.data_dir / "agent-sessions.sqlite3")
        gemini = Gemini(
            config.gemini_api_key.get_secret_value() if config.gemini_api_key else None,
            config.gemini_model,
        )
        app.state.agent = StructuralAgent(
            authorization, model_service, journal, RoutingProvider(gemini), hosted=hosted_agent,
            results=result_queries, jobs=job_service,
            project_egress=config.agent_project_egress,
        )
    app.state.proposals = ProposalService(model_service) if model_service is not None else None
    app.state.meshing = (
        RevisionMesher(revision_preprocessor, artifact_service)
        if revision_preprocessor is not None and artifact_service is not None
        else None
    )
    app.state.preprocessing = revision_preprocessor
    app.state.analysis_plans = analysis_plan_service
    app.state.artifacts = artifact_service
    app.state.jobs = job_service
    app.state.results, app.state.result_queries = result_service, result_queries
    app.state.result_exports = (
        ResultExports(job_service, result_service)
        if job_service is not None and result_service is not None
        else None
    )
    app.state.stream_gate = StreamGate(
        min(2, config.api_max_streams)
        if config.execution_mode == "vercel"
        else config.api_max_streams,
        min(1, config.api_streams_per_identity)
        if config.execution_mode == "vercel"
        else config.api_streams_per_identity,
    )
    app.include_router(model_router)
    app.include_router(tool_check_router)
    app.include_router(preprocessing_router)
    app.include_router(mesh_router)
    app.include_router(analysis_plan_router)
    app.include_router(job_router)
    from fea_backend.api.analysis_runs import router as run_router

    app.include_router(run_router)
    if config.execution_mode == "vercel":
        from fea_backend.api.cloud import login_router, model_recovery_router
        from fea_backend.api.cloud import router as cloud_router

        app.include_router(cloud_router)
        app.include_router(login_router)
        app.include_router(model_recovery_router)
    app.include_router(event_router)
    app.include_router(result_router)
    app.include_router(modal_router)
    app.include_router(spectrum_router)
    app.include_router(history_router)
    app.include_router(pdelta_router)
    app.include_router(axial_router)
    app.include_router(material_static_router)
    app.include_router(direct_history_router)
    app.include_router(artifact_router)
    app.include_router(proposal_router)
    app.include_router(agent_router)
    app.add_middleware(ArtifactReadScope)
    app.add_middleware(RequestBodyLimit, max_bytes=config.http_body_limit_bytes)
    app.add_middleware(OriginBoundary, allowed_origins=config.allowed_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.allowed_origins),
        allow_credentials=config.cookie_auth,
        max_age=3600,
        expose_headers=[
            "ETag",
            "Location",
            "Content-Range",
            "Accept-Ranges",
            "Content-Disposition",
            "X-Request-ID",
            "X-Content-SHA256",
        ],
        allow_methods=["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "X-CSRF-Token",
            "If-Match",
            "Idempotency-Key",
            "Last-Event-ID",
            "Range",
            "If-None-Match",
            "If-Range",
        ],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(config.allowed_hosts))
    app.add_middleware(RequestAdmission, maximum=config.effective_api_max_requests)
    install_errors(app)

    @app.get("/api/v1/auth/me")
    def me(
        identity: Annotated[AuthenticatedIdentity, Depends(current_identity)],
    ) -> dict[str, object]:
        return {
            "principal_id": str(identity.principal_id),
            "kind": identity.kind,
            "expires_at": identity.expires_at.isoformat(),
        }

    @app.get("/api/v1/projects/{project_id}/permissions")
    def permissions(
        project_id: UUID, identity: Annotated[AuthenticatedIdentity, Depends(current_identity)]
    ) -> dict[str, object]:
        if authorization is None:
            raise BackendError("IDENTITY_UNAVAILABLE", "Authorization service unavailable")
        principal, scope = authorization.require(identity, project_id, "model:read")
        return {
            "project_id": str(scope.project_id),
            "tenant_id": str(scope.tenant_id),
            "scopes": sorted(principal.scopes),
        }

    @app.get("/api/v1/health/live")
    def live() -> dict[str, str]:
        return {"status": "alive", "version": __version__}

    @app.get(
        "/api/v1/health/ready",
        response_model=RuntimeReadiness,
        responses={503: {"model": RuntimeReadiness}},
    )
    def ready() -> JSONResponse:
        from fea_backend.runtime.health import readiness

        report = readiness(
            config,
            owned_engine,
            analysis_plan_service.registry
            if analysis_plan_service
            else production_registry(
                config.effective_solver_allowlist, offline_receipt=config.execution_mode == "vercel"
            ),
        )
        return JSONResponse(status_code=200 if report["status"] == "ready" else 503, content=report)

    # FastAPI may retain lazy included routers in app.routes; use the public,
    # fully resolved contract instead of framework-private route traversal.
    app.state.telemetry = Metrics(tuple(app.openapi()["paths"]))
    app.add_middleware(RequestTelemetry, metrics=app.state.telemetry)
    return app
