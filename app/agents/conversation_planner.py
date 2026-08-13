from __future__ import annotations

import json
import logging
import re
from typing import Protocol, cast

from pydantic import Field, ValidationError

from app.llm.base import LLMClient, LLMRequest, ModelInvocationError
from app.prompts.conversation_agent_v1 import (
    ANSWER_SYSTEM_PROMPT,
    DECISION_SYSTEM_PROMPT,
    PROMPT_VERSION,
    build_answer_prompt,
    build_decision_prompt,
)
from app.schemas.agent_chat import AgentAction, AgentChatTurnRequest
from app.schemas.domain import StrictModel

logger = logging.getLogger(__name__)


class ConversationDecision(StrictModel):
    """High-level action decision produced by the planner.

    F2.9.2 — the planner only decides the *action* and routing metadata. It is
    no longer responsible for requirements (the ``RequirementResolver``
    reconstructs them from ConversationState + current user message, with no
    input from the planner). Every payload field is therefore optional:

    * ``answer`` is at most a *suggested* reply — the agent falls back to the
      response generator / restored-state context, so a missing answer can
      never raise a ValidationError (which previously surfaced as HTTP 502).
    """

    action: AgentAction
    execution_summary: str = Field(
        default="已完成本轮意图判断。",
        min_length=1,
        max_length=500,
    )
    query: str | None = Field(default=None, max_length=500)
    jurisdiction_id: str | None = Field(default=None, max_length=128)
    scenario_type: str | None = Field(default=None, max_length=128)
    answer: str | None = Field(default=None, max_length=8000)


class ConversationPlanner(Protocol):
    async def decide(self, request: AgentChatTurnRequest) -> ConversationDecision: ...

    async def compose_answer(
        self,
        request: AgentChatTurnRequest,
        decision: ConversationDecision,
        tool_context: str,
    ) -> str: ...


class DeterministicConversationPlanner:
    """Offline planner for reproducible demos; real mode uses the configured LLM."""

    async def decide(self, request: AgentChatTurnRequest) -> ConversationDecision:
        message = request.message
        has_previous_user_turn = any(item.role == "user" for item in request.history)
        allowed_actions = _compute_allowed_actions(request)

        logger.info(
            "DeterministicPlanner.decide() REQUEST: conversation_id=%r message=%r "
            "has_previous_user_turn=%s has_analysis_summary=%s allowed_actions=%s",
            request.conversation_id,
            message,
            has_previous_user_turn,
            request.analysis_summary is not None,
            allowed_actions,
        )

        if not has_previous_user_turn and not request.analysis_summary:
            logger.info("DeterministicPlanner.decide() → analyze (first turn)")
            return ConversationDecision(
                action="analyze",
                execution_summary="识别为新的低空任务，准备抽取需求并运行受控分析工作流。",
            )
        if any(term in message for term in ("联网", "网上", "最新", "公开搜索")):
            logger.info("DeterministicPlanner.decide() → search_web")
            return ConversationDecision(
                action="search_web",
                query=message,
                jurisdiction_id=_jurisdiction(message),
                execution_summary="用户要求核对最新公开资料，准备检查联网搜索工具。",
            )
        if any(term in message for term in ("政策", "法规", "依据", "条款", "规定")):
            logger.info("DeterministicPlanner.decide() → search_policy")
            return ConversationDecision(
                action="search_policy",
                query=message,
                jurisdiction_id=_jurisdiction(message),
                scenario_type="general",
                execution_summary="问题需要政策依据，准备检索已索引的政策知识库。",
            )
        # Recording Blocker Fix: a read-only summary/overview request maps to
        # ``answer`` — checked BEFORE modification keywords because phrasing like
        # "两次协调修改" (a summary turn) also contains the token "修改".
        if _is_readonly_summary_request(message, request):
            logger.info("DeterministicPlanner.decide() → answer (read-only summary)")
            return ConversationDecision(
                action="answer",
                answer=_summary_answer_hint(message),
                execution_summary=(
                    "识别为只读总结/说明请求，不修改任何任务需求，"
                    "直接基于当前会话状态答复。"
                ),
            )
        if any(
            term in message
            for term in (
                "改成", "调整", "改为", "修改", "变更", "更改",
                "增加", "添加", "补充", "新增", "加上",
                "删除", "去掉", "移除", "取消", "只保留",
                "降低到", "提高到", "变为",
                "重新分析", "重新跑", "再分析", "重新评估",
            )
        ):
            logger.info("DeterministicPlanner.decide() → reanalyze")
            # F2.9.2: the planner only declares intent. The RequirementResolver
            # rebuilds the complete set from ConversationState + this delta.
            return ConversationDecision(
                action="reanalyze",
                execution_summary="用户修改了任务条件，准备基于会话状态重建需求并重新分析。",
            )
        # An explicit analysis / conflict-analysis request on an existing
        # conversation must route to ``analyze`` (never the ``answer`` fallback).
        # First-turn messages already return above; this catches mid-conversation
        # requests like "整理一下这两个任务并分析有没有冲突".
        if _is_explicit_analyze_request(message):
            logger.info("DeterministicPlanner.decide() → analyze (explicit request)")
            return ConversationDecision(
                action="analyze",
                execution_summary="识别到明确的分析/冲突分析请求，准备运行需求抽取与冲突分析工作流。",
            )
        logger.info("DeterministicPlanner.decide() → answer (fallback)")
        return ConversationDecision(
            action="answer",
            answer=(
                "我会结合当前会话与已有分析继续回答。当前运行在离线 Fake 模式，"
                "不会伪装成真实模型推理；如需真实自然语言推理，请启用已授权的模型 Provider。"
            ),
            execution_summary="当前分析上下文足以形成答复，无需额外调用工具。",
        )

    async def compose_answer(
        self,
        request: AgentChatTurnRequest,
        decision: ConversationDecision,
        tool_context: str,
    ) -> str:
        return f"已按你的追问调用受控工具。{tool_context}结果仅供辅助分析，仍需人工核验。"


class LLMConversationPlanner:
    def __init__(self, client: LLMClient) -> None:
        self._client = client

    async def decide(self, request: AgentChatTurnRequest) -> ConversationDecision:
        allowed_actions = _compute_allowed_actions(request)

        response = await self._client.generate(
            LLMRequest(
                prompt=build_decision_prompt(
                    request, allowed_actions=allowed_actions
                ),
                system_prompt=DECISION_SYSTEM_PROMPT,
                prompt_version=PROMPT_VERSION,
                metadata={
                    "operation": "conversation_agent_decision",
                    "temperature": 0,
                    "max_tokens": 512,
                    "response_format": {"type": "json_object"},
                },
            )
        )

        # ── DEBUG: request context ──
        logger.info(
            "LLMConversationPlanner.decide() REQUEST: conversation_id=%r message=%r "
            "allowed_actions=%s",
            request.conversation_id,
            request.message,
            allowed_actions,
        )

        # ── DEBUG: step 1 — raw LLM response ──
        logger.info(
            "LLMConversationPlanner.decide() RAW response.content:\n%s",
            response.content,
        )

        try:
            result = _validate_and_enforce(
                response.content, allowed_actions, request
            )
            return result
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            # ── DEBUG: step 4 — full ValidationError detail ──
            logger.error(
                "LLMConversationPlanner.decide() VALIDATION FAILED.\n"
                "  conversation_id: %r\n"
                "  user message: %r\n"
                "  exception type: %s\n"
                "  exception message: %s\n"
                "  raw response (first 500 chars): %s",
                request.conversation_id,
                request.message,
                type(exc).__name__,
                str(exc),
                response.content[:500],
                exc_info=True,
            )
            # F2.9.1: one controlled retry on contract violation
            if isinstance(exc, _PlannerContractError):
                return await self._retry_on_contract_failure(
                    request, allowed_actions, str(exc)
                )
            # F2.9.2: also retry on Pydantic ValidationError (schema contract
            # violation — e.g. action typed as array, field type mismatch).
            if isinstance(exc, ValidationError):
                return await self._retry_on_contract_failure(
                    request, allowed_actions, _safe_validation_error_summary(exc)
                )
            # Recording Blocker Fix: a read-only summary request must never
            # crash the turn when the model emits an unparseable response.
            # Fall back to ``answer`` (non-mutating) instead of raising.
            if _is_readonly_summary_request(request.message, request):
                logger.warning(
                    "Planner returned invalid output for a read-only summary "
                    "request; falling back to action='answer' conversation_id=%r "
                    "exception=%s",
                    request.conversation_id,
                    type(exc).__name__,
                )
                return ConversationDecision(
                    action="answer",
                    answer=_summary_answer_hint(request.message),
                    execution_summary=(
                        "模型返回不符合 action 契约，但请求为只读总结，"
                        "已安全回退为直接答复，未修改任何任务状态。"
                    ),
                )
            raise ModelInvocationError(
                "Model returned an invalid conversation action"
            ) from exc

    async def _retry_on_contract_failure(
        self,
        request: AgentChatTurnRequest,
        allowed_actions: list[str],
        failure_reason: str,
    ) -> ConversationDecision:
        """One controlled retry when the model violates the action contract."""
        logger.warning(
            "Planner contract violated: %s. Retrying once with explicit "
            "allowed_actions=%s",
            failure_reason,
            allowed_actions,
        )
        response = await self._client.generate(
            LLMRequest(
                prompt=build_decision_prompt(
                    request,
                    allowed_actions=allowed_actions,
                    previous_failure=failure_reason,
                ),
                system_prompt=DECISION_SYSTEM_PROMPT,
                prompt_version=PROMPT_VERSION,
                metadata={
                    "operation": "conversation_agent_decision_retry",
                    "temperature": 0,
                    "max_tokens": 512,
                    "response_format": {"type": "json_object"},
                },
            )
        )
        try:
            return _validate_and_enforce(
                response.content, allowed_actions, request
            )
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.error(
                "Planner retry also failed. conversation_id=%r error=%s",
                request.conversation_id,
                str(exc),
                exc_info=True,
            )
            # Recording Blocker Fix: mirror the decide() fallback — a read-only
            # summary request survives a retry failure as ``answer``.
            if _is_readonly_summary_request(request.message, request):
                logger.warning(
                    "Planner retry failed for a read-only summary request; "
                    "falling back to action='answer' conversation_id=%r",
                    request.conversation_id,
                )
                return ConversationDecision(
                    action="answer",
                    answer=_summary_answer_hint(request.message),
                    execution_summary=(
                        "重试后模型仍返回不符合契约的输出，但请求为只读总结，"
                        "已安全回退为直接答复，未修改任何任务状态。"
                    ),
                )
            raise ModelInvocationError(
                "Model returned an invalid conversation action after retry"
            ) from exc

    async def compose_answer(
        self,
        request: AgentChatTurnRequest,
        decision: ConversationDecision,
        tool_context: str,
    ) -> str:
        response = await self._client.generate(
            LLMRequest(
                prompt=build_answer_prompt(
                    request,
                    action=decision.action,
                    tool_context=tool_context,
                ),
                system_prompt=ANSWER_SYSTEM_PROMPT,
                prompt_version=PROMPT_VERSION,
                metadata={"operation": "conversation_agent_answer"},
            )
        )
        answer = _chat_answer_from_response(response.content)
        if not answer:
            raise ModelInvocationError("Model returned an empty conversation answer")
        return answer


def _chat_answer_from_response(content: str) -> str:
    """Return a natural-language answer if a provider returns legacy answer JSON."""

    normalized = content.strip()
    if not normalized:
        return ""
    try:
        payload = json.loads(normalized)
    except json.JSONDecodeError:
        return normalized[:8000]
    if isinstance(payload, dict) and isinstance(payload.get("answer"), str):
        return cast(str, payload["answer"]).strip()[:8000]
    return normalized[:8000]


def _jurisdiction(message: str) -> str | None:
    if "济南" in message:
        return "jinan"
    if "山东" in message:
        return "shandong"
    return None


def _compute_allowed_actions(request: AgentChatTurnRequest) -> list[str]:
    """Return the set of actions the Planner is allowed to choose.

    F2.9.1 — ``reanalyze`` requires prior analysis to exist. A first-turn
    message with no history and no prior analysis summary cannot be a
    re-analysis request; the model must choose ``analyze`` instead.
    """
    all_actions = sorted(_VALID_ACTIONS)
    has_prior = (
        request.analysis_summary is not None
        or (
            request.conversation_state is not None
            and request.conversation_state.requirements
        )
    )
    if not has_prior:
        all_actions.remove("reanalyze")
    return all_actions


class _PlannerContractError(ValueError):
    """Raised when the model chooses an action outside allowed_actions."""


def _validate_and_enforce(
    raw_content: str,
    allowed_actions: list[str],
    request: AgentChatTurnRequest,
) -> ConversationDecision:
    """Parse, normalize, validate, and enforce allowed_actions.

    F2.9.1 — if the model selects an action that is not in
    ``allowed_actions``, this raises ``_PlannerContractError`` so the
    caller can retry with an explicit corrective prompt.
    """

    payload = _extract_json_from_llm_response(raw_content)

    # ── DEBUG: step 2 — parsed payload (before normalization) ──
    logger.info(
        "LLMConversationPlanner.decide() PARSED payload (before normalize):\n%s",
        json.dumps(payload, ensure_ascii=False, indent=2),
    )

    action_before = payload.get("action")

    payload = _normalize_action(payload, request)

    # ── DEBUG: step 3 — action before / after normalization ──
    action_after = payload.get("action")
    logger.info(
        "LLMConversationPlanner.decide() action: %r → %r  (conversation_id=%r "
        "allowed_actions=%s)",
        action_before,
        action_after,
        request.conversation_id,
        allowed_actions,
    )

    # Recording Blocker Fix: a read-only summary request must never re-run the
    # pipeline. Even a *valid* model action (analyze/reanalyze) is reclassified
    # to ``answer`` when the message is clearly a non-mutating summary — this
    # keeps the golden demo's Turn 4 (a summary turn) from mutating state even
    # when DeepSeek happens to emit a mutation action.
    if action_after in ("analyze", "reanalyze") and _is_readonly_summary_request(
        request.message, request
    ):
        logger.info(
            "Reclassifying action=%r → 'answer' (read-only summary request) "
            "conversation_id=%r",
            action_after,
            request.conversation_id,
        )
        payload["action"] = "answer"
        payload["execution_summary"] = (
            "请求为只读总结/说明，已安全映射为直接答复，"
            "不运行冲突分析，不修改任何任务需求。"
        )
        payload.pop("query", None)
        action_after = "answer"

    result = ConversationDecision.model_validate(payload)

    # F2.9.1: enforce action ∈ allowed_actions
    if result.action not in allowed_actions:
        raise _PlannerContractError(
            f"Model chose action={result.action!r} but allowed_actions="
            f"{allowed_actions}. This turn has "
            f"{'prior analysis' if 'reanalyze' in allowed_actions else 'no prior analysis'}."
        )

    return result


# Fields in the ConversationDecision schema — used by _strip_extra_fields to
# drop extraneous keys some LLMs inject (e.g. "thinking", "notes", "confidence").
_CONVERSATION_DECISION_FIELDS = {
    "action",
    "execution_summary",
    "query",
    "jurisdiction_id",
    "scenario_type",
    "answer",
}

# Valid AgentAction values.
_VALID_ACTIONS: frozenset[str] = frozenset(
    {"analyze", "reanalyze", "answer", "search_policy", "search_web", "clarify"}
)

# Non-standard actions LLMs sometimes emit → canonical AgentAction.
_ACTION_NORMALIZATION: dict[str, str] = {
    "update_requirement": "reanalyze",
    "modify": "reanalyze",
    "update": "reanalyze",
    "add_requirement": "reanalyze",
    "add_task": "reanalyze",
    "delete_requirement": "reanalyze",
    "delete": "reanalyze",
    "remove": "reanalyze",
    "change": "reanalyze",
    "edit": "reanalyze",
    "revise": "reanalyze",
}

# Modification keywords used to infer reanalyze intent from unknown actions.
_MODIFICATION_KEYWORDS: tuple[str, ...] = (
    "改", "调整", "增加", "添加", "新增", "删除", "移除",
    "降低", "提高", "变更", "更改为", "变为", "补充",
    "重新", "修改", "去掉", "取消", "只保留",
)

# ---------------------------------------------------------------------------
# Read-only summary intent detection (Recording Blocker Fix)
# ---------------------------------------------------------------------------
#
# A user request that BOTH references current/final state AND asks for a
# summary/overview is non-mutating: it must map to ``answer``, never to
# ``analyze``/``reanalyze`` (which would re-run the pipeline and mutate
# persisted state). Detection is generic — it covers any summary phrasing,
# not a fixed golden-demo sentence.
#
# Examples handled:
#   帮我总结当前方案 / 整理最终状态 / 汇总完整需求 / 回顾原始冲突 /
#   总结两次调整 / 当前协调结果是什么 / 把整个过程整理一下

#: Summary / overview verbs.
_SUMMARY_VERBS: tuple[str, ...] = (
    "总结", "汇总", "整理", "梳理", "回顾", "归纳", "概括", "复述",
)

#: References to the persisted outcome that make a summary request read-only
#: (describes the current state / the process, not a requested change).
_SUMMARY_STATE_PHRASES: tuple[str, ...] = (
    "当前最终状态", "最终状态", "当前状态", "当前方案", "最终方案",
    "协调结果", "当前结果", "最终结果", "整个过程", "完整需求",
    "原始冲突", "最终冲突", "历史冲突", "修改记录", "协调修改",
    "调整过程", "历次", "两次", "所有需求", "全部需求", "当前需求",
    "已有分析", "现有分析", "分析结果", "分析结论",
)

#: State-question tails — "当前协调结果是什么" carries no summary verb but is
#: still a non-mutating explanation request.
_SUMMARY_QUESTION_TAILS: tuple[str, ...] = (
    "是什么", "有哪些", "有哪几项", "怎么样", "如何",
)

#: Explicit re-analysis triggers that MUST win over summary phrasing. A message
#: containing one of these is a genuine mutation/re-analysis request even when
#: it also mentions summarizing the outcome.
_STRONG_REANALYZE_TRIGGERS: tuple[str, ...] = (
    "重新分析", "重新跑", "再分析", "重新评估", "重新计算", "重新梳理",
    "重新抽取", "重新运行",
)

#: Concrete value-change instructions (modify X to Y) that also defeat summary
#: phrasing — e.g. "把物流高度改为80米" / "调整时间到14:00" / "降低到120米以下".
_VALUE_CHANGE_PATTERN = re.compile(
    r"(?:调整为|调整到|修改为|修改成|改为|改成|变为|降低到|提高到|降低为|提高为)"
    r"[^，。；\n]{0,16}"
    r"(?:米|分钟|小时|架次|时|:|\d)"
)

#: Explicit analysis / conflict-request triggers that MUST defeat summary
#: phrasing. A message like "请整理两项任务的完整需求，并分析是否存在…冲突"
#: contains a summary verb + a state phrase, but the imperative conflict analysis
#: is the real intent and must route to ``analyze`` — never be swallowed as a
#: read-only summary. The negative lookahead blocks noun references to prior
#: analysis ("分析结果"/"分析结论"/"分析显示"…) so genuine summaries survive.
_STRONG_ANALYZE_PATTERN = re.compile(
    r"分析(?!结果|结论|显示|表明|认为)"
    r"[^，。；\n]{0,24}"
    r"(?:冲突|矛盾|风险|问题|有没有|是否存在|是否有|有无|能不能"
    r"|任务|需求|方案|可行性|事项|无人机)"
)


def _normalize_action(
    payload: dict[str, object], request: AgentChatTurnRequest | None = None
) -> dict[str, object]:
    """Normalize an LLM-emitted action to a valid AgentAction.

    F2.9 — this function only maps *clear aliases*; it never guesses a full
    requirement set and never silently re-classifies an unrelated follow-up as
    ``reanalyze``:

    - Known non-standard actions → direct mapping (e.g. "update_requirement" → "reanalyze")
    - Unknown actions with modification keywords → "reanalyze"
    - Unknown actions with policy/web keywords → "search_policy" / "search_web"
    - Otherwise → "clarify" (controlled retry — ask the user to restate the intent,
      instead of fabricating an answer or guessing a re-analysis)

    Requirement reconstruction is entirely the ``RequirementResolver``'s job.
    """

    action = payload.get("action")

    if isinstance(action, str) and action not in _VALID_ACTIONS:
        if action in _ACTION_NORMALIZATION:
            payload["action"] = _ACTION_NORMALIZATION[action]
            logger.info(
                "Normalized non-standard action %r → %r", action, payload["action"]
            )
        else:
            action_str = str(action) if action is not None else ""
            normalized = _infer_action(action_str, request)
            if normalized:
                payload["action"] = normalized
                logger.info(
                    "Inferred action %r → %r based on message/context keywords",
                    action_str,
                    normalized,
                )
            else:
                payload["action"] = "clarify"
                logger.warning(
                    "Unknown action %r not recognized; using controlled 'clarify' "
                    "(ask the user to restate intent rather than guessing).",
                    action_str,
                )

    # Search actions need a query; the agent defaults to the raw message when
    # the LLM omitted it, so no hard requirement here.
    return payload


def _infer_action(
    action_str: str, request: AgentChatTurnRequest | None
) -> str | None:
    """Infer a canonical action from an unrecognized action string and request.

    Inference is driven by *explicit message intent* only — the presence of a
    prior ``analysis_summary`` is intentionally NOT enough to infer ``reanalyze``
    (a policy/answer follow-up would otherwise be re-run through the pipeline).
    """
    combined = action_str + (request.message if request else "")
    # Recording Blocker Fix: an unknown action on a read-only summary request
    # must resolve to ``answer`` (never guess ``reanalyze`` and mutate state).
    if request is not None and _is_readonly_summary_request(request.message, request):
        return "answer"
    if any(kw in combined for kw in _MODIFICATION_KEYWORDS):
        return "reanalyze"
    if any(kw in combined for kw in ("政策", "法规", "依据", "条款", "规定")):
        return "search_policy"
    if any(kw in combined for kw in ("联网", "网上", "最新", "公开搜索")):
        return "search_web"
    if request is not None and _is_explicit_analyze_request(request.message):
        return "analyze"
    return None


def _has_existing_analysis(request: AgentChatTurnRequest | None) -> bool:
    """True when the conversation already has a persisted analysis to summarize.

    A summary request is only non-mutating when there is something to summarize;
    a *fresh* task payload (new facts, dates, altitudes, locations) must never be
    classified as a read-only summary — even when it contains "整理"+"完整需求"
    phrasing (Jinan Turn 1 regression). When *request* is None the caller has no
    context, so the gate is skipped and keyword classification proceeds.
    """
    if request is None:
        return True
    if request.analysis_summary is not None:
        return True
    state = request.conversation_state
    if state is not None and state.requirements:
        return True
    return False


def _is_explicit_analyze_request(message: str) -> bool:
    """True when *message* is an explicit analysis / conflict-analysis request.

    Used to route mid-conversation messages (which never reach the first-turn
    branch) to ``analyze`` instead of the ``answer`` fallback.
    """
    text = message.strip()
    if not text:
        return False
    return _STRONG_ANALYZE_PATTERN.search(text) is not None


def _is_readonly_summary_request(
    message: str, request: AgentChatTurnRequest | None = None
) -> bool:
    """Return ``True`` when *message* is a non-mutating summary/overview request.

    Requires BOTH a summary verb (or a state-question tail) AND a reference to
    current/final state, AND — when *request* is available — a prior analysis to
    summarize. Genuine re-analysis intent (explicit triggers, a concrete value
    change, or an explicit conflict/analysis request) always wins, so real
    ``analyze``/``reanalyze`` requests are never swallowed by this guard.
    """
    text = message.strip()
    if not text:
        return False
    # Summary requires something to summarize: a fresh task payload (no existing
    # analysis) is never eligible, no matter how much it sounds like a summary.
    if request is not None and not _has_existing_analysis(request):
        return False
    has_state = any(p in text for p in _SUMMARY_STATE_PHRASES)
    if not has_state:
        return False
    has_verb = any(v in text for v in _SUMMARY_VERBS)
    is_state_question = any(t in text for t in _SUMMARY_QUESTION_TAILS)
    if not (has_verb or is_state_question):
        return False
    # Genuine re-analysis intent wins over summary phrasing.
    if any(t in text for t in _STRONG_REANALYZE_TRIGGERS):
        return False
    if _VALUE_CHANGE_PATTERN.search(text):
        return False
    # Explicit conflict/analysis request wins over summary phrasing — e.g. the
    # Jinan Turn 1 tail "并分析是否存在时间、高度或空间冲突".
    if _STRONG_ANALYZE_PATTERN.search(text):
        return False
    return True


def _summary_answer_hint(message: str) -> str:
    """A generic answer hint for read-only summary requests.

    The agent appends the structured requirements from the restored state, so
    this is only the tail used when the planner returns a bare ``answer``.
    """
    return (
        "基于当前会话状态，本次仅作只读汇总，未修改任何任务需求。"
        "上方清单为当前已记录的任务需求与冲突状态；"
        "如需就某一冲突检索政策依据，或调整任务条件后重新分析，随时告诉我。"
    )


def _safe_validation_error_summary(exc: ValidationError) -> str:
    """Build a safe correction message from Pydantic errors — no raw input values."""
    parts: list[str] = []
    for error in exc.errors():
        loc = " → ".join(str(p) for p in error["loc"]) if error["loc"] else "（根对象）"
        msg = error.get("msg", "未知错误")
        parts.append(f"字段 {loc}：{msg}")
    summary = "；".join(parts)
    return (
        "JSON 输出不符合要求的格式。请根据以下错误修正："
        + summary
        + "。请只输出一个符合格式的 JSON 对象。"
    )


def _extract_json_from_llm_response(raw: str) -> dict[str, object]:
    """Extract a valid JSON object from an LLM response.

    Handles common LLM output patterns:
    * Pure JSON (``{"action": "analyze", ...}``)
    * Markdown-fenced JSON (`````json\\n{...}\\n`````)
    * JSON with extra fields (stripped before validation)
    """
    text = raw.strip()
    if not text:
        raise ValueError("Empty LLM response")

    # 1) Try direct JSON parse first (most common success path).
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        pass
    else:
        if isinstance(parsed, dict):
            return _strip_extra_fields(parsed)
        raise ValueError(f"LLM response is not a JSON object: {type(parsed).__name__}")

    # 2) Try to extract JSON from markdown code fences.
    fence_match = re.search(
        r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL
    )
    if fence_match:
        inner = fence_match.group(1).strip()
        try:
            parsed = json.loads(inner)
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(parsed, dict):
                return _strip_extra_fields(parsed)

    # 3) Try to find the first JSON object in the text.
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            parsed = json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(parsed, dict):
                return _strip_extra_fields(parsed)

    raise ValueError(
        f"Could not extract JSON from LLM response (first 200 chars): {text[:200]}"
    )


def _strip_extra_fields(parsed: dict[str, object]) -> dict[str, object]:
    """Remove fields not in the ConversationDecision schema."""
    return {k: v for k, v in parsed.items() if k in _CONVERSATION_DECISION_FIELDS}
