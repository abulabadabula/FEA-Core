"""Production modal adapter using the existing kernel and independent quality gate."""

from importlib.metadata import version
from uuid import UUID

from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    ModalBundle,
    RawResult,
    ResultManifest,
    SolverCapabilities,
)
from fea_backend.domain.modal import ModalModeSummary, ModalProvenance, ModalRawResult, ModalSummary
from fea_backend.domain.models import Issue
from fea_backend.domain.planning import SolverOption
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal import verify_modal_result
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.native.advanced3d.modal import solve_modal
from fea_backend.solvers.native.connected3d.adapter import NativeConnected3DAdapter
from fea_backend.solvers.native.modal.matrices import is_planar


class NativeModalAdapter:
    def initialize(self) -> None:
        NativeConnected3DAdapter().initialize()

    def capabilities(self) -> SolverCapabilities:
        base = NativeConnected3DAdapter().capabilities().verified_rules[0]
        rule = base.model_copy(
            update=dict(
                rule_id="native-dense-modal-spatial/1",
                formulation="lumped-spatial-reciprocal-dense/1",
                analysis="modal",
                analyses=("linear_static", "linear_add", "modal"),
                elements=(
                    "frame3d:euler_bernoulli",
                    "frame3d:timoshenko",
                    "surface:Membrane",
                    "surface:Plate-Thin",
                    "surface:Shell-Thin",
                    "surface:Shell-Thick",
                ),
                requires_any_elements=(),
                materials=(
                    "isotropic_elastic",
                    "element_stiffness_modifiers",
                    "building_aggregation",
                    "pier_aggregation",
                ),
                mass=(
                    "lumped_translation_with_rigid_line_inertia/1",
                    "element_self_mass",
                    "nodal_mass",
                    "from_loads",
                ),
                outputs=("modal_summary", "modal_shape"),
            )
        )
        planar = rule.model_copy(
            update=dict(
                rule_id="native-dense-modal-planar/1",
                dimension=2,
                formulation="lumped-planar-reciprocal-dense/1",
                shell_policies=("reject",),
                constraint_policies=("reject",),
                elements=(
                    "frame2d:euler_bernoulli",
                    "truss2d:linear_axial",
                    "surface:plane-stress",
                    "surface:plane-strain",
                ),
                materials=("isotropic_elastic",),
                constraints=("global_fixed", "prescribed_displacement"),
                loads=(
                    "nodal:global",
                    "uniform_frame:local",
                    "uniform_frame:global",
                    "body_force:global",
                    "self_weight",
                ),
            )
        )
        return SolverCapabilities(
            engine="native-modal-3d",
            engine_version=version("fea-backend"),
            adapter_version="native-modal-adapter/1",
            result_stage="modal",
            recovery_version="native-modal-quality/1",
            raw_schema_version="fea-modal-raw/1",
            verified_rules=(rule, planar),
        )

    def validate(
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
    ) -> tuple[Issue, ...]:
        if options:
            return (
                Issue(
                    code="MODAL_OPTIONS_UNSUPPORTED",
                    message="Use explicit modal settings",
                    stage="capability",
                ),
            )
        if is_planar(model):
            from fea_backend.solvers.native.advanced3d.common import projection
            from fea_backend.solvers.native.modal.matrices import stiffness

            try:
                if any(e.releases_i or e.releases_j for e in model.elements):
                    raise BackendError(
                        "MODAL_PLANAR_RELEASE_UNSUPPORTED",
                        "Planar modal end releases are not qualified",
                    )
                projection(model, 1200)
                stiffness(model)
            except BackendError as error:
                return (Issue(code=error.code, message=error.message, stage="capability"),)
            return ()
        return NativeConnected3DAdapter().validate(model, ())

    def prepare(self, model: AnalysisModel, plan: AnalysisPlan) -> PreparedAnalysis:
        from fea_backend.application.analysis_plans.planner import require_frozen_model

        self.initialize()
        require_frozen_model(plan, model)
        execution = plan.execution
        if (
            execution is None
            or execution.modal is None
            or plan.solver != self.capabilities()
            or plan.request.kind != "modal"
            or execution.result_stage != "modal"
            or execution.settings.postprocessing is not None
            or plan.request.case_ids != (execution.modal.analysis.case_id,)
            or not set(plan.request.output_fields) <= {"modal_summary", "modal_shape"}
            or not plan.request.output_fields
        ):
            raise BackendError(
                "PLAN_MODAL_MAPPING_INVALID", "Complete frozen modal execution required"
            )
        problems = self.validate(model, execution.settings.solver_options)
        if problems:
            raise BackendError(problems[0].code, problems[0].message)
        actual = freeze_modal_inputs(model, execution.modal.analysis, mesh=execution.mesh)
        if actual != execution.modal:
            raise BackendError(
                "PINNED_ENGINE_UNAVAILABLE", "Frozen modal input/implementation differs"
            )
        return PreparedAnalysis(model=model, plan=plan, payload=actual.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if prepared.payload != checked.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared modal payload differs")
        assert prepared.plan.execution is not None and prepared.plan.execution.modal is not None
        frozen = prepared.plan.execution.modal
        state = solve_modal(prepared.model, frozen.analysis.mass, frozen.analysis.settings)
        return RawResult(
            attempt_id=attempt_id,
            fields=(),
            diagnostics=(),
            modal_data=ModalRawResult(input_hash=contract_hash(frozen), result=state.result),
        )

    def normalize_results(
        self,
        raw: RawResult,
        manifest: ResultManifest,
        *,
        model: AnalysisModel | None = None,
        plan: AnalysisPlan | None = None,
    ) -> ModalBundle:
        if model is None or plan is None:
            raise BackendError(
                "PLAN_MODAL_MAPPING_INVALID", "Modal normalization requires frozen inputs"
            )
        self.prepare(model, plan)
        assert plan.execution is not None and plan.execution.modal is not None
        frozen = plan.execution.modal
        if (
            raw.modal_data is None
            or raw.fields
            or raw.attempt_id != manifest.attempt_id
            or manifest.revision_id != plan.revision_id
            or manifest.plan_id != plan.plan_id
            or (manifest.engine, manifest.engine_version, manifest.adapter_version)
            != (plan.solver.engine, plan.solver.engine_version, plan.solver.adapter_version)
            or any(k.endswith("_data") and k != "modal_data" for k in raw.model_dump(mode="json"))
        ):
            raise BackendError("RESULT_INTEGRITY_INVALID", "Modal output envelope differs")
        report = verify_modal_result(model, frozen, raw.modal_data)
        if report.status != "passed":
            raise BackendError("RESULT_QUALITY_FAILED", "Independent modal quality failed")
        result = raw.modal_data.result
        metadata = ModalProvenance(
            revision_hash=plan.revision_hash,
            plan_hash=plan.plan_hash,
            compiled_hash=model.compiled_hash,
            implementation_hash=frozen.runtime_source_hash,
            raw_checksum=contract_hash(raw),
            mesh=plan.execution.mesh,
            quality=report,
            summary=ModalSummary(
                solver_diagnostics=result.solver_diagnostics,
                case_id=frozen.analysis.case_id,
                mass_definition=frozen.analysis.mass,
                settings=frozen.analysis.settings,
                modes=tuple(ModalModeSummary.from_mode(m) for m in result.modes),
                direction_mass=result.direction_mass,
                physical_dofs=frozen.physical_dofs,
                reduced_dofs=result.reduced_dofs,
                resolved_finite_modes=result.resolved_finite_modes,
            ),
        )
        return ModalBundle(
            manifest=manifest.model_copy(
                update=dict(
                    postprocessor_version="native-modal-quality/1",
                    raw_checksum=metadata.raw_checksum,
                )
            ),
            normalization=metadata,
            raw=raw.modal_data,
        )
