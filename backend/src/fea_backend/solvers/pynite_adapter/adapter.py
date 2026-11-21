"""Stateless SolverAdapter for the verified optional spatial linear subset."""

from importlib.metadata import version
from uuid import UUID

import numpy as np
import scipy
from pydantic import Field, ValidationError

from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    CapabilityRule,
    RawResult,
    ResultBundle,
    ResultField,
    ResultManifest,
    SolverCapabilities,
)
from fea_backend.domain.models import Contract, Frame3DSection, Issue
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.planning import SolverOption
from fea_backend.domain.spatial_results import SpatialRawData
from fea_backend.errors import BackendError
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.pynite_adapter.engine import case_factors, internal_nodes, solve
from fea_backend.solvers.pynite_adapter.version import (
    ADAPTER_VERSION,
    ENGINE,
    ENGINE_VERSION,
    RECOVERY_VERSION,
)


class PyniteOptions(Contract):
    condition_limit: float = Field(default=1e12, strict=True, ge=1e4, le=1e12)
    residual_tolerance: float = Field(default=1e-8, strict=True, ge=1e-14, le=1e-8)
    member_stations: int = Field(default=11, strict=True, ge=2, le=101)
    split_at_existing_nodes: bool = Field(default=False, strict=True)

    @classmethod
    def parse(cls, options: tuple[SolverOption, ...]) -> "PyniteOptions":
        if len({o.name for o in options}) != len(options):
            raise BackendError("INPUT_INVALID", "Duplicate Pynite setting")
        return cls.model_validate({o.name: o.value for o in options})


class PyniteAdapter:
    def initialize(self) -> None:
        if version("PyniteFEA") != ENGINE_VERSION or (
            np.__version__ != "2.5.4" or scipy.__version__ != "1.18.1"
        ):
            raise BackendError("ENGINE_VERSION_UNAVAILABLE", "Pynite numerical pins differ")
        from Pynite import FEModel3D

        if not callable(FEModel3D):
            raise BackendError("ENGINE_INITIALIZATION_FAILED", "Pynite API unavailable")

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            engine=ENGINE,
            engine_version=ENGINE_VERSION,
            adapter_version=ADAPTER_VERSION,
            result_stage="raw",
            recovery_version=RECOVERY_VERSION,
            raw_schema_version="fea-pynite-raw/1.0",
            default_options=tuple(
                SolverOption(name=k, value=v)
                for k, v in sorted(PyniteOptions().model_dump().items())
            ),
            verified_rules=(
                CapabilityRule(
                    rule_id="pynite-spatial-linear/1",
                    dimension=3,
                    formulation="spatial-linear",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    postprocessing=("linear_add", "envelope"),
                    elements=("frame3d:euler_bernoulli",),
                    materials=("isotropic_elastic",),
                    mass=(),
                    constraints=(
                        "global_fixed",
                        "local_end_release:RX",
                        "local_end_release:RY",
                        "local_end_release:RZ",
                    ),
                    loads=(
                        "nodal:global",
                        "uniform_frame:local",
                        "uniform_frame:global",
                        "self_weight",
                    ),
                    outputs=(
                        "nodal_translation",
                        "nodal_rotation",
                        "support_force",
                        "support_moment",
                        "member_force",
                        "member_displacement",
                    ),
                ),
            ),
        )

    def validate(
        self,
        model: AnalysisModel,
        options: tuple[SolverOption, ...],
    ) -> tuple[Issue, ...]:
        issues = []
        if model.body_reduction is not None:
            return (
                Issue(
                    code="UNSUPPORTED_FEATURE",
                    message="Body production adapter is not verified",
                    stage="capability",
                ),
            )
        if model.diaphragm_reduction is not None:
            return (
                Issue(
                    code="DIAPHRAGM_OFFLINE_ONLY",
                    message="Pynite diaphragm MPC is not verified",
                    stage="capability",
                ),
            )
        if model.equal_reduction is not None:
            return (
                Issue(
                    code="EQUAL_OFFLINE_ONLY",
                    message="Pynite MPC has not been verified",
                    stage="capability",
                ),
            )

        def issue(code: str, message: str, entities: tuple[str, ...] = ()) -> None:
            issues.append(
                Issue(code=code, message=message, entity_ids=entities, stage="capability")
            )

        try:
            settings = PyniteOptions.parse(options)
        except (ValidationError, BackendError):
            issue("PYNITE_SETTINGS_UNSUPPORTED", "Invalid Pynite settings")
            return tuple(issues)
        if (
            not model.elements
            or len(model.dof_map.entries) > 6000
            or len(model.cases) > 32
            or len(model.nodes) * len(model.elements) > 1_000_000
        ):
            issue("PYNITE_RESOURCE_LIMIT", "Spatial DOF/case/topology limit exceeded")
            return tuple(issues)
        for element in model.elements:
            if (
                element.kind != "frame3d"
                or element.formulation != "euler_bernoulli"
                or not isinstance(element.section, Frame3DSection)
                or set(element.releases_i + element.releases_j) - {"RX", "RY", "RZ"}
            ):
                issue(
                    "UNSUPPORTED_FEATURE",
                    "Unsupported spatial element/release",
                    (element.source_id,),
                )
        if any(len(n.dof_indices) != 6 for n in model.nodes):
            issue("UNSUPPORTED_FEATURE", "Every spatial node must have six active frame DOFs")
        if model.settings.prescribed_displacements:
            issue("UNSUPPORTED_FEATURE", "Prescribed displacements are not verified for Pynite")
        if any(m.nu is None for m in model.materials):
            issue(
                "MATERIAL_INVALID", "Spatial isotropic material requires nu and derived/explicit G"
            )
        if any(load.kind not in {"nodal", "uniform_frame"} for load in model.loads):
            issue("UNSUPPORTED_FEATURE", "Unsupported spatial load")
        try:
            case_factors(model)
        except BackendError as exc:
            issue(exc.code, exc.message)
        if not issues:
            internal = internal_nodes(model)
            if internal and not settings.split_at_existing_nodes:
                issue(
                    "PHYSICAL_MEMBER_SPLIT_REQUIRES_OPT_IN",
                    "Internal nodes would join physical members; enable the frozen split setting",
                    internal,
                )
        return tuple(issues)

    def prepare(self, model: AnalysisModel, plan: AnalysisPlan) -> PreparedAnalysis:
        from fea_backend.application.analysis_plans.planner import require_frozen_model

        self.initialize()
        require_frozen_model(plan, model)
        execution = plan.execution
        if (
            plan.solver != self.capabilities()
            or execution is None
            or execution.test_only
            or execution.result_stage != "raw"
            or execution.postprocessor_version is not None
            or execution.recovery_version != RECOVERY_VERSION
            or execution.result_schema_version != "fea-pynite-raw/1.0"
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen Pynite engine/recovery differs")
        errors = self.validate(model, execution.settings.solver_options)
        if errors:
            raise BackendError(errors[0].code, errors[0].message)
        options = PyniteOptions.parse(execution.settings.solver_options)
        children_bound = len(model.elements) * (
            len(model.nodes) - 1 if options.split_at_existing_nodes else 1
        )
        minimum = 8 * len(model.dof_map.entries) * len(plan.request.case_ids) * 4
        if {"member_force", "member_displacement"} & set(plan.request.output_fields):
            minimum += 80 * children_bound * options.member_stations * len(plan.request.case_ids)
        if minimum > execution.budgets.memory_mib * 1024 * 1024:
            raise BackendError("PLAN_BUDGET_EXCEEDED", "Known spatial arrays exceed memory budget")
        return PreparedAnalysis(model=model, plan=plan, payload=options.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if prepared.payload != checked.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared Pynite settings changed")
        options = PyniteOptions.model_validate_json(checked.payload)
        model, plan = prepared.model, prepared.plan
        requested = set(plan.request.output_fields)
        solution = solve(
            model,
            plan.request.case_ids,
            stations=options.member_stations,
            sample_members=bool({"member_force", "member_displacement"} & requested),
            residual_tolerance=options.residual_tolerance,
            condition_limit=options.condition_limit,
        )
        fields = []
        specs = (
            ("nodal_translation", "m", "node", slice(0, 3)),
            ("nodal_rotation", "rad", "node", slice(3, 6)),
            ("support_force", "N", "support", slice(0, 3)),
            ("support_moment", "N*m", "support", slice(3, 6)),
        )
        for case in solution.cases:
            for node in model.nodes:
                for name, unit, location, subset in specs:
                    indices = node.dof_indices[subset]
                    if name not in requested or (
                        location == "support"
                        and not any(
                            model.dof_map.entries[i].prescribed_value is not None for i in indices
                        )
                    ):
                        continue
                    values = case.reactions if location == "support" else case.displacements
                    fields.append(
                        ResultField.model_validate(
                            dict(
                                field=name,
                                unit=unit,
                                location=location,
                                coordinate_system="global",
                                entity_id=node.source_id,
                                case_id=case.case_id,
                                components=tuple(values[i] for i in indices),
                            )
                        )
                    )
        k = solution.stiffness
        return RawResult(
            attempt_id=attempt_id,
            fields=tuple(fields),
            spatial_data=SpatialRawData(
                revision_id=model.revision_id,
                revision_hash=model.revision_hash,
                plan_id=plan.plan_id,
                plan_hash=plan.plan_hash,
                compiled_hash=model.compiled_hash,
                engine_version=ENGINE_VERSION,
                adapter_version=ADAPTER_VERSION,
                recovery_version=RECOVERY_VERSION,
                dof_map=model.dof_map,
                nodes=model.nodes,
                stiffness=SparseMatrix(
                    size=k.shape[0],
                    indptr=tuple(int(v) for v in k.indptr),
                    indices=tuple(int(v) for v in k.indices),
                    data=tuple(k.data),
                ),
                cases=solution.cases,
                submembers=solution.submembers,
            ),
            diagnostics=(
                Issue(
                    code="RAW_RESULT_UNCERTIFIED",
                    stage="numerical",
                    severity="info",
                    message="Raw measurements require explicit frozen shared postprocessing",
                ),
            ),
        )

    def normalize_results(
        self,
        raw: RawResult,
        manifest: ResultManifest,
        *,
        model: AnalysisModel | None = None,
        plan: AnalysisPlan | None = None,
    ) -> ResultBundle:
        from fea_backend.postprocessing.processor import normalize

        return normalize(raw, manifest, model=model, plan=plan)
