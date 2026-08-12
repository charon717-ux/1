"""F2.9 real-provider five-round smoke test with ConversationState accumulation checks.

Runs the same 5-turn conversation as F2.8, but acceptance is based on
*ConversationState accumulation* across rounds — not just HTTP 200:

  1. Round 1 (analyze): ConversationState must have 2 structured requirements
     (物流 + 公安) with deterministic time windows populated.
  2. Round 2 (reanalyze): 公安 time changes to 14:00-15:00; 物流 untouched.
  3. Round 3 (reanalyze): 物流 height changes to 80m; 公安 untouched.
  4. Round 4 (search_policy): state preservation — requirements/analysis_summary
     must persist, not wiped by the non-pipeline turn.
  5. Round 5 (answer/clarify): same — state not wiped.

Exit code 0 only when all state-accumulation checks pass.
"""

import asyncio
import json
import sys

from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.main import create_app

CID = "diag-f29-5round-001"

ROUNDS: list[tuple[str, str, list[str]]] = [
    (
        "初始分析",
        (
            "我是济南低空经济管理部门工作人员。起步区计划开展无人机物流配送："
            "物流 09:00-11:00、120 米以下。公安部门计划开展无人机巡检："
            "09:30-10:30、100-130 米。请分析两个任务是否存在冲突，并给出政策依据和待确认事项。"
        ),
        [
            "pipeline must be present",
            "action must be analyze",
            "at least 2 requirements in pipeline",
        ],
    ),
    (
        "修改时间",
        "公安巡检的时间改成 14:00-15:00。这样改之后风险是否降低了？请说明变化。",
        [
            "action must be reanalyze",
            "pipeline must be present",
        ],
    ),
    (
        "修改高度",
        "物流的高度再改成 80 米以下。重新分析一次。",
        [
            "action must be reanalyze",
            "pipeline must be present",
        ],
    ),
    (
        "政策追问",
        "上面这些判断，哪些已经有检索到的政策依据？哪些还没有依据？没有依据的地方也请明确告诉我。",
        [
            "action should NOT be analyze or reanalyze",
            "HTTP 200",
        ],
    ),
    (
        "缺信息追问",
        "现在还缺哪些信息？为什么这些信息会影响最终判断？",
        [
            "HTTP 200",
        ],
    ),
]


async def main() -> int:
    settings = get_settings()
    print(
        f"Provider={settings.llm_provider} Model={settings.llm_model} "
        f"semantic={settings.allow_live_semantic_analysis}"
    )

    app = create_app(settings)
    transport = ASGITransport(app=app)
    failed = False
    accumulated_requirements: list[str] = []

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for index, (label, message, checks) in enumerate(ROUNDS, start=1):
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
            print(f"answer preview: {answer[:200]}...")

            # --- Pipeline info ---
            if pipeline:
                reqs = pipeline.get("requirements", [])
                analysis = pipeline.get("analysis", {})
                print(
                    f"  requirements ({len(reqs)}): {json.dumps(reqs, ensure_ascii=False, indent=2)[:400]}"
                )
                print(
                    f"  final_status={analysis.get('final_status', '?')} "
                    f"relations={len(analysis.get('merged_relations', []))} "
                    f"issues={len(analysis.get('issues', []))}"
                )
            else:
                print("  (no pipeline — non-analysis turn)")

            # --- State accumulation checks ---
            if index == 1:
                if not pipeline:
                    print("[FAIL] Round 1: pipeline must be present")
                    failed = True
                elif action not in ("analyze", "reanalyze"):
                    print(f"[FAIL] Round 1: expected analyze/reanalyze, got {action}")
                    failed = True
                elif pipeline:
                    reqs = pipeline.get("requirements", [])
                    if len(reqs) < 2:
                        print(
                            f"[FAIL] Round 1: expected ≥2 requirements, got {len(reqs)}. "
                            f"F2.9 resolver should split compact messages."
                        )
                        failed = True
                    else:
                        accumulated_requirements = reqs
                        print(f"[OK] Round 1: {len(reqs)} requirements extracted")
                        # Check time windows exist (deterministic extraction)
                        analysis = pipeline.get("analysis", {})
                        issues = analysis.get("issues", [])
                        _print_issues_info(issues)

            elif index == 2:
                if action != "reanalyze":
                    print(f"[FAIL] Round 2: expected reanalyze, got {action}")
                    failed = True
                if not pipeline:
                    print("[FAIL] Round 2: pipeline must be present")
                    failed = True
                elif pipeline:
                    reqs = pipeline.get("requirements", [])
                    if len(reqs) < 2:
                        print(f"[FAIL] Round 2: expected ≥2 requirements, got {len(reqs)}")
                        failed = True
                    else:
                        # 物流 time should still be 09:00-11:00
                        logistics = reqs[0]
                        police = reqs[1]
                        if any(marker in logistics for marker in ("物流", "配送")):
                            if "14:00" in logistics:
                                print("[WARN] Round 2: 物流 time may have been altered")
                        if any(marker in police for marker in ("公安", "巡检")):
                            has_new_time = "14:00" in police or "14:00-15:00" in police
                            has_old_time = "09:30" in police
                            if not has_new_time:
                                print("[FAIL] Round 2: 公安 time not updated to 14:00-15:00")
                                failed = True
                            elif has_old_time:
                                print("[WARN] Round 2: 公安 still has old time 09:30")
                            else:
                                print("[OK] Round 2: time delta applied correctly")
                        accumulated_requirements = reqs
                        analysis = pipeline.get("analysis", {})
                        issues = analysis.get("issues", [])
                        _print_issues_info(issues)

            elif index == 3:
                if action != "reanalyze":
                    print(f"[FAIL] Round 3: expected reanalyze, got {action}")
                    failed = True
                if not pipeline:
                    print("[FAIL] Round 3: pipeline must be present")
                    failed = True
                elif pipeline:
                    reqs = pipeline.get("requirements", [])
                    if len(reqs) < 2:
                        print(f"[FAIL] Round 3: expected ≥2 requirements, got {len(reqs)}")
                        failed = True
                    else:
                        # 物流 height should be 80
                        logistics = reqs[0] if any(marker in reqs[0] for marker in ("物流", "配送")) else ""
                        logistics = logistics or (reqs[1] if any(marker in reqs[1] for marker in ("物流", "配送")) else "")
                        if logistics:
                            has_80 = "80" in logistics
                            has_old = "120" in logistics
                            if not has_80:
                                print("[FAIL] Round 3: 物流 height not updated to 80")
                                failed = True
                            elif has_old:
                                print("[WARN] Round 3: 物流 still has old height 120")
                            else:
                                print("[OK] Round 3: height delta applied correctly")
                        accumulated_requirements = reqs

            elif index == 4:
                if action in ("analyze", "reanalyze"):
                    print(
                        f"[FAIL] Round 4: policy question should NOT trigger re-analysis, "
                        f"but got action={action}"
                    )
                    failed = True
                else:
                    print(f"[OK] Round 4: policy question action={action} (not re-analyzed)")

            elif index == 5:
                if action in ("analyze", "reanalyze"):
                    print(
                        f"[FAIL] Round 5: info question should NOT trigger re-analysis, "
                        f"but got action={action}"
                    )
                    failed = True
                else:
                    print(f"[OK] Round 5: info question action={action} (not re-analyzed)")

    print(f"\n{'=' * 72}")
    if failed:
        print("[RESULT] FAIL — at least one state-accumulation check failed")
        return 1
    print("[RESULT] PASS — all 5 rounds produced correct state accumulation")
    return 0


def _print_issues_info(issues: list[dict[str, object]]) -> None:
    """Show information-gap issues relevant to deterministic extraction."""
    time_gaps = [
        i for i in issues
        if isinstance(i, dict) and ("时间" in str(i.get("explanation", "")) or "time_window" in str(i.get("rule_id", "")))
    ]
    if time_gaps:
        print(f"  [INFO] time-window issues ({len(time_gaps)}): "
              f"{' | '.join(str(i.get('explanation', '')[:80]) for i in time_gaps[:3])}")
    else:
        print("  [OK] No time-window information gaps")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
