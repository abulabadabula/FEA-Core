import json
from collections.abc import Callable
from typing import Literal
from uuid import UUID, uuid4

from fea_backend.application.agent.contracts import (
    AgentContext,
    AgentDecision,
    AgentEgressPolicy,
    AgentEvent,
    AgentFrame,
    AgentReceipt,
    AgentSectionProperties,
    AgentTimeline,
    AgentToolArgs,
    AgentTurn,
    EgressLevel,
)
from fea_backend.application.agent.orchestrator import run
from fea_backend.application.agent.playbooks import PLAYBOOKS, execute
from fea_backend.application.agent.provider import LLMProvider
from fea_backend.application.agent.query_scope import QueryContext
from fea_backend.application.agent.store import AgentJournal
from fea_backend.application.agent.tools import TOOLS, FrameObservation, Workspace
from fea_backend.application.jobs.service import JobService
from fea_backend.application.models.service import ModelService
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.application.security.service import AuthorizationService
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.models import Frame2DSection, Frame3DSection
from fea_backend.domain.publication import RevisionDetail
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.errors import BackendError


class StructuralAgent:
    def __init__(
        self,
        authorization: AuthorizationService,
        models: ModelService,
        journal: AgentJournal,
        provider: LLMProvider,
        *,
        hosted: bool = False,
        results: ResultQueries | None = None,
        jobs: JobService | None = None,
        project_egress: dict[UUID, EgressLevel] | None = None,
    ) -> None:
        self.authorization = authorization
        self.models = models
        self.journal = journal
        self.provider = provider
        self.results = results
        self.jobs = jobs
        self.project_egress = dict(project_egress or {})
        self.hosted = hosted

    def scope(self, identity: AuthenticatedIdentity, project: UUID) -> ProjectScope:
        action = "project:manage" if self.hosted else "model:read"
        return self.authorization.require(identity, project, action)[1]

    def egress(self, identity: AuthenticatedIdentity, project: UUID) -> AgentEgressPolicy:
        self.scope(identity, project)
        return AgentEgressPolicy(level=self.project_egress.get(project, "L0"))

    def send(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        session: UUID,
        turn: AgentTurn,
        decision: AgentDecision | None = None,
    ) -> AgentTimeline:
        scope = self.scope(identity, project)
        context = turn.context
        policy = self.egress(identity, project)
        original = None
        if context and context.projectId != project:
            raise BackendError(
                "RESOURCE_NOT_FOUND", "Agent workspace is unavailable in this project"
            )
        if self.hosted and len(turn.model_dump_json().encode()) > 8192:
            raise BackendError(
                "AGENT_TURN_TOO_LARGE",
                "Shorten the question or select fewer objects for this turn.",
            )
        with self.journal.transaction(scope, write=True) as db:
            self.journal.require(db, scope, session)
            self.journal.lock(db, session)
            new = self.journal.reserve(
                db,
                session,
                decision.clientRequestId if decision else turn.clientTurnId,
                decision or turn,
                turn=turn.clientTurnId,
            )
            if new:
                previous = self.journal.latest_frames(db, session)
                previous_query = self.journal.latest_query(db, session)
                if decision:
                    question = self.journal.action(db, session, decision.actionId, "ask")
                    original = self.journal.message(db, session, question.turnId)
                    if self.journal.has_reply(db, session, decision.actionId):
                        raise BackendError(
                            "IDEMPOTENCY_CONFLICT", "This Agent question was already answered"
                        )
                self.journal.append(
                    db,
                    session,
                    AgentEvent(
                        cursor=0,
                        turnId=turn.clientTurnId,
                        kind="message",
                        text=turn.prompt,
                        replyTo=decision.actionId if decision else None,
                        providerAllowed=turn.mode == "conversation"
                        and policy.level == "L0"
                        and turn.providerAllowed,
                        attachmentRefs=turn.attachmentRefs,
                    ),
                )
        if new:

            def persist(event: AgentEvent) -> None:
                current = self.scope(identity, project)
                if len(event.model_dump_json().encode()) > 30_000:
                    raise BackendError(
                        "AGENT_TURN_TOO_LARGE", "The Agent response exceeded the journal limit."
                    )
                with self.journal.transaction(current, write=True) as db:
                    self.journal.require(db, current, session)
                    self.journal.append(db, session, event)

            try:
                result = self.resolve(
                    identity, project, turn, original, previous, persist, previous_query
                )
                persist(result)
            except BackendError as exc:
                result = AgentEvent(
                    cursor=0,
                    turnId=turn.clientTurnId,
                    kind="error",
                    text=exc.message,
                    errorCode=exc.code,
                )
                persist(result)
        return self.timeline(identity, project, session, 0, turn=turn.clientTurnId)

    def timeline(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        session: UUID,
        after: int,
        *,
        turn: UUID | None = None,
    ) -> AgentTimeline:
        timeline = self.journal.timeline(self.scope(identity, project), session, after, turn=turn)
        restricted = {
            event.cursor
            for event in timeline.events
            if any(item.source == "result" for item in event.evidence)
            or any(
                card.kind == "task" or (card.kind == "calculator" and card.reaction is not None)
                for card in event.cards
            )
        }
        if not restricted:
            return timeline
        try:
            self.authorization.require(identity, project, "results:read")
        except BackendError as exc:
            if exc.code != "ACTION_FORBIDDEN":
                raise
            events = tuple(
                AgentEvent(
                    cursor=event.cursor,
                    turnId=event.turnId,
                    kind="step" if event.kind == "step" else "error",
                    text="Result evidence is unavailable with the current permissions.",
                    errorCode="ACTION_FORBIDDEN",
                )
                if event.cursor in restricted
                else event
                for event in timeline.events
            )
            return timeline.model_copy(update={"events": events})
        return timeline

    def resolve(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        turn: AgentTurn,
        original: AgentEvent | None,
        previous: AgentEvent | None,
        persist: Callable[[AgentEvent], None],
        previous_query: QueryContext | None = None,
    ) -> AgentEvent:
        if turn.mode == "conversation" and original is None:
            question = " ".join(turn.prompt.casefold().split()).rstrip("?？。!！ ").strip()
            identity_answers = {
                "who are you": (
                    "I’m the FEA-Core Structural Agent. I can inspect model data and published "
                    "results, and help you review calculations and proposals."
                ),
                "你是谁": (
                    "我是 FEA-Core 结构助手。我可以查看模型数据和已发布的分析结果，"
                    "并协助你复核计算和模型提案。"
                ),
            }
            if question in identity_answers:
                return AgentEvent(
                    cursor=0, turnId=turn.clientTurnId, kind="answer",
                    text=identity_answers[question],
                )
        context = turn.context
        revision = None
        if context and context.revisionId:
            revision = self.models.get_revision(identity, project, context.revisionId)
            if (
                context.workspace == "pdf"
                or revision.metadata.model_id != context.modelId
                or revision.metadata.branch_id != context.branchId
                or revision.canonical_model.dimension != (2 if context.workspace == "fea2d" else 3)
            ):
                raise BackendError(
                    "RESOURCE_NOT_FOUND", "Agent revision does not match the workspace"
                )
        targets = (
            list(dict.fromkeys(ref for ref in context.selected if ref.startswith("frame:")))
            if context
            else []
        )
        previous_valid = (
            previous
            if context
            and previous
            and previous.context
            and self.same_model(context, previous.context)
            else None
        )

        def read_frames(args: AgentToolArgs, properties: bool) -> FrameObservation:
            if not context or context.workspace == "pdf" or context.stage != "preprocessing":
                raise BackendError(
                    "AGENT_SELECTION_REQUIRED",
                    "Open the preprocessing workspace to inspect frames.",
                )
            if args.scope == "previous" and previous_valid is None:
                raise BackendError(
                    "AGENT_SELECTION_REQUIRED",
                    "The previous model state changed. Select the frames again.",
                )
            candidates = (
                [frame.id for frame in previous_valid.frames]
                if args.scope == "previous" and previous_valid
                else targets
            )
            if not candidates:
                raise BackendError(
                    "AGENT_SELECTION_REQUIRED", "Select the frames you want to inspect."
                )
            if any(index > len(candidates) for index in args.targets):
                raise BackendError(
                    "AGENT_TOOL_INPUT_INVALID", "Frame index is outside the selection."
                )
            chosen = (
                [candidates[index - 1] for index in dict.fromkeys(args.targets)]
                if args.targets
                else candidates
            )
            source: Literal["local", "revision"]
            if context.dirty:
                prior_frames = (
                    previous_valid.frames if previous_valid and args.scope == "previous" else ()
                )
                available = {frame.id: frame for frame in (*prior_frames, *turn.localFrames)}
                frames = tuple(available[ref] for ref in chosen if ref in available)
                source = "local"
            else:
                if revision is None:
                    raise BackendError(
                        "PRECONDITION_FAILED", "A saved workspace must supply its revision."
                    )
                frames = self.saved_frames(revision, chosen)
                source = "revision"
            found = {frame.id for frame in frames}
            counts = {"frame_count": len(frames), "missing_count": len(chosen) - len(found)}
            fields = {"id", "name", "sectionId", "sectionName"}
            if properties:
                fields.add("properties")
            return FrameObservation(
                source=source,
                reference=context.revisionId if source == "revision" else None,
                counts=counts,
                values={
                    **counts,
                    "frames": [
                        frame.model_dump(mode="json", include=fields, exclude_none=True)
                        for frame in frames[:6]
                    ],
                    "missing": [ref for ref in chosen if ref not in found],
                },
                frames=frames,
                show_properties=properties,
            )

        def authorize(permission: str | None) -> None:
            self.scope(identity, project)
            if permission and (self.hosted or permission != "model:read"):
                self.authorization.require(identity, project, permission)

        if turn.mode == "sections":
            authorize("model:read")
            try:
                observation = read_frames(AgentToolArgs(), False)
            except BackendError as exc:
                if exc.code != "AGENT_SELECTION_REQUIRED":
                    raise
                return AgentEvent(
                    cursor=0,
                    turnId=turn.clientTurnId,
                    kind="ask",
                    text=exc.message,
                    actionId=uuid4(),
                )
            missing = observation.values["missing"]
            assert isinstance(missing, list)
            missing_refs = ", ".join(str(ref) for ref in missing)
            text = "Frame section assignments"
            if missing_refs:
                text += f" · Missing references: {missing_refs}"
            return AgentEvent(
                cursor=0,
                turnId=turn.clientTurnId,
                kind="frames",
                text=text,
                actionId=uuid4(),
                context=context,
                frames=observation.frames,
                source="local" if observation.source == "local" else "revision",
            )

        workspace = Workspace(
            identity,
            project,
            context,
            revision,
            self.results,
            read_frames,
            self.models,
            self.jobs,
            previous_query,
        )
        if turn.mode in PLAYBOOKS:
            return execute(workspace, turn, authorize, persist)
        tools = {
            name: tool
            for name, tool in TOOLS.items()
            if (
                self.jobs is not None
                if name == "inspect_analysis_task"
                else tool.permission != "results:read" or self.results is not None
            )
        }
        return run(
            self.provider,
            workspace,
            tools,
            turn,
            original,
            len(targets),
            len(previous_valid.frames) if previous_valid else 0,
            authorize,
            persist,
            self.egress(identity, project),
        )

    @staticmethod
    def same_model(current: AgentContext, prior: AgentContext) -> bool:
        if (
            current.projectId,
            current.workspace,
            current.modelId,
            current.branchId,
            current.revisionId,
        ) != (
            prior.projectId,
            prior.workspace,
            prior.modelId,
            prior.branchId,
            prior.revisionId,
        ):
            return False
        if not current.dirty and not prior.dirty and current.revisionId is not None:
            return True
        return (
            current.viewInstance == prior.viewInstance
            and current.editGeneration == prior.editGeneration
            and current.dirty == prior.dirty
        )

    @staticmethod
    def saved_frames(revision: RevisionDetail, chosen: list[str]) -> tuple[AgentFrame, ...]:
        model = revision.canonical_model
        elements = {element.id: element for element in model.elements}
        sections = {section.id: section for section in model.sections}
        source_sections: dict[str, str] = {}
        library = revision.library_snapshot.get("sections")
        if isinstance(library, list):
            for item in library:
                if not isinstance(item, dict):
                    continue
                section_id, section_name = item.get("id"), item.get("name")
                if isinstance(section_id, str) and isinstance(section_name, str):
                    source_sections[section_id] = section_name
        planar_sections = {}
        if revision.metadata.source_profile == "frontend-fea2d-v1":
            source = json.loads(revision.source_document)
            for frame in source.get("frames", []):
                section = frame.get("sectionSource") or {}
                planar_sections[f"frame:{frame['id']}"] = (
                    section.get("id"),
                    section.get("name") or "Custom (saved values)",
                )
        frames = []
        for ref in chosen:
            element = elements.get(ref)
            if element is None or element.kind not in {"frame2d", "frame3d"}:
                continue
            section_id, section_name = planar_sections.get(
                ref,
                (
                    element.section_id.removeprefix("section:"),
                    source_sections.get(element.section_id.removeprefix("section:")),
                ),
            )
            section = sections.get(element.section_id)
            properties = None
            if isinstance(section, Frame2DSection):
                properties = AgentSectionProperties(A=section.A, Iz=section.Iz)
            elif isinstance(section, Frame3DSection):
                properties = AgentSectionProperties(
                    A=section.A,
                    Iz=section.Iz,
                    Iy=section.Iy,
                    J=section.J,
                    Ay=section.Ay,
                    Az=section.Az,
                )
            frames.append(
                AgentFrame(
                    id=ref,
                    name="F" + ref.split(":", 1)[1],
                    endpoints=tuple(
                        "N" + node.split(":", 1)[1] if node.startswith("node:") else node
                        for node in element.node_ids
                    ),
                    sectionId=section_id,
                    sectionName=section_name,
                    properties=properties,
                )
            )
        return tuple(frames)

    def receipt(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        session: UUID,
        body: AgentReceipt,
    ) -> AgentTimeline:
        scope = self.scope(identity, project)
        with self.journal.transaction(scope, write=True) as db:
            self.journal.require(db, scope, session)
            self.journal.lock(db, session)
            action = self.journal.action(db, session, body.actionId, "frames")
            if body.targetId not in {frame.id for frame in action.frames}:
                raise BackendError("RESOURCE_NOT_FOUND", "Agent frame reference is unavailable")
            if self.journal.reserve(db, session, body.clientRequestId, body):
                self.journal.append(
                    db,
                    session,
                    AgentEvent(
                        cursor=0,
                        turnId=action.turnId,
                        kind="receipt",
                        text="",
                        clientRequestId=body.clientRequestId,
                        actionId=body.actionId,
                        targetId=body.targetId,
                        status=body.status,
                    ),
                )
        return self.journal.timeline(scope, session, 0, receipt=body.clientRequestId)
