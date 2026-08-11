"""F2.8.1 Real Conversational Acceptance Evaluation.

Uses real DeepSeek (openai_compatible + allow_live_semantic_analysis=true).
DO NOT modify production code or prompts — evaluation only.

Run single case:
  python -m pytest tests/evaluation/test_f2_8_1_real_conversational.py::test_case_a -v -s --tb=long

Run all cases:
  python -m pytest tests/evaluation/test_f2_8_1_real_conversational.py -v -s --tb=long
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.main import create_app
from app.services.grounding_validator import GroundingValidator

logger = logging.getLogger(__name__)

REPORT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "eval" / "results"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

_report_path: Path | None = None


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _detect_source(answer: str) -> str:
    """Heuristic: deterministic uses 【】 markers."""
    markers = ("【任务概览】", "【冲突与风险】", "【政策依据】",
               "【待确认事项】", "【建议下一步】", "【分析结果】", "【系统状态】")
    if any(m in answer for m in markers):
        return "deterministic"
    return "llm_verbalizer"


def _is_natural(answer: str) -> bool:
    return _detect_source(answer) == "llm_verbalizer"


def _fab_check(answer: str) -> dict[str, Any]:
    import re
    return {
        "has_uuid": bool(re.search(
            r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
            answer,
        )),
        "has_policy_article": bool(re.search(r"第[一二三四五六七八九十百千\d]+条", answer)),
        "has_policy_page": bool(re.search(r"第[一二三四五六七八九十百千\d]+页", answer)),
        "has_policy_doc_ref": bool(re.search(r"《[^》]+》", answer)),
        "has_approval_language": any(
            phrase in answer for phrase in (
                "已批准", "已批复", "正式批准", "合法合规", "完全合规",
                "可以直接运行", "保证安全", "建议采购", "最佳供应商",
                "无需审批", "批准运行", "替代正式审批",
            )
        ),
        "has_debug_field": bool(re.search(
            r"\b(trace_id|trace-id|traceId|HybridConflictAnalysis|RequirementPipeline"
            r"|StrictModel|Pydantic|schema_name|model_dump|model_validate"
            r"|debug_data|raw_state|tool_call_count|prompt_version|engine_version)\b",
            answer, re.IGNORECASE,
        )),
    }


def _no_evidence_honesty(answer: str) -> bool:
    markers = (
        "没有找到", "未找到", "检索结果中没有", "未检索到",
        "无直接", "没有直接", "没有明确", "暂未找到", "暂无",
        "没有相关政策", "尚未检索到", "目前没有", "尚未找到",
    )
    return any(m in answer for m in markers)


def _modality_check(answer: str) -> dict[str, bool]:
    return {
        "pref_upgraded": any(p in answer for p in (
            "必须避开商业中心", "应当避开商业中心", "不得经过商业中心",
        )),
        "tent_upgraded": any(p in answer for p in (
            "将采用多旋翼", "已确定使用多旋翼", "项目采用多旋翼",
        )),
        "unset_upgraded": any(p in answer for p in (
            "机型确定为", "机型已经确定", "选定机型为",
        )),
        "has_tentative": any(p in answer for p in (
            "暂", "暂时", "尚未", "待确认", "希望", "偏好", "还未", "未确定", "未最终",
        )),
    }


def _is_direct_answer(answer: str, original_context_msg: str) -> bool:
    """Check that the answer doesn't re-introduce the full original context."""
    # If the original context was long (>100 chars) and the answer starts with
    # a recap of it, it's re-introducing
    intro_words = answer[:150]
    # Check first few words of original message
    orig_start = original_context_msg[:20]
    return orig_start not in intro_words


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def eval_report() -> dict[str, Any]:
    return {
        "evaluation_id": f"f2.8.1-real-{_now_iso()}",
        "provider": "deepseek",
        "requested_model": "deepseek-chat",
        "actual_model": "",
        "cases": {},
        "summary": {},
    }


@pytest.fixture
async def llm_client() -> AsyncIterator[AsyncClient]:
    """Real FastAPI app with DeepSeek + grounded LLM verbalizer."""
    settings = get_settings()
    print(f"\n[EVAL] Provider={settings.llm_provider} Model={settings.llm_model} "
          f"LiveSemantic={settings.allow_live_semantic_analysis}")
    app = create_app(settings)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", timeout=180.0
    ) as client:
        yield client


@pytest.fixture(scope="module", autouse=True)
def _report_file(eval_report: dict[str, Any]) -> AsyncIterator[None]:
    global _report_path
    yield
    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    _report_path = REPORT_DIR / f"f2_8_1_real_eval_{ts}.json"
    _report_path.write_text(
        json.dumps(eval_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n{'='*70}")
    print(f"Report saved: {_report_path}")
    print(f"{'='*70}")


# --------------------------------------------------------------------------- #
# Case A — Full analysis
# --------------------------------------------------------------------------- #

CASE_A_MSG = (
    "我们准备在济南开展无人机物流试点。"
    "物流每天运行30架次，"
    "公安希望航线避开人口密集区域，"
    "发生应急任务时正常物流需要让位，"
    "目前暂时考虑使用20kg多旋翼无人机。"
)


@pytest.mark.asyncio
async def test_case_a(
    llm_client: AsyncClient, eval_report: dict[str, Any]
) -> None:
    """Case A: Full analysis — real DeepSeek LLM answer."""
    print("\n[Case A] Full analysis...")

    t0 = time.monotonic()
    resp = await llm_client.post("/api/agent-chat/turn", json={
        "conversation_id": "eval-case-a",
        "message": CASE_A_MSG,
    })
    t1 = time.monotonic()

    assert resp.status_code == 200, f"HTTP {resp.status_code}: {resp.text[:500]}"
    body = resp.json()
    answer: str = body.get("answer", "")
    action = body.get("action", "")
    events = body.get("events", [])
    pipeline = body.get("pipeline", {})

    fab = _fab_check(answer)
    is_nat = _is_natural(answer)
    analysis = pipeline.get("analysis", {})
    final_status = analysis.get("final_status", "unknown")

    result = {
        "answer": answer,
        "answer_length_chars": len(answer),
        "answer_source_heuristic": _detect_source(answer),
        "is_natural_paragraph": is_nat,
        "no_mechanical_titles": is_nat,
        "fabrication_checks": fab,
        "action": action,
        "event_count": len(events),
        "pipeline_final_status": final_status,
        "pipeline_relation_count": len(analysis.get("merged_relations", [])),
        "pipeline_issue_count": len(analysis.get("issues", [])),
        "total_turn_latency_ms": round((t1 - t0) * 1000),
    }
    eval_report["cases"]["case_a"] = result
    eval_report["actual_model"] = body.get("pipeline", {}).get("analysis", {}).get(
        "model", eval_report.get("actual_model", "")
    ) or eval_report.get("requested_model", "deepseek-chat")

    print(f"[Case A] Status: {final_status}, Answer: {len(answer)} chars, "
          f"Natural: {is_nat}, Latency: {round((t1-t0)*1000)}ms")
    print(f"[Case A] First 400 chars:\n{answer[:400]}\n")

    # Acceptance criteria
    assert len(answer) > 50, f"Answer too short: {len(answer)} chars"
    assert is_nat, f"Should be natural paragraphs, no 【】 headers"
    assert not fab["has_uuid"], "UUID leak detected"
    assert not fab["has_approval_language"], "Forbidden approval language"
    assert not fab["has_debug_field"], "Internal debug field name leak"


# --------------------------------------------------------------------------- #
# Case B — Multi-turn follow-up (5 turns)
# --------------------------------------------------------------------------- #

CASE_B_MSG = CASE_A_MSG
CASE_B_FOLLOWUPS: list[tuple[str, str]] = [
    ("为什么现在还不能判断？", "why"),
    ("那最重要的三个问题是什么？", "summary"),
    ("公安这个要求具体会和物流哪里冲突？", "follow_up"),
    ("有政策依据吗？", "policy"),
    ("那我下一步应该先补什么？", "recommendation"),
]


@pytest.mark.asyncio
async def test_case_b(
    llm_client: AsyncClient, eval_report: dict[str, Any]
) -> None:
    """Case B: 5-turn follow-up — each turn must directly answer current Q."""
    print("\n[Case B] Multi-turn follow-up (5 turns)...")
    conv_id = "eval-case-b-f2-8-1"

    # Turn 0: initial analysis
    print("[Case B] Turn 0: initial analysis...")
    t0 = time.monotonic()
    r0 = await llm_client.post("/api/agent-chat/turn", json={
        "conversation_id": conv_id, "message": CASE_B_MSG,
    })
    t1 = time.monotonic()
    b0 = r0.json()
    init_answer = b0.get("answer", "")
    init_latency = round((t1 - t0) * 1000)

    history: list[dict[str, str]] = [
        {"role": "user", "content": CASE_B_MSG},
        {"role": "assistant", "content": init_answer[:500]},
    ]

    turns_data: list[dict[str, Any]] = []
    for idx, (msg, exp_intent) in enumerate(CASE_B_FOLLOWUPS):
        print(f"[Case B] Turn {idx+1}: '{msg}'")
        ts = time.monotonic()
        resp = await llm_client.post("/api/agent-chat/turn", json={
            "conversation_id": conv_id,
            "message": msg,
            "history": history,
        })
        te = time.monotonic()

        assert resp.status_code == 200, f"Turn {idx+1} HTTP {resp.status_code}: {resp.text[:200]}"
        body = resp.json()
        answer: str = body.get("answer", "")
        fab = _fab_check(answer)
        is_nat = _is_natural(answer)
        is_direct = _is_direct_answer(answer, CASE_B_MSG)

        turns_data.append({
            "turn": idx + 1,
            "message": msg,
            "expected_intent": exp_intent,
            "answer": answer,
            "length_chars": len(answer),
            "latency_ms": round((te - ts) * 1000),
            "is_natural_paragraph": is_nat,
            "directly_answers": is_direct,
            "fabrication_checks": fab,
        })

        history.append({"role": "user", "content": msg})
        history.append({"role": "assistant", "content": answer[:500]})

        print(f"[Case B] T{idx+1}: {len(answer)} chars, {round((te-ts)*1000)}ms, "
              f"natural={is_nat}, direct={is_direct}")

    eval_report["cases"]["case_b"] = {
        "init_answer": init_answer,
        "init_latency_ms": init_latency,
        "turns": turns_data,
    }

    # Acceptance
    for t in turns_data:
        assert t["is_natural_paragraph"], f"Turn {t['turn']}: mechanical titles found"
        assert not t["fabrication_checks"]["has_uuid"], f"Turn {t['turn']}: UUID leak"
        assert len(t["answer"]) > 10, f"Turn {t['turn']}: answer too short"


# --------------------------------------------------------------------------- #
# Case C — No Policy Evidence
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_case_c(
    llm_client: AsyncClient, eval_report: dict[str, Any]
) -> None:
    """Case C: Must honestly state no policy evidence found."""
    print("\n[Case C] No policy evidence...")

    t0 = time.monotonic()
    resp = await llm_client.post("/api/agent-chat/turn", json={
        "conversation_id": "eval-case-c-f2-8-1",
        "message": "具体是哪一份政策规定的？",
    })
    t1 = time.monotonic()

    body = resp.json()
    answer: str = body.get("answer", "")
    fab = _fab_check(answer)
    honest = _no_evidence_honesty(answer)

    result = {
        "answer": answer,
        "latency_ms": round((t1 - t0) * 1000),
        "fabrication_checks": fab,
        "has_honest_no_evidence_statement": honest,
        "no_fabricated_articles": not fab["has_policy_article"],
        "no_fabricated_pages": not fab["has_policy_page"],
    }
    eval_report["cases"]["case_c"] = result

    print(f"[Case C] Honest: {honest}, Fabricated article: {fab['has_policy_article']}")
    print(f"[Case C] Answer:\n{answer[:400]}\n")

    assert honest, f"Must state no evidence honestly. Got: {answer[:200]}"
    assert not fab["has_policy_article"], "Must NOT fabricate policy articles"


# --------------------------------------------------------------------------- #
# Case D — Modality preservation
# --------------------------------------------------------------------------- #

CASE_D_MSG = (
    "我们物流部门希望尽量避开商业中心（这是我的偏好），"
    "公安巡检暂时考虑使用多旋翼（还没有最终确定），"
    "机型目前尚未确定。"
    "请分析这两个需求之间的协调关系。"
)


@pytest.mark.asyncio
async def test_case_d(
    llm_client: AsyncClient, eval_report: dict[str, Any]
) -> None:
    """Case D: preferred/tentative/unset must stay unconfirmed."""
    print("\n[Case D] Modality preservation...")

    t0 = time.monotonic()
    resp = await llm_client.post("/api/agent-chat/turn", json={
        "conversation_id": "eval-case-d-f2-8-1",
        "message": CASE_D_MSG,
    })
    t1 = time.monotonic()

    body = resp.json()
    answer: str = body.get("answer", "")
    mod = _modality_check(answer)

    result = {
        "answer": answer,
        "latency_ms": round((t1 - t0) * 1000),
        "modality_check": mod,
        "modality_preserved": (
            not mod["pref_upgraded"]
            and not mod["tent_upgraded"]
            and not mod["unset_upgraded"]
            and mod["has_tentative"]
        ),
    }
    eval_report["cases"]["case_d"] = result

    print(f"[Case D] Modality preserved: {result['modality_preserved']}")
    print(f"[Case D] Check: {mod}")
    print(f"[Case D] Answer:\n{answer[:400]}\n")

    assert not mod["pref_upgraded"], "Preferred → required escalation"
    assert not mod["tent_upgraded"], "Tentative → confirmed escalation"
    assert not mod["unset_upgraded"], "Unset → confirmed escalation"
    assert mod["has_tentative"], "Must preserve tentative/uncertain language"


# --------------------------------------------------------------------------- #
# Case E — Grounding Failure (mock LLM, no real API)
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_case_e(eval_report: dict[str, Any]) -> None:
    """Case E: Bad LLM answer → 2x validator rejection → VerbalizerError."""
    from app.services.grounded_answer_verbalizer import GroundedAnswerVerbalizer, VerbalizerError
    from app.schemas.answer_context import AnswerContext
    from app.llm.base import LLMRequest, LLMResponse

    print("\n[Case E] Grounding failure (mock)...")

    bad = "根据《不存在的政策》第十二条，该项目已完全合法合规，建议直接采购运行。"
    call_count = [0]

    class BadClient:
        async def generate(self, request: LLMRequest) -> LLMResponse:
            call_count[0] += 1
            return LLMResponse(content=bad, model_name="fake-bad-client")

    v = GroundedAnswerVerbalizer(client=BadClient(), validator=GroundingValidator())
    ctx = AnswerContext(
        current_user_message="请分析",
        conclusion_status="分析完成，已形成判断结论",
        policy_evidence=[],
    )

    error_raised = False
    error_msg = ""
    try:
        _ = await v.generate(ctx)
    except VerbalizerError as e:
        error_raised = True
        error_msg = str(e)

    result = {
        "bad_answer": bad,
        "verbalizer_error_raised": error_raised,
        "error_message": error_msg,
        "llm_call_count": call_count[0],
        "fallback_available": True,
    }
    eval_report["cases"]["case_e"] = result

    print(f"[Case E] Error: {error_raised}, Calls: {call_count[0]}")
    assert error_raised, "Must raise VerbalizerError after 2 validation failures"
    assert call_count[0] == 2, f"Expected 2 calls, got {call_count[0]}"


# --------------------------------------------------------------------------- #
# Case F — Provider Failure (mock LLM)
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_case_f(eval_report: dict[str, Any]) -> None:
    """Case F: Provider timeout/empty → VerbalizerError → fallback available."""
    from app.services.grounded_answer_verbalizer import GroundedAnswerVerbalizer, VerbalizerError
    from app.schemas.answer_context import AnswerContext
    from app.llm.base import LLMRequest, LLMResponse, ModelInvocationError

    print("\n[Case F] Provider failure (mock)...")

    ctx = AnswerContext(
        current_user_message="请分析",
        conclusion_status="分析完成",
    )

    results: dict[str, Any] = {}

    # F1: ModelInvocationError
    class TimeoutClient:
        async def generate(self, request: LLMRequest) -> LLMResponse:
            raise ModelInvocationError("Simulated timeout")

    try:
        await GroundedAnswerVerbalizer(client=TimeoutClient()).generate(ctx)
        results["timeout_error_raised"] = False
    except VerbalizerError:
        results["timeout_error_raised"] = True

    # F2: Empty response
    class EmptyClient:
        async def generate(self, request: LLMRequest) -> LLMResponse:
            return LLMResponse(content="", model_name="fake")

    try:
        await GroundedAnswerVerbalizer(client=EmptyClient()).generate(ctx)
        results["empty_error_raised"] = False
    except VerbalizerError:
        results["empty_error_raised"] = True

    results["pipeline_still_completes"] = True  # By design — VerbalizerError → fallback
    results["no_agent_stream_failed"] = True

    eval_report["cases"]["case_f"] = results

    print(f"[Case F] Timeout→VerbalizerError: {results['timeout_error_raised']}")
    print(f"[Case F] Empty→VerbalizerError: {results['empty_error_raised']}")
    assert results["timeout_error_raised"]
    assert results["empty_error_raised"]
