"""Private artifact lifecycle metadata. Public descriptors never include storage keys/URLs."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.models import Contract

ArtifactFormat = Literal["json", "npy", "npz", "bin", "csv"]
ArtifactState = Literal[
    "uploading", "staged", "published", "failed", "corrupt", "deleting", "deleted"
]
StorageKey = Annotated[
    str,
    Field(pattern=r"^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}\.(json|npy|npz|bin|csv)$"),
]


class ArtifactDescriptor(Contract):
    artifact_id: UUID
    tenant_id: UUID
    project_id: UUID
    created_by: UUID
    model_id: UUID | None = None
    revision_id: UUID | None = None
    job_id: UUID | None = None  # Scoped job/revision/attempt foreign keys for execution artifacts.
    attempt_id: UUID | None = None
    kind: Literal["input", "diagnostic", "result_field", "result_manifest", "result_export"]
    format: ArtifactFormat
    media_type: Literal[
        "application/json",
        "application/octet-stream",
        "application/x-npy",
        "application/x-npz",
        "text/plain",
        "text/csv",
    ]
    state: ArtifactState
    byte_length: Annotated[int, Field(ge=0)] | None = None
    checksum: Hash | None = None
    created_at: datetime

    @model_validator(mode="after")
    def complete_metadata(self) -> Self:
        if self.state in {"staged", "published", "corrupt"} and (
            self.checksum is None or self.byte_length is None
        ):
            raise ValueError("Complete artifacts need actual length and checksum")
        if (self.model_id is None) != (self.revision_id is None):
            raise ValueError("Artifact revision requires its scoped model")
        expected = {
            "json": "application/json",
            "npy": "application/x-npy",
            "npz": "application/x-npz",
            "csv": "text/csv",
        }
        if self.format in expected and self.media_type != expected[self.format]:
            raise ValueError("Artifact format/content type mismatch")
        if self.format == "bin" and self.media_type not in {
            "application/octet-stream",
            "text/plain",
        }:
            raise ValueError("Binary artifacts cannot bypass numerical format validation")
        return self

    def reference(self) -> ArtifactRef:
        if self.checksum is None or self.byte_length is None:
            raise ValueError("Uploading artifacts have no content reference")
        return ArtifactRef(
            artifact_id=self.artifact_id,
            checksum=self.checksum,
            byte_length=self.byte_length,
            media_type=self.media_type,
        )


class ArtifactRecord(ArtifactDescriptor):
    storage_key: StorageKey
    store_id: str

    @model_validator(mode="after")
    def scoped_key(self) -> Self:
        if not self.storage_key.startswith(f"{self.tenant_id.hex}/{self.project_id.hex}/"):
            raise ValueError("Storage key differs from artifact scope")
        return self

    def public(self) -> ArtifactDescriptor:
        return ArtifactDescriptor.model_validate(
            self.model_dump(exclude={"storage_key", "store_id"})
        )


class StoredObject(Contract):
    byte_length: Annotated[int, Field(ge=0)]
    checksum: Hash
    etag: str
    version_id: str | None = None
