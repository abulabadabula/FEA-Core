"""Authorization + immutable revision loading; pure checks run after the DB transaction."""

import json
from uuid import UUID

from fea_backend.application.projects.service import WorkFactory
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.compilation import CompileRequest, CompileSettings, ValidationReport
from fea_backend.domain.connections import (
    ConnectionCheckRequest,
    ConnectionCheckResult,
    ConnectionCheckSettings,
)
from fea_backend.domain.contracts import CompilationResult
from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.connections import inspect_connections
from fea_backend.preprocessing.validation import ModelValidator


class RevisionPreprocessor:
    def __init__(self, authorization: AuthorizationService, work: WorkFactory) -> None:
        self.authorization, self.work = authorization, work

    def _load(
        self, identity: AuthenticatedIdentity, project_id: UUID, revision_id: UUID
    ) -> tuple[CanonicalModel, str]:
        _, scope = self.authorization.require(identity, project_id, "model:read")
        with self.work(scope) as uow:
            snapshot = uow.revisions.get(scope, revision_id)
        return load_canonical(json.loads(snapshot.canonical_json)["model"]), snapshot.content_hash

    def validate(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        settings: CompileSettings | None = None,
    ) -> ValidationReport:
        model, _ = self._load(identity, project_id, revision_id)
        return ModelValidator().report(model, settings)

    def compile(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        settings: CompileSettings | None = None,
    ) -> CompilationResult:
        model, revision_hash = self._load(identity, project_id, revision_id)
        return compile_model(
            model,
            CompileRequest(
                revision_id=revision_id,
                revision_hash=revision_hash,
                settings=settings or CompileSettings(),
            ),
        )

    def connections(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        revision_id: UUID,
        settings: ConnectionCheckSettings | None = None,
    ) -> ConnectionCheckResult:
        model, expected_hash = self._load(identity, project_id, revision_id)
        result = inspect_connections(
            ConnectionCheckRequest(
                model=model, settings=settings or ConnectionCheckSettings(), revision_id=revision_id
            )
        )
        if result.revision_hash != expected_hash:
            raise BackendError(
                "CONNECTION_SOURCE_INVALID", "Connection report differs from persisted revision"
            )
        self.authorization.revalidate(identity, project_id, "model:read")
        return result
