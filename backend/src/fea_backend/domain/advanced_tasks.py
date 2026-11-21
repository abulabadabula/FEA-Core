"""Data-only handoff for bounded advanced numerical execution, without publication authority."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.advanced3d import PDeltaSettings
from fea_backend.domain.unilateral_task import FrozenAxialTask
from fea_backend.domain.pdelta_task import FrozenPDeltaTask
from fea_backend.domain.compilation import Hash
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.execution import ProcessLimits
from fea_backend.domain.inelastic3d import DirectHistorySettings, ModalHistorySettings, StaticPathSettings
from fea_backend.domain.modal import FrozenModalInput, ModalRawResult
from fea_backend.domain.models import Contract
from fea_backend.domain.unilateral import UnilateralInput, CanonicalAxialSettings
from fea_backend.domain.material_static_task import FrozenMaterialStaticTask
from fea_backend.domain.direct_history import DirectHistoryDefinition
from fea_backend.domain.direct_history_task import FrozenDirectTask


class SavedHistoryTask(Contract):
    kind: Literal["modal_history"]
    model: AnalysisModel
    frozen_modal: FrozenModalInput
    modal_raw: ModalRawResult
    settings: ModalHistorySettings
    durable_task_hash: Hash | None = None


class PDeltaTask(Contract):
    kind: Literal["p_delta"]
    model: AnalysisModel
    settings: PDeltaSettings
    production_source: FrozenPDeltaTask | None = None

    @model_validator(mode="after")
    def source_binding(self) -> Self:
        if self.production_source is not None and (
            self.settings != self.production_source.settings
            or self.model.revision_id != self.production_source.revision_id
            or self.model.compiled_hash != self.production_source.compiled_hash
        ):
            raise ValueError("PDELTA_CONTEXT_INVALID")
        return self


class StaticPathTask(Contract):
    kind: Literal["static_path"]
    model: AnalysisModel
    settings: StaticPathSettings
    production_source: FrozenMaterialStaticTask | None = None

    @model_validator(mode="after")
    def source_binding(self) -> Self:
        if self.production_source is not None and (
            self.settings != self.production_source.definition.settings
            or self.model.revision_id != self.production_source.revision_id
            or self.model.compiled_hash != self.production_source.compiled_hash
        ):
            raise ValueError("MATERIAL_STATIC_CONTEXT_INVALID")
        return self


class DirectHistoryTask(Contract):
    kind: Literal["direct_history"]
    model: AnalysisModel
    settings: DirectHistorySettings
    definition: DirectHistoryDefinition | None = None
    production_source: FrozenDirectTask | None = None

    @model_validator(mode="after")
    def definition_binding(self) -> Self:
        if self.definition is not None and self.definition.settings != self.settings:
            raise ValueError("DIRECT_HISTORY_DEFINITION_INVALID")
        if self.production_source is not None and (
            self.definition != self.production_source.definition
            or self.model.revision_id != self.production_source.revision_id
            or self.model.compiled_hash != self.production_source.compiled_hash
        ):
            raise ValueError("DIRECT_HISTORY_CONTEXT_INVALID")
        return self


class UnilateralTask(Contract):
    kind: Literal["unilateral_axial"]
    definition: UnilateralInput


class CanonicalUnilateralTask(Contract):
    kind: Literal["unilateral_canonical"]
    model: AnalysisModel
    settings: CanonicalAxialSettings
    production_source: FrozenAxialTask | None = None

    @model_validator(mode="after")
    def source_binding(self) -> Self:
        if self.production_source is not None and (
            self.settings != self.production_source.settings
            or self.model.revision_id != self.production_source.revision_id
            or self.model.compiled_hash != self.production_source.compiled_hash
        ):
            raise ValueError("UNILATERAL_CONTEXT_INVALID")
        return self


AdvancedTask = Annotated[
    SavedHistoryTask | PDeltaTask | StaticPathTask | DirectHistoryTask | UnilateralTask | CanonicalUnilateralTask,
    Field(discriminator="kind"),
]


class AdvancedTaskContext(Contract):
    schema_version: Literal["fea-advanced-task/1"] = "fea-advanced-task/1"
    runtime_source_hash: Hash
    task: AdvancedTask
    limits: ProcessLimits

    @model_validator(mode="after")
    def bounded_limits(self) -> Self:
        if (self.task.kind == "unilateral_canonical" and self.task.production_source is not None
                and self.runtime_source_hash != self.task.production_source.runtime_source_hash):
            raise ValueError("UNILATERAL_SOURCE_INVALID")
        if (self.task.kind == "p_delta" and self.task.production_source is not None
                and self.runtime_source_hash != self.task.production_source.runtime_source_hash):
            raise ValueError("PDELTA_SOURCE_INVALID")
        if (self.task.kind == "direct_history" and self.task.production_source is not None
                and self.runtime_source_hash != self.task.production_source.runtime_source_hash):
            raise ValueError("DIRECT_HISTORY_SOURCE_INVALID")
        if (self.task.kind == "static_path" and self.task.production_source is not None
                and self.runtime_source_hash != self.task.production_source.runtime_source_hash):
            raise ValueError("MATERIAL_STATIC_SOURCE_INVALID")
        if (
            self.limits.wall_seconds > 120 or self.limits.cpu_seconds > self.limits.wall_seconds
            or self.limits.memory_mib > 2048 or self.limits.output_bytes > 67108864
        ):
            raise ValueError("ADVANCED_TASK_LIMITS_INVALID")
        return self
