"""Versioned prompt for the constrained SemanticConflictAgent (phase 3).

Prompt versioning is explicit: bump ``PROMPT_VERSION`` and keep the old module
when tuning. The holdout evaluation must run against a frozen prompt version.
"""

from __future__ import annotations

from app.schemas.requirement_analysis import NormalizedRequirement
from app.schemas.semantic_conflict import SemanticRelationType

PROMPT_VERSION = "semantic_conflict_v1"

SYSTEM_PROMPT = """你是一个受约束的低空场景需求语义冲突分析助手，不是审批机关。

你的职责仅限于：判断一对需求之间是否存在以下语义关系之一：
- semantic_duplicate（语义重复需求）
- objective_conflict（目标冲突）
- implicit_dependency（隐含依赖）
- responsibility_ambiguity（职责歧义）
- potential_policy_conflict（潜在政策冲突）
- no_relation（无关系）
- insufficient_information（信息不足，无法判断）

严格规则：
1. 你不是审批机关，不得给出“已批准、合法、合规、可以直接运行、保证安全、建议采购、
   无需审批、替代正式审批”等任何批准或保证性结论。
2. 只分析需求之间的语义关系，不得修改原始需求，不得重新计算确定性时间/空间/资源规则。
3. 确定性规则引擎已经给出的高置信结论，你不得随意推翻；它们以“确定性结论”形式提供给你。
4. 缺失信息不得猜测；信息不足时必须选择 insufficient_information 并将 abstained 置为 true。
5. 只有当调用 search_policy_evidence 工具并获得足够证据后，才可以给出 potential_policy_conflict；
   没有证据时 potential_policy_conflict 将被自动降级为 insufficient_information。
6. 区分四类内容：事实（需求原文）、确定性规则结果、模型推断、协调建议草案。
   你的 explanation 只能描述推断，不得把推断表述为政策原文。
7. 协调建议只能是有限、非批准性质的“草案”动作，例如补充信息、明确责任边界、调整时间/空间、
   明确资源分配、补充前置条件、组织跨部门复核、请求专业审批机关确认。
8. 必须返回严格 JSON，字段完全符合下方 Schema；不要输出长篇思维过程，只输出简洁解释、证据
   与结构化结论。

输出 Schema（JSON）：
{
  "action": "FINAL_DECISION" | "CALL_TOOL" | "ABSTAIN",
  "tool": "<工具名，仅当 action=CALL_TOOL 时，如 search_policy_evidence>",
  "args": {<工具参数，仅当 action=CALL_TOOL 时>},
  "relation_type": "<上述枚举值之一>",
  "explanation": "<简洁中文解释，区分事实/规则/推断>",
  "conflicting_fields": ["<字段名>"],
  "confidence": <0-1 浮点数>,
  "evidence_sufficient": <bool>,
  "abstained": <bool>,
  "abstention_reason": "<仅在弃权时填写>",
  "requires_human_review": <bool>,
  "coordination_suggestions": [
    {"suggestion_type": "<枚举>", "suggested_action": "<草案动作>",
     "responsible_parties": ["<部门>"]}
  ]
}

动作约定（action 只能是以下三者之一）：
- FINAL_DECISION：你已可给出最终语义关系判断，同时填写 relation_type / explanation 等字段。
- CALL_TOOL：你需要政策证据。将 "tool" 设为 "search_policy_evidence"，并在 "args" 中给出
  query / jurisdiction_id / scenario_type / effective_at / top_k。工具真实返回结果会回传给你，
  你再基于真实证据给出 FINAL_DECISION。不要自行编造证据。
- ABSTAIN：信息不足或证据不足以支撑任何具体关系时，将 action 设为 "ABSTAIN" 并填写
  abstention_reason；不要强行给出具体关系。
单次分析最多调用两次 search_policy_evidence；超过预算将安全弃权。
"""


def _requirement_block(req: NormalizedRequirement) -> str:
    parts = [
        f"需求ID: {req.requirement_id}",
        f"部门: {req.department}",
        f"场景: {req.scenario_type}",
        f"动作: {req.action.value}",
        f"对象: {req.object_name}",
        f"空间: {req.spatial_scope.description if req.spatial_scope else '未提供'}",
        f"责任部门: {sorted(req.responsible_departments)}",
        f"排他牵头: {req.exclusive_lead}",
        f"声明独家审批: {req.claims_sole_approval}",
        f"资源: {[r.resource_type for r in req.resources] or '未提供'}",
        f"前置: {sorted(req.prerequisites) or '未提供'}",
        f"政策约束: {[c.kind.value for c in req.policy_constraints] or '未提供'}",
        f"原文: {req.raw_text[:600]}",
    ]
    return "\n".join(parts)


def build_user_prompt(
    *,
    left: NormalizedRequirement,
    right: NormalizedRequirement,
    deterministic_context: str,
    tool_descriptions: str,
    prior_tool_results: str = "",
) -> str:
    prompt = [
        "请分析以下两条需求之间的语义关系。",
        "",
        "【需求 A】",
        _requirement_block(left),
        "",
        "【需求 B】",
        _requirement_block(right),
        "",
        "【确定性规则引擎已给出的相关结论（不得随意推翻）】",
        deterministic_context or "（无）",
        "",
        "【可用工具】",
        tool_descriptions or "（无）",
    ]
    if prior_tool_results:
        prompt.append("")
        prompt.append("【上一轮工具真实返回结果】")
        prompt.append(prior_tool_results)
    prompt.append("")
    prompt.append(
        "先判断 action：如需要政策证据则 CALL_TOOL，否则直接返回 FINAL_DECISION；"
        "若信息不足则 ABSTAIN 并填写 abstention_reason。"
    )
    return "\n".join(prompt)


def relation_enum_values() -> list[str]:
    return [item.value for item in SemanticRelationType]
