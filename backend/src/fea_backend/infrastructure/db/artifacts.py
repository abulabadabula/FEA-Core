"""Artifact metadata joins the scoped UoW; byte IO stays outside DB transactions."""

from uuid import UUID

from sqlalchemy import select, update

from fea_backend.domain.artifacts import ArtifactRecord, StoredObject
from fea_backend.errors import BackendError
from fea_backend.infrastructure.db.mappings import ArtifactRow
from fea_backend.infrastructure.db.repositories import ScopedRepository


def artifact_record(row: ArtifactRow) -> ArtifactRecord:
    return ArtifactRecord.model_validate(
        dict(
            artifact_id=row.id,
            tenant_id=row.tenant_id,
            project_id=row.project_id,
            created_by=row.created_by,
            model_id=row.model_id,
            revision_id=row.revision_id,
            job_id=row.job_id,
            attempt_id=row.attempt_id,
            kind=row.kind,
            format=row.format,
            media_type=row.media_type,
            state=row.state,
            storage_key=row.storage_key,
            store_id=row.store_id,
            byte_length=row.byte_length,
            checksum=row.checksum,
            created_at=row.created_at,
        )
    )


class PostgresArtifactRepository(ScopedRepository):
    def reserve(self, artifact: ArtifactRecord) -> ArtifactRecord:
        if (artifact.tenant_id, artifact.project_id, artifact.created_by, artifact.state) != (
            self.scope.tenant_id,
            self.scope.project_id,
            self.scope.principal_id,
            "uploading",
        ):
            raise BackendError(
                "ARTIFACT_SCOPE_INVALID", "Artifact reservation differs from trusted scope"
            )
        row = ArtifactRow(id=artifact.artifact_id, **artifact.model_dump(exclude={"artifact_id"}))
        self.session.add(row)
        self.session.flush()
        return artifact_record(row)

    def get(self, artifact_id: UUID) -> ArtifactRecord:
        row = self.session.scalar(
            select(ArtifactRow).where(
                ArtifactRow.id == artifact_id,
                ArtifactRow.tenant_id == self.scope.tenant_id,
                ArtifactRow.project_id == self.scope.project_id,
            )
        )
        if row is None:
            raise self.not_found()
        return artifact_record(row)

    def complete(self, artifact_id: UUID, content: StoredObject) -> ArtifactRecord:
        row = self.session.scalar(
            update(ArtifactRow)
            .where(
                ArtifactRow.id == artifact_id,
                ArtifactRow.tenant_id == self.scope.tenant_id,
                ArtifactRow.project_id == self.scope.project_id,
                ArtifactRow.state == "uploading",
            )
            .values(state="staged", byte_length=content.byte_length, checksum=content.checksum)
            .returning(ArtifactRow)
        )
        if row is None:
            raise BackendError("ARTIFACT_STATE_CONFLICT", "Upload reservation is no longer active")
        return artifact_record(row)

    def transition(self, artifact_id: UUID, expected: str, state: str) -> ArtifactRecord:
        row = self.session.scalar(
            update(ArtifactRow)
            .where(
                ArtifactRow.id == artifact_id,
                ArtifactRow.tenant_id == self.scope.tenant_id,
                ArtifactRow.project_id == self.scope.project_id,
                ArtifactRow.state == expected,
            )
            .values(state=state)
            .returning(ArtifactRow)
        )
        if row is None:
            raise BackendError("ARTIFACT_STATE_CONFLICT", "Artifact lifecycle changed")
        return artifact_record(row)

    def unpublished(self, attempt_id: UUID, *, limit: int = 100) -> tuple[ArtifactRecord, ...]:
        if not 1 <= limit <= 1000:
            raise BackendError("PAGINATION_INVALID", "Invalid artifact cleanup batch")
        return tuple(
            artifact_record(row)
            for row in self.session.scalars(
                select(ArtifactRow)
                .where(
                    ArtifactRow.tenant_id == self.scope.tenant_id,
                    ArtifactRow.project_id == self.scope.project_id,
                    ArtifactRow.attempt_id == attempt_id,
                    # Job-owned objects require operator maintenance locks and reference
                    # checks. Input/mesh objects are retained conservatively as well.
                    ArtifactRow.job_id.is_(None),
                    ArtifactRow.kind == "diagnostic",
                    ArtifactRow.state.in_(["uploading", "staged", "failed", "corrupt", "deleting"]),
                    ArtifactRow.created_by == self.scope.principal_id,
                )
                .order_by(ArtifactRow.id)
                .limit(limit)
            )
        )
