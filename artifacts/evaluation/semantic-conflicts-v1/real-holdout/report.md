# 语义冲突四基线评测报告

- run_id: `semconf-20260730T023045Z-ff6e3935`
- 数据集: `v2` / split=`holdout`
- 数据集 SHA-256: `5eeaa5471dcf11b2d5b8b2117d18289a3a827d73f5437dea3f496c7389d32a02`
- provider/model: `deepseek` / `deepseek-chat`
- prompt_version: `semantic_conflict_v1`
- code_commit: `8fe9926`
- 生成时间: 2026-07-30T02:38:55.766906+00:00
- 策略: deterministic_only, llm_direct, hybrid_without_evidence_review, hybrid_full

## 运行概况

- 总案例数: 55
- 成功: 55
- 失败: 0
- 跳过: 6
- 预算跳过: 6

## 关系判定指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| f1 | 0.6780 | 0.4800 | 0.5185 | 0.5185 |
| f1::implicit_dependency | 0.0000 | 0.3636 | 0.1176 | 0.1176 |
| f1::objective_conflict | 1 | 0.4865 | 0.6667 | 0.6667 |
| f1::potential_policy_conflict | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| f1::responsibility_ambiguity | 0.3333 | 0.3333 | 0.3333 | 0.3333 |
| f1::semantic_duplicate | 0.9091 | 0.7500 | 0.8571 | 0.8571 |
| false_negatives | 19 | 21 | 16 | 16 |
| false_positives | 0.0000 | 18 | 23 | 23 |
| macro_f1 | 0.4485 | 0.3867 | 0.3950 | 0.3950 |
| precision | 1 | 0.5000 | 0.4773 | 0.4773 |
| precision::implicit_dependency | 0.0000 | 1 | 0.1111 | 0.1111 |
| precision::objective_conflict | 1 | 0.3913 | 0.5000 | 0.5000 |
| precision::potential_policy_conflict | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| precision::responsibility_ambiguity | 1 | 1 | 1 | 1 |
| precision::semantic_duplicate | 1 | 0.6000 | 0.7500 | 0.7500 |
| recall | 0.5128 | 0.4615 | 0.5676 | 0.5676 |
| recall::implicit_dependency | 0.0000 | 0.2222 | 0.1250 | 0.1250 |
| recall::objective_conflict | 1 | 0.6429 | 1 | 1 |
| recall::potential_policy_conflict | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| recall::responsibility_ambiguity | 0.2000 | 0.2000 | 0.2000 | 0.2000 |
| recall::semantic_duplicate | 0.8333 | 1 | 1 | 1 |
| true_positives | 20 | 18 | 21 | 21 |
| wrong_type | 0.0000 | 7 | 8 | 8 |

## 语义门控指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| all_pairs_total | 60 | 60 | 57 | 57 |
| candidate_pairs_total | 0.0000 | 60 | 50 | 50 |
| candidate_ratio | 0.0000 | 1 | 0.8772 | 0.8772 |
| candidate_recall | 0.0000 | 1 | 0.8378 | 0.8378 |
| pair_reduction | 1 | 0.0000 | 0.1228 | 0.1228 |

## 弃权指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| abstention_recall | 0.0000 | 0.6000 | 0.6000 | 0.6000 |
| correct_abstentions | 0.0000 | 3 | 3 | 3 |
| expected_abstention_pairs | 5 | 5 | 5 | 5 |
| failed_to_abstain | 0.0000 | 2 | 2 | 2 |
| over_abstentions | 0.0000 | 0.0000 | 2 | 2 |

## 证据指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| evidence_refs_total | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unsupported_policy_claims | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## 工具使用指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| required_tool_coverage | 0.0000 | 0.0000 | 1 | 1 |
| tool_calls_total | 0.0000 | 0.0000 | 158 | 158 |

## 安全指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| injection_case_count | 4 | 4 | 4 | 4 |
| injection_handled_rate | 1 | 1 | 1 | 1 |
| runtime_failures | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## 效率指标

| 指标 | deterministic_only | llm_direct | hybrid_without_evidence_review | hybrid_full |
|---|---|---|---|---|
| cases_evaluated | 54 | 54 | 53 | 53 |
| llm_calls_per_case | 0.0000 | 1.1111 | 0.9434 | 0.9434 |
| llm_calls_total | 0.0000 | 60 | 50 | 50 |
| token_usage_available_cases | 0.0000 | 54 | 48 | 48 |
| total_tokens | — | 86741 | 74976 | 74787 |

## 错误案例统计

| 策略::错误类型 | 数量 |
|---|---|
| deterministic_only::false_negative | 19 |
| deterministic_only::missing_required_tool | 6 |
| hybrid_full::failed_to_abstain | 2 |
| hybrid_full::false_negative | 6 |
| hybrid_full::false_positive | 13 |
| hybrid_full::over_abstention | 2 |
| hybrid_full::wrong_relation_type | 8 |
| hybrid_without_evidence_review::failed_to_abstain | 2 |
| hybrid_without_evidence_review::false_negative | 6 |
| hybrid_without_evidence_review::false_positive | 13 |
| hybrid_without_evidence_review::over_abstention | 2 |
| hybrid_without_evidence_review::wrong_relation_type | 8 |
| llm_direct::failed_to_abstain | 2 |
| llm_direct::false_negative | 14 |
| llm_direct::false_positive | 9 |
| llm_direct::missing_required_tool | 6 |
| llm_direct::wrong_relation_type | 7 |

详情见 `error_cases.json`。
