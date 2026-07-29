# 真实评测报告

- 运行 ID：`f012442a-8e80-4e3c-8013-d7a0757d33b5`
- 黄金集：`golden-requirements-v1.1/interview-subset`
- 评测器：`real-llm-interview-v2:deepseek-v4-flash`
- 开始时间：`2026-07-20T06:08:05.701767+00:00`
- 完成时间：`2026-07-20T06:08:38.140800+00:00`
- 案例：18（逐案例通过 17，未完全通过 1）
- 同集评测阈值状态：`ready`

## 指标

| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |
|---|---:|---:|---|---|
| 真实模型调用成功率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 场景分类准确率 | 100.00% | 18.00/18.00 | pass | threshold=0.85 |
| 关键字段抽取准确率 | 99.17% | 119.00/120.00 | pass | threshold=0.8 |
| 必填缺失信息召回率 | 100.00% | 15.00/15.00 | pass | threshold=0.9 |
| 缺失字段集合完全匹配率 | 100.00% | 18.00/18.00 | pass | threshold=0.8 |
| 缺失信息精确率 | 100.00% | 15.00/15.00 | informational | — |
| 缺失信息误报率 | 0.00% | 0.00/15.00 | informational | — |
| Pydantic Schema 通过率 | 100.00% | 18.00/18.00 | pass | threshold=1.0 |
| 输入 Token 总数 | 17074.00 tokens | 17074.00/1.00 | informational | — |
| 缓存命中输入 Token | 15232.00 tokens | 15232.00/1.00 | informational | — |
| 缓存未命中输入 Token | 1842.00 tokens | 1842.00/1.00 | informational | — |
| 输出 Token 总数 | 2360.00 tokens | 2360.00/1.00 | informational | — |
| 推理 Token 总数 | 0.00 tokens | 0.00/1.00 | informational | — |
| 平均 Token 消耗 | 1079.67 tokens | 19434.00/18.00 | informational | 来自上游 usage；不包含价格推算 |
| 平均延迟 | 1802.12 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| P95 延迟 | 2972.89 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| 字段准确率：area_description | 100.00% | 16.00/16.00 | informational | — |
| 字段准确率：constraints | 100.00% | 3.00/3.00 | informational | — |
| 字段准确率：department_alias | 100.00% | 17.00/17.00 | informational | — |
| 字段准确率：expected_outputs | 100.00% | 15.00/15.00 | informational | — |
| 字段准确率：frequency | 100.00% | 10.00/10.00 | informational | — |
| 字段准确率：jurisdiction_id | 100.00% | 14.00/14.00 | informational | — |
| 字段准确率：stakeholders | 100.00% | 16.00/16.00 | informational | — |
| 字段准确率：task_objects | 94.12% | 16.00/17.00 | informational | — |
| 字段准确率：timeliness_requirement | 100.00% | 12.00/12.00 | informational | — |

## 逐案例结果

| 案例 | 类型 | 通过 | 延迟 | 错误码 |
|---|---|---|---:|---|
| `interview-urban-complete-a` | interview | 是 | 2972.89 ms | — |
| `interview-urban-missing-region` | interview | 是 | 1737.85 ms | — |
| `interview-urban-missing-frequency` | interview | 是 | 1561.96 ms | — |
| `interview-urban-missing-output` | interview | 是 | 1709.77 ms | — |
| `interview-urban-missing-owner` | interview | 是 | 1680.43 ms | — |
| `interview-urban-complete-b` | interview | 是 | 1797.28 ms | — |
| `interview-urban-missing-area` | interview | 是 | 1960.37 ms | — |
| `interview-emergency-complete-with-constraint` | interview | 是 | 1704.44 ms | — |
| `interview-emergency-missing-region` | interview | 是 | 1852.16 ms | — |
| `interview-emergency-missing-output` | interview | 是 | 1886.16 ms | — |
| `interview-emergency-missing-constraint` | interview | 是 | 1663.91 ms | — |
| `interview-emergency-region-b` | interview | 否 | 1810.40 ms | — |
| `interview-infrastructure-bridge-complete` | interview | 是 | 2073.75 ms | — |
| `interview-infrastructure-missing-frequency` | interview | 是 | 1604.52 ms | — |
| `interview-infrastructure-missing-region` | interview | 是 | 1629.50 ms | — |
| `interview-infrastructure-pipeline-complete` | interview | 是 | 1624.42 ms | — |
| `interview-infrastructure-power-complete` | interview | 是 | 1821.52 ms | — |
| `interview-unknown-vague` | interview | 是 | 1346.83 ms | — |

## 限制

- 实际响应模型：deepseek-v4-flash；密钥、原始提示词和模型原文未写入报告。
- 需求抽取 Prompt 版本：interview-extraction-1.3.0。
- 仅评测黄金集中的需求访谈抽取案例，不代表 RAG 检索、Embedding 或 Reranker 效果。
- 字段指标采用单人标注的严格字符串/列表完全匹配，同义改写也可能被判错。
- 延迟为当前机器串行请求的墙钟时间，不是并发容量或生产 SLA。
- Token 来自提供商 usage；本报告不固化可能变化的价格，因此不推算费用。
- Prompt 在同一 18 条数据上迭代调优，本结果属于 in-sample 诊断，未经独立 holdout 验证。

本报告由项目评测命令根据版本化 JSON 结果自动生成；量化数字不是手工填写。
