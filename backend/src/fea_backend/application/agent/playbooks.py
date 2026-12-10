"""Explicit workflows that also work without a provider."""

from collections.abc import Callable
from typing import Literal
from uuid import uuid4

from pydantic import JsonValue

from fea_backend.application.agent.contracts import AgentCard, AgentEvent, AgentEvidence, AgentTurn
from fea_backend.application.agent.tools import TOOLS, FrameObservation, Workspace
from fea_backend.errors import BackendError

PLAYBOOKS: dict[str, tuple[tuple[str, dict[str, JsonValue]], ...]] = {
    "beam": (
        ("query_frame_section_properties", {}),
        ("run_calc", {"tool_id": "beam-fea"}),
    ),
    "footing": (("prefill_pad_footing", {}),),
    "checks": (("read_model_summary", {}), ("check_model_topology", {})),
    "task": (("inspect_analysis_task", {}),),
    "analysis": (("review_analysis", {}),),
    "restore": (("review_revision_restore", {}),),
}

DESCRIPTIONS = {
    "beam": "Review the selected frame properties and supply loads and restraints in Beam FEA.",
    "footing": "Review the signed reaction. Assign it to a load category in Pad Footing.",
    "checks": "Review topology findings for this saved revision.",
    "task": "Analysis task status for this saved revision.",
    "analysis": "Review analysis settings for the saved revision.",
    "restore": "Choose a prior revision and review the changes before restoring it.",
}


def execute(
    workspace: Workspace,
    turn: AgentTurn,
    authorize: Callable[[str | None], None],
    persist: Callable[[AgentEvent], None],
) -> AgentEvent:
    evidence: list[AgentEvidence] = []
    cards: list[AgentCard] = []
    frame_data = None
    for step, (name, args) in enumerate(PLAYBOOKS[turn.mode], 1):
        tool = TOOLS[name]
        authorize(tool.permission)
        try:
            data = tool.execute(workspace, args)
        except BackendError as exc:
            if exc.code not in {"AGENT_SELECTION_REQUIRED", "PRECONDITION_FAILED"}:
                raise
            return AgentEvent(
                cursor=0,
                turnId=turn.clientTurnId,
                kind="ask",
                actionId=uuid4(),
                text=exc.message,
            )
        values = data.values
        item = AgentEvidence(
            id=chr(ord("A") + step - 1),
            label=tool.label,
            tool=name,
            source=data.source,
            reference=data.reference,
            values=values,
        )
        evidence.append(item)
        cards.extend(data.cards)
        persist(
            AgentEvent(
                cursor=0,
                turnId=turn.clientTurnId,
                kind="step",
                step=step,
                text=name,
                evidence=(item,),
                cards=data.cards,
            )
        )
        if isinstance(data, FrameObservation):
            frame_data = data
    source: Literal["revision", "local"] | None = None
    if frame_data is not None:
        source = "local" if frame_data.source == "local" else "revision"
    return AgentEvent(
        cursor=0,
        turnId=turn.clientTurnId,
        kind="frames" if frame_data else "answer",
        actionId=uuid4() if frame_data else None,
        text=DESCRIPTIONS[turn.mode],
        source=source,
        context=workspace.context,
        frames=frame_data.frames if frame_data else (),
        showProperties=bool(frame_data),
        evidence=tuple(evidence),
        cards=tuple(cards),
    )
