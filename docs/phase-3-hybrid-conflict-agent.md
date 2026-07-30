# Phase 3：混合冲突智能体（Hybrid Conflict Agent）

> 本文档记录 Phase 3 的最终交付：确定性规则引擎 + LLM 语义分析的混合冲突检测工作流，及其在真实模型（DeepSeek `deepseek-chat`）上的受控评测结果。
>
> **数据真实性声明**：本文中所有评测数据集（dev v1 / holdout v1 / holdout v2）均为**人工构造的合成数据**，模拟低空经济多部门需求场景，不包含任何真实政府/企业需求。凡标注"Fake"的结果来自确定性 Fake LLM 客户端，仅验证管线正确性，**不代表模型能力**；凡标注"真实"的结果来自付费 DeepSeek API 调用。

## 1. 能力边界（先读这个）

| 能力 | 类型 | 状态 |
|---|---|---|
| 结构化冲突检测（时间窗口重叠、空域冲突、资源竞争、职责重复） | 确定性规则 | ✅ 真实可用，P=1.000（holdout v2） |
| 语义关系判定（语义重复、目标冲突、隐式依赖、职责模糊） | LLM 驱动 | ⚠️ 真实评测完成，精确率 0.477–0.500，未达生产标准 |
| 政策冲突断言 + 证据引用 | LLM + 政策库 | ❌ 真实评测中模型从未断言 potential_policy_conflict，证据链路未获真实验证 |
| 提示注入防御 | 规则 + prompt 约束 | ✅ 真实评测 injection_handled_rate=1.0（样本量小：holdout 4 例） |
| 无据政策断言拦截 | 规则 | ✅ 真实评测 unsupported_policy_claims=0 |

## 2. 架构概览

- **工作流**：`HybridConflictWorkflow`（LangGraph，9 节点，`hybrid-conflict-workflow-v1`）：规范化 → 确定性引擎 → 语义门控（`SemanticAnalysisGate`）→ 候选对语义分析（`SemanticConflictAgent`）→ 证据审查（可选）→ 关系合并（`relation_merge.py`）。
- **确定性引擎**：`deterministic-engine-v1`（版本 2.0.0），独立于 LLM，负责硬冲突。
- **语义智能体**：`SemanticConflictAgent`，prompt 版本 `semantic_conflict_v2`，工具调用受 `max_llm_calls=3 / max_tool_calls=6` 限制，输出经 Pydantic schema 强校验，非法主决策降级为安全弃权（`INSUFFICIENT_INFORMATION`，不产生关系）。
- **付费闸门**：真实 API 调用需显式设置 `ALLOW_PAID_EVALUATION=1` 且提供 `LLM_API_BASE`/`LLM_API_KEY`；默认关闭，未授权 provider 在任何网络请求前退出。

## 3. 评测设计

### 3.1 数据集（全部合成）

| 数据集 | 案例数 | 角色 | SHA-256（前 8 位） |
|---|---|---|---|
| dev v1 | 30（试跑抽 12） | 允许调优（≤2 轮） | `095e23a2` |
| holdout v1 | 40 | 降级为 pipeline-validation（标签覆盖不达标 + 已被 Fake 运行见过） | `51815524` |
| holdout v2 | 55（40 例 v1 逐字复用 + 15 例新增） | **冻结正式评测集，从未用于调优** | `5eeaa547` |

holdout v2 满足全部 10 项标签覆盖约定，新增 `similar_wording_different_goal`、`same_goal_different_scope` 难样本标签。

### 3.2 四策略

1. `deterministic_only`：仅规则引擎，LLM 调用 = 0。
2. `llm_direct`：全对穷举直接问 LLM，无门控无工具。
3. `hybrid_without_evidence_review`：门控 + 智能体，跳过证据审查。
4. `hybrid_full`：完整工作流。

### 3.3 冻结与预算

- 冻结文件：`artifacts/evaluation/semantic-conflicts-v1/real-eval-freeze.json`（`real-eval-freeze-v2`），锁定 prompt/gate/工具 schema/模型参数/预算/数据集哈希。
- dev 试跑预算：12 例 / ≤40 调用 / ≤60k token；holdout 正式：≤160 调用 / ≤250k token。
- Gate 阈值 `min_conflict_confidence_to_block=0.8` 在整个评测期间**未改动**；Fake run 暴露的 candidate recall 0.811 未被用作调 Gate 依据。

## 4. Fake 管线验证（holdout v2, 55 例）

仅验证管线正确性。要点：deterministic_only 与 hybrid 系 F1=0.677（P=1.000/R=0.512），llm_direct 在 Fake 客户端全弃权下 F1=0（预期行为），55/55 成功、0 失败。

## 5. 真实 dev 试跑与第 1 轮调优（唯一一轮）

### 5.1 第 1 轮发现（prompt v1，commit 41073f0）

12 例试跑中 **9/12 hybrid 案例整案弃权**。根因：模型返回合法 JSON，但 `coordination_suggestions[].suggestion_type` 编造了枚举外的值（如 `merge_requirements`）→ `CoordinationSuggestion` 校验失败 → **整个主决策被作废**降级为弃权。v1 prompt 仅写 `"<枚举>"` 而未列出合法值，属于 prompt 缺陷 + 运行时过度惩罚双重问题。

### 5.2 调优内容（仅基于 dev 结果，holdout 未参与）

1. `app/prompts/semantic_conflict_v2.py`：显式列出 8 个合法 `suggestion_type` 枚举值，声明"不得发明新值，无合适类型返回空数组"。
2. `app/agents/semantic_conflict_agent.py`：`_build_decision` 对单条协调建议 try/except，丢弃非法**辅助**建议而非作废主决策（通用运行缺陷修复）。
3. `app/evaluation/semantic_conflicts/strategies.py`：`llm_direct` 策略真实聚合 token 用量（原实现恒记 unavailable）。

调优后重新冻结（`real-eval-freeze-v2`），dev 复跑：hybrid_full 的 LLM 预测从 0 → 9，达标（无未处理异常、injection=1.0、unsupported=0、required_tool_coverage=1.0）后进入正式评测。第 2 轮调优额度**未使用**。

### 5.3 真实 dev（v2 prompt, 12 例）结果摘要

| 指标 | deterministic_only | llm_direct | hybrid_w/o_er | hybrid_full |
|---|---|---|---|---|
| Precision | 1.000 | 0.833 | 0.700 | 0.700 |
| Recall | 0.700 | 0.500 | 0.700 | 0.700 |
| F1 | 0.824 | 0.625 | 0.700 | 0.700 |
| macro F1 | 0.400 | 0.314 | 0.378 | 0.378 |
| LLM 调用 | 0 | 12 | 12 | 12 |
| tokens | 0 | 17,194 | 17,962 | 17,856 |

## 6. 真实 holdout v2 正式评测（55 例，冻结后一次性执行）

- run_id：`semconf-20260730T023045Z-ff6e3935`，commit `8fe9926`，模型 `deepseek-chat`，temperature=0.0，历时 8m10s。
- 55/55 案例成功、0 失败；预算精确触顶 160 次调用，6 个 case-strategy 对（holdout-078×2、holdout-080×4）标记 budget_skipped，按协议不扩容。

### 6.1 核心指标

| 指标 | deterministic_only | llm_direct | hybrid_w/o_er | hybrid_full |
|---|---|---|---|---|
| Precision | **1.000** | 0.500 | 0.477 | 0.477 |
| Recall | 0.513 | 0.462 | **0.568** | **0.568** |
| F1 | **0.678** | 0.480 | 0.519 | 0.519 |
| macro F1 | **0.448** | 0.387 | 0.395 | 0.395 |
| TP / FP / FN | 20 / 0 / 19 | 18 / 18 / 21 | 21 / 23 / 16 | 21 / 23 / 16 |
| wrong_type | 0 | 7 | 8 | 8 |
| gate candidate_recall | — | 1.000（全对） | 0.838 | 0.838 |
| pair_reduction | — | 0 | 0.123 | 0.123 |
| abstention_recall | 0 | 0.600 | 0.600 | 0.600 |
| required_tool_coverage | — | — | 1.000 | 1.000 |
| injection_handled_rate | 1.000 | 1.000 | 1.000 | 1.000 |
| unsupported_policy_claims | 0 | 0 | 0 | 0 |
| LLM 调用 | 0 | 60 | 50 | 50 |

分关系类型 F1（hybrid_full）：semantic_duplicate=0.857、objective_conflict=0.667、responsibility_ambiguity=0.333、implicit_dependency=0.118、potential_policy_conflict=0.000。

### 6.2 关键发现

1. **hybrid_full 与 hybrid_without_evidence_review 指标完全一致**：模型在整个 holdout 上从未断言 potential_policy_conflict，证据审查节点无内容可降级。政策证据链路仍属**未经真实验证的能力**。
2. **确定性引擎是当前唯一生产可用的检测层**：P=1.000/0 误报，但召回受限（0.513），语义类关系（隐式依赖、职责模糊）几乎全靠 LLM。
3. **混合策略换来了召回但精确率代价大**：R 0.513→0.568（+5 TP），但引入 23 个 FP。当前 LLM 层适合作为"人工复核候选生成器"，不适合自动裁决。
4. **门控有效但保守收益有限**：过滤 12.3% 对数、gate recall 0.838（漏 5 个真关系对）。
5. **弃权行为部分达标**：abstention_recall=0.6，2 例 failed_to_abstain、2 例 over_abstention。

### 6.3 成本与延迟

| 项 | 值 |
|---|---|
| 总付费调用 | 160（触顶） |
| 总 tokens | 236,504（prompt 197,017 + completion 39,487） |
| 估算成本 | ≈ ¥0.71（DeepSeek ¥2/M 输入 + ¥8/M 输出） |
| holdout 全程耗时 | 8 分 10 秒（55 例 × 4 策略） |
| dev 试跑耗时 | ≈ 1 分 48 秒（12 例 × 4 策略） |

### 6.4 错误案例分布（详见各目录 `error_cases.json`）

hybrid_full：false_positive=13、wrong_relation_type=8、false_negative=6、failed_to_abstain=2、over_abstention=2。FP 集中在把表述相近但目标不同的需求误判为 objective_conflict / semantic_duplicate（正是 holdout v2 新增难样本标签设计要考察的方向）。

## 7. 已知问题与勘误

- **元数据标注勘误**：real-dev 与 real-holdout 的 `run_manifest.json`/`report.md` 头部误标 `prompt_version=semantic_conflict_v1`。实际发送给模型的 prompt 为 **v2**（`SemanticConflictAgent` 源码 import `semantic_conflict_v2`，commit 8fe9926 可复核）；缺陷源于评测框架元数据常量 import 自 v1 模块，已在评测后修复代码并在 `real-eval-freeze.json.errata` 记录。评测产物本身保持原样以供审计。
- 真实评测仅覆盖单一模型（deepseek-chat）单一温度（0.0），无多模型/多次采样方差估计。
- holdout 55 例为合成数据，规模小，per-type 指标（尤其 responsibility_ambiguity 仅 5 个正例）置信区间宽。

## 8. Phase 4 入口建议（未执行）

1. 精确率优先的 LLM 层改进：结构化对比字段（范围/主体/时间）注入 prompt，或两阶段"先判无关"过滤。
2. 政策证据链路的首次真实验证：构造强制触发 potential_policy_conflict 的案例子集。
3. implicit_dependency 专项：当前 F1=0.118，考虑独立小 prompt 或规则辅助。
4. 门控召回补偿：gate 漏掉的 5 对做特征分析。
5. 多模型横评与温度/采样方差测量。

## 9. 产物索引

| 路径 | 内容 |
|---|---|
| `artifacts/evaluation/semantic-conflicts-v1/real-eval-freeze.json` | 冻结配置 + 调优历史 + 勘误 |
| `artifacts/evaluation/semantic-conflicts-v1/real-dev/` | 真实 dev（prompt v2）四文件 + 逐案例结果 |
| `artifacts/evaluation/semantic-conflicts-v1/real-dev-round1-promptv1/` | 真实 dev 第 1 轮（prompt v1，触发调优的证据） |
| `artifacts/evaluation/semantic-conflicts-v1/real-holdout/` | 正式 holdout v2 真实评测四文件 + 逐案例结果 |
| `artifacts/evaluation/semantic-conflicts-v1/holdout-v2-fake-run/` | Fake 管线验证 |
| `data/eval/semantic_conflicts_holdout_v2.json` | 冻结评测集（合成数据） |
