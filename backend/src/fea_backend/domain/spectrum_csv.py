"""Statistical CSV metadata and local conversion receipt, never a static result."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from fea_backend.domain.compilation import Hash
from fea_backend.domain.exports import EXPORT_MAX_BYTES, EXPORT_MAX_ROWS
from fea_backend.domain.modal import ModalQualityReport
from fea_backend.domain.models import Contract, Scalar
from fea_backend.domain.spectrum import FrozenSpectrumInput
from fea_backend.domain.spectrum_exchange import SpectrumExportMetadata
from fea_backend.domain.spectrum_quality import SpectrumQualityReport


class SpectrumCSVDirection(Contract):
    direction: Literal["UX", "UY", "UZ"]
    mass_ratio: Annotated[Scalar, Field(ge=0, le=1.00000001)]


class SpectrumCSVMetadata(Contract):
    schema_version: Literal["fea-spectrum-csv-metadata/1"] = "fea-spectrum-csv-metadata/1"
    analysis: Literal["response_spectrum"] = "response_spectrum"
    dtype: Literal["float64"] = "float64"
    unsigned_scalar_peaks: Literal[True] = True
    simultaneous_signed_vector: Literal[False] = False
    cell_encoding: Literal["JSON in every data cell; directional peaks follow directions order"] = (
        "JSON in every data cell; directional peaks follow directions order"
    )
    export_job_id: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    export_attempt_id: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    source_exchange_checksum: Hash
    source: SpectrumExportMetadata
    frozen: FrozenSpectrumInput
    modal_quality: ModalQualityReport
    quality: SpectrumQualityReport
    directions: tuple[SpectrumCSVDirection, ...]
    warnings: tuple[str, ...]


class SpectrumCSVReceipt(Contract):
    schema_version: Literal["fea-spectrum-csv-output/1"] = "fea-spectrum-csv-output/1"
    export_job_id: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    export_attempt_id: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    source_exchange_checksum: Hash
    source_receipt_checksum: Hash
    checksum: Hash
    rows: Annotated[int, Field(strict=True, ge=0, le=EXPORT_MAX_ROWS)]
    byte_length: Annotated[int, Field(strict=True, ge=1, le=EXPORT_MAX_BYTES)]
