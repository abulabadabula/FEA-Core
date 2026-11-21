"""Verified native rectangular MITC4/EB production adapter."""

import json
from importlib.metadata import version
from uuid import UUID

from pydantic import ValidationError

from fea_backend.domain.contracts import (
    AnalysisModel,
    AnalysisPlan,
    CapabilityRule,
    RawResult,
    ResultBundle,
    ResultManifest,
    SolverCapabilities,
)
from fea_backend.domain.models import CanonicalModel, Constraint, Issue, SurfaceSection
from fea_backend.domain.numerics import SparseMatrix
from fea_backend.domain.planning import SolverOption
from fea_backend.domain.shell_results import ShellRawData
from fea_backend.errors import BackendError
from fea_backend.preprocessing.geometry import dot, point_on_segment
from fea_backend.preprocessing.shell_geometry import require_surface_load, surface_geometry
from fea_backend.solvers.base import PreparedAnalysis
from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter, Native3DOptions
from fea_backend.solvers.native.frame3d.kernel import segments
from fea_backend.solvers.native.kernel import _case_factors
from fea_backend.solvers.native.shell.kernel import solve, validate
from fea_backend.solvers.native.shell.version import (
    ADAPTER_VERSION as ADAPTER_VERSION,
)
from fea_backend.solvers.native.shell.version import (
    ENGINE as ENGINE,
)
from fea_backend.solvers.native.shell.version import (
    RAW_SCHEMA as RAW_SCHEMA,
)
from fea_backend.solvers.native.shell.version import (
    RECOVERY_VERSION as RECOVERY_VERSION,
)


class NativeShellAdapter:
    allows_connections = False
    raw_schema = RAW_SCHEMA
    adapter_identity = ADAPTER_VERSION
    recovery_identity = RECOVERY_VERSION

    def initialize(self) -> None:
        Native3DAdapter().initialize()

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
                    shell_policies=(
                        "planar_surface_cartesian",
                        "rectangular_surface_cartesian",
                        "mitc4_rectangular_cartesian",
                    ),
                    constraint_policies=("reject",),
                    rule_id="native-planar-mitc4-spatial-eb/3",
                    # All three policies have independent verification fixtures.
                    dimension=3,
                    formulation="planar-q4-mitc4-and-spatial-eb",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    elements=("surface:Shell-Thick", "frame3d:euler_bernoulli"),
                    requires_any_elements=("surface:Shell-Thick",),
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
                        "surface_traction:local",
                        "surface_traction:global",
                        "normal_pressure:local",
                        "self_weight",
                    ),
                    outputs=(
                        "nodal_translation",
                        "nodal_rotation",
                        "support_force",
                        "support_moment",
                        "member_force",
                        "member_displacement",
                        "shell_membrane_force",
                        "shell_bending_moment",
                        "shell_shear_force",
                        "shell_surface_stress",
                    ),
                ),
            )
            + self.surface_rules(),
        )

    @staticmethod
    def surface_rules() -> tuple[CapabilityRule, ...]:
        common = (
            "nodal_translation",
            "nodal_rotation",
            "support_force",
            "support_moment",
            "member_force",
            "member_displacement",
            "shell_surface_stress",
        )
        result = []
        for behavior, outputs in (
            ("Membrane", ("shell_membrane_force",)),
            ("Plate-Thin", ("shell_bending_moment", "shell_shear_force")),
            ("Shell-Thin", ("shell_membrane_force", "shell_bending_moment", "shell_shear_force")),
        ):
            result.append(
                CapabilityRule(
                    shell_policies=("planar_surface_cartesian", "rectangular_surface_cartesian"),
                    constraint_policies=("reject",),
                    rule_id=f"native-rectangular-{behavior.lower()}-eb/2",
                    dimension=3,
                    formulation=f"rectangular-{behavior.lower()}-spatial-eb",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    elements=(f"surface:{behavior}", "frame3d:euler_bernoulli"),
                    requires_any_elements=(f"surface:{behavior}",),
                    materials=("isotropic_elastic",),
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
                        "surface_traction:local",
                        "surface_traction:global",
                        "self_weight",
                    )
                    + (() if behavior == "Membrane" else ("normal_pressure:local",)),
                    outputs=common + outputs,
                )
            )
        result[0] = result[0].model_copy(
            update={
                "rule_id": "native-planar-cst-q4-membrane-eb/3",
                "formulation": "planar-cst-q4-membrane-spatial-eb",
            }
        )
        base = result[-1]
        result.append(
            base.model_copy(
                update={
                    "rule_id": "native-rectangular-mixed-surfaces-eb/2",
                    "formulation": "rectangular-distinct-surfaces-spatial-eb",
                    "elements": (
                        "surface:Membrane",
                        "surface:Plate-Thin",
                        "surface:Shell-Thin",
                        "surface:Shell-Thick",
                        "frame3d:euler_bernoulli",
                    ),
                    "requires_any_elements": ("surface:Shell-Thin", "surface:Shell-Thick"),
                }
            )
        )
        return tuple(result)

    def validate(
        self, model: AnalysisModel, options: tuple[SolverOption, ...]
    ) -> tuple[Issue, ...]:
        try:
            settings = Native3DOptions.parse(options)
            if (model.spatial_reduction is not None) != self.allows_connections:
                raise BackendError(
                    "UNSUPPORTED_FEATURE", "Use the explicit spatial connection engine/policy"
                )
            if settings.split_at_existing_nodes and any(
                e.rigid_ends is not None for e in model.elements
            ):
                raise BackendError(
                    "UNSUPPORTED_FEATURE", "Rigid-end members require explicit source segmentation"
                )
            validate(model)
            _case_factors(model, None)
            materials = {m.id: m for m in model.materials}
            patches: dict[str, list[Constraint]] = {}
            translations_by_node: dict[str, set[str]] = {n.source_id: set() for n in model.nodes}
            if self.allows_connections:
                source = CanonicalModel.model_validate(
                    json.loads(model.canonical_snapshot)["model"]
                )
                for constraint in source.constraints:
                    if constraint.kind == "Body" and constraint.body is not None:
                        patches.setdefault(constraint.body.reference_node_id, []).append(constraint)
                for entry in model.dof_map.entries:
                    if entry.dof.startswith("U"):
                        translations_by_node[entry.node_id].add(entry.dof)
            for e in model.elements:
                if e.kind in {"shell3", "shell4"}:
                    section = e.section
                    assert isinstance(section, SurfaceSection)
                    material = materials[section.material_id]
                    if material.nu is None or material.nu >= 0.49:
                        raise BackendError(
                            "SHELL_PARAMETERS_UNSUPPORTED", "Shell requires explicit nu<0.49"
                        )
                    points = tuple(model.nodes[i].coordinates for i in e.node_indices)
                    surface_geometry(points, e.formulation, model.settings.shell_policy)
                    if (
                        e.formulation in {"Plate-Thin", "Shell-Thin"}
                        or model.settings.shell_policy == "planar_surface_cartesian"
                    ):
                        for node_index, node in enumerate(model.nodes):
                            if node_index in e.node_indices:
                                continue
                            if self.allows_connections and node.generated_for_member is not None:
                                continue
                            if node.source_id in patches:
                                # An explicit distributed rigid patch owns this edge connection.
                                # Require both vertices and every active wall translation.
                                connected_edges = []
                                for j in range(len(points)):
                                    vertices = {
                                        model.nodes[e.node_indices[k]].source_id
                                        for k in (j, (j + 1) % len(points))
                                    }
                                    translations = set().union(
                                        *(translations_by_node[v] for v in vertices)
                                    )
                                    if any(
                                        c.kind == "Body"
                                        and c.body is not None
                                        and c.body.reference_node_id == node.source_id
                                        and vertices <= set(c.node_ids)
                                        and translations <= set(c.dofs)
                                        for c in patches[node.source_id]
                                    ):
                                        connected_edges.append(j)
                                if connected_edges and all(
                                    j in connected_edges
                                    for j in range(len(points))
                                    if point_on_segment(
                                        node.coordinates,
                                        points[j],
                                        points[(j + 1) % len(points)],
                                        model.settings.length_tolerance,
                                    )
                                ):
                                    continue
                            if any(
                                point_on_segment(
                                    node.coordinates,
                                    points[j],
                                    points[(j + 1) % len(points)],
                                    model.settings.length_tolerance,
                                )
                                for j in range(len(points))
                            ):
                                raise BackendError(
                                    "SHELL_CONNECTION_UNSUPPORTED",
                                    "Surface edges require matching vertices; "
                                    "hanging nodes are unverified",
                                )
            elements = {e.analysis_id: e for e in model.elements}
            for load in model.loads:
                if load.kind == "surface_traction":
                    target = elements[load.target_analysis_id]
                    local = (
                        load.values
                        if load.coordinate_system == "local"
                        else tuple(dot(row, load.values) for row in target.local_axes)
                    )
                    require_surface_load(target.formulation, (local[0], local[1], local[2]))
            frames = model.model_copy(
                update={"elements": tuple(e for e in model.elements if e.kind == "frame3d")}
            )
            for segment in segments(frames, settings.split_at_existing_nodes):
                if any(len(model.nodes[i].dof_indices) != 6 for i in segment.node_indices):
                    raise BackendError(
                        "SHELL_CONNECTION_UNSUPPORTED",
                        "Beam split needs explicit compatible six-DOF nodes",
                    )
        except ValidationError:
            return (
                Issue(
                    code="SHELL_SETTINGS_UNSUPPORTED",
                    message="Invalid shell setting",
                    stage="capability",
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
            or execution.result_schema_version != self.raw_schema
            or execution.recovery_version != self.recovery_identity
            or execution.result_stage != "raw"
            or execution.postprocessor_version is not None
        ):
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen MITC4 implementation differs")
        problems = self.validate(model, execution.settings.solver_options)
        if problems:
            raise BackendError(problems[0].code, problems[0].message)
        post = execution.settings.postprocessing
        if post is not None and (post.combinations or post.envelopes):
            raise BackendError(
                "UNSUPPORTED_FEATURE", "Derived shell combinations/envelopes are not verified"
            )
        options = Native3DOptions.parse(execution.settings.solver_options)
        cases = len(plan.request.case_ids)
        observations = cases * sum(
            1 if e.kind == "shell3" else (9 if e.formulation in {"Plate-Thin", "Shell-Thin"} else 4)
            for e in model.elements
            if e.kind in {"shell3", "shell4"}
        )
        if observations > 100_000:
            raise BackendError("SHELL_RESOURCE_LIMIT", "Shell point budget exceeded")
        minimum = (
            len(model.dof_map.entries) * cases * 8 * 8
            + len(model.elements) * 576 * 128
            + observations * 4096
        )
        if minimum > execution.budgets.memory_mib * 1024 * 1024:
            raise BackendError(
                "PLAN_BUDGET_EXCEEDED", "Known shell storage exceeds frozen memory budget"
            )
        return PreparedAnalysis(model=model, plan=plan, payload=options.model_dump_json().encode())

    def solve(self, prepared: PreparedAnalysis, attempt_id: UUID) -> RawResult:
        checked = self.prepare(prepared.model, prepared.plan)
        if checked.payload != prepared.payload:
            raise BackendError("PLAN_INTEGRITY_INVALID", "Prepared shell settings changed")
        options = Native3DOptions.model_validate_json(checked.payload)
        result = solve(
            prepared.model,
            prepared.plan.request.case_ids,
            split=options.split_at_existing_nodes,
            stations=options.member_stations,
            condition_limit=options.condition_limit,
            residual_tolerance=options.residual_tolerance,
        )
        model, plan = prepared.model, prepared.plan
        K = result.stiffness
        return RawResult(
            attempt_id=attempt_id,
            fields=(),
            diagnostics=(
                Issue(
                    code="RAW_RESULT_UNCERTIFIED",
                    stage="numerical",
                    severity="info",
                    message="Shell raw requires frozen independent shared postprocessing",
                ),
            ),
            shell_data=ShellRawData(
                schema_version=self.raw_schema,
                engine=plan.solver.engine,
                spatial_reduction=model.spatial_reduction,
                connection_cases=result.connection_cases,
                revision_id=model.revision_id,
                revision_hash=model.revision_hash,
                plan_id=plan.plan_id,
                plan_hash=plan.plan_hash,
                compiled_hash=model.compiled_hash,
                engine_version=plan.solver.engine_version,
                adapter_version=self.adapter_identity,
                recovery_version=self.recovery_identity,
                dof_map=model.dof_map,
                nodes=model.nodes,
                stiffness=SparseMatrix(
                    size=K.shape[0],
                    indptr=tuple(int(v) for v in K.indptr),
                    indices=tuple(int(v) for v in K.indices),
                    data=tuple(K.data),
                ),
                cases=result.cases,
                shells=result.shells,
                submembers=result.submembers,
                condition_estimate=result.condition_estimate,
                factorizations=result.factorizations,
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
