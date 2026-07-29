# 真实评测报告

- 运行 ID：`5b5081ce-d87d-4e5b-b046-bc1ec1c9b018`
- 黄金集：`golden-requirements-v1.1/interview-subset`
- 评测器：`real-llm-interview-v1:deepseek-v4-flash`
- 开始时间：`2026-07-20T06:03:36.021499+00:00`
- 完成时间：`2026-07-20T06:04:08.337814+00:00`
- 案例：18（逐案例通过 1，未完全通过 17）
- 发布门禁：`needs_review`

## 指标

| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |
|---|---:|---:|---|---|
| 真实模型调用成功率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 场景分类准确率 | 100.00% | 18.00/18.00 | pass | threshold=0.85 |
| 关键字段抽取准确率 | 74.17% | 89.00/120.00 | fail | threshold=0.8 |
| 必填缺失信息召回率 | 93.33% | 14.00/15.00 | pass | threshold=0.9 |
| 缺失字段集合完全匹配率 | 5.56% | 1.00/18.00 | fail | threshold=0.8 |
| 缺失信息精确率 | 45.16% | 14.00/31.00 | informational | — |
| 缺失信息误报率 | 54.84% | 17.00/31.00 | informational | — |
| Pydantic Schema 通过率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 输入 Token 总数 | 16480.00 tokens | 16480.00/1.00 | informational | — |
| 缓存命中输入 Token | 12672.00 tokens | 12672.00/1.00 | informational | — |
| 缓存未命中输入 Token | 3808.00 tokens | 3808.00/1.00 | informational | — |
| 输出 Token 总数 | 2354.00 tokens | 2354.00/1.00 | informational | — |
| 推理 Token 总数 | 0.00 tokens | 0.00/1.00 | informational | — |
| 平均 Token 消耗 | 1046.33 tokens | 18834.00/18.00 | informational | 来自上游 usage；不包含价格推算 |
| 平均延迟 | 1795.32 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| P95 延迟 | 2545.00 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| 字段准确率：area_description | 100.00% | 16.00/16.00 | informational | — |
| 字段准确率：constraints | 100.00% | 3.00/3.00 | informational | — |
| 字段准确率：department_alias | 0.00% | 0.00/17.00 | informational | — |
| 字段准确率：expected_outputs | 100.00% | 15.00/15.00 | informational | — |
| 字段准确率：frequency | 100.00% | 10.00/10.00 | informational | — |
| 字段准确率：jurisdiction_id | 100.00% | 14.00/14.00 | informational | — |
| 字段准确率：stakeholders | 93.75% | 15.00/16.00 | informational | — |
| 字段准确率：task_objects | 94.12% | 16.00/17.00 | informational | — |
| 字段准确率：timeliness_requirement | 0.00% | 0.00/12.00 | informational | — |

## 逐案例结果

| 案例 | 类型 | 通过 | 延迟 | 错误码 |
|---|---|---|---:|---|
| `interview-urban-complete-a` | interview | 否 | 2545.00 ms | — |
| `interview-urban-missing-region` | interview | 否 | 2116.14 ms | — |
| `interview-urban-missing-frequency` | interview | 否 | 1704.67 ms | — |
| `interview-urban-missing-output` | interview | 否 | 1767.99 ms | — |
| `interview-urban-missing-owner` | interview | 否 | 2075.46 ms | — |
| `interview-urban-complete-b` | interview | 否 | 1811.99 ms | — |
| `interview-urban-missing-area` | interview | 否 | 1777.17 ms | — |
| `interview-emergency-complete-with-constraint` | interview | 否 | 1623.58 ms | — |
| `interview-emergency-missing-region` | interview | 否 | 1677.48 ms | — |
| `interview-emergency-missing-output` | interview | 否 | 1492.86 ms | — |
| `interview-emergency-missing-constraint` | interview | 否 | 1613.60 ms | — |
| `interview-emergency-region-b` | interview | 否 | 1689.10 ms | — |
| `interview-infrastructure-bridge-complete` | interview | 否 | 1980.70 ms | — |
| `interview-infrastructure-missing-frequency` | interview | 否 | 1761.16 ms | — |
| `interview-infrastructure-missing-region` | interview | 否 | 1740.24 ms | — |
| `interview-infrastructure-pipeline-complete` | interview | 否 | 1689.20 ms | — |
| `interview-infrastructure-power-complete` | interview | 否 | 1788.53 ms | — |
| `interview-unknown-vague` | interview | 是 | 1460.80 ms | — |

## 限制

- 实际响应模型：deepseek-v4-flash；密钥、原始提示词和模型原文未写入报告。
- 需求抽取 Prompt 版本：interview-extraction-1.2.0。
- 仅评测黄金集中的需求访谈抽取案例，不代表 RAG 检索、Embedding 或 Reranker 效果。
- 字段指标采用单人标注的严格字符串/列表完全匹配，同义改写也可能被判错。
- 延迟为当前机器串行请求的墙钟时间，不是并发容量或生产 SLA。
- Token 来自提供商 usage；本报告不固化可能变化的价格，因此不推算费用。

本报告由项目评测命令根据版本化 JSON 结果自动生成；量化数字不是手工填写。
