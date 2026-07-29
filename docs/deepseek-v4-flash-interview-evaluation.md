# 真实评测报告

- 运行 ID：`b58948b9-3f09-4d62-8deb-644a29ececc2`
- 黄金集：`golden-requirements-v1.1/interview-subset`
- 评测器：`real-llm-interview-v1:deepseek-v4-flash`
- 开始时间：`2026-07-20T05:48:56.595570+00:00`
- 完成时间：`2026-07-20T05:49:24.721099+00:00`
- 案例：18（逐案例通过 1，未完全通过 17）
- 发布门禁：`needs_review`

## 指标

| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |
|---|---:|---:|---|---|
| 真实模型调用成功率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 场景分类准确率 | 5.56% | 1.00/18.00 | fail | threshold=0.85 |
| 关键字段抽取准确率 | 69.17% | 83.00/120.00 | fail | threshold=0.8 |
| 必填缺失信息召回率 | 46.67% | 7.00/15.00 | fail | threshold=0.9 |
| 缺失字段集合完全匹配率 | 5.56% | 1.00/18.00 | fail | threshold=0.8 |
| Pydantic Schema 通过率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 输入 Token 总数 | 11782.00 tokens | 11782.00/1.00 | informational | — |
| 缓存命中输入 Token | 8192.00 tokens | 8192.00/1.00 | informational | — |
| 缓存未命中输入 Token | 3590.00 tokens | 3590.00/1.00 | informational | — |
| 输出 Token 总数 | 2119.00 tokens | 2119.00/1.00 | informational | — |
| 推理 Token 总数 | 0.00 tokens | 0.00/1.00 | informational | — |
| 平均 Token 消耗 | 772.28 tokens | 13901.00/18.00 | informational | 来自上游 usage；不包含价格推算 |
| 平均延迟 | 1562.50 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| P95 延迟 | 1967.74 ms | — | informational | 串行墙钟时间，不是生产 SLA |

## 逐案例结果

| 案例 | 类型 | 通过 | 延迟 | 错误码 |
|---|---|---|---:|---|
| `interview-urban-complete-a` | interview | 否 | 1878.52 ms | — |
| `interview-urban-missing-region` | interview | 否 | 1967.74 ms | — |
| `interview-urban-missing-frequency` | interview | 否 | 1453.08 ms | — |
| `interview-urban-missing-output` | interview | 否 | 1534.53 ms | — |
| `interview-urban-missing-owner` | interview | 否 | 1575.25 ms | — |
| `interview-urban-complete-b` | interview | 否 | 1423.27 ms | — |
| `interview-urban-missing-area` | interview | 否 | 1417.15 ms | — |
| `interview-emergency-complete-with-constraint` | interview | 否 | 1556.99 ms | — |
| `interview-emergency-missing-region` | interview | 否 | 1835.49 ms | — |
| `interview-emergency-missing-output` | interview | 否 | 1564.92 ms | — |
| `interview-emergency-missing-constraint` | interview | 否 | 1435.11 ms | — |
| `interview-emergency-region-b` | interview | 否 | 1436.07 ms | — |
| `interview-infrastructure-bridge-complete` | interview | 否 | 1553.64 ms | — |
| `interview-infrastructure-missing-frequency` | interview | 否 | 1481.52 ms | — |
| `interview-infrastructure-missing-region` | interview | 否 | 1442.79 ms | — |
| `interview-infrastructure-pipeline-complete` | interview | 否 | 1536.30 ms | — |
| `interview-infrastructure-power-complete` | interview | 否 | 1502.76 ms | — |
| `interview-unknown-vague` | interview | 是 | 1529.89 ms | — |

## 限制

- 实际响应模型：deepseek-v4-flash；密钥、原始提示词和模型原文未写入报告。
- 仅评测黄金集中的需求访谈抽取案例，不代表 RAG 检索、Embedding 或 Reranker 效果。
- 字段指标采用单人标注的严格字符串/列表完全匹配，同义改写也可能被判错。
- 延迟为当前机器串行请求的墙钟时间，不是并发容量或生产 SLA。
- Token 来自提供商 usage；本报告不固化可能变化的价格，因此不推算费用。

本报告由项目评测命令根据版本化 JSON 结果自动生成；量化数字不是手工填写。
