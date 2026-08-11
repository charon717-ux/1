"""LLM-based atomic fact extraction for F2.9.3 Hybrid Requirement Understanding.

Two implementations:
- ``LLMFactExtractor`` — calls the LLM with structured prompt, validates output
  with Pydantic, 1 controlled retry on failure.
- ``DeterministicFakeFactExtractor`` — regex/keyword-based offline extractor
  for tests and demos; no network calls.

Both conform to ``FactExtractionModel`` protocol.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Protocol

from pydantic import ValidationError

from app.domain.input_segmentation import Segment
from app.llm.base import LLMClient, LLMRequest, ModelInvocationError
from app.prompts.fact_extraction_v1 import (
    FACT_EXTRACTION_SYSTEM_PROMPT,
    PROMPT_VERSION,
    build_fact_extraction_prompt,
)
from app.schemas.atomic_fact import (
    AtomicFact,
    AtomicFactList,
    FactModality,
    FactOperation,
    FactType,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Error types
# ---------------------------------------------------------------------------


class ExtractionFailedError(RuntimeError):
    """Raised when LLM fact extraction fails after all retries.

    The system MUST NOT fall back to the old marker-based split_initial parser.
    """

    def __init__(
        self,
        message: str = "需求理解暂未成功，请尝试用更明确的方式重新描述需求。",
        *,
        attempts: int = 2,
        failure_reason: str = "",
    ) -> None:
        self.code = "EXTRACTION_FAILED"
        self.attempts = attempts
        self.failure_reason = failure_reason
        super().__init__(message)


class CapacityExceededError(RuntimeError):
    """Raised when resolved requirements exceed system capacity.

    Never silently truncate — the caller MUST be told how many were identified
    and what to do next.
    """

    def __init__(
        self,
        *,
        identified_count: int,
        max_supported: int,
        suggestion: str = "请缩小输入范围或分批提交",
    ) -> None:
        self.code = "CAPACITY_EXCEEDED"
        self.identified_count = identified_count
        self.max_supported = max_supported
        self.suggestion = suggestion
        super().__init__(
            f"已识别 {identified_count} 条需求，当前单次最大支持 {max_supported} 条。"
            f" {suggestion}。"
        )


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


class FactExtractionModel(Protocol):
    """Protocol for fact extraction — testable with Fake implementations."""

    prompt_version: str

    async def extract(
        self,
        segments: list[Segment],
        existing_state_summary: str | None,
        turn_type: str,
        message: str,
    ) -> list[AtomicFact]: ...


# ---------------------------------------------------------------------------
# LLM implementation
# ---------------------------------------------------------------------------


class LLMFactExtractor:
    """Calls the LLM for atomic fact extraction with strict Pydantic validation.

    On validation failure: 1 controlled retry with explicit error hint.
    On second failure: raises ``ExtractionFailedError`` — NEVER falls back
    to the old marker-based parser.
    """

    prompt_version = PROMPT_VERSION

    def __init__(self, client: LLMClient) -> None:
        self._client = client

    async def extract(
        self,
        segments: list[Segment],
        existing_state_summary: str | None,
        turn_type: str,
        message: str,
    ) -> list[AtomicFact]:
        if not segments:
            return []

        segments_json = json.dumps(
            [
                {
                    "segment_id": seg.segment_id,
                    "text": seg.text,
                    "start_char": seg.start_char,
                    "end_char": seg.end_char,
                    "marker_kind": seg.marker.kind,
                }
                for seg in segments
            ],
            ensure_ascii=False,
        )

        prompt = build_fact_extraction_prompt(
            segments_json=segments_json,
            existing_state_summary=existing_state_summary,
            turn_type=turn_type,
            message=message,
        )

        # --- Attempt 1 ---
        try:
            facts = await self._extract_once(prompt)
        except (ValidationError, ModelInvocationError, ValueError, json.JSONDecodeError) as exc:
            logger.warning(
                "Fact extraction attempt 1 failed: %s. Retrying with error hint.",
                type(exc).__name__,
            )
            # --- Attempt 2 (retry with explicit error guidance) ---
            retry_prompt = build_fact_extraction_prompt(
                segments_json=segments_json,
                existing_state_summary=existing_state_summary,
                turn_type=turn_type,
                message=message,
            )
            retry_prompt += (
                "\n\n⚠️ 上一次输出被拒绝，原因：" + str(exc)[:300]
                + "\n请确保输出严格符合 AtomicFact JSON 格式。只输出一个 JSON 对象，"
                "包含 facts 数组。不要输出 Markdown 代码块或思维链。"
            )
            try:
                facts = await self._extract_once(retry_prompt)
            except Exception as retry_exc:
                raise ExtractionFailedError(
                    failure_reason=str(retry_exc),
                    attempts=2,
                ) from retry_exc

        return facts

    async def _extract_once(self, prompt: str) -> list[AtomicFact]:
        """Single extraction call → parse → validate."""
        response = await self._client.generate(
            LLMRequest(
                prompt=prompt,
                prompt_version=PROMPT_VERSION,
                system_prompt=FACT_EXTRACTION_SYSTEM_PROMPT,
                metadata={
                    "operation": "fact_extraction",
                    "temperature": 0,
                    "max_tokens": 4096,
                    "response_format": {"type": "json_object"},
                },
            )
        )

        content = response.content.strip()
        logger.debug("Fact extraction raw response (first 500 chars): %s", content[:500])

        # Extract JSON from possible markdown fencing
        result = AtomicFactList.model_validate_json(
            _extract_json(content)
        )

        if not result.facts:
            logger.warning("Fact extraction returned zero facts. Prompt was %d chars.", len(prompt))

        return result.facts


# ---------------------------------------------------------------------------
# Deterministic fake (offline testing)
# ---------------------------------------------------------------------------


class DeterministicFakeFactExtractor:
    """Regex/keyword-based fact extraction for offline tests and demos.

    Does NOT use the LLM at all — applies deterministic rules to the raw
    message to produce ``AtomicFact`` objects. Used when the Fake LLM
    provider is active so that the entire system can run offline.
    """

    prompt_version = PROMPT_VERSION

    async def extract(
        self,
        segments: list[Segment],
        existing_state_summary: str | None,
        turn_type: str,
        message: str,
    ) -> list[AtomicFact]:
        if not segments:
            return []
        # For deterministic extraction, we work on the full message.
        # This is a simplified keyword/regex extractor — real extraction
        # in production uses the LLM.
        return _deterministic_extract(message, segments, turn_type)


# ---------------------------------------------------------------------------
# Deterministic extraction rules (offline only)
# ---------------------------------------------------------------------------


def _deterministic_extract(
    message: str, segments: list[Segment], turn_type: str
) -> list[AtomicFact]:
    """Keyword + regex based fact extraction for offline/fake mode.

    This is deliberately simple — it covers the known test cases and provides
    reasonable coverage for demo scenarios. It is NOT used in production.
    """
    facts: list[AtomicFact] = []
    fact_index = 0

    for seg in segments:
        text = seg.text
        seg_id = seg.segment_id

        # --- Frequency ---
        freq_patterns = [
            (r"(\d+)\s*架次", "架次"),
            (r"每天[飞]?\s*([六七八九十三四五六一二\d]+)[架次]*", "架次/日"),
            (r"(\d+)\s*次/天", "次/天"),
            (r"频率\s*(\d+)", "次"),
            (r"(\d+)\s*架次/日", "架次/日"),
        ]
        for pat, unit in freq_patterns:
            m = re.search(pat, text)
            if m:
                raw = m.group(1)
                if raw.isdigit():
                    facts.append(_make_fact(
                        seg_id, text, m.start(), m.end(),
                        FactType.OPERATION_FREQUENCY, raw, unit,
                        message, fact_index,
                        modality=_modality(text),
                        operation=_operation(text, turn_type),
                    ))
                    fact_index += 1
                    break

        # --- Time window ---
        time_pat = re.search(
            r"(\d{1,2}:\d{2})\s*[-到至]\s*(\d{1,2}:\d{2})", text
        )
        if time_pat:
            facts.append(_make_fact(
                seg_id, text, time_pat.start(), time_pat.end(),
                FactType.TIME_WINDOW,
                f"{time_pat.group(1)}-{time_pat.group(2)}", "时间",
                message, fact_index,
                modality=_modality(text),
                operation=_operation(text, turn_type),
            ))
            fact_index += 1

        # --- Altitude ---
        alt_pat = re.search(
            r"(\d+)\s*[-到至]\s*(\d+)\s*米|(\d+)\s*米\s*以[下上]|高度.*?(\d+)[-到至](\d+)",
            text,
        )
        if alt_pat:
            raw = alt_pat.group(0).strip()
            facts.append(_make_fact(
                seg_id, text, alt_pat.start(), alt_pat.end(),
                FactType.ALTITUDE_CONSTRAINT, raw, "米",
                message, fact_index,
                modality=_modality(text),
                operation=_operation(text, turn_type),
            ))
            fact_index += 1

        # --- Payload ---
        payload_pat = re.search(
            r"(\d+)\s*(?:公斤|kg|千克)(?:级|级别)?", text, re.IGNORECASE
        )
        if payload_pat:
            raw = payload_pat.group(0).strip()
            facts.append(_make_fact(
                seg_id, text, payload_pat.start(), payload_pat.end(),
                FactType.PAYLOAD, raw, "kg",
                message, fact_index,
                modality=_modality(text),
                operation=_operation(text, turn_type),
            ))
            fact_index += 1

        # --- Aircraft type ---
        aircraft_terms = [
            ("多旋翼", FactType.AIRCRAFT_TYPE),
            ("固定翼", FactType.AIRCRAFT_TYPE),
            ("垂直起降", FactType.AIRCRAFT_TYPE),
            ("VTOL", FactType.AIRCRAFT_TYPE),
            ("直升机", FactType.AIRCRAFT_TYPE),
        ]
        for term, ftype in aircraft_terms:
            if term in text:
                facts.append(_make_fact(
                    seg_id, text,
                    text.find(term), text.find(term) + len(term),
                    ftype, term, None,
                    message, fact_index,
                    modality="tentative" if _has_tentative(text) else "proposed",
                    operation=_operation(text, turn_type),
                ))
                fact_index += 1
                break

        # --- Route constraint ---
        route_terms = [
            ("人口密集", "避开人口密集区域"),
            ("居民区", "避开居民区"),
            ("学校", "避开学校"),
            ("医院", "避开医院"),
            ("生态敏感", "避开生态敏感区域"),
            ("噪声敏感", "避开噪声敏感区域"),
        ]
        matched_route = False
        for term, raw in route_terms:
            if term in text:
                facts.append(_make_fact(
                    seg_id, text,
                    text.find(term), text.find(term) + len(term),
                    FactType.ROUTE_CONSTRAINT, raw, None,
                    message, fact_index,
                    modality="required" if "必须" in text else "preferred",
                    operation=_operation(text, turn_type),
                ))
                fact_index += 1
                matched_route = True
                break
        if not matched_route:
            # Generic geographic constraint
            geo_terms = ["济南", "起步区", "高新区", "历下区", "市中区"]
            for term in geo_terms:
                if term in text and f"在{term}" in text or (
                    term in text and "区域" in text
                ):
                    facts.append(_make_fact(
                        seg_id, text,
                        text.find(term), text.find(term) + len(term),
                        FactType.GEOGRAPHIC_CONSTRAINT, term, None,
                        message, fact_index,
                        modality="proposed",
                        operation=_operation(text, turn_type),
                    ))
                    fact_index += 1
                    break

        # --- Task priority ---
        priority_terms = [
            ("应急", "应急优先", "task_priority"),
            ("优先", "优先", "task_priority"),
            ("让位", "让位", "task_priority"),
        ]
        for term, raw, _ptype in priority_terms:
            if term in text and (
                "优先" in text or "让位" in text
            ):
                facts.append(_make_fact(
                    seg_id, text,
                    text.find(term), text.find(term) + len(term),
                    FactType.TASK_PRIORITY, raw, None,
                    message, fact_index,
                    modality="required",
                    operation=_operation(text, turn_type),
                ))
                fact_index += 1
                break

        # --- Task type ---
        task_terms = ["物流", "巡检", "测绘", "配送", "运输", "巡查", "勘测", "监测"]
        for term in task_terms:
            if term in text and not any(
                f.fact_type == FactType.TASK_TYPE and term == f.raw_value
                for f in facts
            ):
                if _is_task_description(text, term):
                    facts.append(_make_fact(
                        seg_id, text,
                        text.find(term), text.find(term) + len(term),
                        FactType.TASK_TYPE, term, None,
                        message, fact_index,
                        modality="proposed",
                        operation=_operation(text, turn_type),
                    ))
                    fact_index += 1
                    break

        # --- Responsibility / Actor ---
        actor_terms = [
            ("物流", "物流部门"),
            ("公安", "公安部门"),
            ("应急", "应急部门"),
            ("城管", "城管部门"),
            ("消防", "消防部门"),
            ("交通", "交通部门"),
            ("环保", "环保部门"),
            ("电力", "电力部门"),
            ("企业", "企业"),
        ]
        for term, full in actor_terms:
            if term in text and "部门" in text:
                facts.append(_make_fact(
                    seg_id, text,
                    text.find(term), text.find(term) + len(term),
                    FactType.RESPONSIBILITY, full, None,
                    message, fact_index,
                    modality="proposed",
                    operation=_operation(text, turn_type),
                ))
                fact_index += 1
                break

        # --- Environmental / ecological ---
        eco_terms = ["生态", "噪声", "环保", "低空"]
        for term in eco_terms:
            if term in text and any(
                w in text for w in ("敏感", "降低", "限制", "保护", "减少")
            ):
                facts.append(_make_fact(
                    seg_id, text,
                    text.find(term), text.find(term) + len(term),
                    FactType.ENVIRONMENTAL_CONSTRAINT, text.strip()[:200], None,
                    message, fact_index,
                    modality="preferred",
                    operation=_operation(text, turn_type),
                ))
                fact_index += 1
                break

        # --- Unresolved / tentative facts ---
        unresolved_patterns = [
            (r"暂时不[确定要]", "飞机选型暂未确定"),
            (r"还没有.*确定", "参数待定"),
            (r"可能.*换", "设备可能更换"),
        ]
        for pat, raw in unresolved_patterns:
            m = re.search(pat, text)
            if m:
                facts.append(_make_fact(
                    seg_id, text, m.start(), m.end(),
                    FactType.UNRESOLVED_FACT, raw, None,
                    message, fact_index,
                    modality="tentative",
                    operation="keep" if turn_type == "update" else "add",
                ))
                fact_index += 1
                break

    return facts


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def _make_fact(
    segment_id: str,
    source_text: str,
    start: int,
    end: int,
    fact_type: FactType,
    raw_value: str | None,
    unit: str | None,
    message: str,
    index: int,
    modality: str = "unknown",
    operation: str = "add",
    confidence: float | None = None,
) -> AtomicFact:
    """Create an AtomicFact with source traceability."""
    actor = _detect_actor(source_text, message)
    subject = _detect_subject(source_text)

    return AtomicFact(
        source_text=source_text[max(0, start - 5): min(len(source_text), end + 5)],
        segment_id=segment_id,
        source_start=start,
        source_end=end,
        fact_type=fact_type,
        raw_value=raw_value,
        unit=unit,
        actor=actor,
        subject=subject,
        modality=(
            FactModality(modality)
            if modality in FactModality.__members__
            else FactModality.UNKNOWN
        ),
        operation=(
            FactOperation(operation)
            if operation in FactOperation.__members__
            else FactOperation.ADD
        ),
        confidence=confidence,
    )


def _detect_actor(text: str, full_message: str) -> str | None:
    """Detect which department/actor this text mentions."""
    actors = [
        "公安部门", "应急部门", "物流部门", "城管部门",
        "消防部门", "交通部门", "环保部门", "电力部门",
        "水务部门", "文旅部门", "农林部门",
        "企业", "管理部门",
    ]
    for actor in actors:
        if actor in text:
            return actor
    # Check full message for context
    for actor in actors:
        if actor in full_message:
            return actor
    return None


def _detect_subject(text: str) -> str | None:
    """Detect the business subject of a fact."""
    subjects = [
        "物流配送", "公安巡检", "城管巡查", "应急响应",
        "消防巡检", "交通监测", "环保监测", "电力巡检",
        "无人机物流", "低空经济",
    ]
    for subj in subjects:
        if subj in text:
            return subj
    return None


def _is_task_description(text: str, term: str) -> bool:
    """Check if 'term' is used as a task description, not just a mention."""
    return any(
        phrase in text
        for phrase in [
            f"{term}配送", f"{term}巡检", f"{term}运输",
            f"{term}巡查", f"{term}勘测", f"{term}监测",
            f"{term}任务", f"开展{term}",
        ]
    )


def _modality(text: str) -> str:
    """Detect modality from language cues."""
    if any(w in text for w in ("必须", "要求", "需要", "应", "不得")):
        return "required"
    if any(w in text for w in ("最好", "希望", "建议", "尽可能", "适当")):
        return "preferred"
    if any(w in text for w in ("计划", "打算", "考虑", "准备")):
        return "proposed"
    if any(w in text for w in ("暂时", "不确定", "可能", "也许", "以后")):
        return "tentative"
    return "unknown"


def _has_tentative(text: str) -> bool:
    return any(w in text for w in ("暂时", "不确定", "可能", "也许", "以后", "未确定"))


def _operation(text: str, turn_type: str) -> str:
    """Detect the operation type from language cues."""
    if turn_type == "initial":
        return "add"
    if any(w in text for w in ("改成", "调整为", "提高到", "降低到", "变为",
                                "改为", "变更", "更改", "改成")):
        return "update"
    if any(w in text for w in ("删除", "去掉", "移除", "取消", "不需要")):
        return "remove"
    if any(w in text for w in ("暂时不要", "先不定", "暂不", "以后再说")):
        return "unset"
    if any(w in text for w in ("还是", "保持不变", "继续", "照旧")):
        return "keep"
    if turn_type == "update":
        return "add"  # default for update turns: treat as new facts unless specified
    return "add"


def _extract_json(raw: str) -> str:
    """Extract a JSON object string from raw LLM output."""
    text = raw.strip()
    if not text:
        raise ValueError("Empty response")
    # Try direct parse
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass
    # Try markdown fenced
    m = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    # Try first brace pair
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        return m.group(0)
    raise ValueError(f"Cannot extract JSON from: {text[:200]}")
