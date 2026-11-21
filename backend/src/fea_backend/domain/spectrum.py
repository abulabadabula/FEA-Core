"""Frozen numerical spectrum dependency and independent quality, never static fields.

These contracts do not authorize a persisted modal result or publish a job. The
application must supply an authorized dependency before using the numerical API.
"""

from typing import Literal, Self

from pydantic import model_validator

from fea_backend.domain.advanced3d import SpectrumResult, SpectrumSettings
from fea_backend.domain.compilation import Hash
from fea_backend.domain.modal import FrozenModalInput, ModalQualityReport
from fea_backend.domain.models import Contract
from fea_backend.domain.serialization import contract_hash
from fea_backend.domain.spectrum_quality import SpectrumQualityReport


class FrozenSpectrumInput(Contract):
    schema_version: Literal["fea-spectrum-input/1"] = "fea-spectrum-input/1"
    formula_version: Literal["srss_or_equal_damping_cqc/1"] = "srss_or_equal_damping_cqc/1"
    quality_version: Literal["native-spectrum-quality/1"] = "native-spectrum-quality/1"
    modal: FrozenModalInput
    modal_raw_hash: Hash
    settings: SpectrumSettings


class SpectrumRawResult(Contract):
    schema_version: Literal["fea-spectrum-raw/1"] = "fea-spectrum-raw/1"
    input_hash: Hash
    modal_raw_hash: Hash
    result: SpectrumResult


class VerifiedSpectrumResult(Contract):
    """Local verification receipt, not production publication authority."""

    execution: Literal["local_numerical_api"] = "local_numerical_api"
    frozen: FrozenSpectrumInput
    raw: SpectrumRawResult
    modal_quality: ModalQualityReport
    quality: SpectrumQualityReport

    @model_validator(mode="after")
    def passed_dependencies(self) -> Self:
        if (
            self.modal_quality.status != "passed"
            or self.quality.status != "passed"
            or self.quality.input_hash != self.raw.input_hash
            or self.quality.modal_raw_hash != self.raw.modal_raw_hash
            or self.raw.modal_raw_hash != self.frozen.modal_raw_hash
            or self.raw.input_hash != contract_hash(self.frozen)
            or self.quality.raw_hash != contract_hash(self.raw)
            or self.quality.modal_quality_hash != contract_hash(self.modal_quality)
            or self.modal_quality.input_hash != contract_hash(self.frozen.modal)
            or self.modal_quality.raw_hash != self.frozen.modal_raw_hash
            or self.quality.runtime_source_hash != self.frozen.modal.runtime_source_hash
            or self.modal_quality.runtime_source_hash != self.frozen.modal.runtime_source_hash
            or self.raw.result.settings != self.frozen.settings
            or self.raw.result.modal_dependency_hash != self.frozen.modal.modal_dependency_hash
        ):
            raise ValueError("SPECTRUM_VERIFIED_DEPENDENCY_INVALID")
        return self
