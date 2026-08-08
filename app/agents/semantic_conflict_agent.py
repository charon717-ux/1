"""Constrained SemanticConflictAgent (phase 3) — a finite-state machine.

The agent judges whether a candidate requirement pair has a *semantic* relation
the deterministic engine cannot decide. It may call exactly one real tool
(``search_policy_evidence``) to fetch policy evidence. It is deliberately NOT an
open-ended ReAct loop:

* each turn the model must emit one of three actions — ``FINAL_DECISION``,
  ``CALL_TOOL``, ``ABSTAIN``;
* the loop is bounded by ``max_steps`` (default 4), ``max_llm_calls`` (2) and
  ``max_tool_calls`` (2) so it can never run infinitely;
* unknown tools, timeouts, budget exhaustion and schema failures all resolve to
  a safe *abstained* decision rather than guessing or looping;
* JSON parse failures are repaired at most once, then it degrades to abstain.

It must NOT modify requirements, recompute deterministic rules, fabricate
policy evidence, or emit approval / guarantee conclusions (enforced in the
schema).
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.llm.base import LLMClient, LLMRequest, LLMResponse, ModelInvocationError
from app.prompts.semantic_conflict_v3 import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_user_prompt,
)
from app.schemas.domain import EvidenceReference
from app.schemas.policy_evidence import EvidenceReferenceV2
from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.semantic_conflict import (
    CONCRETE_SEMANTIC_RELATIONS,
    AgentActionType,
    CoordinationSuggestion,
    SemanticConflictDecision,
    SemanticRelationType,
    TokenUsage,
    ToolExecutionRecord,
    ToolResultStatus,
)
from app.tools import ToolExecutionError, ToolRegistry

# Explicit FSM states (not an open-ended ReAct graph).
_STATE_LLM = "llm"
_STATE_TOOL = "tool"
_STATE_FINAL = "final"
_STATE_ABSTAIN = "abstain"


class SemanticConflictAgentError(ValueError):
    def __init__(self, *, code: str, message: str, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _extract_json(text: str) -> dict[str, Any]:
    """Best-effort extraction of the first JSON object, tolerating code fences."""

    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```\s*$", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found in model output")
    parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("model output JSON is not an object")
    return parsed


def _parse_action(parsed: dict[str, Any]) -> AgentActionType | None:
    raw = parsed.get("action")
    if not isinstance(raw, str):
        return None
    try:
        return AgentActionType(raw.strip().upper())
    except ValueError:
        return None


class SemanticConflictAgent:
    agent_name = "semantic_conflict_agent"
    allowed_tools: tuple[str, ...] = ("search_policy_evidence", "search_web")

    def __init__(
        self,
        *,
        llm_client: LLMClient,
        tool_registry: ToolRegistry,
        prompt_version: str = PROMPT_VERSION,
        model_name: str = "unknown",
        max_tool_calls: int = 2,
        max_llm_calls: int = 2,
        max_steps: int = 4,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        min_confidence: float = 0.5,
    ) -> None:
        if max_llm_calls < 1:
            raise ValueError("max_llm_calls must be >= 1")
        if max_tool_calls < 0:
            raise ValueError("max_tool_calls must be >= 0")
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        if not 0.0 <= min_confidence <= 1.0:
            raise ValueError("min_confidence must be in [0, 1]")
        self._llm = llm_client
        self._tools = tool_registry
        self._prompt_version = prompt_version
        self._model_name = model_name
        self._max_tool_calls = max_tool_calls
        self._max_llm_calls = max_llm_calls
        self._max_steps = max_steps
        self._temperature = temperature
        self._max_tokens = max_tokens
        # Phase 4B precision gate. Real-model holdout showed the semantic layer
        # emitting low-confidence concrete relations as findings, collapsing
        # hybrid precision to ~0.48 (deterministic stays at 1.0). A concrete
        # relation below this confidence is downgraded to an abstention flagged
        # for human review; the merge skips abstained decisions, so it is never
        # asserted as a final finding.
        self._min_confidence = min_confidence

    @property
    def max_llm_calls_per_pair(self) -> int:
        """Worst-case LLM calls for one pair (used for global budgeting)."""

        return self._max_llm_calls

    @property
    def max_tool_calls_per_pair(self) -> int:
        """Worst-case tool calls for one pair (used for global budgeting)."""

        return self._max_tool_calls

    async def analyze_pair(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
        deterministic_context: str,
        as_of: datetime | None = None,
    ) -> tuple[SemanticConflictDecision, list[ToolExecutionRecord], TokenUsage]:
        tool_records: list[ToolExecutionRecord] = []
        accumulated = TokenUsage.empty(model_name=self._model_name)
        evidence_refs: list[EvidenceReference] = []
        evidence_sufficient = False
        # Phase 4A: page/version-aware references returned by the upgraded tool.
        policy_evidence_refs: list[EvidenceReferenceV2] = []
        prior_tool_results = ""
        last_parsed: dict[str, Any] | None = None

        state = _STATE_LLM
        steps = 0
        llm_calls = 0
        tool_calls = 0

        while steps < self._max_steps:
            steps += 1

            if state == _STATE_LLM:
                if llm_calls >= self._max_llm_calls:
                    state = _STATE_FINAL if last_parsed is not None else _STATE_ABSTAIN
                    continue
                llm_calls += 1
                user_prompt = build_user_prompt(
                    left=left,
                    right=right,
                    deterministic_context=deterministic_context,
                    tool_descriptions=self._tool_descriptions(),
                    prior_tool_results=prior_tool_results,
                )
                try:
                    response = await self._generate(user_prompt, accumulated)
                except ModelInvocationError:
                    return (
                        self._abstain(left, right, "llm_invocation_error"),
                        tool_records,
                        accumulated,
                    )
                try:
                    parsed = _extract_json(response.content)
                except (ValueError, json.JSONDecodeError):
                    if llm_calls == 1:
                        continue  # exactly one retry
                    state = _STATE_ABSTAIN
                    continue
                last_parsed = parsed
                action = _parse_action(parsed)
                if action is AgentActionType.CALL_TOOL:
                    if tool_calls < self._max_tool_calls:
                        state = _STATE_TOOL
                    else:
                        state = _STATE_ABSTAIN  # tool budget exhausted -> safe
                    continue
                if action is AgentActionType.ABSTAIN:
                    state = _STATE_ABSTAIN
                    continue
                state = _STATE_FINAL  # FINAL_DECISION or unrecognized -> finalize
                continue

            if state == _STATE_TOOL:
                tool_calls += 1
                ok, refs, sufficient, policy_evidence, record, output = await self._call_tool(
                    last_parsed, as_of
                )
                tool_records.append(record)
                if ok:
                    evidence_refs = refs
                    evidence_sufficient = sufficient
                    policy_evidence_refs = policy_evidence
                    prior_tool_results = self._summarize_tool(
                        record, refs, sufficient, policy_evidence, raw_output=output
                    )
                state = _STATE_LLM  # the model must now issue FINAL_DECISION
                continue

            if state == _STATE_FINAL:
                return self._finalize(
                    left,
                    right,
                    last_parsed,
                    evidence_refs,
                    evidence_sufficient,
                    policy_evidence_refs,
                    accumulated,
                    tool_records,
                )

            # _STATE_ABSTAIN
            return (
                self._abstain(left, right, self._abstain_reason(last_parsed)),
                tool_records,
                accumulated,
            )

        # Steps exhausted: finalize from last parsed if possible, else abstain.
        if last_parsed is not None:
            return self._finalize(
                left,
                right,
                last_parsed,
                evidence_refs,
                evidence_sufficient,
                policy_evidence_refs,
                accumulated,
                tool_records,
            )
        return (
            self._abstain(left, right, "max_steps_exceeded"),
            tool_records,
            accumulated,
        )

    # -- internals --------------------------------------------------------- #
    async def _generate(self, user_prompt: str, accumulated: TokenUsage) -> LLMResponse:
        response = await self._llm.generate(
            LLMRequest(
                prompt=user_prompt,
                prompt_version=self._prompt_version,
                system_prompt=SYSTEM_PROMPT,
                metadata={
                    "temperature": self._temperature,
                    "max_tokens": self._max_tokens,
                    "response_format": {"type": "json_object"},
                },
            )
        )
        accumulated.prompt_tokens = (accumulated.prompt_tokens or 0) + (response.prompt_tokens or 0)
        accumulated.completion_tokens = (accumulated.completion_tokens or 0) + (
            response.completion_tokens or 0
        )
        accumulated.total_tokens = (accumulated.total_tokens or 0) + (
            (response.prompt_tokens or 0) + (response.completion_tokens or 0)
        )
        accumulated.call_count += 1
        return response

    async def _call_tool(
        self, parsed: dict[str, Any] | None, as_of: datetime | None
    ) -> tuple[
        bool,
        list[EvidenceReference],
        bool,
        list[EvidenceReferenceV2],
        ToolExecutionRecord,
        object | None,
    ]:
        if not isinstance(parsed, dict):
            parsed = {}
        tool_name = parsed.get("tool")
        if not isinstance(tool_name, str) or tool_name not in self.allowed_tools:
            record = ToolExecutionRecord.from_failure(
                tool_name=str(tool_name) if isinstance(tool_name, str) else "unknown",
                input_summary="disallowed or missing tool requested by model",
                error_code="TOOL_NOT_ALLOWED",
                latency_ms=0,
                status=ToolResultStatus.REJECTED,
            )
            return False, [], False, [], record, None
        args = dict(parsed.get("args", {}) or {})
        if as_of is not None and "effective_at" not in args:
            args["effective_at"] = as_of.date()
        try:
            record, output = await self._tools.dispatch(tool_name, args)
        except ToolExecutionError as exc:
            record = ToolExecutionRecord.from_failure(
                tool_name=tool_name,
                input_summary=f"dispatch {tool_name}",
                error_code=exc.code,
                latency_ms=0,
                status=ToolResultStatus.ERROR,
            )
            return False, [], False, [], record, None
        if output is None:
            return False, [], False, [], record, None
        refs = list(getattr(output, "evidence", []) or [])
        sufficient = bool(getattr(output, "has_sufficient_evidence", False))
        # Phase 4A: attach the page/version-aware references when the tool
        # produced them (requires an injected PolicyVersionProvider). Legacy
        # output simply has an empty list here.
        policy_evidence = list(getattr(output, "policy_evidence", []) or [])
        return True, refs, sufficient, policy_evidence, record, output

    def _finalize(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
        parsed: dict[str, Any] | None,
        evidence_refs: list[EvidenceReference],
        evidence_sufficient: bool,
        policy_evidence_refs: list[EvidenceReferenceV2],
        accumulated: TokenUsage,
        tool_records: list[ToolExecutionRecord],
    ) -> tuple[SemanticConflictDecision, list[ToolExecutionRecord], TokenUsage]:
        # If the model ended on a tool request without ever issuing a
        # FINAL_DECISION (e.g. budget exhausted), degrade safely rather than
        # emit an unfinished decision.
        if _parse_action(parsed or {}) is AgentActionType.CALL_TOOL:
            return (
                self._abstain(left, right, "ended_on_tool_request"),
                tool_records,
                accumulated,
            )
        try:
            decision = self._build_decision(
                left,
                right,
                parsed or {},
                evidence_refs=evidence_refs,
                evidence_sufficient=evidence_sufficient,
                policy_evidence_refs=policy_evidence_refs,
            )
        except (ValidationError, ValueError):
            return (
                self._abstain(left, right, "schema_invalid"),
                tool_records,
                accumulated,
            )
        return decision, tool_records, accumulated

    def _build_decision(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
        parsed: dict[str, Any],
        *,
        evidence_refs: list[EvidenceReference],
        evidence_sufficient: bool,
        policy_evidence_refs: list[EvidenceReferenceV2] | None = None,
    ) -> SemanticConflictDecision:
        relation_type = SemanticRelationType(
            parsed.get("relation_type", "insufficient_information")
        )
        model_confidence = float(parsed.get("confidence", 0.0))
        model_abstained = bool(parsed.get("abstained", False))
        # Phase 4B confidence gate: a concrete relation asserted with low
        # confidence is not emitted as a final finding. It becomes an abstention
        # flagged for human review (the schema downgrades an abstained concrete
        # relation to insufficient_information while keeping the reason), so the
        # deterministic merge skips it and it never pollutes the precision.
        low_confidence = (
            relation_type in CONCRETE_SEMANTIC_RELATIONS and model_confidence < self._min_confidence
        )
        abstained = model_abstained or low_confidence
        requires_human_review = bool(parsed.get("requires_human_review", False)) or low_confidence
        abstention_reason = parsed.get("abstention_reason")
        if low_confidence and not abstention_reason:
            abstention_reason = (
                f"model confidence {model_confidence:.2f} below min_confidence "
                f"{self._min_confidence:.2f}; flagged for human review"
            )
        # Coordination suggestions are auxiliary draft actions.  An invalid
        # suggestion (e.g. an invented suggestion_type outside the enum) must
        # NOT void an otherwise valid primary decision — drop it instead.
        # (Generic runtime defect found during the real dev trial.)
        suggestions = []
        for s in parsed.get("coordination_suggestions", []) or []:
            if not isinstance(s, dict) or not s.get("suggestion_type"):
                continue
            try:
                suggestions.append(
                    CoordinationSuggestion(
                        suggestion_type=s["suggestion_type"],
                        suggested_action=s.get("suggested_action", ""),
                        responsible_parties=list(s.get("responsible_parties", [])),
                        related_relation_ids=list(s.get("related_relation_ids", [])),
                        evidence_refs=[],
                        generation_source="llm",
                    )
                )
            except (ValidationError, ValueError, TypeError):
                continue  # skip the invalid draft suggestion, keep the decision
        return SemanticConflictDecision(
            left_requirement_id=left.requirement_id,
            right_requirement_id=right.requirement_id,
            relation_type=relation_type,
            explanation=parsed.get("explanation", "模型未提供解释"),
            conflicting_fields=list(parsed.get("conflicting_fields", []) or []),
            confidence=model_confidence,
            evidence_refs=evidence_refs,
            evidence_sufficient=(
                evidence_sufficient
                or bool(evidence_refs)
                or bool(parsed.get("evidence_sufficient", False))
            ),
            policy_evidence_refs=list(policy_evidence_refs or []),
            abstained=abstained,
            abstention_reason=abstention_reason,
            requires_human_review=requires_human_review,
            coordination_suggestions=suggestions,
            model_name=self._model_name,
            prompt_version=self._prompt_version,
        )

    def _abstain(
        self,
        left: NormalizedRequirement,
        right: NormalizedRequirement,
        reason: str,
    ) -> SemanticConflictDecision:
        return SemanticConflictDecision(
            left_requirement_id=left.requirement_id,
            right_requirement_id=right.requirement_id,
            relation_type=SemanticRelationType.INSUFFICIENT_INFORMATION,
            explanation=f"模型输出无法解析或工具调用失败，已安全降级为弃权：{reason}",
            conflicting_fields=[],
            confidence=0.0,
            evidence_refs=[],
            evidence_sufficient=False,
            abstained=True,
            abstention_reason=reason,
            requires_human_review=True,
            coordination_suggestions=[],
            model_name=self._model_name,
            prompt_version=self._prompt_version,
        )

    @staticmethod
    def _abstain_reason(parsed: dict[str, Any] | None) -> str:
        if isinstance(parsed, dict):
            reason = parsed.get("abstention_reason")
            if isinstance(reason, str) and reason:
                return reason
        return "model chose to abstain"

    def _summarize_tool(
        self,
        record: ToolExecutionRecord,
        refs: list[EvidenceReference],
        sufficient: bool,
        policy_evidence: list[EvidenceReferenceV2] | None = None,
        *,
        raw_output: object | None = None,
    ) -> str:
        if record.status.value != "success":
            return f"工具 {record.tool_name} 执行失败：{record.error_code}"
        # P2-6B: the web search tool returns WebSearchOutput (results, status)
        # rather than EvidenceReference lists — summarize its hits truthfully.
        if record.tool_name == "search_web":
            status = getattr(raw_output, "status", None) or "none"
            hits = list(getattr(raw_output, "results", []) or [])
            lines = [
                f"工具 {record.tool_name} 检索状态={status}，命中 {len(hits)} 条 .gov.cn 来源。"
            ]
            for hit in hits[:3]:
                title = getattr(hit, "title", "")
                url = getattr(hit, "url", "")
                snippet = (getattr(hit, "snippet", "") or "")[:120]
                lines.append(f"- {title}（{url}）{snippet}")
            if not hits:
                lines.append("未检索到匹配的政府网站内容。")
            return "\n".join(lines)
        v2 = len(policy_evidence or [])
        lines = [
            f"工具 {record.tool_name} 返回 {len(refs)} 条证据（其中 {v2} 条带页码/版本标注），"
            f"证据充分={sufficient}。"
        ]
        for ref in refs[:3]:
            lines.append(f"- [{ref.title}] {ref.quoted_summary[:160]}")
        if not refs:
            lines.append("未检索到可用政策证据。")
        return "\n".join(lines)

    def _tool_descriptions(self) -> str:
        lines = []
        for name in self.allowed_tools:
            try:
                tool = self._tools.get(name)
            except ToolExecutionError:
                continue
            lines.append(f"- {name}: {tool.description}")
        return "\n".join(lines)
