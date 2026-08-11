"""Grounding Validator v1 — post-generation safety checks on LLM verbalizer output.

F2.8.1: The validator only checks what CAN be determined mechanically.
It does NOT attempt general semantic fact verification (which would require
another LLM or full NLP pipeline). Its job is to catch:

1. UUID / internal ID leaks
2. Trace / schema / debug field leaks
3. Policy citation fabrication when evidence is empty
4. Policy article / page number fabrication
5. Requirement display-name consistency

A failed validation triggers ONE controlled regeneration; a second failure
falls back to the deterministic renderer.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.schemas.answer_context import AnswerContext

logger = logging.getLogger(__name__)

#: UUID v4 pattern.
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)

#: Internal ID patterns (short hashes, hex IDs, trace IDs).
_INTERNAL_ID_RE = re.compile(
    r"\b(trace_id|trace-id|traceId|embedding_id|rerank_id|chunk_id|node_id)\b",
    re.IGNORECASE,
)

#: Debug / schema field patterns.
_DEBUG_FIELD_RE = re.compile(
    r"\b(debug_data|raw_state|tool_call_count|prompt_version|engine_version"
    r"|node_trace|agent_trace|HybridConflictAnalysis|RequirementPipeline"
    r"|StrictModel|Pydantic|schema_name|model_dump"
    r"|HybridAnalysisUsage|HybridConflictAnalysisResponse"
    r"|RequirementPipelineResponse|EvidenceReviewResult"
    r"|SemanticConflictDecision|CoordinationSuggestion"
    r"|ConversationState|AtomicFact|TrackedFact)\b",
    re.IGNORECASE,
)

#: Policy citation patterns — article, page, clause.
_POLICY_ARTICLE_RE = re.compile(r"第[一二三四五六七八九十百千\d]+条")
_POLICY_PAGE_RE = re.compile(r"第[一二三四五六七八九十百千\d]+页")
_POLICY_CLAUSE_RE = re.compile(r"第[一二三四五六七八九十百千\d]+款")
_POLICY_DOC_REF = re.compile(r"《[^》]+》")

#: Forbidden approval / guarantee phrases (from semantic_conflict.py).
_FORBIDDEN_APPROVAL = (
    "已批准", "已批复", "正式批准", "合法合规", "完全合规",
    "可以直接运行", "保证安全", "建议采购", "最佳供应商",
    "无需审批", "批准运行", "替代正式审批",
)


@dataclass
class ValidationResult:
    passed: bool
    failures: list[str] = field(default_factory=list)

    @property
    def failure_summary(self) -> str:
        return "; ".join(self.failures)


class GroundingValidator:
    """Post-generation safety validator for LLM answer output."""

    def validate(
        self,
        answer: str,
        context: AnswerContext,
    ) -> ValidationResult:
        """Run all grounding checks. Returns a ValidationResult."""

        if not answer or not answer.strip():
            return ValidationResult(
                passed=False,
                failures=["回答为空"],
            )

        failures: list[str] = []

        # 1. UUID check
        if self._has_uuid(answer):
            failures.append("回答中包含 UUID 或内部标识符")

        # 2. Internal trace/ID check
        if self._has_internal_ids(answer):
            failures.append("回答中包含内部 trace/schema/debug 字段")

        # 3. Policy citation consistency when evidence is empty
        if not context.policy_evidence:
            if self._has_policy_articles(answer):
                failures.append("policy_evidence 为空时回答中出现具体条款引用")
            if self._has_policy_pages(answer):
                failures.append("policy_evidence 为空时回答中出现页码引用")
            if self._has_policy_doc_ref(answer) and not self._has_generic_policy_stmt(answer):
                failures.append("policy_evidence 为空时回答中引用具体政策文件名称")

        # 4. Policy citation consistency when evidence IS present
        if context.policy_evidence:
            doc_titles = {e.document_title for e in context.policy_evidence}
            fabricated = self._check_fabricated_policy_docs(answer, doc_titles)
            if fabricated:
                failures.append(
                    f"回答中引用了 ANSWER_CONTEXT 中不存在的政策文件: {fabricated}"
                )

        # 5. Forbidden approval language
        if self._has_approval_language(answer):
            failures.append("回答中包含禁止的批准/保证语言")

        # 6. Requirement display-name consistency
        req_titles = {r.title for r in context.requirement_summaries}
        mismatched = self._check_requirement_names(answer, req_titles)
        if mismatched:
            failures.append(
                f"回答中出现了 ANSWER_CONTEXT 中不存在的需求名称: {mismatched}"
            )

        # 7. Severity / status modifier check — the LLM must not upgrade severity
        if self._has_severity_upgrade(answer, context):
            failures.append("回答中升级了冲突严重程度")

        passed = len(failures) == 0
        return ValidationResult(passed=passed, failures=failures)

    # ------------------------------------------------------------------ #
    # Individual checks
    # ------------------------------------------------------------------ #

    @staticmethod
    def _has_uuid(text: str) -> bool:
        return bool(_UUID_RE.search(text))

    @staticmethod
    def _has_internal_ids(text: str) -> bool:
        return bool(_INTERNAL_ID_RE.search(text)) or bool(
            _DEBUG_FIELD_RE.search(text)
        )

    @staticmethod
    def _has_policy_articles(text: str) -> bool:
        return bool(_POLICY_ARTICLE_RE.search(text))

    @staticmethod
    def _has_policy_pages(text: str) -> bool:
        return bool(_POLICY_PAGE_RE.search(text))

    @staticmethod
    def _has_policy_doc_ref(text: str) -> bool:
        """Check if the answer references a specific policy document by name."""
        return bool(_POLICY_DOC_REF.search(text))

    @staticmethod
    def _has_generic_policy_stmt(text: str) -> bool:
        """Check if policy references are wrapped in a generic 'no evidence' statement.

        The model is allowed to say "没有找到《XXX》的直接依据" — this is a
        legitimate negative statement, not fabrication.
        """
        generic_stmts = (
            "没有找到", "未找到", "不存在", "检索结果中没有",
            "未检索到", "无直接", "没有直接", "没有明确",
        )
        return any(stmt in text for stmt in generic_stmts)

    @staticmethod
    def _check_fabricated_policy_docs(
        text: str, known_titles: set[str]
    ) -> list[str]:
        """Find policy document title references not in the known set."""
        matches = _POLICY_DOC_REF.findall(text)
        fabricated = []
        for match in matches:
            inner = match[1:-1]  # Strip 《》
            # Check exact match first, then fuzzy containment
            if inner in known_titles:
                continue
            if any(inner in known or known in inner for known in known_titles):
                continue
            fabricated.append(match)
        return fabricated

    @staticmethod
    def _has_approval_language(text: str) -> bool:
        return any(phrase in text for phrase in _FORBIDDEN_APPROVAL)

    @staticmethod
    def _check_requirement_names(
        text: str, known_titles: set[str]
    ) -> list[str]:
        """Find requirement display names not in the known set.

        This is a best-effort check — the model should use the exact display
        names from the context, not invent new ones.
        """
        # Pattern: 任务X「...」 — only 「...」 references are checked against
        # known titles. Bare "任务X" references are always OK (ordinals).
        task_refs = set(re.findall(r"任务[一二三四五六七八九十][「][^」]+[」]", text))
        fabricated = []
        for ref in task_refs:
            # ref looks like: 任务一「物流配送」
            if ref not in known_titles:
                # Check fuzzy — maybe the model slightly rephrased
                inner_match = re.search(r"[「]([^」]+)[」]", ref)
                if inner_match:
                    inner = inner_match.group(1)
                    if not any(inner in known or known in inner for known in known_titles):
                        fabricated.append(ref)
        return fabricated

    @staticmethod
    def _has_severity_upgrade(text: str, context: AnswerContext) -> bool:
        """Detect if the model upgrades severity beyond what's in the context.

        This is a heuristic pattern check, not a full semantic analysis.
        """
        context_has_critical = any(
            c.severity == "critical" for c in context.conflict_summaries
        )
        context_has_high = any(
            c.severity == "high" for c in context.conflict_summaries
        )

        # If no "critical" in context, "严重冲突" in answer is a red flag
        if not context_has_critical:
            if re.search(r"严重冲突|极其严重|最严重", text):
                return True

        # If no "high" or "critical" in context, "高冲突" is a red flag
        if not context_has_critical and not context_has_high:
            if re.search(r"(存在|发现|检出).{0,5}(严重|高危|高风险)", text):
                return True

        return False
