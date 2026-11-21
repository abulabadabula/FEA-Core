"""Small frozen mesh references; no dependency on plans or full mesh payloads."""

from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Identifier, Scalar


class MeshSelection(Contract):
    artifact_id: UUID
    mesh_hash: Hash


class MeshElementBinding(Contract):
    analysis_id: Identifier
    input_id: Identifier
    source_id: Identifier
    member_span_m: tuple[Scalar, Scalar] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def span_order(self) -> Self:
        if (
            self.member_span_m is not None
            and not 0 <= self.member_span_m[0] < self.member_span_m[1]
        ):
            raise ValueError("Frozen member span must have ordered nonnegative stations")
        return self


class FrozenMeshBinding(Contract):
    artifact_id: UUID
    checksum: Hash
    byte_length: Annotated[int, Field(strict=True, gt=0, le=8388608)]
    mesh_hash: Hash
    cache_key: Hash
    source_revision_hash: Hash
    analysis_model_hash: Hash
    implementation_hash: Hash
    generator_version: str
    elements: Annotated[tuple[MeshElementBinding, ...], Field(max_length=5000)]
