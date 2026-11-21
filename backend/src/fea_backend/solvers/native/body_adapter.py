"""Opt-in production Body engine; one affine transformation in the numerical layer."""

import json
from importlib.metadata import version
from uuid import UUID

from pydantic import Field, ValidationError

from fea_backend.domain.body_results import BodyExecutionRaw, BodySolveRequest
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
from fea_backend.domain.planning import SolverOption
from fea_backend.errors import BackendError
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.native.body import solve_body
from fea_backend.solvers.native.version import NUMPY_VERSION, SCIPY_VERSION

ENGINE = "native-body-2d"
ADAPTER_VERSION = f"native-body-2d/1+np{NUMPY_VERSION}.sp{SCIPY_VERSION}"
RECOVERY_VERSION = "native-body-recovery/1"
OUTPUTS = (
    "nodal_translation",
    "nodal_rotation",
    "support_force",
    "support_moment",
    "constraint_force",
    "constraint_moment",
    "member_force",
    "member_displacement",
)


class BodyOptions(Contract):
    condition_limit: float = Field(default=1e12, ge=1e4, le=1e12, strict=True)
    residual_tolerance: float = Field(default=1e-8, ge=1e-14, le=1e-8, strict=True)
    member_stations: int = Field(default=11, ge=2, le=101, strict=True)

    @classmethod
    def parse(cls, options: tuple[SolverOption, ...]) -> "BodyOptions":
        if len({o.name for o in options}) != len(options):
            raise BackendError("INPUT_INVALID", "Duplicate Body option")
        return cls.model_validate({o.name: o.value for o in options})


class NativeBodyAdapter:
    def initialize(self) -> None:
        NativeAdapter().initialize()

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            engine=ENGINE,
            engine_version=version("fea-backend"),
            adapter_version=ADAPTER_VERSION,
            result_stage="raw",
            recovery_version=RECOVERY_VERSION,
            raw_schema_version="fea-body-execution/1.0",
            default_options=tuple(
                SolverOption(name=k, value=v) for k, v in sorted(BodyOptions().model_dump().items())
            ),
            verified_rules=(
                CapabilityRule(
                    shell_policies=("reject",),
                    constraint_policies=("body_rigid_2d",),
                    rule_id="native-body-frame-truss-static/1",
                    dimension=2,
                    formulation="Body-affine-frame-truss",
                    analysis="linear_static",
                    analyses=("linear_static",),
                    elements=("frame2d:euler_bernoulli", "truss2d:linear_axial"),
                    materials=("isotropic_elastic",),
                    constraints=(
                        "global_fixed",
                        "prescribed_displacement",
                        "local_end_release:RZ",
                        "mpc:Body",
                    ),
                    loads=(
                        "nodal:global",
                        "uniform_frame:local",
                        "uniform_frame:global",
                        "self_weight",
                    ),
                    outputs=OUTPUTS,
                ),
            ),
        )

    def validate(
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
    ) -> tuple[Issue, ...]:
        try:
            if model.diaphragm_reduction is not None:
                raise BackendError(
                    "UNSUPPORTED_FEATURE", "Body engine cannot mix diaphragm constraints"
                )
            if model.equal_reduction is not None:
                raise BackendError(
                    "UNSUPPORTED_FEATURE", "Body engine cannot mix Equal constraints"
                )
            settings = BodyOptions.parse(options)
            if (
                model.settings.constraint_policy != "body_rigid_2d"
                or model.body_reduction is None
                or model.body_reduction.application != "native_transform_once"
                or model.body_reduction.dimension != 2
            ):
                raise BackendError(
                    "BODY_PRODUCTION_POLICY_REQUIRED",
                    "Production Body requires body_rigid_2d compilation",
                )
            source = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
            if (
                source.dimension != 2
                or not source.constraints
                or source.load_combinations
                or source.mass_sources
                or source.functions
                or any(c.kind != "Body" or c.body is None for c in source.constraints)
                or any(e.kind not in {"frame2d", "truss2d"} for e in model.elements)
                or any(c.kind != "linear_static" for c in model.cases)
            ):
                raise BackendError(
                    "UNSUPPORTED_FEATURE",
                    "Body production supports constrained 2D frame/truss static cases only",
                )
            cases, elements = len(model.cases), len(model.elements)
            if (
                len(model.dof_map.entries) > 50_000
                or not 1 <= cases <= 32
                or cases * elements * settings.member_stations > 100_000
                or cases * elements * max(1, len(model.loads)) > 1_000_000
            ):
                raise BackendError(
                    "MPC_RESOURCE_LIMIT", "Body DOF/case/sample/quality budget exceeded"
                )
        except ValidationError:
            return (
                Issue(
                    code="NATIVE_SETTINGS_UNSUPPORTED",
                    message="Invalid Body settings",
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
            or execution.result_schema_version != "fea-body-execution/1.0"
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen Body engine/recovery differs")
        settings = execution.settings
        if (
            execution.mesh is not None
            or settings.postprocessing is None
            or settings.postprocessing.combinations
            or settings.postprocessing.envelopes
        ):
            raise BackendError(
                "UNSUPPORTED_FEATURE",
                "Body requires shared static checking without mesh or derived cases",
            )
        canonical = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
        required = collect_requirements(canonical, plan.request, settings)
        if not any(
            r.rule_id == execution.rule_id and not mismatches(required, r)
            for r in self.capabilities().verified_rules
        ):
            raise BackendError("UNSUPPORTED_FEATURE", "Frozen request exceeds verified Body rule")
        errors = self.validate(model, settings.solver_options)
        if errors:
            raise BackendError(errors[0].code, errors[0].message)
        assert model.body_reduction is not None
        options = BodyOptions.parse(settings.solver_options)
        cases = len(plan.request.case_ids)
        if (
            not cases
            or len(set(plan.request.case_ids)) != cases
            or not set(plan.request.case_ids) <= {c.id for c in model.cases}
        ):
            raise BackendError("REFERENCE_NOT_FOUND", "Body plan needs distinct known cases")
        samples = len(model.elements) * cases * options.member_stations
        dofs = len(model.dof_map.entries) * cases
        if (
            8 * (5 * dofs + 32 * samples) + 16 * sum(len(row) for row in model.body_reduction.rows)
            > execution.budgets.memory_mib * 1024 * 1024
        ):
            raise BackendError("PLAN_BUDGET_EXCEEDED", "Known Body arrays exceed memory budget")
        return PreparedAnalysis(model=model, plan=plan, payload=options.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if checked.payload != prepared.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared Body settings changed")
        model, plan = checked.model, checked.plan
        assert plan.execution is not None
        options = BodyOptions.model_validate_json(checked.payload)
        result = solve_body(
            BodySolveRequest(
                model=CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"]),
                revision_id=model.revision_id,
                compiler=plan.execution.settings.compiler,
                case_ids=plan.request.case_ids,
                **options.model_dump(),
            )
        )
        return RawResult(
            attempt_id=attempt_id,
            fields=(),
            diagnostics=(
                Issue(
                    code="RAW_RESULT_UNCERTIFIED",
                    message="Body raw requires independent shared checking",
                    stage="numerical",
                    severity="info",
                ),
            ),
            body_data=BodyExecutionRaw(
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
