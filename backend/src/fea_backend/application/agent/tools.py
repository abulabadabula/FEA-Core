"""Typed tools bound to the authorized workspace, never to provider-supplied IDs."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import Field, JsonValue, ValidationError, field_validator

from fea_backend.application.agent.contracts import (
    AgentCard,
    AgentContext,
    AgentFrame,
    AgentToolArgs,
    AnalysisCard,
    CalculatorCard,
    CalculatorId,
    ProposalCard,
    SectionCalculatorInput,
    SupportReaction,
    TaskCard,
)
from fea_backend.application.jobs.service import JobService
from fea_backend.application.models.service import ModelService, etag
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.domain.contracts import ResultField
from fea_backend.domain.execution import PublishedModalResult, PublishedResult
from fea_backend.domain.models import Contract, StaticCase
from fea_backend.domain.publication import RevisionDetail
from fea_backend.domain.queries import ResultQuery
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError

Source = Literal["revision", "local", "result", "guidance"]
Label = Literal["Model data", "Calculated", "Model check", "Code ref"]
PAGE_SIZE = 6
RESULT_FIELDS = get_args(ResultField.model_fields["field"].annotation)


class Observation(Contract):
    source: Source
    reference: UUID | None = None
    values: dict[str, JsonValue]
    counts: dict[str, JsonValue]
    cards: tuple[AgentCard, ...] = ()


class FrameObservation(Observation):
    frames: tuple[AgentFrame, ...]
    show_properties: bool


@dataclass
class Workspace:
    identity: AuthenticatedIdentity
    project: UUID
    context: AgentContext | None
    revision: RevisionDetail | None
    results: ResultQueries | None
    frames: Callable[[AgentToolArgs, bool], FrameObservation]
    models: ModelService | None = None
    jobs: JobService | None = None

    def saved(self) -> RevisionDetail:
        if self.context is None or self.context.dirty or self.revision is None:
            raise BackendError("PRECONDITION_FAILED", "Save or open the current model revision.")
        return self.revision

    def result(self) -> PublishedResult | PublishedModalResult:
        revision = self.saved()
        if self.results is None or self.context is None or self.context.resultId is None:
            raise BackendError("PRECONDITION_FAILED", "Open a published result for this revision.")
        value = self.results.results.get_any(self.identity, self.project, self.context.resultId)
        if value.revision_id != revision.metadata.revision_id:
            raise BackendError("RESOURCE_NOT_FOUND", "The result does not match the revision.")
        if isinstance(value, PublishedResult | PublishedModalResult):
            return value
        raise BackendError("RESULT_ANALYSIS_UNSUPPORTED", "Select a static or modal result.")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: type[Contract]
    output_schema: type[Observation]
    permission: str
    label: Label
    execute: Callable[[Workspace, dict[str, JsonValue]], Observation]
    mode: Literal["read", "review", "client"] = "read"

    def declaration(self) -> dict[str, JsonValue]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema.model_json_schema(),
        }


def tool[Args: Contract, Output: Observation](
    name: str,
    description: str,
    inputs: type[Args],
    output: type[Output],
    permission: str,
    label: Label,
    handler: Callable[[Workspace, Args], Output],
    *,
    mode: Literal["read", "review", "client"] = "read",
) -> Tool:
    def execute(workspace: Workspace, values: dict[str, JsonValue]) -> Observation:
        try:
            args = inputs.model_validate(values)
        except ValidationError:
            raise BackendError(
                "AGENT_TOOL_INPUT_INVALID", "Invalid arguments for this tool."
            ) from None
        return output.model_validate(handler(workspace, args))

    return Tool(name, description, inputs, output, permission, label, execute, mode)


class Empty(Contract):
    pass


class ModelDataArgs(Contract):
    category: Literal["elements", "sections", "materials", "loads", "supports", "cases"]
    offset: Annotated[int, Field(ge=0, le=10000, strict=True)] = 0


class StaticFieldArgs(Contract):
    field: Annotated[str, Field(json_schema_extra={"enum": list(RESULT_FIELDS)})]
    component: (
        Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Za-z][A-Za-z0-9_]*$")]
        | None
    ) = None

    @field_validator("field")
    @classmethod
    def valid_field(cls, field: str) -> str:
        if field not in RESULT_FIELDS:
            raise ValueError("Unsupported result field")
        return field


class ResultRowsArgs(StaticFieldArgs):
    use_selection: bool = True


def model_summary(workspace: Workspace, _: Empty) -> Observation:
    revision = workspace.saved()
    model = revision.canonical_model
    counts = {
        "nodes": len(model.nodes),
        "elements": len(model.elements),
        "sections": len(model.sections),
        "materials": len(model.materials),
        "supports": len(model.supports),
        "loads": len(model.loads),
        "load_cases": len(model.load_cases),
    }
    return Observation(
        source="revision",
        reference=revision.metadata.revision_id,
        counts=counts,
        values={
            **counts,
            "dimension": model.dimension,
            "up_axis": model.coordinate_system.up_axis,
            "units": model.units.model_dump(mode="json"),
        },
    )


# Limit even local evidence to the fields used by the engineering read tools.
MODEL_FIELDS = {
    "elements": {"kind"},
    "sections": {"kind", "A", "Iy", "Iz", "J", "Ay", "Az", "thickness"},
    "materials": {"kind", "E", "G", "nu", "mass_density"},
    "loads": {"kind", "coordinate_system", "force", "moment", "value", "pressure", "edge"},
    "supports": {"fixed_dofs", "coordinate_system"},
    "cases": {"kind"},
}


def model_data(workspace: Workspace, args: ModelDataArgs) -> Observation:
    revision = workspace.saved()
    model = revision.canonical_model
    tables: dict[str, Sequence[Contract]] = {
        "elements": model.elements,
        "sections": model.sections,
        "materials": model.materials,
        "loads": model.loads,
        "supports": model.supports,
        "cases": model.load_cases,
    }
    table = tables[args.category]
    rows = table[args.offset : args.offset + PAGE_SIZE]
    data = {
        "category": args.category,
        "count": len(table),
        "offset": args.offset,
        "has_more": args.offset + len(rows) < len(table),
    }
    fields = MODEL_FIELDS[args.category]
    identifiers = {
        "id",
        "section_id",
        "node_ids",
        "material_id",
        "target_id",
        "pattern_id",
        "node_id",
    }
    return Observation(
        source="revision",
        reference=revision.metadata.revision_id,
        counts=data,
        values={
            **data,
            "rows": [row.model_dump(mode="json", include=fields | identifiers) for row in rows],
        },
    )


def model_checks(workspace: Workspace, _: Empty) -> Observation:
    revision = workspace.saved()
    model = revision.canonical_model
    connected = {node.id: set[str]() for node in model.nodes}
    attached: set[str] = set()
    for item in (*model.elements, *model.constraints):
        nodes = [node for node in item.node_ids if node in connected]
        attached.update(nodes)
        if nodes:
            connected[nodes[0]].update(nodes[1:])
            for node in nodes[1:]:
                connected[node].add(nodes[0])
    isolated = [node.id for node in model.nodes if node.id not in attached]
    supported_nodes = {support.node_id for support in model.supports if support.fixed_dofs}
    unexplored = attached.copy()
    unrestrained = []
    for node in sorted(attached):
        if node not in unexplored:
            continue
        unexplored.remove(node)
        visited = [node]
        for member in visited:
            neighbours = connected[member] & unexplored
            visited.extend(neighbours)
            unexplored.difference_update(neighbours)
        if supported_nodes.isdisjoint(visited):
            unrestrained.append(node)
    restrained = {dof for support in model.supports for dof in support.fixed_dofs}
    dofs = ("UX", "UY", "RZ") if model.dimension == 2 else ("UX", "UY", "UZ", "RX", "RY", "RZ")
    counts = {
        "isolated_node_count": len(isolated),
        "connected_groups_without_direct_support": len(unrestrained),
        "support_count": len(model.supports),
    }
    data = {
        **counts,
        "directly_unrestrained_dof_directions": [dof for dof in dofs if dof not in restrained],
        "basis": "Topology and direct restraints only. No stability or design verification.",
    }
    return Observation(
        source="revision",
        reference=revision.metadata.revision_id,
        counts=counts,
        values={
            **data,
            "isolated_node_examples": isolated[:PAGE_SIZE],
            "unsupported_group_examples": unrestrained[:PAGE_SIZE],
        },
    )


def result_summary(workspace: Workspace, _: Empty) -> Observation:
    result = workspace.result()
    if isinstance(result, PublishedModalResult):
        modes = result.header.normalization.summary.modes
        counts = {"mode_count": len(modes)}
        rows = [
            mode.model_dump(
                mode="json",
                include={
                    "index",
                    "frequency_hz",
                    "period_s",
                    "effective_mass_xyz_kg",
                    "residual_relative",
                },
            )
            for mode in modes[:PAGE_SIZE]
        ]
        data = {**counts, "analysis": "modal", "modes": rows}
        return Observation(source="result", reference=result.result_id, counts=counts, values=data)
    summary = result.header.normalization.summary
    counts = {"case_count": len(summary.case_ids), "field_rows": summary.field_rows}
    data = {
        **counts,
        "analysis": "linear_static",
        "quality": result.quality,
        "extrema_basis": summary.extrema_basis,
    }
    return Observation(
        source="result",
        reference=result.result_id,
        counts=counts,
        values={
            **data,
            "case_ids": list(summary.case_ids[:PAGE_SIZE]),
            "has_more_cases": len(summary.case_ids) > PAGE_SIZE,
        },
    )


def result_extremes(workspace: Workspace, args: StaticFieldArgs) -> Observation:
    result = workspace.result()
    if not isinstance(result, PublishedResult):
        raise BackendError("RESULT_ANALYSIS_UNSUPPORTED", "Open a published static result.")
    summary = result.header.normalization.summary
    rows = [
        row
        for row in summary.extrema
        if row.field == args.field and (args.component is None or row.component == args.component)
    ]
    counts = {"extrema_count": len(rows)}
    metadata = {
        **counts,
        "basis": summary.extrema_basis,
        "quality": result.quality,
        "scope": "All result cases",
        "has_more": len(rows) > PAGE_SIZE,
    }
    return Observation(
        source="result",
        reference=result.result_id,
        counts=counts,
        values={**metadata, "rows": [row.model_dump(mode="json") for row in rows[:PAGE_SIZE]]},
    )


def result_rows(workspace: Workspace, args: ResultRowsArgs) -> Observation:
    result = workspace.result()
    if not isinstance(result, PublishedResult):
        raise BackendError("RESULT_ANALYSIS_UNSUPPORTED", "Open a published static result.")
    assert workspace.context is not None and workspace.results is not None
    context = workspace.context
    case = context.caseId
    if case is None or case not in result.header.normalization.summary.case_ids:
        raise BackendError("PRECONDITION_FAILED", "Choose a case shown in the current result.")
    entities = tuple(dict.fromkeys(context.selected)) if args.use_selection else ()
    if args.use_selection and not entities:
        raise BackendError("PRECONDITION_FAILED", "Select the result entities to inspect.")
    page = workspace.results.query(
        workspace.identity,
        workspace.project,
        result.result_id,
        ResultQuery(
            field=args.field,
            case_ids=(case,),
            entity_ids=entities,
            components=(args.component,) if args.component else (),
            limit=PAGE_SIZE,
        ),
    )
    counts = {"returned_rows": len(page.rows), "has_more": page.next_cursor is not None}
    fields = {
        "field",
        "unit",
        "coordinate_system",
        "components",
        "component_names",
        "availability",
        "location",
        "station",
        "side",
    }
    return Observation(
        source="result",
        reference=page.result_id,
        counts=counts,
        values={
            **counts,
            "quality": page.quality,
            "case_id": case,
            "rows": [
                row.model_dump(mode="json", include=fields | {"entity_id"}) for row in page.rows
            ],
        },
    )


class CalculatorArgs(Contract):
    tool_id: CalculatorId
    inputs: SectionCalculatorInput | None = None


def calculator(workspace: Workspace, args: CalculatorArgs) -> Observation:
    if args.inputs is not None and args.tool_id != "section-properties":
        raise BackendError("AGENT_TOOL_INPUT_INVALID", "Enter inputs in the calculator's own form.")
    return Observation(
        source="guidance",
        values={"calculator": args.tool_id, "execution": "browser"},
        counts={},
        cards=(CalculatorCard(toolId=args.tool_id, sectionInput=args.inputs),),
    )


def footing_reaction(workspace: Workspace, _: Empty) -> Observation:
    result = workspace.result()
    revision = workspace.saved()
    context = workspace.context
    assert context is not None and workspace.results is not None
    model = revision.canonical_model
    if not isinstance(result, PublishedResult):
        raise BackendError("PRECONDITION_FAILED", "Open a published static result.")
    case = next(
        (
            case
            for case in model.load_cases
            if isinstance(case, StaticCase) and case.id == context.caseId
        ),
        None,
    )
    if (
        case is None
        or len(case.patterns) != 1
        or case.patterns[0].factor != 1
        or case.id not in result.header.normalization.summary.case_ids
    ):
        raise BackendError(
            "PRECONDITION_FAILED", "Select a static case with one unfactored load pattern."
        )
    if len(context.selected) != 1:
        raise BackendError("PRECONDITION_FAILED", "Select one support in the published result.")
    node_id = context.selected[0]
    up = model.coordinate_system.up_axis
    component: Literal["FY", "FZ"] = "FY" if up == "Y" else "FZ"
    if not any(node_id == item.node_id and f"U{up}" in item.fixed_dofs for item in model.supports):
        raise BackendError("PRECONDITION_FAILED", "Select a support with vertical restraint.")
    page = workspace.results.query(
        workspace.identity,
        workspace.project,
        result.result_id,
        ResultQuery(
            field="support_force",
            case_ids=(case.id,),
            entity_ids=(node_id,),
            components=(component,),
            limit=2,
        ),
    )
    if len(page.rows) != 1 or page.next_cursor is not None:
        raise BackendError("PRECONDITION_FAILED", "A unique support reaction is required.")
    row = page.rows[0]
    if (
        row.unit != "N"
        or row.coordinate_system != "global"
        or row.location != "support"
        or row.component_names != (component,)
        or len(row.components) != 1
        or row.components[0] is None
        or (row.availability and not row.availability[0])
    ):
        raise BackendError("PRECONDITION_FAILED", "A verified vertical reaction is unavailable.")
    reaction = SupportReaction(
        resultId=result.result_id,
        revisionId=result.revision_id,
        caseId=case.id,
        nodeId=node_id,
        component=component,
        forceN=row.components[0],
        quality=result.quality,
    )
    return Observation(
        source="result",
        reference=result.result_id,
        values=reaction.model_dump(mode="json"),
        counts={"support_count": 1},
        cards=(CalculatorCard(toolId="pad-footing", reaction=reaction),),
    )


class AnalysisReviewArgs(Contract):
    analysis: Literal["linear_static", "modal"] = "linear_static"
    case_number: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None


def analysis_review(workspace: Workspace, args: AnalysisReviewArgs) -> Observation:
    revision = workspace.saved()
    cases = [case for case in revision.canonical_model.load_cases if case.kind == args.analysis]
    if not cases or (args.case_number is not None and args.case_number > len(cases)):
        raise BackendError("PRECONDITION_FAILED", "Define or select an analysis case first.")
    case = cases[args.case_number - 1] if args.case_number is not None else None
    return Observation(
        source="revision",
        reference=revision.metadata.revision_id,
        counts={"case_count": len(cases)},
        values={"analysis": args.analysis, "case_id": case.id if case else None},
        cards=(AnalysisCard(analysis=args.analysis, caseId=case.id if case else None),),
    )


def inspect_task(workspace: Workspace, _: Empty) -> Observation:
    revision = workspace.saved()
    if workspace.context is None or workspace.context.jobId is None or workspace.jobs is None:
        raise BackendError("PRECONDITION_FAILED", "Open an analysis task for the current revision.")
    job = workspace.jobs.get(workspace.identity, workspace.project, workspace.context.jobId)
    if job.revision_id != revision.metadata.revision_id or job.kind != "analysis":
        raise BackendError("RESOURCE_NOT_FOUND", "The task does not match this revision.")
    return Observation(
        source="result",
        counts={},
        reference=job.job_id,
        values={"state": job.state, "phase": job.phase, "error_code": job.error_code},
        cards=(TaskCard(jobId=job.job_id, revisionId=job.revision_id, state=job.state),),
    )


def review_restore(workspace: Workspace, _: Empty) -> Observation:
    revision = workspace.saved().metadata
    if workspace.models is None:
        raise BackendError("PRECONDITION_FAILED", "Model proposals are unavailable.")
    branch = next(
        (
            branch
            for branch in workspace.models.branches(
                workspace.identity, workspace.project, revision.model_id
            )
            if branch.branch_id == revision.branch_id
            and branch.head_revision_id == revision.revision_id
        ),
        None,
    )
    if branch is None:
        raise BackendError(
            "PRECONDITION_FAILED", "Open the current branch head before proposing a restore."
        )
    return Observation(
        source="revision",
        reference=revision.revision_id,
        counts={},
        values={"proposal": "restore"},
        cards=(
            ProposalCard(
                modelId=revision.model_id,
                branchId=branch.branch_id,
                revisionId=revision.revision_id,
                etag=etag("branch", branch.branch_id, branch.version),
                sourceProfile=revision.source_profile,
            ),
        ),
    )


class GuidanceArgs(Contract):
    topic: Literal["pad_footing", "toolbox_inputs", "numerical_quality", "modal_shapes"]


GUIDANCE = {
    "pad_footing": (
        "Pad Footing calculator",
        "The calculator takes permanent, imposed, wind and earthquake column actions separately "
        "and forms its own combinations. Review load classification, other column actions, "
        "soil properties and geometry before relying on a calculation.",
    ),
    "toolbox_inputs": (
        "Toolbox",
        "Calculator pages show units and separate editable inputs from calculated values. "
        "Review the example inputs and replace them with project values before using the output.",
    ),
    "numerical_quality": (
        "FEA-Core results",
        "Static numerical quality checks assess the published analysis result. "
        "They do not perform a structural design code check.",
    ),
    "modal_shapes": (
        "FEA-Core modal results",
        "Modal shapes are normalized patterns. Use the reported frequencies and periods "
        "with their stated units. The shape amplitudes are not physical displacements.",
    ),
}


def app_guidance(workspace: Workspace, args: GuidanceArgs) -> Observation:
    title, summary = GUIDANCE[args.topic]
    return Observation(source="guidance", counts={}, values={"title": title, "summary": summary})


TOOLS = {
    item.name: item
    for item in (
        tool(
            "query_frame_sections",
            "Read section assignments for selected or previous frames.",
            AgentToolArgs,
            FrameObservation,
            "model:read",
            "Model data",
            lambda workspace, args: workspace.frames(args, False),
        ),
        tool(
            "query_frame_section_properties",
            "Read section assignments and SI properties.",
            AgentToolArgs,
            FrameObservation,
            "model:read",
            "Model data",
            lambda workspace, args: workspace.frames(args, True),
        ),
        tool(
            "locate_frames",
            "Prepare Locate buttons for the selected or previous frames.",
            AgentToolArgs,
            FrameObservation,
            "model:read",
            "Model data",
            lambda workspace, args: workspace.frames(args, False),
        ),
        tool(
            "read_model_summary",
            "Read counts, dimension, up direction and units of a saved model.",
            Empty,
            Observation,
            "model:read",
            "Model data",
            model_summary,
        ),
        tool(
            "read_model_data",
            "Read a bounded page of canonical elements, sections, materials, loads, "
            "supports or cases in SI.",
            ModelDataArgs,
            Observation,
            "model:read",
            "Model data",
            model_data,
        ),
        tool(
            "check_model_topology",
            "Check isolated nodes and directions with no direct restraint. "
            "This does not assess stability.",
            Empty,
            Observation,
            "model:read",
            "Model check",
            model_checks,
        ),
        tool(
            "read_result_summary",
            "Read the current published result cases or confirmed modal frequencies and mass.",
            Empty,
            Observation,
            "results:read",
            "Calculated",
            result_summary,
        ),
        tool(
            "read_result_extremes",
            "Read verified static extrema across all result cases for a field "
            "and optional component.",
            StaticFieldArgs,
            Observation,
            "results:read",
            "Calculated",
            result_extremes,
        ),
        tool(
            "read_result_values",
            "Read a bounded page of current case values, e.g. support_force, support_moment "
            "or story_drift_ratio. Use the current selection to narrow to specific entities.",
            ResultRowsArgs,
            Observation,
            "results:read",
            "Calculated",
            result_rows,
        ),
        tool(
            "run_calc",
            "Offer a browser calculator for user-reviewed inputs. Optional inputs apply only "
            "to section-properties, with explicit rectangle or circle dimensions in mm.",
            CalculatorArgs,
            Observation,
            "model:read",
            "Model data",
            calculator,
            mode="client",
        ),
        tool(
            "prefill_pad_footing",
            "Offer an unfactored vertical support reaction for Pad Footing.",
            Empty,
            Observation,
            "results:read",
            "Calculated",
            footing_reaction,
            mode="client",
        ),
        tool(
            "review_analysis",
            "Prepare an analysis settings card. The user must review and run.",
            AnalysisReviewArgs,
            Observation,
            "analysis:submit",
            "Model data",
            analysis_review,
            mode="review",
        ),
        tool(
            "inspect_analysis_task",
            "Read the current authorized analysis task state.",
            Empty,
            Observation,
            "results:read",
            "Model data",
            inspect_task,
        ),
        tool(
            "review_revision_restore",
            "Offer an ETag-bound proposal to restore a saved revision.",
            Empty,
            Observation,
            "model:write",
            "Model data",
            review_restore,
            mode="review",
        ),
        tool(
            "read_app_guidance",
            "Read app-authored guidance on toolbox inputs and results.",
            GuidanceArgs,
            Observation,
            "model:read",
            "Code ref",
            app_guidance,
        ),
    )
}
