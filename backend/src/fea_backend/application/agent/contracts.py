from typing import Annotated, Literal, Self, cast
from uuid import UUID

from pydantic import Field, TypeAdapter, model_validator

from fea_backend.domain.models import Contract

ShortText = Annotated[str, Field(min_length=1, max_length=256)]
Prompt = Annotated[str, Field(min_length=1, max_length=1000)]
ObjectRef = Annotated[str, Field(pattern=r"^[a-z][a-z-]*:[A-Za-z0-9_.:-]{1,100}$")]
FrameRef = Annotated[str, Field(pattern=r"^frame:[0-9]{1,16}$")]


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
    mode: Literal["conversation", "sections"] = "conversation"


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


class AgentEvent(Contract):
    cursor: int
    turnId: UUID
    kind: Literal["message", "answer", "ask", "frames", "receipt", "error"]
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


class AgentTimeline(Contract):
    sessionId: UUID
    cursor: int
    events: tuple[AgentEvent, ...]
    hasMore: bool = False


class AgentAnswer(Contract):
    kind: Literal["answer"]
    text: Prompt


class AgentAsk(Contract):
    kind: Literal["ask"]
    text: Prompt


class AgentToolArgs(Contract):
    targets: Annotated[
        tuple[Annotated[int, Field(ge=1, le=20, strict=True)], ...], Field(max_length=20)
    ] = ()
    scope: Literal["selection", "previous"] = "selection"


class AgentTool(Contract):
    kind: Literal["call_tool"]
    name: Literal["query_frame_sections", "query_frame_section_properties", "locate_frames"]
    args: AgentToolArgs


AgentIntent = Annotated[AgentAnswer | AgentAsk | AgentTool, Field(discriminator="kind")]
INTENT: TypeAdapter[AgentIntent] = TypeAdapter(cast(type[AgentIntent], AgentIntent))
