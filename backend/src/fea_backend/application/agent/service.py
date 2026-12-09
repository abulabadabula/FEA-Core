import json
from collections.abc import Callable
from typing import Literal
from uuid import UUID, uuid4

from fea_backend.application.agent.contracts import (
    AgentAsk,
    AgentContext,
    AgentDecision,
    AgentEvent,
    AgentFrame,
    AgentIntent,
    AgentReceipt,
    AgentSectionProperties,
    AgentTimeline,
    AgentTool,
    AgentToolArgs,
    AgentTurn,
)
from fea_backend.application.agent.store import AgentJournal
from fea_backend.application.models.service import ModelService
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
        classify: Callable[[str, str, int, int], AgentIntent],
        *,
        hosted: bool = False,
    ) -> None:
        self.authorization = authorization
        self.models = models
        self.journal = journal
        self.classify = classify
        self.hosted = hosted

    def scope(self, identity: AuthenticatedIdentity, project: UUID) -> ProjectScope:
        action = "project:manage" if self.hosted else "model:read"
        return self.authorization.require(identity, project, action)[1]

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
        prior_prompt = None
        if context and context.projectId != project:
            raise BackendError(
                "RESOURCE_NOT_FOUND", "Agent workspace is unavailable in this project"
            )
        if self.hosted and len(turn.model_dump_json().encode()) > 8192:
            raise BackendError("AGENT_TURN_TOO_LARGE", "Select fewer objects for this Agent turn")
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
                if decision:
                    question = self.journal.action(db, session, decision.actionId, "ask")
                    original = self.journal.message(db, session, question.turnId)
                    if original.providerAllowed:
                        prior_prompt = original.text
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
                        providerAllowed=turn.providerAllowed,
                        attachmentRefs=turn.attachmentRefs,
                    ),
                )
        if new:
            try:
                result = self.resolve(
                    identity, project, turn, prior_prompt=prior_prompt, previous=previous
                )
            except BackendError as exc:
                result = AgentEvent(
                    cursor=0,
                    turnId=turn.clientTurnId,
                    kind="error",
                    text=exc.message,
                    errorCode=exc.code,
                )
            scope = self.scope(identity, project)
            with self.journal.transaction(scope, write=True) as db:
                self.journal.require(db, scope, session)
                self.journal.append(db, session, result)
        return self.journal.timeline(scope, session, 0, turn=turn.clientTurnId)

    def resolve(
        self,
        identity: AuthenticatedIdentity,
        project: UUID,
        turn: AgentTurn,
        *,
        prior_prompt: str | None = None,
        previous: AgentEvent | None = None,
    ) -> AgentEvent:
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
        if not context or context.workspace == "pdf" or context.stage != "preprocessing":
            intent: AgentIntent = AgentAsk(
                kind="ask", text="请打开 2D 或 3D FEA 的前处理工作区，再选择要查看的梁。"
            )
        elif not targets and (turn.mode == "sections" or not previous):
            intent = AgentAsk(kind="ask", text="请在结构树或画布选择要查询的梁，再回复。")
        elif turn.mode == "sections":
            intent = AgentTool(kind="call_tool", name="query_frame_sections", args=AgentToolArgs())
        elif not turn.providerAllowed:
            raise BackendError(
                "GEMINI_CONTEXT_REQUIRED",
                "Confirm synthetic or de-identified text, or use Query sections",
            )
        else:
            prompt = (
                f"原问题：{prior_prompt}\n用户澄清：{turn.prompt}" if prior_prompt else turn.prompt
            )
            intent = self.classify(
                prompt,
                context.workspace,
                len(targets),
                len(previous.frames) if previous else 0,
            )

        if isinstance(intent, AgentTool):
            assert context is not None
            if intent.args.scope == "previous":
                if (
                    not previous
                    or not previous.context
                    or not self.same_model(context, previous.context)
                ):
                    return AgentEvent(
                        cursor=0,
                        turnId=turn.clientTurnId,
                        kind="ask",
                        actionId=uuid4(),
                        text="The previous model state has changed. Select the frames again.",
                    )
                targets = [frame.id for frame in previous.frames]
            if not targets:
                return AgentEvent(
                    cursor=0,
                    turnId=turn.clientTurnId,
                    kind="ask",
                    actionId=uuid4(),
                    text="Select the frames you want to inspect.",
                )
            requested = intent.args.targets
            if any(index > len(targets) for index in requested):
                raise BackendError(
                    "GEMINI_OUTPUT_INVALID", "Gemini referenced a frame outside the selection"
                )
            chosen = (
                [targets[index - 1] for index in dict.fromkeys(requested)] if requested else targets
            )
            self.scope(identity, project)
            source: Literal["local", "revision"]
            if context.dirty:
                prior_frames = (
                    previous.frames if previous and intent.args.scope == "previous" else ()
                )
                available = {frame.id: frame for frame in (*prior_frames, *turn.localFrames)}
                frames = tuple(available[ref] for ref in chosen if ref in available)
                source = "local"
            else:
                if revision is None:
                    raise BackendError(
                        "PRECONDITION_FAILED", "A saved workspace must supply its revision"
                    )
                frames = self.saved_frames(revision, chosen)
                source = "revision"
            missing = [ref for ref in chosen if ref not in {frame.id for frame in frames}]
            show_properties = intent.name == "query_frame_section_properties"
            chinese = any("一" <= char <= "鿿" for char in turn.prompt)
            messages = {
                "query_frame_sections": (
                    "梁的截面如下。",
                    "Here are the frame section assignments.",
                ),
                "query_frame_section_properties": (
                    "梁的截面属性如下。",
                    "Here are the frame section properties.",
                ),
                "locate_frames": (
                    "点击 Locate 在当前画布定位。",
                    "Select Locate to focus a frame.",
                ),
            }
            message = messages[intent.name][0 if chinese else 1]
            if missing:
                message += (" 缺少引用：" if chinese else " Missing references: ") + ", ".join(
                    missing
                )
            return AgentEvent(
                cursor=0,
                turnId=turn.clientTurnId,
                kind="frames",
                text=message,
                actionId=uuid4(),
                frames=frames,
                source=source,
                showProperties=show_properties,
                context=context,
            )
        return AgentEvent(
            cursor=0,
            turnId=turn.clientTurnId,
            kind=intent.kind,
            text=intent.text,
            actionId=uuid4() if isinstance(intent, AgentAsk) else None,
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
