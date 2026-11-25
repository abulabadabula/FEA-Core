"""Explainable whole-model selection. Does not prepare, solve, submit or store jobs."""

import json
from uuid import UUID, uuid4

from fea_backend.domain.capabilities import collect_requirements, mismatches
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    CompilationResult,
    PlanInput,
    PlanPreview,
)
from fea_backend.domain.mesh_binding import FrozenMeshBinding
from fea_backend.domain.modal import FrozenModalInput
from fea_backend.domain.models import CanonicalModel, Issue
from fea_backend.domain.planning import (
    CandidateDecision,
    PlanExecution,
    ResourceEstimate,
    ResourceLimits,
    SolverOption,
)
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.registry import AvailableAdapter, SolverRegistry


def plan_hash(plan: AnalysisPlan) -> str:
    """UUID-independent semantic execution hash; canonicalizer version is in execution."""
    return digest(
        json.dumps(
            plan.model_dump(mode="json", exclude={"plan_id", "plan_hash"}),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )


def normalized_input(request: PlanInput) -> PlanInput:
    return request.model_copy(
        update={
            "analysis": request.analysis.model_copy(
                update={
                    "case_ids": tuple(sorted(set(request.analysis.case_ids))),
                    "output_fields": tuple(sorted(set(request.analysis.output_fields))),
                }
            ),
            "settings": request.settings.model_copy(
                update={
                    "solver_options": tuple(
                        sorted(request.settings.solver_options, key=lambda o: o.name)
                    ),
                    "compiler": request.settings.compiler.model_copy(
                        update={
                            "prescribed_displacements": tuple(
                                sorted(
                                    request.settings.compiler.prescribed_displacements,
                                    key=lambda d: (d.node_id, d.dof),
                                )
                            ),
                        }
                    ),
                }
            ),
        }
    )


def selected_cases(model: AnalysisModel, request: PlanInput) -> tuple[str, ...]:
    """Compiler guarantees topological order; reject envelope addition and kind mismatch."""
    cases = {c.id: c for c in model.cases}
    if request.analysis.kind == "modal":
        modal = request.settings.modal
        if modal is None:
            raise BackendError("PLAN_CASE_INVALID", "Explicit modal mapping is required")
        if (
            modal is None
            or request.analysis.case_ids != (modal.case_id,)
            or modal.case_id in cases
            or request.settings.postprocessing is not None
            or not request.analysis.output_fields
            or not set(request.analysis.output_fields) <= {"modal_summary", "modal_shape"}
        ):
            raise BackendError(
                "PLAN_MODAL_MAPPING_INVALID",
                "Explicit distinct modal case/mass/settings and modal outputs required",
            )
        return ()
    if request.settings.modal is not None:
        raise BackendError("PLAN_MODAL_MAPPING_INVALID", "Modal settings require a modal request")
    if not request.analysis.case_ids or not request.analysis.output_fields:
        raise BackendError("PLAN_REQUEST_INVALID", "At least one case and output required")
    selected = set(request.analysis.case_ids)
    pending = list(selected)
    while pending:
        key = pending.pop()
        case = cases.get(key)
        if case is None:
            raise BackendError("PLAN_CASE_INVALID", "Requested case does not exist")
        if case.kind == "linear_static" and request.analysis.kind != "linear_static":
            raise BackendError("PLAN_CASE_INVALID", "Request analysis kind differs from its cases")
        if case.kind == "linear_add" and any(
            cases[d].kind == "envelope" for d in case.dependencies
        ):
            raise BackendError("PLAN_COMBINATION_INVALID", "Envelope cannot be linearly superposed")
        for dependency in case.dependencies:
            if dependency not in selected:
                selected.add(dependency)
                pending.append(dependency)
    return tuple(c.id for c in model.cases if c.id in selected)


class Planner:
    def __init__(self, registry: SolverRegistry, *, cache_compilation: bool = False) -> None:
        self.registry = registry
        self._compilations: dict[str, CompilationResult] | None = {} if cache_compilation else None

    def preview(
        self,
        model: CanonicalModel,
        revision_id: UUID,
        revision_hash: str,
        request: PlanInput,
        tenant_limits: ResourceLimits,
        *,
        mesh_binding: FrozenMeshBinding | None = None,
    ) -> PlanPreview:
        if (request.settings.mesh is None) != (mesh_binding is None):
            raise BackendError(
                "MESH_BINDING_REQUIRED", "Mesh selection requires a verified binding"
            )
        if mesh_binding is not None and (
            mesh_binding.source_revision_hash != revision_hash
            or request.settings.mesh is None
            or (request.settings.mesh.artifact_id, request.settings.mesh.mesh_hash)
            != (mesh_binding.artifact_id, mesh_binding.mesh_hash)
        ):
            raise BackendError("MESH_INTEGRITY_INVALID", "Mesh selection/source binding differs")
        request = normalized_input(request)
        if request.settings.postprocessing is not None:
            from fea_backend.postprocessing.version import implementation_hash

            postprocessing = request.settings.postprocessing
            actual_hash = implementation_hash()
            if postprocessing.implementation_hash not in (None, actual_hash):
                raise BackendError(
                    "PINNED_POSTPROCESSOR_UNAVAILABLE",
                    "Requested postprocessor implementation differs",
                )
            request = request.model_copy(
                update={
                    "settings": request.settings.model_copy(
                        update={
                            "postprocessing": postprocessing.model_copy(
                                update={"implementation_hash": actual_hash}
                            )
                        }
                    )
                }
            )
        requirements = collect_requirements(model, request.analysis, request.settings)
        compile_request = CompileRequest(
            revision_id=revision_id,
            revision_hash=mesh_binding.analysis_model_hash
            if mesh_binding is not None
            else revision_hash,
            settings=request.settings.compiler,
        )
        cache_key = (
            digest((model.model_dump_json() + compile_request.model_dump_json()).encode())
            if self._compilations is not None
            else ""
        )
        compiled = self._compilations.get(cache_key) if self._compilations is not None else None
        if compiled is None:
            compiled = compile_model(model, compile_request)
            if self._compilations is not None and len(self._compilations) < 5:
                self._compilations[cache_key] = compiled
        decisions = list(self.registry.excluded)
        matches: list[tuple[AvailableAdapter, str]] = []
        adapter_issues: dict[tuple[str, str, str], tuple[Issue, ...]] = {}
        adapter_options: dict[tuple[str, str, str], tuple[SolverOption, ...]] = {}
        rejected_issues: list[Issue] = []
        explicit_available = False
        for candidate in self.registry.available():
            registration = candidate.registration
            if mesh_binding is not None and registration.engine not in {
                "native-plane-2d",
                "native-shell-3d",
                "native-connected-3d",
                "native-modal-3d",
            }:
                decisions.append(
                    self.registry.decision(
                        registration,
                        "MESH_ENGINE_UNSUPPORTED",
                        ("Frozen meshes require a verified native plane/surface static engine",),
                    )
                )
                continue
            selection = request.solver
            if selection.mode == "explicit" and registration.key != (
                selection.engine,
                selection.engine_version,
                selection.adapter_version,
            ):
                continue
            if selection.mode == "explicit":
                explicit_available = True
            if selection.allowed_engines and registration.engine not in selection.allowed_engines:
                decisions.append(
                    self.registry.decision(
                        registration,
                        "REQUEST_ENGINE_EXCLUDED",
                        ("Engine excluded by request",),
                    )
                )
                continue
            rules = sorted(candidate.capabilities.verified_rules, key=lambda r: r.rule_id)
            compatible = [
                r
                for r in rules
                if not mismatches(requirements, r)
                and (r.analysis == "modal") == (request.analysis.kind == "modal")
            ]
            if not compatible:
                reasons = tuple(
                    f"{r.rule_id}:" + ",".join(mismatches(requirements, r)) for r in rules
                )
                decisions.append(
                    self.registry.decision(registration, "CAPABILITY_MISMATCH", reasons)
                )
                continue
            if compiled.model is not None:
                try:
                    options = {o.name: o for o in candidate.capabilities.default_options}
                    options.update({o.name: o for o in request.settings.solver_options})
                    resolved_options = tuple(options[key] for key in sorted(options))
                    errors = candidate.adapter.validate(compiled.model, resolved_options)
                except Exception:
                    decisions.append(
                        self.registry.decision(
                            registration,
                            "ADAPTER_VALIDATION_FAILED",
                            ("Adapter validation failed",),
                        )
                    )
                    continue
                if any(i.severity == "error" for i in errors):
                    rejected_issues.extend(errors)
                    decisions.append(
                        self.registry.decision(
                            registration,
                            "ADAPTER_SETTINGS_UNSUPPORTED",
                            tuple(i.code for i in errors),
                        )
                    )
                    continue
                adapter_issues[registration.key] = errors
                adapter_options[registration.key] = resolved_options
            rule_id = compatible[0].rule_id
            if compiled.model is None:
                decisions.append(
                    self.registry.decision(
                        registration,
                        "MODEL_REJECTED",
                        ("Model compilation failed; adapter not validated",),
                    )
                )
                continue
            matches.append((candidate, rule_id))
            decisions.append(
                CandidateDecision(
                    engine=registration.engine,
                    engine_version=registration.engine_version,
                    adapter_version=registration.adapter_version,
                    code="ELIGIBLE",
                    reasons=("One verified rule covers the entire model and request",),
                    matching_rule=rule_id,
                )
            )

        def rejected(code: str, issues: tuple[Issue, ...] | None = None) -> PlanPreview:
            return PlanPreview(
                plan=None,
                code=code,
                requirements=requirements,
                candidates=tuple(decisions),
                issues=compiled.report.issues if issues is None else issues,
            )

        if compiled.model is None:
            return rejected("PLAN_MODEL_INVALID", compiled.report.issues)
        try:
            case_ids = selected_cases(compiled.model, request)
        except BackendError as exc:
            return rejected(
                exc.code,
                (
                    Issue(
                        code=exc.code,
                        message=exc.message,
                        pointer="/analysis/case_ids",
                        stage="input",
                    ),
                ),
            )
        budgets = ResourceLimits(
            wall_time_seconds=min(
                request.analysis.wall_time_seconds, tenant_limits.wall_time_seconds
            ),
            memory_mib=min(request.analysis.memory_mib, tenant_limits.memory_mib),
            max_dofs=min(request.settings.max_dofs, tenant_limits.max_dofs),
        )
        dofs = len(compiled.model.dof_map.entries)
        if dofs > budgets.max_dofs:
            return rejected(
                "PLAN_BUDGET_EXCEEDED",
                (
                    Issue(
                        code="PLAN_BUDGET_EXCEEDED",
                        message="Compiled DOFs exceed the requested or deployment limit",
                        pointer="/settings/max_dofs",
                        stage="capability",
                    ),
                ),
            )
        if not matches:
            code = (
                "SOLVER_VERSION_UNAVAILABLE"
                if request.solver.mode == "explicit" and not explicit_available
                else "SOLVER_CAPABILITY_UNSUPPORTED"
            )
            if code == "SOLVER_VERSION_UNAVAILABLE":
                rejected_issues.append(
                    Issue(
                        code=code,
                        message="Exact engine/version unavailable; no fallback is performed",
                        pointer="/solver",
                        stage="capability",
                    )
                )
            if not rejected_issues:
                # A union of individually supported objects is not a verified whole model.
                for collection in ("elements", "constraints"):
                    rejected_issues.extend(
                        Issue(
                            code=code,
                            message=(
                                f"No whole-model rule covers {item.kind} with the requested "
                                "outputs and compiler policies"
                            ),
                            pointer=f"/{collection}/{i}",
                            entity_ids=(item.id,),
                            stage="capability",
                        )
                        for i, item in enumerate(getattr(model, collection))
                    )
                rejected_issues.append(
                    Issue(
                        code=code,
                        message="Outputs or compiler policies lack a single whole-model rule",
                        pointer="/analysis/output_fields",
                        stage="capability",
                    )
                )
            return rejected(code, compiled.report.issues + tuple(rejected_issues))
        # Registry order is lexicographic engine/version/adapter, never latest-version guessing.
        chosen, rule_id = matches[0]
        decisions = [
            d.model_copy(
                update={
                    "code": "SELECTED"
                    if (d.engine, d.engine_version, d.adapter_version) == chosen.registration.key
                    else "ELIGIBLE_NOT_SELECTED",
                    "reasons": d.reasons
                    + ("Deterministic lexicographic selection; no runtime fallback",),
                }
            )
            if d.code == "ELIGIBLE"
            else d
            for d in decisions
        ]
        try:
            modal_binding = self._freeze_modal(compiled.model, request, mesh_binding)
        except BackendError as exc:
            return rejected(
                exc.code,
                (
                    Issue(
                        code=exc.code,
                        message=exc.message,
                        pointer="/settings/modal",
                        stage="capability",
                    ),
                ),
            )
        execution = PlanExecution(
            modal=modal_binding,
            mesh=mesh_binding,
            mesh_strategy="frozen_mesh_artifact"
            if mesh_binding is not None
            else "preserve_explicit_elements",
            compiler_version=compiled.model.compiler_version,
            validator_version=compiled.report.validator_version,
            compiled_hash=compiled.model.compiled_hash,
            mesh_provenance=compiled.model.plugin_provenance,
            settings=request.settings.model_copy(
                update={
                    "solver_options": adapter_options.get(chosen.registration.key, ()),
                }
            ),
            requirements=requirements,
            case_dag=tuple(c for c in compiled.model.cases if c.id in case_ids),
            budgets=budgets,
            postprocessor_version=chosen.registration.postprocessor_version,
            result_stage=chosen.capabilities.result_stage,
            recovery_version=chosen.capabilities.recovery_version,
            result_schema_version=chosen.capabilities.raw_schema_version or "fea-native-raw/1.0"
            if chosen.capabilities.result_stage in {"raw", "modal"}
            else "fea-result/1.0",
            rule_id=rule_id,
            verification=chosen.verification,
            test_only=chosen.registration.test_only,
        )
        plan = AnalysisPlan(
            plan_id=uuid4(),
            revision_id=revision_id,
            revision_hash=revision_hash,
            plan_hash="",
            request=request.analysis,
            solver=chosen.capabilities,
            execution=execution,
        )
        plan = plan.model_copy(update={"plan_hash": plan_hash(plan)})
        return PlanPreview(
            plan=plan,
            code="PLAN_PREVIEW_READY",
            requirements=requirements,
            candidates=tuple(decisions),
            issues=compiled.report.issues + adapter_issues.get(chosen.registration.key, ()),
            resource_estimate=ResourceEstimate(dofs=dofs),
        )

    @staticmethod
    def _freeze_modal(
        model: AnalysisModel, request: PlanInput, mesh: FrozenMeshBinding | None
    ) -> FrozenModalInput | None:
        from fea_backend.postprocessing.modal_inputs import freeze_modal_inputs

        return (
            freeze_modal_inputs(model, request.settings.modal, mesh=mesh)
            if request.settings.modal is not None
            else None
        )


def require_frozen_model(
    plan: AnalysisPlan,
    model: AnalysisModel,
) -> None:
    """Pure content integrity shared by the native adapter and future worker handoff."""
    execution = plan.execution
    if execution is None or plan.plan_hash != plan_hash(plan):
        raise BackendError("PLAN_INTEGRITY_INVALID", "Frozen plan payload/hash is invalid")
    if (model.revision_id, model.revision_hash, model.compiled_hash, model.compiler_version) != (
        plan.revision_id,
        execution.mesh.analysis_model_hash if execution.mesh is not None else plan.revision_hash,
        execution.compiled_hash,
        execution.compiler_version,
    ):
        raise BackendError("PLAN_MODEL_MISMATCH", "Compiled model differs from frozen plan")
    actual_compiled_hash = digest(
        json.dumps(
            model.model_dump(mode="json", exclude={"compiled_hash"}),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )
    if (
        actual_compiled_hash != execution.compiled_hash
        or model.settings != execution.settings.compiler
    ):
        raise BackendError("PLAN_MODEL_MISMATCH", "Compiled artifact content/settings changed")
    if execution.mesh is not None:
        binding = execution.mesh
        if (
            binding.source_revision_hash != plan.revision_hash
            or {(e.analysis_id, e.input_id) for e in binding.elements}
            != {(e.analysis_id, e.source_id) for e in model.elements}
            or len(binding.elements) != len(model.elements)
        ):
            raise BackendError("PLAN_MODEL_MISMATCH", "Frozen mesh element map differs")


def require_frozen_adapter(
    plan: AnalysisPlan,
    model: AnalysisModel,
    registry: SolverRegistry,
) -> AvailableAdapter:
    """Worker handoff; authorization and current limits also require M13/M14 revalidation."""
    require_frozen_model(plan, model)
    execution = plan.execution
    assert execution is not None
    available = registry.require(
        (plan.solver.engine, plan.solver.engine_version, plan.solver.adapter_version)
    )
    if (
        available.capabilities != plan.solver
        or available.verification != execution.verification
        or available.registration.postprocessor_version != execution.postprocessor_version
        or available.registration.test_only != execution.test_only
    ):
        raise BackendError(
            "PINNED_ENGINE_UNAVAILABLE", "Frozen verification/version is unavailable"
        )
    return available
