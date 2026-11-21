"""Typed spectrum task output points to a verified statistical receipt, never static fields."""

from typing import Literal, Self

from pydantic import model_validator

from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import ArtifactRef
from fea_backend.domain.execution import ProcessMeasurements
from fea_backend.domain.models import Contract


class SpectrumTaskOutput(Contract):
    version: Literal["fea-spectrum-output/1"] = "fea-spectrum-output/1"
    artifact: ArtifactRef
    input_hash: Hash
    modal_raw_hash: Hash
    measurements: ProcessMeasurements
    simultaneous_signed_vector: Literal[False] = False

    @model_validator(mode="after")
    def completed(self) -> Self:
        if (
            self.measurements.error_code is not None
            or self.measurements.exit_code != 0
            or self.artifact.byte_length > 67_108_864
        ):
            raise ValueError("SPECTRUM_OUTPUT_INVALID")
        return self
