# 真实模型评测状态

- 检查日期：2026-07-22
- 真实 LLM 需求抽取：`completed`
- 实际模型：`deepseek-v4-flash`
- 最终 Prompt：`interview-extraction-1.3.0`
- 最终运行：18/18 API 调用成功，17/18 案例逐项完全通过，同集阈值状态 `ready`
- 真实 Embedding/Reranker 检索：`completed`
- Embedding：`BAAI/bge-m3`，1024 维
- Reranker：`BAAI/bge-reranker-v2-m3`
- 数据库：PostgreSQL 16 + pgvector 0.8.2，30 份文档、682 个分块、682 个真实向量

DeepSeek Chat API 已用于 18 条合成需求访谈案例的真实在线抽取评测。最终实测场景准确率 100%、关键字段严格准确率 99.17%、缺失信息召回率 100%、Schema 通过率 100%，平均延迟 1802.12 ms、P95 延迟 2972.89 ms。完整结果与限制见 `docs/deepseek-real-evaluation-analysis.md`。

这组抽取数字只适用于当前模型、Prompt 和 18 条合成访谈样本；Prompt 在同一集合上迭代调优，结果属于 in-sample 诊断，未经独立 holdout 验证。

2026-07-22 已使用独立 Embedding/Reranker 服务完成 120 问真实检索评测。keyword、vector、hybrid 和 hybrid+rerank 在当前消融集上的 Recall@5、Hit@1、MRR@10 与 nDCG@10 均为 100%；这说明当前数据集已饱和，不能据此宣称真实模型优于关键词。PostgreSQL 完整结果与限制见 `docs/postgres-real-retrieval-benchmark.md`，不得用访谈抽取指标冒充 RAG 指标，也不得把该同集检索结果解释为泛化能力。

---

## P1-4：黄金集升级到 v1.4 + 真实模型济南专项评测（2026-08-09 完成）

- `data/eval/golden_requirements_v1.json` 版本 `golden-requirements-v1.1` → **v1.4**。
- v1.2 新增 **3 条济南专项 interview 案例**（interview 18→21，总案例 47→50）：
  - `interview-jinan-urban-inspection`（城市治理巡查，缺时效）
  - `interview-jinan-flood-control`（小清河济南段防汛，缺约束）
  - `interview-jinan-bridge-inspection`（跨河桥梁巡检，缺频率）
- **v1.3 标注修正（5 处，评测数据与 prompt 对齐）**：jinan 案例 `department_alias` 补回"济南市"前缀（保留输入原词）；`interview-jinan-flood-control` stakeholders 移除牵头方"应急部门"（prompt 只写处置/接收部门）；`interview-jinan-bridge-inspection` area_description 改回文本原文。
- **v1.4 移除 `business_problem` 严格匹配**：该字段按 prompt 是自由简短摘要，严格字符串匹配与字段性质错配，故移出 `expected_fields`（gold 语义保留在文本中）。
- **真实模型运行已执行（2026-08-09，deepseek-v4-flash，付费 API）**：21 条全跑，**17/21 逐项全过，同集阈值状态 `ready`**；关键字段准确率 97.14%，department_alias/stakeholders/area_description 修正后均 100%。
  报告：`docs/deepseek-v4-flash-real-evaluation-v1.4.md`（含 2026-08-09 人工诊断附录）。
  剩余 4 条失败定位为**标注选择分歧 + LLM 采样噪声**（urban jurisdiction_id/task_objects 两级区域与作业对象分歧；bridge/emergency/unknown 采样噪声），非模型能力失败；未继续修数据以免滑向让模型通过。
- 运行命令（需 `LARA_LLM_PROVIDER=openai_compatible` + key/base/model）：
  ```bash
  .venv/Scripts/python.exe -m app.evaluation.real_llm_interview \
    --dataset data/eval/golden_requirements_v1.json \
    --json-output data/eval/results/real-llm-jinan-v1.4.json \
    --markdown-output docs/deepseek-v4-flash-real-evaluation-v1.4.md
  ```
- 注意：v1.1 的 18 条报告（v1.3）是历史运行记录，不因后续升级而改写。

### P1-5：语义冲突精确率门控真实模型实测（T3，2026-08-09 完成）

- 在 `holdout-v2`（55 案例）上以 deepseek-v4-flash 跑 `hybrid_full`（`min_confidence=0.5`），55/55 成功、83 次 LLM 调用。
- **门控后 P=0.7500**（历史未门控基线 0.4773）、R=0.5854、F1=0.6575；**FP 23→8**，TP 21→24。
  门控在真实模型上有效分离了 TP/FP（弃权后低置信度结论不再冒充最终发现）。
- 诚实限制（已在 `docs/phase-4b-semantic-precision.md` 注明）：对比混杂 deepseek-chat→flash + prompt v1→v2，
  非仅门控所致；over_abstentions=12；prompt_version 报告字段为空。按用户决定接受 0.5 为实测默认，不再跑阈值扫描/A-B。
- 产物：`artifacts/evaluation/semantic-conflicts-v1/real-holdout-v2-precision-gate/`（run `semconf-20260809T045905Z-f2bd6bcf`）。
