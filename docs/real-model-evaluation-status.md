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

## P1-4：黄金集升级到 v1.2（济南专项，2026-08-08）

- `data/eval/golden_requirements_v1.json` 版本 `golden-requirements-v1.1` → `golden-requirements-v1.2`。
- 新增 **3 条济南专项 interview 案例**（interview 18→21，总案例 47→50，达到 schema 上限）：
  - `interview-jinan-urban-inspection`（城市治理巡查，缺时效）
  - `interview-jinan-flood-control`（小清河济南段防汛，缺约束）
  - `interview-jinan-bridge-inspection`（跨河桥梁巡检，缺频率）
- 3 条案例均用 `predicted_missing` 做过**确定性一致性校验**（离线、无需付费模型）：
  若模型抽取到 `expected_fields` 全部字段，`expected_missing` 必须精确复现——见 `tests/unit/test_real_llm_interview_benchmark.py::test_jinan_interview_cases_are_internally_consistent`。
- **真实模型运行在 v1.2 上尚未执行**（付费 API，需 `ALLOW_PAID_EVALUATION` 授权 + 配置 LLM Provider）。
  运行命令：
  ```bash
  .venv/Scripts/python.exe -m app.evaluation.real_llm_interview \
    --dataset data/eval/golden_requirements_v1.json \
    --json-output data/eval/results/real-llm-jinan-v12.json \
    --markdown-output docs/deepseek-v4-flash-real-evaluation-v1.4.md
  ```
  （要求 `LARA_LLM_PROVIDER=openai_compatible`；结果属 in-sample 诊断，须照 v1.3 报告的格式如实标注限制。）
- 注意：v1.1 的 18 条报告（v1.3）是历史运行记录，不因 v1.2 升级而改写。
