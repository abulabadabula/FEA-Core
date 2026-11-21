"""Prepared statistical JSON exchange: byte-preserved receipt and frozen task lineage."""

import json
from typing import Literal, Self

from pydantic import model_validator

from fea_backend.domain.models import Contract
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.spectrum import VerifiedSpectrumResult
from fea_backend.domain.spectrum_queries import SpectrumStatus

SPECTRUM_RECEIPT_BYTES = 67_108_864
SPECTRUM_METADATA_BYTES = 2_097_152
SPECTRUM_EXCHANGE_BYTES = SPECTRUM_RECEIPT_BYTES + SPECTRUM_METADATA_BYTES + 128
EXCHANGE_SUFFIX = b"}\n"


class SpectrumExportMetadata(Contract):
    schema_version: Literal["fea-spectrum-export-metadata/1"] = "fea-spectrum-export-metadata/1"
    analysis: Literal["response_spectrum"] = "response_spectrum"
    dtype: Literal["float64"] = "float64"
    unsigned_scalar_peaks: Literal[True] = True
    simultaneous_signed_vector: Literal[False] = False
    source: SpectrumStatus

    @model_validator(mode="after")
    def published_source(self) -> Self:
        source = self.source
        if (
            source.job.kind != "response_spectrum"
            or source.job.state != "succeeded"
            or source.output is None
            or not 0 < source.output.artifact.byte_length <= SPECTRUM_RECEIPT_BYTES
            or source.output.artifact.media_type != "application/json"
        ):
            raise ValueError("SPECTRUM_EXPORT_NOT_PUBLISHED")
        return self


class SpectrumExchange(Contract):
    schema_version: Literal["fea-spectrum-exchange/1"] = "fea-spectrum-exchange/1"
    metadata: SpectrumExportMetadata
    receipt: VerifiedSpectrumResult

    @model_validator(mode="after")
    def frozen_binding(self) -> Self:
        source, receipt = self.metadata.source, self.receipt
        output = source.output
        if (
            output is None
            or contract_hash(receipt) != output.artifact.checksum
            or receipt.raw.input_hash != output.input_hash
            or receipt.raw.modal_raw_hash != output.modal_raw_hash
            or receipt.frozen.settings != source.source.query.settings
            or contract_hash(receipt.frozen.modal) != source.source.query.modal.input_hash
            or receipt.frozen.modal.revision_id != source.job.revision_id
        ):
            raise ValueError("SPECTRUM_EXPORT_BINDING_INVALID")
        return self


def exchange_prefix(metadata: SpectrumExportMetadata) -> bytes:
    prefix = (
        b'{"schema_version":"fea-spectrum-exchange/1","metadata":'
        + json.dumps(
            metadata.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
        + b',"receipt":\n'
    )
    if len(prefix) > SPECTRUM_METADATA_BYTES:
        raise ValueError("SPECTRUM_EXPORT_METADATA_BUDGET")
    return prefix
