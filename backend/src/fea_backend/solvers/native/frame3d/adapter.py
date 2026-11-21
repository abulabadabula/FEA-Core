"""Independent native spatial SolverAdapter using the existing frozen-plan pipeline."""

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
from fea_backend.domain.models import Contract, Issue
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.planning import SolverOption
from fea_backend.domain.spatial_results import SpatialRawData
from fea_backend.errors import BackendError
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.native.frame3d.kernel import segments, solve, validate_model
from fea_backend.solvers.native.frame3d.version import (
    ADAPTER_VERSION,
    ENGINE,
    RAW_SCHEMA,
    RECOVERY_VERSION,
)
from fea_backend.solvers.native.kernel import _case_factors


class Native3DOptions(Contract):
    condition_limit: float = Field(default=1e12, strict=True, ge=1e4, le=1e12)
    residual_tolerance: float = Field(default=1e-8, strict=True, ge=1e-14, le=1e-8)
    member_stations: int = Field(default=11, strict=True, ge=2, le=101)
    split_at_existing_nodes: bool = Field(default=False, strict=True)

    @classmethod
    def parse(cls, options: tuple[SolverOption, ...]) -> "Native3DOptions":
        if len({o.name for o in options}) != len(options):
            raise BackendError("INPUT_INVALID", "Duplicate native-3d setting")
        return cls.model_validate({o.name: o.value for o in options})


class Native3DAdapter:
    def initialize(self) -> None:
        if np.__version__ != "2.5.4" or scipy.__version__ != "1.18.1":
            raise BackendError("ENGINE_VERSION_UNAVAILABLE", "Native spatial numerical pins differ")

    def capabilities(self) -> SolverCapabilities:
        return SolverCapabilities(
            engine=ENGINE,
            engine_version=version("fea-backend"),
            adapter_version=ADAPTER_VERSION,
            result_stage="raw",
            recovery_version=RECOVERY_VERSION,
            raw_schema_version=RAW_SCHEMA,
            default_options=tuple(
                SolverOption(name=k, value=v)
                for k, v in sorted(Native3DOptions().model_dump().items())
            ),
            verified_rules=(
                CapabilityRule(
                    shell_policies=("reject",),
                    constraint_policies=("reject",),
                    rule_id="native-spatial-eb-linear/1",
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
                        "prescribed_displacement",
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
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
    ) -> tuple[Issue, ...]:
        try:
            settings = Native3DOptions.parse(options)
            validate_model(model)
            _case_factors(model, None)
            segments(model, settings.split_at_existing_nodes)
        except ValidationError:
            return (
                Issue(
                    code="NATIVE3D_SETTINGS_UNSUPPORTED",
                    stage="capability",
                    message="Invalid native spatial settings",
                ),
            )
        except BackendError as exc:
            return (Issue(code=exc.code, message=exc.message, stage="capability"),)
        return ()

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
            or execution.result_schema_version != RAW_SCHEMA
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen native spatial engine differs")
        errors = self.validate(model, execution.settings.solver_options)
        if errors:
            raise BackendError(errors[0].code, errors[0].message)
        options = Native3DOptions.parse(execution.settings.solver_options)
        children = len(segments(model, options.split_at_existing_nodes))
        samples = children * options.member_stations * len(plan.request.case_ids)
        sampled = bool({"member_force", "member_displacement"} & set(plan.request.output_fields))
        if sampled and samples > 100_000:
            raise BackendError("NATIVE3D_RESOURCE_LIMIT", "Spatial member sample limit exceeded")
        # Known dense/COO storage, local recovery and Python/DTO sample overhead;
        # actual sparse fill/RSS/output limits remain enforced by the existing Worker.
        minimum = (
            len(model.dof_map.entries) * len(plan.request.case_ids) * 8 * 6
            + children * (144 * 32 + 12 * len(plan.request.case_ids) * 8 * 5)
            + (samples * 2048 if sampled else 0)
        )
        if minimum > execution.budgets.memory_mib * 1024 * 1024:
            raise BackendError(
                "PLAN_BUDGET_EXCEEDED", "Known spatial storage exceeds memory budget"
            )
        return PreparedAnalysis(model=model, plan=plan, payload=options.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if checked.payload != prepared.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared native spatial settings changed")
        options = Native3DOptions.model_validate_json(checked.payload)
        model, plan = prepared.model, prepared.plan
        result = solve(
            model,
            plan.request.case_ids,
            stations=options.member_stations,
            sample_members=bool(
                {"member_force", "member_displacement"} & set(plan.request.output_fields)
            ),
            split_at_existing_nodes=options.split_at_existing_nodes,
            condition_limit=options.condition_limit,
            residual_tolerance=options.residual_tolerance,
        )
        k = result.stiffness
        fields = []
        requested = set(plan.request.output_fields)
        for case in result.cases:
            for node in model.nodes:
                for name, unit, location, slots in (
                    ("nodal_translation", "m", "node", node.dof_indices[:3]),
                    ("nodal_rotation", "rad", "node", node.dof_indices[3:]),
                    ("support_force", "N", "support", node.dof_indices[:3]),
                    ("support_moment", "N*m", "support", node.dof_indices[3:]),
                ):
                    if name not in requested:
                        continue
                    available = tuple(
                        location == "node" or model.dof_map.entries[i].prescribed_value is not None
                        for i in slots
                    )
                    if not any(available):
                        continue
                    vector = case.displacements if location == "node" else case.reactions
                    fields.append(
                        ResultField.model_validate(
                            dict(
                                field=name,
                                unit=unit,
                                location=location,
                                coordinate_system="global",
                                entity_id=node.source_id,
                                case_id=case.case_id,
                                components=tuple(
                                    vector[i] if active else None
                                    for i, active in zip(slots, available, strict=True)
                                ),
                                availability=available,
                                component_names=(
                                    tuple(model.dof_map.entries[i].dof for i in slots)
                                    if location == "node"
                                    else ("FX", "FY", "FZ")
                                    if unit == "N"
                                    else ("MX", "MY", "MZ")
                                ),
                            )
                        )
                    )
        return RawResult(
            attempt_id=attempt_id,
            fields=tuple(fields),
            spatial_data=SpatialRawData(
                schema_version=RAW_SCHEMA,
                engine="native-3d",
                section_sign_convention="native-positive-x-cut/1",
                revision_id=model.revision_id,
                revision_hash=model.revision_hash,
                plan_id=plan.plan_id,
                plan_hash=plan.plan_hash,
                compiled_hash=model.compiled_hash,
                engine_version=plan.solver.engine_version,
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
                cases=result.cases,
                submembers=result.submembers,
            ),
            diagnostics=(
                Issue(
                    code="RAW_RESULT_UNCERTIFIED",
                    stage="numerical",
                    severity="info",
                    message="Native spatial raw requires frozen shared postprocessing",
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
