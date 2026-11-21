"""Scoped repositories. No method owns a transaction or returns an ORM instance."""

import json
from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import func, literal, select, tuple_, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from fea_backend.domain.contracts import ModelRevisionSnapshot, ProjectScope
from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.persistence import Branch, Draft, Project, StoredModel
from fea_backend.domain.publication import RevisionMetadata, RevisionPage
from fea_backend.domain.serialization import canonical_bytes, digest, json_numeric_equivalent
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import (
    BranchRow,
    DraftRow,
    ModelRow,
    ProjectRow,
    RevisionRow,
)


def _name(value: str) -> str:
    if not value.strip() or len(value) > 200:
        raise BackendError("NAME_INVALID", "Name must contain 1–200 characters")
    return value.strip()


def _project(row: ProjectRow) -> Project:
    return Project(
        project_id=row.id,
        tenant_id=row.tenant_id,
        name=row.name,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def _branch(row: BranchRow) -> Branch:
    return Branch(
        branch_id=row.id,
        model_id=row.model_id,
        name=row.name,
        head_revision_id=row.head_revision_id,
        version=row.version,
    )


def _draft(row: DraftRow) -> Draft:
    return Draft(
        draft_id=row.id,
        model_id=row.model_id,
        branch_id=row.branch_id,
        source_json=cast(dict[str, JsonValue], _json_copy(row.source_json)),
        version=row.version,
        source_profile=row.source_profile,
        source_bytes=row.source_bytes,
        base_revision_id=row.base_revision_id,
    )


class ScopedRepository:
    def __init__(self, session: Session, scope: ProjectScope) -> None:
        self.session = session
        self.scope = scope

    def ownership(self) -> dict[str, UUID]:
        return {"tenant_id": self.scope.tenant_id, "project_id": self.scope.project_id}

    def not_found(self) -> BackendError:
        return BackendError("RESOURCE_NOT_FOUND", "Resource is unavailable in this project")


class PostgresProjectRepository(ScopedRepository):
    def create(self, name: str) -> Project:
        row = ProjectRow(
            id=self.scope.project_id,
            tenant_id=self.scope.tenant_id,
            name=_name(name),
            created_by=self.scope.principal_id,
        )
        self.session.add(row)
        self.session.flush()
        return _project(row)

    def get(self) -> Project:
        row = self.session.scalar(
            select(ProjectRow).where(
                ProjectRow.id == self.scope.project_id,
                ProjectRow.tenant_id == self.scope.tenant_id,
                ProjectRow.deleted_at.is_(None),
            )
        )
        if row is None:
            raise self.not_found()
        return _project(row)

    def rename(self, name: str) -> Project:
        row = self.session.scalar(
            update(ProjectRow)
            .where(
                ProjectRow.id == self.scope.project_id,
                ProjectRow.tenant_id == self.scope.tenant_id,
                ProjectRow.deleted_at.is_(None),
            )
            .values(name=_name(name))
            .returning(ProjectRow)
        )
        if row is None:
            raise self.not_found()
        return _project(row)

    def delete(self) -> None:
        result = self.session.execute(
            update(ProjectRow)
            .where(
                ProjectRow.id == self.scope.project_id,
                ProjectRow.tenant_id == self.scope.tenant_id,
                ProjectRow.deleted_at.is_(None),
            )
            .values(deleted_at=func.now())
            .execution_options(synchronize_session=False)
        )
        if cast(CursorResult[Any], result).rowcount != 1:
            raise self.not_found()


class PostgresModelRepository(ScopedRepository):
    def create(self, name: str, dimension: int, *, model_id: UUID | None = None) -> StoredModel:
        if type(dimension) is not int or dimension not in (2, 3):
            raise BackendError("DIMENSION_INVALID", "Model dimension must be 2 or 3")
        row = ModelRow(
            id=model_id or uuid4(), dimension=dimension, name=_name(name), **self.ownership()
        )
        self.session.add(row)
        self.session.flush()
        return self._dto(row)

    def get(self, model_id: UUID) -> StoredModel:
        row = self.session.scalar(
            select(ModelRow).filter_by(id=model_id, deleted_at=None, **self.ownership())
        )
        if row is None:
            raise self.not_found()
        return self._dto(row)

    @staticmethod
    def _dto(row: ModelRow) -> StoredModel:
        return StoredModel.model_validate(
            {
                "model_id": row.id,
                "project_id": row.project_id,
                "dimension": row.dimension,
                "name": row.name,
            }
        )

    def list(self, limit: int, offset: int) -> tuple[StoredModel, ...]:
        return tuple(
            self._dto(row)
            for row in self.session.scalars(
                select(ModelRow)
                .filter_by(deleted_at=None, **self.ownership())
                .order_by(ModelRow.id)
                .limit(limit)
                .offset(offset)
            )
        )

    def rename(self, model_id: UUID, name: str) -> StoredModel:
        row = self.session.scalar(
            update(ModelRow)
            .filter_by(id=model_id, deleted_at=None, **self.ownership())
            .values(name=_name(name))
            .returning(ModelRow)
        )
        if row is None:
            raise self.not_found()
        return self._dto(row)

    def delete(self, model_id: UUID) -> None:
        result = self.session.execute(
            update(ModelRow)
            .filter_by(id=model_id, deleted_at=None, **self.ownership())
            .values(deleted_at=func.now())
            .execution_options(synchronize_session=False)
        )
        if cast(CursorResult[Any], result).rowcount != 1:
            raise self.not_found()


class PostgresBranchRepository(ScopedRepository):
    def create(self, model_id: UUID, name: str, *, branch_id: UUID | None = None) -> Branch:
        row = BranchRow(
            id=branch_id or uuid4(),
            model_id=model_id,
            name=_name(name),
            head_revision_id=None,
            **self.ownership(),
        )
        self.session.add(row)
        self.session.flush()
        return _branch(row)

    def get(self, branch_id: UUID) -> Branch:
        row = self.session.scalar(select(BranchRow).filter_by(id=branch_id, **self.ownership()))
        if row is None:
            raise self.not_found()
        return _branch(row)

    def compare_and_set_head(
        self, branch_id: UUID, expected_version: int, expected_head: UUID | None, revision_id: UUID
    ) -> Branch:
        if type(expected_version) is not int or expected_version < 0:
            raise BackendError("PRECONDITION_FAILED", "Invalid expected branch version")
        row = self.session.scalar(
            update(BranchRow)
            .filter_by(
                id=branch_id,
                version=expected_version,
                head_revision_id=expected_head,
                **self.ownership(),
            )
            .values(head_revision_id=revision_id, version=BranchRow.version + 1)
            .returning(BranchRow)
        )
        if row is None:
            raise BackendError("PRECONDITION_FAILED", "Branch changed or is unavailable")
        return _branch(row)

    def list(self, model_id: UUID) -> tuple[Branch, ...]:
        return tuple(
            _branch(row)
            for row in self.session.scalars(
                select(BranchRow)
                .filter_by(model_id=model_id, **self.ownership())
                .order_by(BranchRow.id)
            )
        )


class PostgresDraftRepository(ScopedRepository):
    def create(
        self,
        model_id: UUID,
        branch_id: UUID,
        source_json: dict[str, JsonValue],
        *,
        source_profile: str | None = None,
        source_bytes: bytes | None = None,
        base_revision_id: UUID | None = None,
    ) -> Draft:
        row = DraftRow(
            id=uuid4(),
            model_id=model_id,
            branch_id=branch_id,
            source_json=_json_copy(source_json),
            source_profile=source_profile,
            source_bytes=source_bytes,
            base_revision_id=base_revision_id,
            **self.ownership(),
        )
        self.session.add(row)
        self.session.flush()
        return _draft(row)

    def get(self, draft_id: UUID) -> Draft:
        row = self.session.scalar(select(DraftRow).filter_by(id=draft_id, **self.ownership()))
        if row is None:
            raise self.not_found()
        return _draft(row)

    def replace(
        self,
        draft_id: UUID,
        expected_version: int,
        source_json: dict[str, JsonValue],
        *,
        source_profile: str | None = None,
        source_bytes: bytes | None = None,
        base_revision_id: UUID | None = None,
    ) -> Draft:
        row = self.session.scalar(
            update(DraftRow)
            .filter_by(id=draft_id, version=expected_version, **self.ownership())
            .values(
                source_json=_json_copy(source_json),
                version=DraftRow.version + 1,
                source_profile=source_profile,
                source_bytes=source_bytes,
                base_revision_id=base_revision_id,
            )
            .returning(DraftRow)
        )
        if row is None:
            raise BackendError("PRECONDITION_FAILED", "Draft changed or is unavailable")
        return _draft(row)

    def lock(self, draft_id: UUID) -> Draft:
        row = self.session.scalar(
            select(DraftRow).filter_by(id=draft_id, **self.ownership()).with_for_update()
        )
        if row is None:
            raise self.not_found()
        return _draft(row)


def _json_copy(value: dict[str, JsonValue]) -> dict[str, Any]:
    try:
        return cast(dict[str, Any], json.loads(json.dumps(value, allow_nan=False)))
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise BackendError("SOURCE_JSON_INVALID", "Finite JSON object required") from None


class PostgresRevisionRepository(ScopedRepository):
    def add(
        self,
        model_id: UUID,
        branch_id: UUID,
        source: bytes,
        model: CanonicalModel,
        *,
        source_profile: str,
        revision_id: UUID | None = None,
        base_revision_id: UUID | None = None,
        publication_metadata: dict[str, JsonValue] | None = None,
    ) -> ModelRevisionSnapshot:
        if not source_profile.strip() or len(source_profile) > 100:
            raise BackendError("UNIT_PROFILE_REQUIRED", "Source profile required")
        if len(source) > 10_485_760:
            raise BackendError("INPUT_TOO_LARGE", "Revision source exceeds byte limit")
        try:
            source_doc = json.loads(source)
            if not isinstance(source_doc, dict):
                raise ValueError("Object required")
            source_doc = _json_copy(source_doc)
        except (ValueError, UnicodeError, RecursionError):
            raise BackendError("SOURCE_JSON_INVALID", "JSON object required") from None
        frozen_model = load_canonical(cast(dict[str, JsonValue], model.model_dump(mode="json")))
        frozen = canonical_bytes(frozen_model)
        library = source_doc.get("library", {})
        if not isinstance(library, dict):
            raise BackendError("PROPERTY_LIBRARY_INVALID", "Property library must be an object")
        row = RevisionRow(
            id=revision_id or uuid4(),
            model_id=model_id,
            branch_id=branch_id,
            base_revision_id=base_revision_id,
            dimension=frozen_model.dimension,
            created_by=self.scope.principal_id,
            source_profile=source_profile,
            schema_version=frozen_model.schema_version,
            canonicalizer_version="fea-canonical-json/1",
            source_hash=digest(source),
            content_hash=digest(frozen),
            source_json=source_doc,
            canonical_json=json.loads(frozen)["model"],
            library_snapshot=library,
            source_bytes=source,
            canonical_bytes=frozen,
            publication_metadata=_json_copy(publication_metadata or {}),
            **self.ownership(),
        )
        self.session.add(row)
        self.session.flush()
        return self._snapshot(row)

    def get(self, scope: ProjectScope, revision_id: UUID) -> ModelRevisionSnapshot:
        if scope != self.scope:
            raise BackendError("SCOPE_MISMATCH", "Repository scope differs from transaction scope")
        row = self.session.scalar(select(RevisionRow).filter_by(id=revision_id, **self.ownership()))
        if row is None:
            raise self.not_found()
        if (
            digest(row.source_bytes) != row.source_hash
            or digest(row.canonical_bytes) != row.content_hash
        ):
            raise BackendError("REVISION_INTEGRITY_FAILED", "Revision checksum mismatch")
        frozen_model = json.loads(row.canonical_bytes)["model"]
        verified = load_canonical(cast(dict[str, JsonValue], frozen_model))
        mirror = json.dumps(row.canonical_json, ensure_ascii=False, allow_nan=False).encode()
        frozen_json = json.dumps(frozen_model, ensure_ascii=False, allow_nan=False).encode()
        if (canonical_bytes(verified) != row.canonical_bytes
                or not json_numeric_equivalent(mirror, frozen_json)):
            raise BackendError("REVISION_INTEGRITY_FAILED", "Revision canonicalization mismatch")
        return self._snapshot(row)

    def _snapshot(self, row: RevisionRow) -> ModelRevisionSnapshot:
        return ModelRevisionSnapshot(
            revision_id=row.id,
            project=self.scope,
            source_hash=row.source_hash,
            content_hash=row.content_hash,
            canonical_json=row.canonical_bytes,
            source_json=row.source_bytes,
        )

    def describe(self, revision_id: UUID) -> RevisionMetadata:
        row = self.session.scalar(select(RevisionRow).filter_by(id=revision_id, **self.ownership()))
        if row is None:
            raise self.not_found()
        return self._metadata(row)

    def history(self, model_id: UUID, limit: int, before: UUID | None) -> RevisionPage:
        query = select(RevisionRow).filter_by(model_id=model_id, **self.ownership())
        if before is not None:
            cursor = self.describe(before)
            if cursor.model_id != model_id:
                raise self.not_found()
            query = query.where(
                tuple_(RevisionRow.created_at, RevisionRow.id)
                < tuple_(literal(cursor.created_at), literal(cursor.revision_id))
            )
        rows = self.session.scalars(
            query.order_by(RevisionRow.created_at.desc(), RevisionRow.id.desc()).limit(limit + 1)
        ).all()
        items = tuple(self._metadata(row) for row in rows[:limit])
        return RevisionPage(
            items=items, next_cursor=items[-1].revision_id if len(rows) > limit else None
        )

    @staticmethod
    def _metadata(row: RevisionRow) -> RevisionMetadata:
        extra = row.publication_metadata
        return RevisionMetadata.model_validate(
            {
                "revision_id": row.id,
                "model_id": row.model_id,
                "branch_id": row.branch_id,
                "base_revision_id": row.base_revision_id,
                "created_by": row.created_by,
                "created_at": row.created_at,
                "source_profile": row.source_profile,
                "source_hash": row.source_hash,
                "content_hash": row.content_hash,
                "schema_version": row.schema_version,
                "canonicalizer_version": row.canonicalizer_version,
                "mapping": extra.get("mapping", []),
                "provenance": extra.get("provenance", {}),
                "validation": extra.get("validation"),
            }
        )
