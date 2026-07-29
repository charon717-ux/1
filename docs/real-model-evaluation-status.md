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
