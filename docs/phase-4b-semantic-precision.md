# Phase 4B 语义冲突精确率优化（2026-08-08）

## 结论

- **确定性层已到安全天花板**：holdout-v2 上 P=1.000 / R=0.512。漏检 20/41 中 **19 条是纯语义型**
  （`implicit_dependency` 10、`potential_policy_conflict` 5、`responsibility_ambiguity` 4），仅 1 条
  `semantic_duplicate` 本可由规则复得（收益 <0.025 R，且风险伤 P，不做）。
- **语义层是精确率问题，不是召回问题**：真实模型（deepseek-chat）holdout 上 `hybrid_full`
  P=0.477 / R=0.568 / F1=0.519 —— 召回只 +5.5%，**精确率从 1.0 崩到 0.477**，F1 反而低于确定层（0.677）。
  根因：语义 agent 把低置信度的具体结论直接当最终发现输出，制造大量误报（FP）。

## 已修复：置信度门控（本提交）

`SemanticConflictAgent` 新增 `min_confidence`（默认 0.5，构造参数可调）：

- `_build_decision` 中，具体关系类型 + 置信度低于阈值 → 置 `abstained=True` + `requires_human_review=True`，
  原因写入 `abstention_reason`；
- schema 校验器将 abstained 的具体决策自动降级为 `insufficient_information`（保留原因）；
- `merge_relations` 跳过 abstained 决策 → **低置信度结论永远不作为最终发现（FP）出现**，同时留给人工复核。

与系统「诚实优先」原则一致：低置信度结论不冒充事实，升级给人工。

## 验证

- 新增 3 个单测（`tests/unit/test_semantic_conflict_agent.py`）：
  - 低置信度具体结论 → 弃权 + 不进 merge（`merge.relations == []`, `skipped_decisions == 1`）；
  - 高置信度 → 保持具体结论；
  - `min_confidence` 越界抛错。
- fake 评测无回归：`deterministic_only` 与 `hybrid_full` 在 holdout-v2 上均 P=1.0/R=0.512，与冻结一致。

## 诚实限制

- 真实模型（付费，`ALLOW_PAID_EVALUATION` 门控）在门控后的精确率**尚未实测**；0.5 阈值是设计默认，
  不是实测最优。需一次授权付费 run 验证并调阈值：
  ```bash
  ALLOW_PAID_EVALUATION=1 python -m scripts.evaluate_semantic_conflicts \
    --dataset data/eval/semantic_conflicts_holdout_v2.json \
    --strategies hybrid_full --provider <provider> \
    --output artifacts/evaluation/semantic-conflicts-v1/real-holdout-v2-precision-gate
  ```
- 若真实模型对 TP/FP 的置信度无分离，阈值门控收益有限；届时评估改为 prompt 侧加强弃权指引（备选路径）。
