# 阶段 8 检索消融评测

- 数据集：`retrieval-benchmark-v2.0.0`
- 数据集 SHA-256：`ec6bb06ba78fbc703a4a51777a7ac29fdd7f9651cd33ecd1a34da817a046131a`
- 运行档位：`offline_diagnostic`
- 文档：30
- 查询：120

| 策略 | Recall@5 | Precision@5 | Hit@1 | MRR@10 | nDCG@10 | 平均延迟 |
|---|---:|---:|---:|---:|---:|---:|
| keyword | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 3.23 ms |
| vector | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 3.23 ms |
| hybrid | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 3.88 ms |
| hybrid_rerank | 100.00% | 20.67% | 100.00% | 100.00% | 100.00% | 3.72 ms |

## 限制

- This is a deterministic offline ablation, not a real semantic-model result.
- Public entries use bounded official summaries; synthetic entries are clearly labeled.
- The lexical reranker only validates the rerank path and is not a production reranker.
