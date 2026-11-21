"""Immutable planning inputs; no engine, transport or persistence dependencies."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.compilation import CompiledCase, CompileSettings, Hash, PluginProvenance
from fea_backend.domain.mesh_binding import FrozenMeshBinding, MeshSelection
from fea_backend.domain.modal import FrozenModalInput, ModalInput
from fea_backend.domain.models import Contract, Positive, Scalar
from fea_backend.domain.results import PostprocessSettings

Name = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:/+\-]+$")]


class SolverOption(Contract):
    name: Name
    value: str | bool | int | Scalar


class SolverSelection(Contract):
    mode: Literal["auto", "explicit"] = "auto"
    engine: Name | None = None
    engine_version: Name | None = None
    adapter_version: Name | None = None
    allowed_engines: tuple[Name, ...] = ()

    @model_validator(mode="after")
    def precise_selection(self) -> Self:
        pins = (self.engine, self.engine_version, self.adapter_version)
        if self.mode == "explicit" and (not all(pins) or self.allowed_engines):
            raise ValueError("Explicit selection requires exact engine/adapter versions only")
        if self.mode == "auto" and any(pins):
            raise ValueError("Auto selection does not accept explicit version pins")
        return self


class PlanSettings(Contract):
    modal: ModalInput | None = Field(default=None, exclude_if=lambda v: v is None)
    mesh: MeshSelection | None = Field(default=None, exclude_if=lambda v: v is None)
    compiler: CompileSettings = CompileSettings()
    solver_options: tuple[SolverOption, ...] = ()
    max_dofs: Annotated[int, Field(strict=True, ge=1, le=1_000_000)] = 50_000
    postprocessing: PostprocessSettings | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def unique_options(self) -> Self:
        if len({o.name for o in self.solver_options}) != len(self.solver_options):
            raise ValueError("Duplicate solver option")
        return self


class ResourceLimits(Contract):
    wall_time_seconds: Positive = 120.0
    memory_mib: Positive = 2048.0
    max_dofs: Annotated[int, Field(strict=True, ge=1, le=1_000_000)] = 50_000


class Requirements(Contract):
    dimension: Literal[2, 3]
    elements: tuple[str, ...]
    materials: tuple[str, ...]
    constraints: tuple[str, ...]
    loads: tuple[str, ...]
    analyses: tuple[str, ...]
    mass: tuple[str, ...]
    outputs: tuple[str, ...]
    shell_policy: str = Field(default="reject", exclude_if=lambda v: v == "reject")
    constraint_policy: str = Field(default="reject", exclude_if=lambda v: v == "reject")
    postprocessing: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)


class VerificationReceipt(Contract):
    """Issued by trusted deployment verification, never accepted from HTTP input."""

    capabilities_hash: Hash
    rule_ids: tuple[Name, ...]
    suite_version: Name
    evidence_hash: Hash


class PlanExecution(Contract):
    modal: FrozenModalInput | None = Field(default=None, exclude_if=lambda v: v is None)
    schema_version: Literal["fea-plan/1.0"] = "fea-plan/1.0"
    planner_version: Literal["fea-planner/1"] = "fea-planner/1"
    hash_algorithm: Literal["fea-plan-json/1"] = "fea-plan-json/1"
    compiler_version: str
    validator_version: str
    compiled_hash: Hash
    mesh_strategy: Literal["preserve_explicit_elements", "frozen_mesh_artifact"] = (
        "preserve_explicit_elements"
    )
    mesh: FrozenMeshBinding | None = Field(default=None, exclude_if=lambda v: v is None)
    mesh_provenance: tuple[PluginProvenance, ...]
    settings: PlanSettings
    requirements: Requirements
    case_dag: tuple[CompiledCase, ...]
    budgets: ResourceLimits
    postprocessor_version: Name | None
    result_schema_version: Literal[
        "fea-result/1.0",
        "fea-native-raw/1.0",
        "fea-pynite-raw/1.0",
        "fea-native3d-raw/1.0",
        "fea-shell-execution/1.0",
        "fea-connected3d-raw/1.0",
        "fea-plane-execution/1.0",
        "fea-equal-execution/1.0",
        "fea-diaphragm-execution/1.0",
        "fea-body-execution/1.0",
        "fea-modal-raw/1",
    ] = "fea-result/1.0"
    result_stage: Literal["raw", "certified", "modal"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    recovery_version: Name | None = Field(default=None, exclude_if=lambda v: v is None)
    rule_id: Name
    verification: VerificationReceipt
    test_only: bool = False

    @model_validator(mode="after")
    def result_boundary(self) -> Self:
        if (
            (self.modal is None) != (self.settings.modal is None)
            or (
                self.modal is not None
                and (
                    self.result_stage != "modal"
                    or self.result_schema_version != "fea-modal-raw/1"
                    or self.postprocessor_version != "native-modal-quality/1"
                    or self.modal.analysis != self.settings.modal
                    or self.settings.postprocessing is not None
                )
            )
            or self.result_stage == "modal"
            and self.modal is None
        ):
            raise ValueError("Frozen modal execution requires its distinct input/quality boundary")
        if (
            (self.mesh is None) != (self.settings.mesh is None)
            or (self.mesh is None and self.mesh_strategy != "preserve_explicit_elements")
            or (
                self.mesh is not None
                and (
                    self.mesh_strategy != "frozen_mesh_artifact"
                    or self.settings.mesh is None
                    or (self.mesh.artifact_id, self.mesh.mesh_hash)
                    != (self.settings.mesh.artifact_id, self.settings.mesh.mesh_hash)
                )
            )
        ):
            raise ValueError("Frozen mesh binding differs from plan selection")
        if self.result_stage == "raw" and (
            self.postprocessor_version is not None
            or self.recovery_version is None
            or self.result_schema_version
            not in {
                "fea-native-raw/1.0",
                "fea-pynite-raw/1.0",
                "fea-native3d-raw/1.0",
                "fea-shell-execution/1.0",
                "fea-connected3d-raw/1.0",
                "fea-plane-execution/1.0",
                "fea-equal-execution/1.0",
                "fea-diaphragm-execution/1.0",
                "fea-body-execution/1.0",
            }
        ):
            raise ValueError(
                "Raw execution requires recovery version and raw schema, no postprocessor"
            )
        if self.result_stage == "certified" and (
            self.postprocessor_version is None or self.result_schema_version != "fea-result/1.0"
        ):
            raise ValueError("Certified execution requires a postprocessor and result schema")
        return self


class CandidateDecision(Contract):
    engine: str
    engine_version: str
    adapter_version: str
    code: str
    reasons: tuple[str, ...]
    matching_rule: str | None = None


class ResourceEstimate(Contract):
    dofs: int | None = None
    wall_time_seconds: tuple[Positive, Positive] | None = None
    memory_mib: tuple[Positive, Positive] | None = None
    basis: Literal["unknown_no_measured_profile"] = "unknown_no_measured_profile"
