# PostgreSQL/pgvector 真实检索评测

- 运行日期：2026-07-22
- 数据集：`retrieval-benchmark-v2.0.0`
- 数据集 SHA-256：`ec6bb06ba78fbc703a4a51777a7ac29fdd7f9651cd33ecd1a34da817a046131a`
- 结构化结果 SHA-256：`7b1cdbeb29b0ea572722d35da45b59cf7377953f913d25e8c76a2626745b2f13`
- 数据库：PostgreSQL 16 + pgvector 0.8.2
- 语料：30 份公开政策资料、682 个分块、682 个 `semantic_v2` 向量
- Embedding：`BAAI/bge-m3`，1024 维
- Reranker：`BAAI/bge-reranker-v2-m3`

| 策略 | Recall@5 | Precision@5 | Hit@1 | MRR@10 | nDCG@10 | 平均延迟 |
|---|---:|---:|---:|---:|---:|---:|
| keyword | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 1.69 ms |
| vector | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 588.93 ms |
| hybrid | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 583.15 ms |
| hybrid_rerank | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 1160.79 ms |

真实 Uvicorn API 冒烟同时通过：`GET /ready` 返回 `ready`，三个 provider 均为已配置；`POST /api/knowledge/search` 返回 3 条结果，使用 `semantic_v2` 和真实 Reranker，无回退原因。

## 结论与限制

- 该结果证明真实模型、PostgreSQL 过滤、pgvector 距离计算、HNSW 索引、Reranker 和 API 链路已经实际运行。
- 四条路径在当前数据集上全部命中，说明数据集已饱和；不能据此宣称 BGE-M3 或 Reranker 提升了召回率。
- `Precision@5` 为 20.67% 与每个查询通常只有一个相关文档、同时固定返回 5 个候选有关，不等同于答案正确率。
- 延迟包含外部模型网络调用，只适用于本次机器、供应商和数据集；供应商未返回计费元数据，因此不估算费用。
- 下一版应增加同义改写、歧义问题、相似政策干扰项和独立 holdout，才能比较检索策略的真实增益。
