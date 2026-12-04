"""Authorized immutable upload/verification/download; M14 owns result publication transactions."""

import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import IO, Literal
from uuid import UUID, uuid4

from fea_backend.application.ports.artifacts import ArtifactStore
from fea_backend.application.projects.service import WorkFactory
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.artifacts import (
    ArtifactDescriptor,
    ArtifactFormat,
    ArtifactRecord,
    StoredObject,
)
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError
from fea_backend.telemetry import worker_stage


class ArtifactService:
    def __init__(
        self,
        authorization: AuthorizationService,
        work: WorkFactory,
        store_factory: Callable[[], ArtifactStore],
        *,
        max_bytes: int = 268_435_456,
    ) -> None:
        self.authorization, self.work, self.store_factory, self.max_bytes = (
            authorization,
            work,
            store_factory,
            max_bytes,
        )
        self._store: ArtifactStore | None = None

    @property
    def store(self) -> ArtifactStore:
        if self._store is None:
            self._store = self.store_factory()
        return self._store

    def stage(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        source: IO[bytes],
        *,
        format: ArtifactFormat = "bin",
        media_type: str = "application/octet-stream",
        kind: Literal[
            "input", "diagnostic", "result_field", "result_manifest", "result_export"
        ] = "diagnostic",
        revision_id: UUID | None = None,
        attempt_id: UUID | None = None,
        job_id: UUID | None = None,
    ) -> ArtifactDescriptor:
        with worker_stage("artifact_auth", artifact_kind=kind):
            scope = self.authorization.require(identity, project_id, "analysis:submit")[1]
        if job_id is not None and (attempt_id is None or revision_id is None):
            raise BackendError("JOB_CONTEXT_REQUIRED", "Job artifacts require attempt and revision")
        if revision_id is not None:
            with worker_stage("artifact_auth", artifact_kind=kind):
                self.authorization.require(identity, project_id, "model:read")
        store_id = self.store.store_id
        with worker_stage("artifact_reserve", artifact_kind=kind), self.work(scope) as uow:
            if job_id is not None:
                assert attempt_id is not None and revision_id is not None
                uow.jobs.authorize_artifact(job_id, attempt_id, revision_id)
            model_id = uow.revisions.describe(revision_id).model_id if revision_id is not None else None
            record = ArtifactRecord.model_validate(
                dict(
                    artifact_id=uuid4(),
                    tenant_id=scope.tenant_id,
                    project_id=scope.project_id,
                    created_by=scope.principal_id,
                    model_id=model_id,
                    revision_id=revision_id,
                    job_id=job_id,
                    attempt_id=attempt_id,
                    format=format,
                    media_type=media_type,
                    kind=kind,
                    state="uploading",
                    created_at=datetime.now(UTC),
                    store_id=store_id,
                    storage_key=(
                        f"{scope.tenant_id.hex}/{scope.project_id.hex}/"
                        f"{(attempt_id or uuid4()).hex}/{uuid4().hex}.{format}"
                    ),
                )
            )
            uow.artifacts.reserve(record)
            uow.commit()
        stored = None
        try:
            with worker_stage("artifact_upload", artifact_kind=kind):
                stored = self.store.put_new(record.storage_key, source)
            if format in {"npy", "npz"}:
                from fea_backend.application.artifacts.formats import validate_arrays

                with self.store.open_range(record.storage_key, expected=stored) as chunks:
                    with tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b") as file:
                        for chunk in chunks:
                            file.write(chunk)
                        validate_arrays(file, format, stored.byte_length, max_bytes=self.max_bytes)
            with worker_stage("artifact_auth", artifact_kind=kind):
                scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
            with worker_stage("artifact_complete", artifact_kind=kind), self.work(scope) as uow:
                if job_id is not None:
                    assert attempt_id is not None and revision_id is not None
                    uow.jobs.authorize_artifact(job_id, attempt_id, revision_id)
                complete = uow.artifacts.complete(record.artifact_id, stored)
                uow.commit()
            return complete.public()
        except Exception as exc:
            if stored is not None:
                try:
                    self.store.delete(record.storage_key)
                except Exception:
                    # Keep the original failure; an unpublished orphan is recoverable by cleanup.
                    pass
            try:
                with self.work(scope) as uow:
                    uow.artifacts.transition(record.artifact_id, "uploading", "failed")
                    uow.commit()
            except BackendError:
                # A revoked/expired actor cannot mutate metadata; M36 can reap the reservation.
                pass
            if isinstance(exc, BackendError):
                raise
            raise BackendError(
                "ARTIFACT_STORAGE_FAILURE", "Private artifact upload failed"
            ) from exc

    def _record(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        artifact_id: UUID,
        *,
        staged: bool = False,
    ) -> ArtifactRecord:
        action = "analysis:submit" if staged else "results:read"
        scope = self.authorization.require(identity, project_id, action)[1]
        with self.work(scope) as uow:
            record = uow.artifacts.get(artifact_id)
            if record.state != ("staged" if staged else "published"):
                raise BackendError("RESOURCE_NOT_FOUND", "Artifact is unavailable")
            if staged and record.created_by != scope.principal_id:
                raise BackendError("RESOURCE_NOT_FOUND", "Artifact is unavailable")
        if record.store_id != self.store.store_id:
            raise BackendError(
                "ARTIFACT_BACKEND_UNAVAILABLE", "Artifact requires its original store namespace"
            )
        return record

    @staticmethod
    def _expected(record: ArtifactRecord) -> StoredObject:
        assert record.byte_length is not None and record.checksum is not None
        return StoredObject(
            byte_length=record.byte_length, checksum=record.checksum, etag=record.checksum
        )

    def verify_staged(
        self, identity: AuthenticatedIdentity, project_id: UUID, artifact_id: UUID
    ) -> ArtifactDescriptor:
        with worker_stage("artifact_verify_record"):
            record = self._record(identity, project_id, artifact_id, staged=True)
        with worker_stage("artifact_verify_content", artifact_kind=record.kind):
            actual = self.store.head(record.storage_key)
        expected = self._expected(record)
        if (actual.checksum, actual.byte_length) != (expected.checksum, expected.byte_length):
            raise BackendError(
                "ARTIFACT_CORRUPT", "Staged content differs from its immutable metadata"
            )
        return record.public()

    def head(
        self, identity: AuthenticatedIdentity, project_id: UUID, artifact_id: UUID
    ) -> ArtifactDescriptor:
        record = self._record(identity, project_id, artifact_id)
        actual = self.store.head(record.storage_key)
        if (actual.checksum, actual.byte_length) != (record.checksum, record.byte_length):
            raise BackendError(
                "ARTIFACT_CORRUPT", "Published content differs from its immutable metadata"
            )
        return record.public()

    def reauthorize(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        artifact_id: UUID,
    ) -> ArtifactDescriptor:
        """Fresh scope/parent/lifecycle checks between chunks, without repeated blob hashing."""
        return self._record(identity, project_id, artifact_id).public()

    @contextmanager
    def open_range(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        artifact_id: UUID,
        *,
        offset: int = 0,
        length: int | None = None,
    ) -> Iterator[tuple[ArtifactDescriptor, Iterator[bytes]]]:
        record = self._record(identity, project_id, artifact_id)
        with self.store.open_range(
            record.storage_key, offset=offset, length=length, expected=self._expected(record)
        ) as chunks:
            yield record.public(), chunks

    def read_result_range(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        reference: ArtifactRef,
        *,
        offset: int,
        length: int,
        checksum: str,
    ) -> bytes:
        """Only trusted result metadata supplies these digests; no public checksum parameter."""
        self.authorization.revalidate(identity, project_id, "results:read")
        record = self._record(identity, project_id, reference.artifact_id)
        if (
            record.kind != "result_field"
            or record.format != "bin"
            or record.reference() != reference
        ):
            raise BackendError("ARTIFACT_CORRUPT", "Published result reference differs")
        data = self.store.read_verified_range(
            record.storage_key,
            offset=offset,
            length=length,
            expected=self._expected(record),
            checksum=checksum,
        )
        self.authorization.revalidate(identity, project_id, "results:read")
        self._record(identity, project_id, reference.artifact_id)
        return data

    def read_history_range(
        self, identity: AuthenticatedIdentity, project_id: UUID, reference: ArtifactRef,
        *, offset: int, length: int, checksum: str,
    ) -> bytes:
        """Window supplied only by a persisted history output index, never HTTP input."""
        self.authorization.revalidate(identity, project_id, "results:read")
        record = self._record(identity, project_id, reference.artifact_id)
        if record.kind != "result_manifest" or record.format != "json" or record.reference() != reference:
            raise BackendError("ARTIFACT_CORRUPT", "Published history reference differs")
        data = self.store.read_verified_range(record.storage_key, offset=offset, length=length,
            expected=self._expected(record), checksum=checksum)
        self.authorization.revalidate(identity, project_id, "results:read")
        self._record(identity, project_id, reference.artifact_id)
        return data

    def cleanup_unpublished_attempt(
        self,
        identity: AuthenticatedIdentity,
        project_id: UUID,
        attempt_id: UUID,
        *,
        limit: int = 100,
    ) -> tuple[UUID, ...]:
        scope = self.authorization.require(identity, project_id, "analysis:submit")[1]
        with self.work(scope) as uow:
            records = uow.artifacts.unpublished(attempt_id, limit=limit)
        removed = []
        for record in records:
            if record.store_id != self.store.store_id:
                raise BackendError(
                    "ARTIFACT_BACKEND_UNAVAILABLE", "Cleanup requires original store namespace"
                )
            scope = self.authorization.revalidate(identity, project_id, "analysis:submit")[1]
            if record.state != "deleting":
                with self.work(scope) as uow:
                    uow.artifacts.transition(record.artifact_id, record.state, "deleting")
                    uow.commit()
            self.store.delete(record.storage_key)
            with self.work(scope) as uow:
                uow.artifacts.transition(record.artifact_id, "deleting", "deleted")
                uow.commit()
            removed.append(record.artifact_id)
        return tuple(removed)
