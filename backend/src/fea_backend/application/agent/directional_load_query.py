"""Handle unambiguous axis totals with the saved-model load calculator."""

import re
from collections.abc import Callable
from uuid import uuid4

from pydantic import JsonValue

from fea_backend.application.agent.contracts import AgentEvent, AgentEvidence, AgentTurn
from fea_backend.application.agent.tools import Tool, Workspace
from fea_backend.domain.models import StaticCase
from fea_backend.errors import BackendError

TOOL_NAME = "query_load_resultant"
_ENGLISH = re.compile(
    r"(?:(?P<followup>what about|how about|and) )?(?:what(?: is|['’]s) )?(?:the )?"
    r"total (?:applied )?load (?:in|along) (?:the )?(?:global )?"
    r"(?P<axis>[xyz])(?: (?:direction|axis))?",
    re.IGNORECASE,
)
_CHINESE = re.compile(
    r"(?P<followup>那么|那)?\s*(?:全局)?\s*(?P<axis>[xyz])\s*"
    r"(?:轴|方向|向)?\s*(?:的)?(?:总荷载|荷载合力|合力)(?:是多少|多少|多大|呢)?",
    re.IGNORECASE,
)
_CASE_REQUIRED = "Choose a saved linear static case."
_CHINESE_MESSAGES = {
    _CASE_REQUIRED: "请选择已保存的线性静力工况。",
    "Save or open the current model revision.": "请先保存或打开当前模型版本。",
    "A planar force query uses X or Y.": "平面模型可查询 X 或 Y 向荷载。",
    "Specify the scope again for the current saved revision.": "请重新指定当前模型版本的查询范围。",
    "A load contribution exceeds numeric range.": "有一项荷载超出了可计算的数值范围。",
    "The load subtotal exceeds numeric range.": "荷载小计超出了可计算的数值范围。",
}


def _match(prompt: str) -> tuple[re.Match[str] | None, bool]:
    question = " ".join(prompt.split()).rstrip("?？。!！ ")
    english = _ENGLISH.fullmatch(question)
    if english:
        return english, False
    return _CHINESE.fullmatch(question), True


def answer_directional_load(
    tool: Tool,
    workspace: Workspace,
    turn: AgentTurn,
    prior_prompt: str | None,
    authorize: Callable[[str | None], None],
    persist: Callable[[AgentEvent], None],
) -> AgentEvent | None:
    match, chinese = _match(turn.prompt)
    case_id = None
    if match is None and prior_prompt:
        match, chinese = _match(prior_prompt)
        case_id = turn.prompt.strip()
    if match is None:
        return None

    authorize(tool.permission)
    revision = workspace.revision
    case_ids = [
        case.id for case in revision.canonical_model.load_cases if isinstance(case, StaticCase)
    ] if revision else []
    if case_id is not None and case_id not in case_ids:
        return None

    axis = match.group("axis").upper()
    reuse_scope = bool(match.group("followup") and workspace.previous_query is not None)
    args: dict[str, JsonValue] = {"direction": axis, "scope": "previous" if reuse_scope else {}}
    if case_id is not None:
        args["case_id"] = case_id
    try:
        observation = tool.execute(workspace, args)
    except BackendError as exc:
        if exc.code not in {"PRECONDITION_FAILED", "AGENT_SCOPE_REFRESH_REQUIRED"}:
            raise
        message = _CHINESE_MESSAGES.get(exc.message, exc.message) if chinese else exc.message
        if exc.message == _CASE_REQUIRED and case_ids:
            examples = ", ".join(case_ids[:5])
            if len(case_ids) > 5:
                examples += ", …"
            message += (
                f" 请回复工况 ID（{examples}）。" if chinese
                else f" Reply with a case ID ({examples})."
            )
        return AgentEvent(
            cursor=0, turnId=turn.clientTurnId, kind="ask", text=message, actionId=uuid4()
        )

    values = observation.values
    query = observation.query_context
    assert query is not None
    evidence = AgentEvidence(
        id="A", tool=tool.name, label=tool.label, source=observation.source,
        reference=observation.reference,
        values={key: value for key, value in values.items() if key not in {
            "details", "offset", "next_offset",
        }},
    )
    persist(AgentEvent(
        cursor=0, turnId=turn.clientTurnId, kind="step", step=1, text=tool.name,
        evidence=(evidence,),
    ))
    partial = "known_subtotal_N" in values
    force = values["known_subtotal_N" if partial else "resultant_N"]
    assert isinstance(force, (int, float))
    signed_force = f"{force:+.8g}" if force else "0"
    if chinese:
        scope = "上一问的范围" if reuse_scope else "全模型"
        quantity = "已知荷载小计（部分荷载未计入）" if partial else "总荷载"
        text = f"工况 {query.case_id}，{scope}的全局 {axis} 向{quantity}为 {signed_force} N。"
    else:
        scope = "the previous query scope" if reuse_scope else "the whole model"
        quantity = "known load subtotal (partial)" if partial else "total applied load"
        text = (
            f"The global {axis} {quantity} is {signed_force} N for case {query.case_id} in {scope}."
        )
    return AgentEvent(
        cursor=0, turnId=turn.clientTurnId, kind="answer", text=text,
        evidence=(evidence,), queryContext=query,
    )
