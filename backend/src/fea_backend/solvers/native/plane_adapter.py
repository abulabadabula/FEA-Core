"""Opt-in CST/Q4 and mixed member adapter; verified whole-model rules."""

import json
from importlib.metadata import version
from uuid import UUID

from pydantic import Field, ValidationError

from fea_backend.domain.capabilities import collect_requirements, mismatches
from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    CapabilityRule,
    RawResult,
    ResultBundle,
    ResultManifest,
    SolverCapabilities,
)
from fea_backend.domain.models import CanonicalModel, Contract, Issue
from fea_backend.domain.plane import PlaneExecutionRaw, PlaneSolveRequest
from fea_backend.domain.planning import SolverOption
from fea_backend.errors import BackendError
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.native.kernel import _case_factors
from fea_backend.solvers.native.plane import solve_plane
from fea_backend.solvers.native.version import NUMPY_VERSION, SCIPY_VERSION

ENGINE = "native-plane-2d"
ADAPTER_VERSION = f"native-plane-2d/1+np{NUMPY_VERSION}.sp{SCIPY_VERSION}"
RECOVERY_VERSION = "native-plane-recovery/1"


class PlaneOptions(Contract):
    condition_limit: float = Field(default=1e12, ge=1e4, le=1e12, strict=True)
    residual_tolerance: float = Field(default=1e-8, ge=1e-14, le=1e-8, strict=True)

    member_stations: int = Field(default=11, ge=2, le=101, strict=True)

    @classmethod
    def parse(cls, options: tuple[SolverOption, ...]) -> "PlaneOptions":
        if len({o.name for o in options}) != len(options):
            raise BackendError("INPUT_INVALID", "Duplicate plane option")
        return cls.model_validate({o.name: o.value for o in options})


class NativePlaneAdapter:
    def initialize(self) -> None:
        NativeAdapter().initialize()

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            engine=ENGINE,
            engine_version=version("fea-backend"),
            adapter_version=ADAPTER_VERSION,
            result_stage="raw",
            recovery_version=RECOVERY_VERSION,
            raw_schema_version="fea-plane-execution/1.0",
            default_options=tuple(
                SolverOption(name=k, value=v)
                for k, v in sorted(PlaneOptions().model_dump().items())
            ),
            verified_rules=(
                CapabilityRule(
                    shell_policies=("reject",),
                    constraint_policies=("reject",),
                    rule_id="native-pure-plane-linear/1",
                    dimension=2,
                    formulation="pure-plane-CST-Q4",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    postprocessing=("linear_add", "envelope"),
                    elements=("surface:plane-stress", "surface:plane-strain"),
                    materials=("isotropic_elastic",),
                    constraints=("global_fixed", "prescribed_displacement"),
                    loads=(
                        "nodal:global",
                        "body_force:global",
                        "edge_traction:global",
                        "self_weight",
                    ),
                    outputs=("nodal_translation", "support_force", "plane_stress", "plane_strain"),
                ),
                CapabilityRule(
                    shell_policies=("reject",),
                    constraint_policies=("reject",),
                    rule_id="native-mixed-plane-linear/1",
                    dimension=2,
                    formulation="mixed-plane-CST-Q4-frame-truss",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    postprocessing=("linear_add", "envelope"),
                    elements=(
                        "surface:plane-stress",
                        "surface:plane-strain",
                        "frame2d:euler_bernoulli",
                        "truss2d:linear_axial",
                    ),
                    requires_any_elements=("frame2d:euler_bernoulli", "truss2d:linear_axial"),
                    materials=("isotropic_elastic",),
                    constraints=("global_fixed", "prescribed_displacement", "local_end_release:RZ"),
                    loads=(
                        "nodal:global",
                        "body_force:global",
                        "edge_traction:global",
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
                        "plane_stress",
                        "plane_strain",
                    ),
                ),
            ),
        )

    def validate(
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
    ) -> tuple[Issue, ...]:
        try:
            if model.body_reduction is not None:
                raise BackendError("UNSUPPORTED_FEATURE", "Body production adapter is not verified")
            if model.diaphragm_reduction is not None:
                raise BackendError(
                    "DIAPHRAGM_OFFLINE_ONLY", "Plane/production diaphragm MPC is not enabled"
                )
            if model.equal_reduction is not None:
                raise BackendError(
                    "EQUAL_OFFLINE_ONLY", "Equal plane/production MPC is not enabled"
                )
            PlaneOptions.parse(options)
            if not any(e.kind in {"plane3", "plane4"} for e in model.elements) or any(
                e.kind not in {"plane3", "plane4", "frame2d", "truss2d"} for e in model.elements
            ):
                raise BackendError(
                    "UNSUPPORTED_FEATURE",
                    "Plane adapter requires CST/Q4 with optional frame/truss elements",
                )
            if len(model.dof_map.entries) > 50_000 or len(model.cases) > 32:
                raise BackendError("NATIVE_RESOURCE_LIMIT", "Plane DOF/case limit exceeded")
            _case_factors(model, None)
        except ValidationError:
            return (
                Issue(
                    code="NATIVE_SETTINGS_UNSUPPORTED",
                    message="Invalid plane settings",
                    stage="capability",
                ),
            )
        except BackendError as exc:
            return (Issue(code=exc.code, message=exc.message, stage="capability"),)
        return ()

    def prepare(self, model: AnalysisModel, plan: AnalysisPlan) -> PreparedAnalysis:
        from fea_backend.application.analysis_plans.planner import require_frozen_model

        require_frozen_model(plan, model)
        execution = plan.execution
        if (
            plan.solver != self.capabilities()
            or execution is None
            or execution.test_only
            or execution.result_stage != "raw"
            or execution.postprocessor_version is not None
            or execution.recovery_version != RECOVERY_VERSION
            or execution.result_schema_version != "fea-plane-execution/1.0"
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen plane engine/recovery differs")
        canonical = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
        required = collect_requirements(canonical, plan.request, execution.settings)
        if not any(
            r.rule_id == execution.rule_id and not mismatches(required, r)
            for r in self.capabilities().verified_rules
        ):
            raise BackendError("UNSUPPORTED_FEATURE", "Frozen request exceeds verified plane rules")
        errors = self.validate(model, execution.settings.solver_options)
        if errors:
            raise BackendError(errors[0].code, errors[0].message)
        points = sum(
            1 if e.kind == "plane3" else 4 for e in model.elements if e.kind in {"plane3", "plane4"}
        ) * len(plan.request.case_ids)
        options = PlaneOptions.parse(execution.settings.solver_options)
        samples = (
            sum(e.kind in {"frame2d", "truss2d"} for e in model.elements)
            * len(plan.request.case_ids)
            * options.member_stations
        )
        if samples > 100_000:
            raise BackendError("NATIVE_RESOURCE_LIMIT", "Mixed member sample budget exceeded")
        dof_cases = len(model.dof_map.entries) * len(plan.request.case_ids)
        if points > 100_000 or dof_cases > 1_000_000:
            raise BackendError("NATIVE_RESOURCE_LIMIT", "Plane result row budget exceeded")
        if (
            8 * (4 * dof_cases + 16 * points + 32 * samples)
            > execution.budgets.memory_mib * 1024 * 1024
        ):
            raise BackendError("PLAN_BUDGET_EXCEEDED", "Known plane arrays exceed memory budget")
        options = PlaneOptions.parse(execution.settings.solver_options)
        return PreparedAnalysis(model=model, plan=plan, payload=options.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if checked.payload != prepared.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared plane settings changed")
        model, plan = checked.model, checked.plan
        assert plan.execution is not None
        options = PlaneOptions.model_validate_json(checked.payload)
        result = solve_plane(
            PlaneSolveRequest(
                model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
                revision_id=model.revision_id,
                compiler=plan.execution.settings.compiler,
                case_ids=plan.request.case_ids,
                member_stations=options.member_stations,
            ),
            condition_limit=options.condition_limit,
            residual_tolerance=options.residual_tolerance,
        )
        return RawResult(
            attempt_id=attempt_id,
            fields=(),
            diagnostics=(
                Issue(
                    code="RAW_RESULT_UNCERTIFIED",
                    message="Plane raw requires frozen shared postprocessing",
                    stage="numerical",
                    severity="info",
                ),
            ),
            plane_data=PlaneExecutionRaw(
                revision_id=model.revision_id,
                plan_id=plan.plan_id,
                plan_hash=plan.plan_hash,
                engine_version=plan.solver.engine_version,
                adapter_version=ADAPTER_VERSION,
                recovery_version=RECOVERY_VERSION,
                result=result,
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
