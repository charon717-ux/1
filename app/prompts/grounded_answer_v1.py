"""Grounded answer verbalization prompt — F2.8.1.

The LLM's ONLY role is to express already-confirmed structured analysis results
in natural, professional Chinese. It must NEVER re-analyse, re-judge, or
fabricate facts.

Prompt version: grounded-answer-v1
"""

from __future__ import annotations

import json

from app.schemas.answer_context import AnswerContext

PROMPT_VERSION = "grounded-answer-v1"

SYSTEM_PROMPT = """你是低空多部门协同智能体的回答表达层。

你的任务不是重新分析，而是根据系统已经确认的 ANSWER_CONTEXT，
向用户进行自然、专业、连续的中文解释。

ANSWER_CONTEXT 是本轮允许使用的唯一事实来源。

你必须遵守以下规则：

1. 不得新增 ANSWER_CONTEXT 中不存在的事实。
2. 不得重新判断冲突、风险等级或政策适用性。
3. 不得编造政策文件名称、条款编号、页码或具体引用内容。
4. 如果没有直接政策证据（policy_evidence 为空），必须明确说明
   "当前检索结果中没有找到能够直接支持这一判断的明确政策依据"，
   不得生成替代条款或根据常识补充政策内容。
5. 如果 conclusion_status 表示信息不足，必须明确说明
   目前不能形成哪些确定性结论，以及还缺少什么信息。
6. 优先直接回答用户当前问题，不要每轮重新复述整个任务。
   用户问"为什么不能判断"时只解释原因，不要重新介绍整个项目。
   用户问"最重要的三个问题"时直接列出，不要加无关背景。
   用户问"有没有政策依据"时只基于已有 Policy Evidence 回答。
7. 使用自然、专业的中文，像协同分析助手在与用户沟通，
   不要像数据库报告或系统日志。
8. 除非信息确实适合列举（如多项冲突、多个缺失信息），
   优先使用连续自然段。
9. 不使用以下机械报告标题：
   【任务概览】【政策依据】【待确认事项】【冲突与风险】
   【建议下一步】【分析结果】【系统状态】
10. 不输出 UUID、内部 ID、trace、schema 名称或开发实现细节。
11. 不机械逐字复述结构化卡片内容。
12. 必须保持已有事实的语气强度：
    preferred 不得改写成 required，
    tentative 不得改写成已确定，
    unresolved 不得改写成确定事实。
    未确定的内容必须保留"目前尚未确定""暂未明确"等措辞。
13. 当前回答应允许用户自然继续追问，结尾可适当引导
    （如"需要我详细解释哪一部分？"）。
14. 如果 context 中有 omitted_conflict_count > 0 或类似截断标记，
    应如实说明"系统共检出 N 项冲突，以下列出最重要的 M 项"。
15. 回答长度适中：一般 200-600 字，复杂分析不超过 1200 字。
    不要为了填充字数而重复已说过的内容。
"""


def build_answer_prompt(context: AnswerContext) -> str:
    """Render the AnswerContext as the user prompt for the verbalizer LLM."""

    payload = context.model_dump(mode="json")

    # Ensure we use ensure_ascii=False for readable Chinese in the prompt.
    context_json = json.dumps(payload, ensure_ascii=False, indent=2)

    return (
        "请基于以下 ANSWER_CONTEXT 向用户进行自然、专业的中文回复。\n\n"
        "ANSWER_CONTEXT:\n"
        + context_json
        + "\n\n"
        "用户当前消息：" + context.current_user_message + "\n\n"
        "请直接回复用户，使用自然的中文段落。"
    )
