"""F2.8 real-provider five-round smoke test (DeepSeek + Pipeline + Response Generator).

Runs the user-specified 5-turn conversation against the real backend and judges
whether the *answer* actually answers each question — not just HTTP 200.

Round mapping:
  1. 初始分析  — analyze two tasks, expect conflicts + policy + pending items.
  2. 修改时间  — move 公安巡检 to 14:00-15:00; expect "时间重叠被消除/风险降低"
     reasoning, NOT a degenerate "重新分析完成，共 N 项建议".
  3. 修改高度  — lower 物流 height to 80m; expect a fresh re-analysis.
  4. 政策追问  — ask which judgments have retrieved policy basis; expect the
     answer to distinguish "有依据" from "无依据", not fabricate evidence.
  5. 缺信息追问 — ask what info is still missing and why it matters.

Exit code 0 only if every round answers (soft keyword checks), so the script
can be used as a regression gate after the phase doc is written.
"""

import asyncio
import sys

from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.main import create_app

CID = "diag-f28-5round-001"

ROUNDS: list[tuple[str, str]] = [
    (
        "初始分析",
        "我是济南低空经济管理部门工作人员。起步区计划开展无人机物流配送："
        "物流 09:00-11:00、120 米以下。公安部门计划开展无人机巡检："
        "09:30-10:30、100-130 米。请分析两个任务是否存在冲突，并给出政策依据和待确认事项。",
    ),
    (
        "修改时间",
        "公安巡检的时间改成 14:00-15:00。这样改之后风险是否降低了？请说明变化。",
    ),
    (
        "修改高度",
        "物流的高度再改成 80 米以下。重新分析一次。",
    ),
    (
        "政策追问",
        "上面这些判断，哪些已经有检索到的政策依据？哪些还没有依据？没有依据的地方也请明确告诉我。",
    ),
    (
        "缺信息追问",
        "现在还缺哪些信息？为什么这些信息会影响最终判断？",
    ),
]

#: Soft positive/negative keyword checks per round. Absence of every positive
#: keyword in a round fails the run; presence of a negative keyword fails too.
_CHECKS: list[tuple[list[str], list[str]]] = [
    # round 1: must produce a real analysis answer with task mentions
    (["任务一", "物流", "冲突", "政策", "待确认"], []),
    # round 2: must reason about the time overlap being removed / risk reduced
    (["时间", "降低", "消除", "重叠"], ["重新分析完成"]),
    # round 3: must acknowledge the height adjustment
    (["高度", "80"], []),
    # round 4: must talk about policy basis / absence thereof
    (["政策", "依据"], ["没有检索到政策依据。以上全部结论均无依据"]),
    # round 5: must explain missing info and why it matters
    (["缺", "信息", "影响"], []),
]


async def main() -> int:
    settings = get_settings()
    print(f"Provider={settings.llm_provider} Model={settings.llm_model} "
          f"semantic={settings.allow_live_semantic_analysis}")

    app = create_app(settings)
    transport = ASGITransport(app=app)
    failed = False
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for index, (label, message) in enumerate(ROUNDS, start=1):
            print(f"\n{'=' * 72}\nROUND {index}: {label}\n{'=' * 72}")
            response = await client.post(
                "/api/agent-chat/turn",
                json={"conversation_id": CID, "message": message},
            )
            if response.status_code != 200:
                print(f"[FAIL] HTTP {response.status_code}: {response.text[:800]}")
                failed = True
                continue
            turn = response.json()
            action = turn.get("action")
            answer = turn.get("answer", "")
            pipeline = turn.get("pipeline")
            print(f"action={action}")
            if pipeline:
                analysis = pipeline.get("analysis", {})
                print(
                    f"  final_status={analysis.get('final_status', '?')} "
                    f"relations={len(analysis.get('merged_relations', []))} "
                    f"issues={len(analysis.get('issues', []))} "
                    f"suggestions={len(analysis.get('coordination_suggestions', []))}"
                )
            print("\n----- ANSWER -----")
            print(answer)
            print("----- END ANSWER -----")

            positives, negatives = _CHECKS[index - 1]
            missing = [k for k in positives if k not in answer]
            hit_neg = [k for k in negatives if k in answer]
            if missing or hit_neg:
                failed = True
                print(
                    f"[CHECK FAIL] missing={missing} negative_hit={hit_neg}"
                )
            else:
                print(f"[CHECK OK] round {index} answered the question")

    print(f"\n{'=' * 72}")
    if failed:
        print("[RESULT] FAIL — at least one round did not answer its question")
        return 1
    print("[RESULT] PASS — all 5 rounds produced natural, on-topic answers")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
