"""Recording UI smoke test — Golden Demo Turn 1-5 against a LIVE backend.

Drives the exact same endpoints the frontend (AgentWorkspace) calls, against a
restarted backend running real DeepSeek, then exports Word + Excel and verifies
the INITIAL → UPDATE1 → UPDATE2 → FINAL arc is expressed semantically.

Requires the backend to be running first:
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Checks:
  Blocker 2 — /api/providers/status reports a real provider (DeepSeek, not Fake)
  Blocker 1 — Turn 4 summary must map to action=answer, never "invalid action"
  Blocker 4 — Turn 5 must actually run search_policy with real citations
  Blocker 3 — Word + Excel express INITIAL → UPDATE1 → UPDATE2 → FINAL,
              with X-Export-LLM-Calls: 0 (no proactive policy search on export)
"""

from __future__ import annotations

import asyncio
import sys
from uuid import uuid4

import httpx

BASE = "http://127.0.0.1:8000"
CID = f"recording-golden-demo-{uuid4().hex}"

GOLDEN_TURNS: list[tuple[str, str]] = [
    (
        "Turn 1 初始分析",
        "我是济南低空经济管理部门工作人员。公安部门计划明天上午9点到11点"
        "在历下区开展无人机巡查，飞行高度大约100到130米。物流部门也计划"
        "明天上午10点到12点在同一个区域开展无人机配送，飞行高度控制在"
        "120米以下。请完整分析这两个任务的需求、冲突和协调建议。",
    ),
    (
        "Turn 2 高度调整",
        "请把物流配送的飞行高度调整为80米以下，其他条件不变，重新分析。",
    ),
    (
        "Turn 3 时间调整",
        "物流任务的时间改到下午2点到4点（14:00-16:00），公安任务不要修改。请重新分析。",
    ),
    (
        "Turn 4 状态总结",
        "请基于当前最终状态，整理两项任务的完整需求、原始冲突、两次协调修改以及最终冲突状态。",
    ),
    (
        "Turn 5 政策检索",
        "当前最终方案涉及哪些济南市的低空政策法规依据？请检索相关政策。",
    ),
]


def _emoji(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


async def main() -> int:
    results: list[tuple[str, bool, str]] = []

    # trust_env=False: never route localhost through the OS system proxy.
    # httpx by default reads urllib's getproxies(), which on Windows returns
    # the registry-configured proxy; that proxy cannot reach 127.0.0.1 and
    # answers 502. This is a localhost-only smoke test — no proxy.
    async with httpx.AsyncClient(base_url=BASE, timeout=180.0, trust_env=False) as client:
        # ------------------------------------------------------------------
        # Blocker 2: real provider status from runtime metadata
        # ------------------------------------------------------------------
        print("\n=== Provider Status (runtime metadata) ===")
        resp = await client.get("/api/providers/status")
        status = resp.json() if resp.status_code == 200 else {}
        print(f"status={status}")
        runtime_mode = status.get("runtime_mode")
        model = (
            (status.get("llm") or {}).get("model")
            if isinstance(status.get("llm"), dict)
            else status.get("model")
        )
        provider = status.get("provider") or status.get("provider_id")
        is_real = runtime_mode == "real" and model and "deepseek" in str(model).lower()
        results.append(
            (
                "Blocker2: Real provider status",
                is_real,
                f"runtime_mode={runtime_mode} model={model} provider={provider}",
            )
        )
        print(f"  {_emoji(is_real)} runtime_mode={runtime_mode} model={model} provider={provider}")

        # ------------------------------------------------------------------
        # Golden Demo Turn 1-5
        # ------------------------------------------------------------------
        actions: list[str] = []
        turn_bodies: list[dict] = []
        for label, message in GOLDEN_TURNS:
            print(f"\n{'=' * 72}\n{label}\n{'=' * 72}")
            resp = await client.post(
                "/api/agent-chat/turn",
                json={"conversation_id": CID, "message": message},
            )
            if resp.status_code != 200:
                print(f"  [ERROR] HTTP {resp.status_code}: {resp.text[:500]}")
                results.append((label, False, f"HTTP {resp.status_code}"))
                continue
            body = resp.json()
            turn_bodies.append(body)
            action = body.get("action")
            actions.append(action)
            answer = (body.get("answer", "") or "")[:400]
            citations = body.get("citations", [])
            pipeline = body.get("pipeline")
            print(f"  action={action}  error={bool(body.get('error'))}")
            if pipeline:
                analysis = pipeline.get("analysis", {})
                reqs = pipeline.get("requirements", [])
                print(
                    f"  requirements={len(reqs)} "
                    f"final_status={analysis.get('final_status', '?')} "
                    f"relations={len(analysis.get('merged_relations', []))}"
                )
            print(f"  citations={len(citations)}")
            print(f"  answer: {answer}")

        # ------------------------------------------------------------------
        # Blocker 1: Turn 4 must be action=answer, never invalid
        # ------------------------------------------------------------------
        t4 = turn_bodies[3] if len(turn_bodies) >= 4 else {}
        t4_action = t4.get("action", "")
        t4_invalid = "invalid" in str(t4_action).lower() or bool(t4.get("error"))
        t4_ok = t4_action == "answer" and not t4_invalid
        results.append(
            (
                "Blocker1: Turn4 summary -> answer",
                t4_ok,
                f"action={t4_action} error={bool(t4.get('error'))}",
            )
        )
        print(f"\n  {_emoji(t4_ok)} Turn 4 action={t4_action} (expected 'answer', never 'invalid')")

        # ------------------------------------------------------------------
        # Blocker 4: Turn 5 must run search_policy with real citations
        # ------------------------------------------------------------------
        t5 = turn_bodies[4] if len(turn_bodies) >= 5 else {}
        t5_action = t5.get("action", "")
        t5_citations = t5.get("citations", [])
        t5_ok = t5_action == "search_policy" and len(t5_citations) > 0
        results.append(
            (
                "Blocker4: Turn5 search_policy + citations",
                t5_ok,
                f"action={t5_action} citations={len(t5_citations)}",
            )
        )
        print(f"  {_emoji(t5_ok)} Turn 5 action={t5_action} citations={len(t5_citations)}")

        # ------------------------------------------------------------------
        # Turn 1 / 2 / 3 semantic checks (requirements arc)
        # ------------------------------------------------------------------
        def _req_text(body: dict) -> str:
            pipeline = body.get("pipeline") or {}
            return str(pipeline.get("requirements", []) or [])

        t1_text = _req_text(turn_bodies[0]) if turn_bodies else ""
        t2_text = _req_text(turn_bodies[1]) if len(turn_bodies) >= 2 else ""
        t3_text = _req_text(turn_bodies[2]) if len(turn_bodies) >= 3 else ""
        t1_answer = str(turn_bodies[0].get("answer", "")) if turn_bodies else ""
        t2_answer = str(turn_bodies[1].get("answer", "")) if len(turn_bodies) >= 2 else ""
        t3_answer = str(turn_bodies[2].get("answer", "")) if len(turn_bodies) >= 3 else ""
        t4_answer = str(t4.get("answer", ""))
        t1_ok = (
            "公安" in t1_text
            and "物流" in t1_text
            and any(h in t1_text for h in ["100", "130"])
            and "120" in t1_text
        )
        t2_ok = "80" in t2_text and "120" not in t2_text
        t3_ok = "14" in t3_text and "16" in t3_text
        results.append(("Golden: Turn1 two-task parse", t1_ok, "公安/物流/100-130/120 present"))
        results.append(("Golden: Turn2 logistics height<=80", t2_ok, "80 present, 120 gone"))
        results.append(("Golden: Turn3 logistics 14:00-16:00", t3_ok, "14/16 present"))

        def _has_all_dimensions(answer: str) -> bool:
            return (
                "\u65f6\u95f4" in answer
                and "\u9ad8\u5ea6" in answer
                and any(
                    marker in answer
                    for marker in ("\u7a7a\u95f4", "\u533a\u57df", "\u4f5c\u4e1a\u533a")
                )
                and "\u7efc\u5408\u8fd0\u884c\u51b2\u7a81" in answer
            )

        t1_answer_ok = _has_all_dimensions(t1_answer)
        t2_answer_ok = _has_all_dimensions(t2_answer)
        t3_answer_ok = _has_all_dimensions(t3_answer)
        t4_history_ok = all(
            marker in t4_answer
            for marker in (
                "120",
                "80",
                "10:00",
                "14:00",
                "\u7a7a\u95f4\u4ecd\u91cd\u53e0/\u5171\u57df",
                "engine relation 0",
            )
        )
        forbidden_operation = any(
            marker in "\n".join((t1_answer, t2_answer, t3_answer))
            for marker in (
                "\u5e76\u884c\u6267\u884c",
                "\u65e0\u9700\u989d\u5916\u7684\u534f\u8c03",
            )
        )
        results.extend(
            [
                (
                    "Consistency: Turn1 all dimensions",
                    t1_answer_ok,
                    "time/altitude/space/composite",
                ),
                (
                    "Consistency: Turn2 all dimensions",
                    t2_answer_ok,
                    "time/altitude/space/composite",
                ),
                (
                    "Consistency: Turn3 all dimensions",
                    t3_answer_ok,
                    "time/altitude/space/composite",
                ),
                (
                    "Consistency: Turn4 exact history",
                    t4_history_ok,
                    "120->80, 10:00->14:00, spatial remains",
                ),
                (
                    "Consistency: no operational authorization",
                    not forbidden_operation,
                    "no parallel/no-coordination claim",
                ),
            ]
        )
        print(f"  {_emoji(t1_ok)} Turn1: two-task parse")
        print(f"  {_emoji(t2_ok)} Turn2: logistics height<=80")
        print(f"  {_emoji(t3_ok)} Turn3: logistics 14:00-16:00")

        # ------------------------------------------------------------------
        # Blocker 3: export Word + Excel
        # ------------------------------------------------------------------
        print("\n=== Exports ===")

        for fmt, check in (("word", _check_word), ("excel", _check_excel)):
            resp = await client.get(f"/api/conversations/{CID}/export/{fmt}")
            if resp.status_code != 200:
                results.append((f"Export {fmt}: HTTP", False, str(resp.status_code)))
                print(f"  {_emoji(False)} export/{fmt} HTTP {resp.status_code}")
                continue
            llm_calls = resp.headers.get("X-Export-LLM-Calls", "?")
            content = resp.content
            ok, detail = check(content)
            # Export must never call the model — zero-LLM guarantee.
            zero_llm = llm_calls == "0"
            results.append(
                (
                    f"Export {fmt}: semantic arc",
                    ok and zero_llm,
                    f"{detail}; X-Export-LLM-Calls={llm_calls}",
                )
            )
            print(f"  {_emoji(ok)} export/{fmt}: {detail}")
            print(f"  X-Export-LLM-Calls={llm_calls}")

    # ----------------------------------------------------------------------
    # Summary
    # ----------------------------------------------------------------------
    print("\n" + "=" * 72)
    all_pass = all(ok for _, ok, _ in results)
    for name, ok, detail in results:
        print(f"  {_emoji(ok)} {name} — {detail}")
    print("=" * 72)
    if all_pass:
        print("RECORDING_UI_SMOKE_TEST: PASS")
        print("REAL_DEEPSEEK: VERIFIED")
        print("EXPORT_HISTORY: VERIFIED")
        print("STATUS: READY_FOR_RECORDING")
        return 0
    print("RECORDING_UI_SMOKE_TEST: FAIL")
    print("STATUS: NOT_READY_FOR_RECORDING")
    return 1


def _check_word(content: bytes) -> tuple[bool, str]:
    """Verify the Word report expresses INITIAL → UPDATE1 → UPDATE2 → FINAL."""
    import io

    from docx import Document

    doc = Document(io.BytesIO(content))
    text = "\n".join(p.text for p in doc.paragraphs)
    tables = []
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                tables.append(cell.text)

    full = text + "\n" + "\n".join(tables)

    has_initial_time = "10:00" in full and "12:00" in full
    has_initial_height = "120" in full
    has_final_time = "14:00" in full and "16:00" in full
    has_final_height = "80" in full
    has_coord = "协调" in text or "修改" in text
    has_conflict_state = any(
        k in full
        for k in [
            "时间冲突",
            "空间冲突",
            "重叠",
            "未检出原始冲突关系",
            "原始冲突为0",
        ]
    )

    ok = (
        has_initial_time
        and has_initial_height
        and has_final_time
        and has_final_height
        and has_coord
        and has_conflict_state
    )
    detail = (
        f"initial 10:00/12:00/120m={has_initial_time and has_initial_height}, "
        f"final 14:00/16:00/80m={has_final_time and has_final_height}, "
        f"coord={has_coord}, conflict_state={has_conflict_state}"
    )
    return ok, detail


def _check_excel(content: bytes) -> tuple[bool, str]:
    """Verify the Excel workbook has 原始任务需求 + final requirements."""
    import io

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sheet_names = wb.sheetnames
    has_original_sheet = "原始任务需求" in sheet_names
    has_final_sheet = "任务需求清单" in sheet_names

    original_text = ""
    for sheet in wb.worksheets:
        for row in sheet.iter_rows(values_only=True):
            for val in row:
                if val is not None:
                    original_text += str(val)

    has_initial = "10:00" in original_text and "120" in original_text
    has_final = "14:00" in original_text and "80" in original_text

    ok = has_original_sheet and has_final_sheet and has_initial and has_final
    detail = f"sheets={sheet_names}, initial 10:00/120={has_initial}, final 14:00/80={has_final}"
    return ok, detail


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
