"""Engine adapter producing portable raw results, never M11-certified bundles."""

from importlib.metadata import version
from uuid import UUID

import numpy as np
import scipy
from pydantic import Field, ValidationError

from fea_backend.domain.compilation import DofEntry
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
from fea_backend.domain.models import Contract, Issue
from fea_backend.domain.numerics import (
    NativeCaseResult,
    NativeRawData,
    NumericalMeasurements,
    SparseMatrix,
)
from fea_backend.domain.planning import SolverOption
from fea_backend.errors import BackendError
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.kernel import _case_factors, solve
from fea_backend.solvers.native.version import (
    ADAPTER_VERSION,
    ENGINE,
    NUMPY_VERSION,
    RECOVERY_VERSION,
    SCIPY_VERSION,
)


class NativeOptions(Contract):
    condition_limit: float = Field(default=1e12, ge=1e4, le=1e12, strict=True)
    residual_tolerance: float = Field(default=1e-8, ge=1e-14, le=1e-8, strict=True)
    member_stations: int = Field(default=11, ge=2, le=101, strict=True)

    @classmethod
    def parse(cls, options: tuple[SolverOption, ...]) -> "NativeOptions":
        if len({o.name for o in options}) != len(options):
            raise BackendError("INPUT_INVALID", "Duplicate native option")
        return cls.model_validate({o.name: o.value for o in options})


class NativeAdapter:
    def initialize(self) -> None:
        if np.__version__ != NUMPY_VERSION or scipy.__version__ != SCIPY_VERSION:
            raise BackendError(
                "ENGINE_VERSION_UNAVAILABLE", "Native numerical dependency pins differ"
            )

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            engine=ENGINE,
            engine_version=version("fea-backend"),
            adapter_version=ADAPTER_VERSION,
            result_stage="raw",
            recovery_version=RECOVERY_VERSION,
            default_options=tuple(
                SolverOption(name=k, value=v)
                for k, v in sorted(NativeOptions().model_dump().items())
            ),
            verified_rules=(
                CapabilityRule(
                    shell_policies=("reject",),
                    constraint_policies=("reject",),
                    rule_id="native-planar-linear/1",
                    dimension=2,
                    formulation="planar-linear",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    postprocessing=("linear_add", "envelope"),
                    elements=("frame2d:euler_bernoulli", "truss2d:linear_axial"),
                    materials=("isotropic_elastic",),
                    mass=(),
                    constraints=("global_fixed", "prescribed_displacement", "local_end_release:RZ"),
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
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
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
            issues.append(
                Issue(
                    code="DIAPHRAGM_OFFLINE_ONLY",
                    message="Use the explicit offline diaphragm path",
                    stage="capability",
                )
            )
        if model.equal_reduction is not None:
            issues.append(
                Issue(
                    code="EQUAL_OFFLINE_ONLY",
                    message="Equal MPC production normalization is not enabled",
                    stage="capability",
                )
            )
        try:
            NativeOptions.parse(options)
        except (ValidationError, BackendError):
            issues.append(
                Issue(
                    code="NATIVE_SETTINGS_UNSUPPORTED",
                    message="Invalid native settings",
                    stage="capability",
                )
            )
        if len(model.dof_map.entries) > 50_000 or len(model.cases) > 32:
            issues.append(
                Issue(
                    code="NATIVE_RESOURCE_LIMIT",
                    message="Native DOF/case limit exceeded",
                    stage="capability",
                )
            )
        targets = {e.analysis_id: e for e in model.elements}
        for element in model.elements:
            if element.kind not in {"frame2d", "truss2d"} or element.formulation != (
                "euler_bernoulli" if element.kind == "frame2d" else "linear_axial"
            ):
                issues.append(
                    Issue(
                        code="UNSUPPORTED_FEATURE",
                        message="Unsupported native element",
                        stage="capability",
                        entity_ids=(element.source_id,),
                    )
                )
        for load in model.loads:
            if load.kind == "nodal":
                continue
            target = targets.get(load.target_analysis_id)
            if (
                load.kind != "uniform_frame"
                or target is None
                or (target.kind == "truss2d" and load.values[1] != 0)
                or load.values[2] != 0
            ):
                issues.append(
                    Issue(
                        code="UNSUPPORTED_FEATURE",
                        message="Unsupported member load",
                        stage="capability",
                        entity_ids=(load.source_id,),
                    )
                )
        try:
            _case_factors(model, None)
        except BackendError as exc:
            issues.append(Issue(code=exc.code, message=exc.message, stage="capability"))
        return tuple(issues)

    def prepare(self, model: AnalysisModel, plan: AnalysisPlan) -> PreparedAnalysis:
        # Reuse the same pure frozen-plan integrity boundary as future workers.
        from fea_backend.application.analysis_plans.planner import require_frozen_model

        require_frozen_model(plan, model)
        if (
            plan.solver != self.capabilities()
            or plan.execution is None
            or plan.execution.result_stage != "raw"
            or plan.execution.postprocessor_version is not None
            or plan.execution.recovery_version != RECOVERY_VERSION
            or plan.execution.test_only
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen native engine/recovery differs")
        errors = self.validate(model, plan.execution.settings.solver_options)
        if errors:
            raise BackendError(errors[0].code, errors[0].message)
        options = NativeOptions.parse(plan.execution.settings.solver_options)
        # Known array working set lower bound, not an OS memory-limit guarantee (M14).
        minimum = 8 * len(model.dof_map.entries) * len(plan.request.case_ids) * 4
        if {"member_force", "member_displacement"} & set(plan.request.output_fields):
            minimum += (
                48 * options.member_stations * len(model.elements) * len(plan.request.case_ids)
            )
        if minimum > plan.execution.budgets.memory_mib * 1024 * 1024:
            raise BackendError("PLAN_BUDGET_EXCEEDED", "Known numeric arrays exceed memory budget")
        return PreparedAnalysis(model=model, plan=plan, payload=options.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if prepared.payload != checked.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared native settings changed")
        options = NativeOptions.model_validate_json(checked.payload)
        model, plan = prepared.model, prepared.plan
        result = solve(
            model,
            plan.request.case_ids,
            condition_limit=options.condition_limit,
            residual_tolerance=options.residual_tolerance,
        )
        fields = []
        requested = set(plan.request.output_fields)
        entries_by_node: dict[str, dict[str, DofEntry]] = {}
        for entry in model.dof_map.entries:
            entries_by_node.setdefault(entry.node_id, {})[entry.dof] = entry
        specs: tuple[tuple[str, str, str, tuple[str, ...], Array], ...] = (
            ("nodal_translation", "m", "node", ("UX", "UY"), result.displacements),
            ("nodal_rotation", "rad", "node", ("RZ",), result.displacements),
            ("support_force", "N", "support", ("UX", "UY"), result.reactions),
            ("support_moment", "N*m", "support", ("RZ",), result.reactions),
        )
        for column, case_id in enumerate(result.cases):
            for node in model.nodes:
                entries = entries_by_node.get(node.source_id, {})
                if not entries:
                    continue
                for name, unit, location, dofs, values in specs:
                    if name not in requested or not all(d in entries for d in dofs):
                        continue
                    if location == "support" and not any(
                        entries[d].prescribed_value is not None for d in dofs
                    ):
                        continue
                    fields.append(
                        ResultField.model_validate(
                            dict(
                                field=name,
                                unit=unit,
                                location=location,
                                coordinate_system="global",
                                entity_id=node.source_id,
                                case_id=case_id,
                                components=tuple(
                                    float(values[entries[d].index, column]) for d in dofs
                                ),
                            )
                        )
                    )
        cases = []
        for column, case_id in enumerate(result.cases):
            measure = result.diagnostics[column]
            cases.append(
                NativeCaseResult(
                    case_id=case_id,
                    displacements=tuple(result.displacements[:, column]),
                    applied_loads=tuple(result.loads[:, column]),
                    reactions=tuple(result.reactions[:, column]),
                    measurements=NumericalMeasurements(
                        free_residual=measure.free_residual,
                        equilibrium=measure.equilibrium,
                        equilibrium_relative=measure.equilibrium_relative,
                        discrete_strain_energy=measure.strain_energy,
                        load_work=measure.load_work,
                        prescribed_work=measure.prescribed_work,
                        energy_relative=measure.energy_relative,
                    ),
                )
            )
        from fea_backend.solvers.native.raw_members import member_results

        members = member_results(
            model,
            result,
            options.member_stations,
            bool({"member_force", "member_displacement"} & requested),
        )
        assert plan.execution is not None
        raw = NativeRawData(
            revision_id=model.revision_id,
            revision_hash=model.revision_hash,
            plan_id=plan.plan_id,
            plan_hash=plan.plan_hash,
            compiled_hash=model.compiled_hash,
            engine=ENGINE,
            engine_version=plan.solver.engine_version,
            adapter_version=ADAPTER_VERSION,
            recovery_version=RECOVERY_VERSION,
            dof_map=model.dof_map,
            nodes=model.nodes,
            stiffness=SparseMatrix(
                size=result.stiffness.shape[0],
                indptr=tuple(int(v) for v in result.stiffness.indptr),
                indices=tuple(int(v) for v in result.stiffness.indices),
                data=tuple(result.stiffness.data),
            ),
            cases=tuple(cases),
            members=tuple(members),
            condition_estimate=result.condition_estimate,
            factorization_key=result.factorization_key,
            factorizations=result.factorizations,
        )
        return RawResult(
            attempt_id=attempt_id,
            fields=tuple(fields),
            native_data=raw,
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
