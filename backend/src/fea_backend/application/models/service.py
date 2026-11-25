import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Protocol, cast
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import JsonValue, ValidationError

from fea_backend.application.projects.service import WorkFactory, pagination
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.persistence import Branch, Draft, StoredModel
from fea_backend.domain.publication import (
    CreatedModel,
    Publication,
    ReadinessReport,
    RevisionComparison,
    RevisionDetail,
    RevisionMetadata,
    RevisionPage,
    SavedDraft,
    SavedSnapshot,
)
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.domain.validation import reference_issues
from fea_backend.errors import BackendError
from fea_backend.preprocessing.importers.frontend import (
    PROFILES,
    import_document,
    parse_source_document,
)


class DeepValidator(Protocol):
    """M07 supplies a real validator; absence is recorded, never replaced by a fake pass."""

    version: str

    def validate(self, model: CanonicalModel) -> tuple[Issue, ...]: ...


def etag(kind: str, resource_id: UUID, version: int) -> str:
    return f'"{kind}:{resource_id}:{version}"'


def require_etag(value: str | None, kind: str, resource_id: UUID, version: int) -> None:
    if value is None:
        raise BackendError("PRECONDITION_REQUIRED", "A current strong ETag is required")
    if value != etag(kind, resource_id, version):
        raise BackendError(
            "PRECONDITION_FAILED", "Resource changed; recover and compare your draft"
        )


def _profile(profile: str) -> None:
    if profile not in PROFILES | {"canonical-si/1"}:
        raise BackendError(
            "UNIT_PROFILE_REQUIRED", "An explicit supported source profile is required"
        )


def _source_projection_matches(left: dict[str, JsonValue], right: dict[str, JsonValue]) -> bool:
    """Compare JSONB's decimal numeric projection without losing JSON type identity.

    PostgreSQL can expand 1e160 into an integer. Python's float/int comparison then
    compares binary float precision instead of the unchanged JSON decimal value.
    Original source bytes and all publication ETags are checked separately.
    """

    def key(value: JsonValue) -> object:
        if isinstance(value, dict):
            return "object", tuple(sorted((name, key(item)) for name, item in value.items()))
        if isinstance(value, list):
            return "array", tuple(key(item) for item in value)
        if value is None or isinstance(value, str | bool):
            return type(value).__name__, value
        return "number", Decimal(str(value))

    return key(left) == key(right)


class ModelService:
    def __init__(
        self,
        authorization: AuthorizationService,
        work: WorkFactory,
        validator: DeepValidator | None = None,
    ) -> None:
        self.authorization, self.work, self.validator = authorization, work, validator

    def _scope(
        self, identity: AuthenticatedIdentity, project_id: UUID, *, write: bool = False
    ) -> ProjectScope:
        return self.authorization.require(
            identity, project_id, "model:write" if write else "model:read"
        )[1]

    def create(
        self, identity: AuthenticatedIdentity, project_id: UUID, name: str, dimension: int
    ) -> CreatedModel:
        with self.work(self._scope(identity, project_id, write=True)) as uow:
            model = uow.models.create(name, dimension)
            branch = uow.branches.create(model.model_id, "main")
            uow.commit()
            return CreatedModel(
                model=model, branch=branch, etag=etag("branch", branch.branch_id, branch.version)
            )

    def get(self, identity: AuthenticatedIdentity, project_id: UUID, model_id: UUID) -> StoredModel:
        with self.work(self._scope(identity, project_id)) as uow:
            return uow.models.get(model_id)

    def list(
        self, identity: AuthenticatedIdentity, project_id: UUID, limit: int = 25, offset: int = 0
    ) -> tuple[StoredModel, ...]:
        pagination(limit, offset)
        with self.work(self._scope(identity, project_id)) as uow:
            return uow.models.list(limit, offset)

    def rename(
        self, identity: AuthenticatedIdentity, project_id: UUID, model_id: UUID, name: str
    ) -> StoredModel:
        with self.work(self._scope(identity, project_id, write=True)) as uow:
            model = uow.models.rename(model_id, name)
            uow.commit()
            return model

    def delete(self, identity: AuthenticatedIdentity, project_id: UUID, model_id: UUID) -> None:
        with self.work(self._scope(identity, project_id, write=True)) as uow:
            uow.models.delete(model_id)
            uow.commit()

    def branches(
        self, identity: AuthenticatedIdentity, project_id: UUID, model_id: UUID
    ) -> tuple[Branch, ...]:
        with self.work(self._scope(identity, project_id)) as uow:
            uow.models.get(model_id)
            return uow.branches.list(model_id)

    def create_branch(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        model_id: UUID,
        name: str,
        base_revision_id: UUID | None = None,
    ) -> Branch:
        with self.work(self._scope(identity, project_id, write=True)) as uow:
            uow.models.get(model_id)
            if base_revision_id is not None:
                if uow.revisions.describe(base_revision_id).model_id != model_id:
                    raise BackendError("RESOURCE_NOT_FOUND", "Revision is unavailable")
            branch = uow.branches.create(model_id, name)
            if base_revision_id is not None:
                branch = uow.branches.compare_and_set_head(
                    branch.branch_id, 0, None, base_revision_id
                )
            uow.commit()
            return branch

    def update_head(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        branch_id: UUID,
        revision_id: UUID,
        base_revision_id: UUID | None,
        if_match: str | None,
    ) -> Branch:
        with self.work(self._scope(identity, project_id, write=True)) as uow:
            branch = uow.branches.get(branch_id)
            require_etag(if_match, "branch", branch_id, branch.version)
            if branch.head_revision_id != base_revision_id:
                raise BackendError("PRECONDITION_FAILED", "Branch base changed")
            if uow.revisions.describe(revision_id).model_id != branch.model_id:
                raise BackendError("RESOURCE_NOT_FOUND", "Revision is unavailable")
            branch = uow.branches.compare_and_set_head(
                branch_id, branch.version, base_revision_id, revision_id
            )
            uow.commit()
            return branch

    def _prepare(
        self, source: bytes, profile: str
    ) -> tuple[
        dict[str, JsonValue], CanonicalModel | None, ReadinessReport, tuple[tuple[str, str], ...]
    ]:
        _profile(profile)
        document = cast(dict[str, JsonValue], parse_source_document(source))
        mapping: tuple[tuple[str, str], ...] = ()
        model: CanonicalModel | None = None
        if profile == "canonical-si/1":
            try:
                model = load_canonical(document)
                issues = reference_issues(model)
            except BackendError as exc:
                issues = (
                    Issue(code=exc.code, message=exc.message, pointer=exc.pointer, stage="input"),
                )
            except ValidationError as exc:
                issues = tuple(
                    Issue(
                        code="CANONICAL_SCHEMA_INVALID",
                        message=error["msg"],
                        pointer="/" + "/".join(str(p) for p in error["loc"]),
                        stage="input",
                    )
                    for error in exc.errors(include_input=False, include_url=False)
                )
        else:
            imported = import_document(source, profile)
            model, issues, mapping = imported.canonical_model, imported.issues, imported.mapping
        structural = model is not None and not any(i.severity == "error" for i in issues)
        deep: Literal["not_available", "checked"] = "not_available"
        if structural and model is not None and self.validator is not None:
            # Deep-check pointers use the canonical ordering actually persisted in the revision.
            validation_model = load_canonical(json.loads(canonical_bytes(model))["model"])
            issues += self.validator.validate(validation_model)
            deep = "checked"
        issues += (
            Issue(
                code="ANALYSIS_NOT_READY",
                stage="capability",
                message="Publication does not authorize analysis; M07/M08 checks required",
            ),
        )
        if self.validator is None:
            issues += (
                Issue(
                    code="DEEP_VALIDATION_NOT_AVAILABLE",
                    stage="geometry",
                    message="M07 deep validation has not been installed",
                ),
            )
        report = ReadinessReport(
            validator_version="publication-input/1"
            + ("+" + self.validator.version if self.validator else ""),
            content_hash=content_hash(model) if model is not None else None,
            checked_at=datetime.now(UTC),
            structurally_valid=structural,
            deep_validation=deep,
            issues=issues,
        )
        return document, model, report, mapping

    def save_draft(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        branch_id: UUID,
        source: bytes,
        source_profile: str,
        base_revision_id: UUID | None,
        *,
        draft_id: UUID | None = None,
        if_match: str | None = None,
    ) -> SavedDraft:
        scope = self._scope(identity, project_id, write=True)
        document, _, report, _ = self._prepare(source, source_profile)
        with self.work(scope) as uow:
            branch = uow.branches.get(branch_id)
            if base_revision_id is not None:
                if uow.revisions.describe(base_revision_id).model_id != branch.model_id:
                    raise BackendError("RESOURCE_NOT_FOUND", "Revision is unavailable")
            if draft_id is None:
                draft = uow.drafts.create(
                    branch.model_id,
                    branch_id,
                    document,
                    source_profile=source_profile,
                    source_bytes=source,
                    base_revision_id=base_revision_id,
                )
            else:
                current = uow.drafts.lock(draft_id)
                self._draft_branch(current, branch)
                require_etag(if_match, "draft", draft_id, current.version)
                draft = uow.drafts.replace(
                    draft_id,
                    current.version,
                    document,
                    source_profile=source_profile,
                    source_bytes=source,
                    base_revision_id=base_revision_id,
                )
            uow.commit()
            return SavedDraft(
                draft=draft, etag=etag("draft", draft.draft_id, draft.version), validation=report
            )

    @staticmethod
    def _draft_branch(draft: Draft, branch: Branch) -> None:
        if draft.branch_id != branch.branch_id or draft.model_id != branch.model_id:
            raise BackendError("RESOURCE_NOT_FOUND", "Draft is unavailable on this branch")

    def get_draft(
        self, identity: AuthenticatedIdentity, project_id: UUID, draft_id: UUID
    ) -> SavedDraft:
        with self.work(self._scope(identity, project_id)) as uow:
            draft = uow.drafts.get(draft_id)
            source = draft.source_bytes or json.dumps(draft.source_json, allow_nan=False).encode()
            _, _, report, _ = self._prepare(source, draft.source_profile or "canonical-si/1")
            return SavedDraft(
                draft=draft, etag=etag("draft", draft_id, draft.version), validation=report
            )

    def publish(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        branch_id: UUID,
        draft_id: UUID,
        source: bytes,
        source_profile: str,
        base_revision_id: UUID | None,
        *,
        if_match: str | None,
        draft_etag: str | None,
    ) -> Publication:
        scope = self._scope(identity, project_id, write=True)
        document, model, report, mapping = self._prepare(source, source_profile)
        if model is None or not report.structurally_valid:
            raise BackendError(
                "REVISION_INPUT_INVALID",
                "Complete structural input required; draft retained",
                issues=report.issues,
            )
        with self.work(scope) as uow:
            draft = uow.drafts.lock(draft_id)
            branch = uow.branches.get(branch_id)
            self._draft_branch(draft, branch)
            require_etag(draft_etag, "draft", draft_id, draft.version)
            require_etag(if_match, "branch", branch_id, branch.version)
            if (
                branch.head_revision_id != base_revision_id
                or draft.base_revision_id != base_revision_id
            ):
                raise BackendError(
                    "PRECONDITION_FAILED", "Branch/draft base changed; draft retained"
                )
            if (
                not _source_projection_matches(draft.source_json, document)
                or draft.source_profile not in (None, source_profile)
                or draft.source_bytes is not None
                and draft.source_bytes != source
            ):
                raise BackendError(
                    "PRECONDITION_FAILED", "Payload differs from saved draft; save it first"
                )
            if uow.models.get(branch.model_id).dimension != model.dimension:
                raise BackendError("DIMENSION_INVALID", "Source and model dimensions differ")
            metadata: dict[str, JsonValue] = {
                "mapping": [[a, b] for a, b in mapping],
                "validation": report.model_dump(mode="json"),
                "provenance": {
                    "importer_version": source_profile
                    + ("/1" if source_profile in PROFILES else ""),
                    "publication_version": "publication/1",
                    "draft_id": str(draft_id),
                    "draft_version": draft.version,
                    "principal_id": str(identity.principal_id),
                },
            }
            revision = uow.revisions.add(
                branch.model_id,
                branch_id,
                source,
                model,
                source_profile=source_profile,
                base_revision_id=base_revision_id,
                publication_metadata=metadata,
            )
            branch = uow.branches.compare_and_set_head(
                branch_id, branch.version, base_revision_id, revision.revision_id
            )
            result = Publication(
                revision=uow.revisions.describe(revision.revision_id),
                branch=branch,
                etag=etag("branch", branch_id, branch.version),
            )
            uow.commit()
            return result

    def save_snapshot(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        branch_id: UUID,
        source: bytes,
        source_profile: str,
        base_revision_id: UUID | None,
        *,
        if_match: str | None,
    ) -> SavedSnapshot:
        """Commit the exact editor input once, without an intermediate mutable draft.

        A deterministic, caller-scoped ID permits replay of a lost acknowledgement,
        but only while that snapshot is still the branch head. No revision is overwritten.
        """
        if len(source) > 1_048_576:
            raise BackendError("INPUT_TOO_LARGE", "Snapshot source exceeds 1 MiB")
        scope = self._scope(identity, project_id, write=True)
        revision_id = uuid5(
            NAMESPACE_URL,
            json.dumps(
                [
                    str(scope.tenant_id),
                    str(project_id),
                    str(identity.principal_id),
                    str(branch_id),
                    str(base_revision_id),
                    source_profile,
                    digest(source),
                ]
            ),
        )
        with self.work(scope) as uow:
            branch = uow.branches.get(branch_id)
            stored_model = uow.models.get(branch.model_id)
            if branch.head_revision_id is not None:
                head = uow.revisions.get(scope, branch.head_revision_id)
                metadata = uow.revisions.describe(branch.head_revision_id)
                replay = (
                    branch.head_revision_id == revision_id
                    and metadata.created_by == identity.principal_id
                    and metadata.base_revision_id == base_revision_id
                )
                if not replay:
                    require_etag(if_match, "branch", branch_id, branch.version)
                    if branch.head_revision_id != base_revision_id:
                        raise BackendError("PRECONDITION_FAILED", "Branch base changed")
                if head.source_json == source and metadata.source_profile == source_profile:
                    return SavedSnapshot(
                        binding=CreatedModel(
                            model=stored_model,
                            branch=branch,
                            etag=etag("branch", branch_id, branch.version),
                        ),
                        revision=self._snapshot_detail(
                            metadata, head.source_json, head.canonical_json
                        ),
                        reused=True,
                    )
            else:
                require_etag(if_match, "branch", branch_id, branch.version)
                if base_revision_id is not None:
                    raise BackendError("PRECONDITION_FAILED", "Branch base changed")
        document, model, report, mapping = self._prepare(source, source_profile)
        if model is None or not report.structurally_valid:
            raise BackendError(
                "REVISION_INPUT_INVALID", "Complete structural input required", issues=report.issues
            )
        if model.dimension != stored_model.dimension:
            raise BackendError("DIMENSION_INVALID", "Source and model dimensions differ")
        scope = self.authorization.revalidate(identity, project_id, "model:write")[1]
        with self.work(scope) as uow:
            current = uow.branches.get(branch_id)
            require_etag(if_match, "branch", branch_id, current.version)
            if current.head_revision_id != base_revision_id:
                raise BackendError("PRECONDITION_FAILED", "Branch base changed")
            snapshot = uow.revisions.add(
                current.model_id,
                branch_id,
                source,
                model,
                source_profile=source_profile,
                revision_id=revision_id,
                base_revision_id=base_revision_id,
                publication_metadata={
                    "mapping": [[a, b] for a, b in mapping],
                    "validation": report.model_dump(mode="json"),
                    "provenance": {
                        "publication_version": "direct-snapshot/1",
                        "principal_id": str(identity.principal_id),
                    },
                },
            )
            current = uow.branches.compare_and_set_head(
                branch_id, current.version, base_revision_id, revision_id
            )
            detail = self._snapshot_detail(
                uow.revisions.describe(revision_id), snapshot.source_json, snapshot.canonical_json
            )
            uow.commit()
            return SavedSnapshot(
                binding=CreatedModel(
                    model=stored_model,
                    branch=current,
                    etag=etag("branch", branch_id, current.version),
                ),
                revision=detail,
            )

    @staticmethod
    def _snapshot_detail(
        metadata: RevisionMetadata, source: bytes, canonical: bytes
    ) -> RevisionDetail:
        document = parse_source_document(source)
        library = document.get("library", {})
        if not isinstance(library, dict):
            raise BackendError("PROPERTY_LIBRARY_INVALID", "Property library must be an object")
        return RevisionDetail(
            metadata=metadata,
            source_document=source.decode("utf-8"),
            canonical_model=load_canonical(json.loads(canonical)["model"]),
            library_snapshot=library,
        )

    def get_revision(
        self, identity: AuthenticatedIdentity, project_id: UUID, revision_id: UUID
    ) -> RevisionDetail:
        scope = self._scope(identity, project_id)
        with self.work(scope) as uow:
            snapshot = uow.revisions.get(scope, revision_id)
            source = parse_source_document(snapshot.source_json)
            return RevisionDetail(
                metadata=uow.revisions.describe(revision_id),
                source_document=snapshot.source_json.decode("utf-8"),
                canonical_model=load_canonical(json.loads(snapshot.canonical_json)["model"]),
                library_snapshot=source.get("library", {}),
            )

    def history(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        model_id: UUID,
        limit: int = 25,
        before: UUID | None = None,
    ) -> RevisionPage:
        pagination(limit)
        with self.work(self._scope(identity, project_id)) as uow:
            uow.models.get(model_id)
            return uow.revisions.history(model_id, limit, before)

    def compare(
        self, identity: AuthenticatedIdentity, project_id: UUID, left: UUID, right: UUID
    ) -> RevisionComparison:
        with self.work(self._scope(identity, project_id)) as uow:
            first, second = uow.revisions.describe(left), uow.revisions.describe(right)
            if first.model_id != second.model_id:
                raise BackendError(
                    "COMPARISON_MODEL_MISMATCH", "Compare revisions of the same model"
                )
            return RevisionComparison(
                left=first,
                right=second,
                same_content=first.content_hash == second.content_hash,
                same_source=first.source_hash == second.source_hash,
            )
