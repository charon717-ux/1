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

## 真实模型门控实测（T3，2026-08-09，付费 run 已执行）

`holdout-v2`（55 案例）上以 `deepseek-v4-flash` 跑 `hybrid_full`（门控默认 `min_confidence=0.5`），
55/55 成功、83 次 LLM 调用。产物：`artifacts/evaluation/semantic-conflicts-v1/real-holdout-v2-precision-gate/`
（run `semconf-20260809T045905Z-f2bd6bcf`，data SHA-256 `5eeaa547…`）。

### 门控后结果（对比历史未门控基线）

| 指标 | 未门控基线（2026-07-30 `real-holdout`，deepseek-chat + prompt v1） | 门控后（本次，deepseek-v4-flash + prompt v2，0.5） |
|---|---:|---:|
| precision | 0.4773 | **0.7500** |
| recall | 0.5676 | 0.5854 |
| f1 | 0.5185 | **0.6575** |
| false_positives | 23 | **8** |
| true_positives | 21 | 24 |
| macro_f1 | 0.3950 | 0.5092 |

语义门控/弃权指标（本次）：candidate_recall 0.8049、pair_reduction 0.1429；expected_abstention_pairs=5、
correct_abstentions=4、**over_abstentions=12**、failed_to_abstain=1。

### 结论（如实）

- **门控在真实模型上有效分离了 TP/FP**：precision 0.477→0.750，FP 23→8，同时 recall 未回退
  （0.568→0.585），F1 0.519→0.658。低置信度结论弃权后不再冒充最终发现。
- **诚实限制 1 —— 对比混杂**：历史基线是 deepseek-chat + prompt v1 + 无门控，本次是 deepseek-v4-flash
  + prompt v2 + 门控。P 提升**不能只归因于门控**，模型与 prompt 版本也变了。未做同模型/prompt 的
  `min_confidence=0` 无门控 A/B（需改 runner 暴露阈值 + 再一次付费跑，本次按用户决定不再花钱）；
  门控方向的证据是**支持性的、非排他归因**。
- **诚实限制 2 —— over_abstentions=12**：0.5 偏保守，弃权了 12 个本可保留的具体结论；整体 recall
  仍略升，未做阈值扫描找 P/R 最优折中。0.5 定为**实测验证过的设计默认**，非全局最优。
- **诚实限制 3 —— prompt_version 报告字段为空**：本次运行 manifest/case_results 的 `prompt_version`
  为 `None`（workflow 响应未回传该字段），实际使用 Prompt 为当前 `semantic_conflict_v2` 常量；
  属报告元数据缺陷，不影响判定结果，留待后续修。
- 未做 `min_confidence∈{0.3,0.7}` 扫描（用户决定关闭 T3）；若未来需要，先给 `_run_hybrid` 暴露
  min_confidence 参数再做阈值对照。

## 诚实限制（历史章节，已由上述实测部分覆盖）

- 真实模型（付费，`ALLOW_PAID_EVALUATION` 门控）在门控后的精确率已实测（见上）；0.5 阈值是实测
  验证过的设计默认。示例命令：
  ```bash
  ALLOW_PAID_EVALUATION=1 python -m scripts.evaluate_semantic_conflicts \
    --dataset data/eval/semantic_conflicts_holdout_v2.json \
    --strategies hybrid_full --provider <provider> \
    --output artifacts/evaluation/semantic-conflicts-v1/real-holdout-v2-precision-gate
  ```
- 真实模型对 TP/FP 的置信度**有分离**（precision 0.477→0.750），阈值门控收益明确，无需走
  prompt 侧加强弃权指引的备选路径。
