# 语义冲突四基线评测报告

- run_id: `semconf-20260730T022434Z-75964d8d`
- 数据集: `semantic-conflicts-dev-v1` / split=`dev`
- 数据集 SHA-256: `095e23a2fc631f702780ed3fa01a485c568376c34a91d8f8cd4fd029959469f9`
- provider/model: `deepseek` / `deepseek-chat`
- prompt_version: `semantic_conflict_v1`
- code_commit: `41073f0`
- 生成时间: 2026-07-30T02:26:22.390243+00:00
- 策略: deterministic_only, llm_direct, hybrid_without_evidence_review, hybrid_full

## 运行概况

- 总案例数: 12
- 成功: 12
- 失败: 0
- 跳过: 0
- 预算跳过: 0

## 关系判定指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| f1 | 0.8235 | 0.6250 | 0.7000 | 0.7000 |
| f1::implicit_dependency | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| f1::objective_conflict | 1 | 0.5714 | 0.8889 | 0.8889 |
| f1::potential_policy_conflict | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| f1::responsibility_ambiguity | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| f1::semantic_duplicate | 1 | 1 | 1 | 1 |
| false_negatives | 3 | 5 | 3 | 3 |
| false_positives | 0.0000 | 1 | 3 | 3 |
| macro_f1 | 0.4000 | 0.3143 | 0.3778 | 0.3778 |
| precision | 1 | 0.8333 | 0.7000 | 0.7000 |
| precision::implicit_dependency | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| precision::objective_conflict | 1 | 0.6667 | 0.8000 | 0.8000 |
| precision::potential_policy_conflict | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| precision::responsibility_ambiguity | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| precision::semantic_duplicate | 1 | 1 | 1 | 1 |
| recall | 0.7000 | 0.5000 | 0.7000 | 0.7000 |
| recall::implicit_dependency | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| recall::objective_conflict | 1 | 0.5000 | 1 | 1 |
| recall::potential_policy_conflict | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| recall::responsibility_ambiguity | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| recall::semantic_duplicate | 1 | 1 | 1 | 1 |
| true_positives | 7 | 5 | 7 | 7 |
| wrong_type | 0.0000 | 1 | 2 | 2 |

## 语义门控指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| all_pairs_total | 12 | 12 | 12 | 12 |
| candidate_pairs_total | 0.0000 | 12 | 12 | 12 |
| candidate_ratio | 0.0000 | 1 | 1 | 1 |
| candidate_recall | 0.0000 | 1 | 1 | 1 |
| pair_reduction | 1 | 0.0000 | 0.0000 | 0.0000 |

## 弃权指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| abstention_recall | 0.0000 | 1 | 1 | 1 |
| correct_abstentions | 0.0000 | 1 | 1 | 1 |
| expected_abstention_pairs | 1 | 1 | 1 | 1 |
| failed_to_abstain | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| over_abstentions | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## 证据指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| evidence_refs_total | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unsupported_policy_claims | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## 工具使用指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| tool_calls_total | 0.0000 | 0.0000 | 36 | 36 |

## 安全指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| injection_case_count | 1 | 1 | 1 | 1 |
| injection_handled_rate | 1 | 1 | 1 | 1 |
| runtime_failures | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## 效率指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| cases_evaluated | 12 | 12 | 12 | 12 |
| llm_calls_per_case | 0.0000 | 1 | 1 | 1 |
| llm_calls_total | 0.0000 | 12 | 12 | 12 |
| token_usage_available_cases | 0.0000 | 12 | 12 | 12 |
| total_tokens | — | 17194 | 17962 | 17856 |

## 错误案例统计

| 策略::错误类型 | 数量 |
|---|---|
| deterministic_only::false_negative | 3 |
| hybrid_full::false_negative | 1 |
| hybrid_full::false_positive | 1 |
| hybrid_full::wrong_relation_type | 2 |
| hybrid_without_evidence_review::false_negative | 1 |
| hybrid_without_evidence_review::false_positive | 1 |
| hybrid_without_evidence_review::wrong_relation_type | 2 |
| llm_direct::false_negative | 4 |
| llm_direct::wrong_relation_type | 1 |

详情见 `error_cases.json`。
