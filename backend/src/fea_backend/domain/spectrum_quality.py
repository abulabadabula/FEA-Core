"""Statistical scalar spectrum quality evidence, separate from static quality."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.models import Contract, Scalar


class SpectrumQualityMetric(Contract):
    name: str
    direction: Literal["UX", "UY", "UZ"] | None = None
    error: Annotated[Scalar, Field(ge=0)]
    limit: Annotated[Scalar, Field(gt=0)]


class SpectrumQualityReport(Contract):
    schema_version: Literal["fea-spectrum-quality/1"] = "fea-spectrum-quality/1"
    quality_version: Literal["native-spectrum-quality/1"] = "native-spectrum-quality/1"
    status: Literal["passed", "failed"]
    input_hash: Hash
    raw_hash: Hash
    modal_raw_hash: Hash
    modal_quality_hash: Hash
    runtime_source_hash: Hash
    metrics: Annotated[tuple[SpectrumQualityMetric, ...], Field(min_length=1, max_length=128)]
    unsigned_scalar_peaks: Literal[True] = True
    simultaneous_signed_vector: Literal[False] = False

    @model_validator(mode="after")
    def consistent_status(self) -> Self:
        expected = "failed" if any(m.error > m.limit for m in self.metrics) else "passed"
        if self.status != expected:
            raise ValueError("SPECTRUM_QUALITY_STATUS_MISMATCH")
        return self
