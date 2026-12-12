from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from fea_backend.application.agent.query_scope import QueryContext
from fea_backend.domain.jobs import JobState
from fea_backend.domain.models import Contract, Scalar

ShortText = Annotated[str, Field(min_length=1, max_length=256)]
Prompt = Annotated[str, Field(min_length=1, max_length=2400)]
ObjectRef = Annotated[str, Field(pattern=r"^[a-z][a-z-]*:[A-Za-z0-9_.:-]{1,100}$")]
FrameRef = Annotated[str, Field(pattern=r"^frame:[0-9]{1,16}$")]
Notes = Annotated[tuple[ShortText, ...], Field(max_length=5)]
EgressLevel = Literal["off", "L0"]


class AgentEgressPolicy(Contract):
    level: EgressLevel


CalculatorId = Literal[
    "section-properties",
    "beam-fea",
    "fin-plate-connection",
    "beam-splice-connection",
    "portal-frame",
    "seismic-distribution",
    "plywood-shear-wall",
    "timber-screw-connection",
    "concrete-beam",
    "concrete-column",
    "differential-settlement",
    "raft-slab",
    "nzs1170-loads",
    "timber-beam",
    "pad-footing",
]


class SupportReaction(Contract):
    resultId: UUID
    revisionId: UUID
    caseId: ShortText
    nodeId: ShortText
    component: Literal["FY", "FZ"]
    forceN: Scalar
    quality: Literal["passed", "warning"]


DimensionMM = Annotated[float, Field(strict=True, gt=0, le=1_000_000)]


class RectangularSectionInput(Contract):
    shape: Literal["rectangle"]
    widthMm: DimensionMM
    depthMm: DimensionMM


class CircularSectionInput(Contract):
    shape: Literal["circle"]
    diameterMm: DimensionMM


SectionCalculatorInput = Annotated[
    RectangularSectionInput | CircularSectionInput, Field(discriminator="shape")
]


class CalculatorCard(Contract):
    kind: Literal["calculator"] = "calculator"
    toolId: CalculatorId
    reaction: SupportReaction | None = None
    sectionInput: SectionCalculatorInput | None = None


class AnalysisCard(Contract):
    kind: Literal["analysis"] = "analysis"
    caseId: ShortText | None = None
    analysis: Literal["linear_static", "modal"] = "linear_static"


class TaskCard(Contract):
    kind: Literal["task"] = "task"
    jobId: UUID
    revisionId: UUID
    state: JobState


class ProposalCard(Contract):
    kind: Literal["proposal"] = "proposal"
    modelId: UUID
    branchId: UUID
    revisionId: UUID
    etag: ShortText
    sourceProfile: ShortText


AgentCard = Annotated[
    CalculatorCard | AnalysisCard | TaskCard | ProposalCard, Field(discriminator="kind")
]


class AgentContext(Contract):
    projectId: UUID
    workspace: Literal["fea2d", "fea3d", "pdf"]
    viewInstance: ShortText
    modelId: UUID | None
    branchId: UUID | None
    revisionId: UUID | None
    editGeneration: Annotated[int, Field(ge=0)]
    selected: Annotated[tuple[ObjectRef, ...], Field(max_length=20)]
    caseId: ShortText | None
    resultId: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    jobId: UUID | None = Field(default=None, exclude_if=lambda v: v is None)
    dirty: bool
    stage: Literal["preprocessing", "postprocessing"]
    supportedUiActions: Annotated[tuple[Literal["focus"], ...], Field(max_length=1)]

    @model_validator(mode="after")
    def binding(self) -> Self:
        if self.revisionId and (not self.modelId or not self.branchId):
            raise ValueError("A saved revision requires model and branch bindings")
        return self


SectionValue = Annotated[float, Field(ge=0, strict=True)]


class AgentSectionProperties(Contract):
    """Editor and published section properties in canonical SI units."""

    A: SectionValue
    Iz: SectionValue
    Iy: SectionValue | None = None
    J: SectionValue | None = None
    Ay: SectionValue | None = None
    Az: SectionValue | None = None


class AgentFrame(Contract):
    id: FrameRef
    name: ShortText
    endpoints: Annotated[tuple[ShortText, ...], Field(min_length=2, max_length=2)]
    sectionId: ShortText | None
    sectionName: ShortText | None
    properties: AgentSectionProperties | None = Field(default=None, exclude_if=lambda v: v is None)


class AgentSessionCreate(Contract):
    clientRequestId: UUID


class AgentSession(Contract):
    sessionId: UUID
    cursor: int


class AgentSessionPage(Contract):
    items: tuple[AgentSession, ...]
    nextCursor: int | None = None


class AgentTurn(Contract):
    clientTurnId: UUID
    prompt: Prompt
    context: AgentContext | None = None
    localFrames: Annotated[tuple[AgentFrame, ...], Field(max_length=20)] = ()
    attachmentRefs: Annotated[tuple[ShortText, ...], Field(max_length=8)] = ()
    providerAllowed: bool = False
    mode: Literal[
        "conversation", "sections", "beam", "footing", "checks", "task", "analysis", "restore"
    ] = "conversation"


class AgentDecision(Contract):
    clientRequestId: UUID
    actionId: UUID
    turn: AgentTurn


FocusStatus = Literal["shown", "dismissed", "stale", "unsupported"]


class AgentReceipt(Contract):
    clientRequestId: UUID
    actionId: UUID
    targetId: FrameRef
    status: FocusStatus


class AgentEvidence(Contract):
    id: str
    tool: str
    label: Literal["Model data", "Calculated", "Model check", "Code ref"]
    source: Literal["revision", "local", "result", "guidance"]
    reference: UUID | None = None
    values: dict[str, JsonValue]


class AgentEvent(Contract):
    cursor: int
    turnId: UUID
    kind: Literal["message", "answer", "ask", "frames", "receipt", "error", "step"]
    text: str
    actionId: UUID | None = None
    replyTo: UUID | None = None
    clientRequestId: UUID | None = None
    providerAllowed: bool = False
    attachmentRefs: tuple[ShortText, ...] = ()
    context: AgentContext | None = None
    frames: tuple[AgentFrame, ...] = ()
    source: Literal["revision", "local"] | None = None
    showProperties: bool = False
    errorCode: str | None = None
    targetId: FrameRef | None = None
    status: FocusStatus | None = None
    evidence: tuple[AgentEvidence, ...] = Field(default=(), exclude_if=lambda v: not v)
    assumptions: Notes = Field(default=(), exclude_if=lambda v: not v)
    missingInputs: Notes = Field(default=(), exclude_if=lambda v: not v)
    suggestions: Notes = Field(default=(), exclude_if=lambda v: not v)
    step: int | None = Field(default=None, exclude_if=lambda v: v is None)
    cards: tuple[AgentCard, ...] = Field(default=(), exclude_if=lambda v: not v)
    queryContext: QueryContext | None = Field(default=None, exclude=True)


class AgentTimeline(Contract):
    sessionId: UUID
    cursor: int
    events: tuple[AgentEvent, ...]
    hasMore: bool = False


class AgentAnswer(Contract):
    kind: Literal["answer", "ask"]
    answer: Prompt
    evidence: Annotated[tuple[ShortText, ...], Field(max_length=5)] = ()
    assumptions: Notes = ()
    missing_inputs: Notes = ()
    suggestions: Notes = ()


class AgentToolArgs(Contract):
    targets: Annotated[
        tuple[Annotated[int, Field(ge=1, le=20, strict=True)], ...], Field(max_length=20)
    ] = ()
    scope: Literal["selection", "previous"] = "selection"


class AgentTool(Contract):
    kind: Literal["call_tool"]
    name: ShortText
    args: dict[str, JsonValue]
