# 真实评测报告

- 运行 ID：`bd2fd4f7-1821-404c-bdf1-3c90ce41602a`
- 黄金集：`golden-requirements-v1.1/interview-subset`
- 评测器：`real-llm-interview-v1:deepseek-v4-flash`
- 开始时间：`2026-07-20T05:55:06.856152+00:00`
- 完成时间：`2026-07-20T05:55:37.111505+00:00`
- 案例：18（逐案例通过 1，未完全通过 17）
- 发布门禁：`needs_review`

## 指标

| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |
|---|---:|---:|---|---|
| 真实模型调用成功率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 场景分类准确率 | 100.00% | 18.00/18.00 | pass | threshold=0.85 |
| 关键字段抽取准确率 | 72.50% | 87.00/120.00 | fail | threshold=0.8 |
| 必填缺失信息召回率 | 93.33% | 14.00/15.00 | pass | threshold=0.9 |
| 缺失字段集合完全匹配率 | 16.67% | 3.00/18.00 | fail | threshold=0.8 |
| Pydantic Schema 通过率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 输入 Token 总数 | 14212.00 tokens | 14212.00/1.00 | informational | — |
| 缓存命中输入 Token | 10624.00 tokens | 10624.00/1.00 | informational | — |
| 缓存未命中输入 Token | 3588.00 tokens | 3588.00/1.00 | informational | — |
| 输出 Token 总数 | 2339.00 tokens | 2339.00/1.00 | informational | — |
| 推理 Token 总数 | 0.00 tokens | 0.00/1.00 | informational | — |
| 平均 Token 消耗 | 919.50 tokens | 16551.00/18.00 | informational | 来自上游 usage；不包含价格推算 |
| 平均延迟 | 1680.83 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| P95 延迟 | 2272.50 ms | — | informational | 串行墙钟时间，不是生产 SLA |

## 逐案例结果

| 案例 | 类型 | 通过 | 延迟 | 错误码 |
|---|---|---|---:|---|
| `interview-urban-complete-a` | interview | 否 | 2272.50 ms | — |
| `interview-urban-missing-region` | interview | 否 | 1811.84 ms | — |
| `interview-urban-missing-frequency` | interview | 否 | 1560.97 ms | — |
| `interview-urban-missing-output` | interview | 否 | 1605.26 ms | — |
| `interview-urban-missing-owner` | interview | 否 | 1890.54 ms | — |
| `interview-urban-complete-b` | interview | 否 | 1759.24 ms | — |
| `interview-urban-missing-area` | interview | 否 | 1631.65 ms | — |
| `interview-emergency-complete-with-constraint` | interview | 否 | 1707.09 ms | — |
| `interview-emergency-missing-region` | interview | 否 | 1598.72 ms | — |
| `interview-emergency-missing-output` | interview | 否 | 1634.01 ms | — |
| `interview-emergency-missing-constraint` | interview | 否 | 1726.47 ms | — |
| `interview-emergency-region-b` | interview | 否 | 1612.94 ms | — |
| `interview-infrastructure-bridge-complete` | interview | 否 | 1678.55 ms | — |
| `interview-infrastructure-missing-frequency` | interview | 否 | 1523.87 ms | — |
| `interview-infrastructure-missing-region` | interview | 否 | 1698.71 ms | — |
| `interview-infrastructure-pipeline-complete` | interview | 否 | 1421.40 ms | — |
| `interview-infrastructure-power-complete` | interview | 否 | 1689.73 ms | — |
| `interview-unknown-vague` | interview | 是 | 1431.40 ms | — |

## 限制

- 实际响应模型：deepseek-v4-flash；密钥、原始提示词和模型原文未写入报告。
- 需求抽取 Prompt 版本：interview-extraction-1.1.0。
- 仅评测黄金集中的需求访谈抽取案例，不代表 RAG 检索、Embedding 或 Reranker 效果。
- 字段指标采用单人标注的严格字符串/列表完全匹配，同义改写也可能被判错。
- 延迟为当前机器串行请求的墙钟时间，不是并发容量或生产 SLA。
- Token 来自提供商 usage；本报告不固化可能变化的价格，因此不推算费用。

本报告由项目评测命令根据版本化 JSON 结果自动生成；量化数字不是手工填写。
