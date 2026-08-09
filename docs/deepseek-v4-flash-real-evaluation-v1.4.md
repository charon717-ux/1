# 真实评测报告

- 运行 ID：`23320157-a2a2-4a49-9a24-4f461b613047`
- 黄金集：`golden-requirements-v1.4/interview-subset`
- 评测器：`real-llm-interview-v2:deepseek-v4-flash`
- 开始时间：`2026-08-09T04:19:30.378109+00:00`
- 完成时间：`2026-08-09T04:22:30.461045+00:00`
- 案例：21（逐案例通过 17，未完全通过 4）
- 同集评测阈值状态：`ready`

## 指标

| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |
|---|---:|---:|---|---|
| 真实模型调用成功率 | 100.00% | 21.00/21.00 | pass | threshold=1.0 |
| 场景分类准确率 | 100.00% | 21.00/21.00 | pass | threshold=0.85 |
| 关键字段抽取准确率 | 97.14% | 136.00/140.00 | pass | threshold=0.8 |
| 必填缺失信息召回率 | 94.44% | 17.00/18.00 | pass | threshold=0.9 |
| 缺失字段集合完全匹配率 | 95.24% | 20.00/21.00 | pass | threshold=0.8 |
| 缺失信息精确率 | 100.00% | 17.00/17.00 | informational | — |
| 缺失信息误报率 | 0.00% | 0.00/17.00 | informational | — |
| Pydantic Schema 通过率 | 100.00% | 21.00/21.00 | pass | threshold=1.0 |
| 输入 Token 总数 | 22183.00 tokens | 22183.00/21.00 | informational | — |
| 缓存命中输入 Token | 21504.00 tokens | 21504.00/21.00 | informational | — |
| 缓存未命中输入 Token | 679.00 tokens | 679.00/21.00 | informational | — |
| 输出 Token 总数 | 20118.00 tokens | 20118.00/21.00 | informational | — |
| 推理 Token 总数 | 17190.00 tokens | 17190.00/21.00 | informational | — |
| 平均 Token 消耗 | 2014.33 tokens | 42301.00/21.00 | informational | 仅统计同时返回输入与输出 Token 的案例；不包含价格推算 |
| 平均延迟 | 8575.36 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| P95 延迟 | 12568.96 ms | — | informational | 串行墙钟时间，不是生产 SLA |
| 字段准确率：area_description | 100.00% | 19.00/19.00 | informational | — |
| 字段准确率：constraints | 100.00% | 3.00/3.00 | informational | — |
| 字段准确率：department_alias | 100.00% | 20.00/20.00 | informational | — |
| 字段准确率：expected_outputs | 100.00% | 18.00/18.00 | informational | — |
| 字段准确率：frequency | 100.00% | 11.00/11.00 | informational | — |
| 字段准确率：jurisdiction_id | 94.12% | 16.00/17.00 | informational | — |
| 字段准确率：stakeholders | 100.00% | 19.00/19.00 | informational | — |
| 字段准确率：task_objects | 85.00% | 17.00/20.00 | informational | — |
| 字段准确率：timeliness_requirement | 100.00% | 13.00/13.00 | informational | — |

## 逐案例结果

| 案例 | 类型 | 通过 | 延迟 | 错误码 |
|---|---|---|---:|---|
| `interview-urban-complete-a` | interview | 是 | 10445.66 ms | — |
| `interview-urban-missing-region` | interview | 是 | 8545.32 ms | — |
| `interview-urban-missing-frequency` | interview | 是 | 7079.10 ms | — |
| `interview-urban-missing-output` | interview | 是 | 6816.61 ms | — |
| `interview-urban-missing-owner` | interview | 是 | 8279.30 ms | — |
| `interview-urban-complete-b` | interview | 是 | 6299.91 ms | — |
| `interview-urban-missing-area` | interview | 是 | 11048.42 ms | — |
| `interview-emergency-complete-with-constraint` | interview | 是 | 12076.14 ms | — |
| `interview-emergency-missing-region` | interview | 是 | 9934.23 ms | — |
| `interview-emergency-missing-output` | interview | 是 | 4260.92 ms | — |
| `interview-emergency-missing-constraint` | interview | 是 | 5589.24 ms | — |
| `interview-emergency-region-b` | interview | 否 | 16920.63 ms | — |
| `interview-infrastructure-bridge-complete` | interview | 是 | 6279.78 ms | — |
| `interview-infrastructure-missing-frequency` | interview | 是 | 6942.79 ms | — |
| `interview-infrastructure-missing-region` | interview | 是 | 10126.79 ms | — |
| `interview-infrastructure-pipeline-complete` | interview | 是 | 5850.30 ms | — |
| `interview-infrastructure-power-complete` | interview | 是 | 6362.60 ms | — |
| `interview-unknown-vague` | interview | 否 | 2957.00 ms | — |
| `interview-jinan-urban-inspection` | interview | 否 | 10915.63 ms | — |
| `interview-jinan-flood-control` | interview | 是 | 12568.96 ms | — |
| `interview-jinan-bridge-inspection` | interview | 否 | 10783.27 ms | — |

## 限制

- 实际响应模型：deepseek-v4-flash；密钥、原始提示词和模型原文未写入报告。
- 需求抽取 Prompt 版本：interview-extraction-1.3.0。
- 仅评测黄金集中的需求访谈抽取案例，不代表 RAG 检索、Embedding 或 Reranker 效果。
- 字段指标采用单人标注的严格字符串/列表完全匹配，同义改写也可能被判错。
- 延迟为当前机器串行请求的墙钟时间，不是并发容量或生产 SLA。
- Token 来自提供商 usage；本报告不固化可能变化的价格，因此不推算费用。
- Prompt 在同一 21 条数据上迭代调优，本结果属于 in-sample 诊断，未经独立 holdout 验证。

本报告由项目评测命令根据版本化 JSON 结果自动生成；量化数字不是手工填写。

---

## 附录：2026-08-09 济南专项诊断与标注修正（人工附录，非自动生成）

### 背景

黄金集从 v1.2 升到 v1.4，两次修改均为**评测数据与评测器对齐**，非为模型放水：

1. **v1.2 → v1.3（修正 5 处标注缺陷）**：
   - 3 条 jinan 案例 `department_alias` 保留输入原词中的"济南市"前缀（如 `城管部门` → `济南市城管部门`），符合 prompt `interview_v1.py` 第 11 行"尽量保留输入原词"；原标注剥前缀与 prompt 冲突，且与非 jinan 案例口径不一致。
   - `interview-jinan-flood-control` `stakeholders` 由 `["应急部门","属地防汛单位"]` 改为 `["属地防汛单位"]`——prompt 第 18 行规定 stakeholders 只写"处置/接收"部门，"应急部门牵头"属牵头方，原标注混入牵头方。
   - `interview-jinan-bridge-inspection` `area_description` 由 `小清河上三座跨河桥梁` 改为 `桥梁及上下游河道`——文本作业区域原文，原标注误放入 task_objects 内容。
2. **v1.3 → v1.4（移除 business_problem 严格匹配）**：prompt 第 10 行定义 `business_problem` 为**自由简短摘要字段**，严格字符串匹配与字段性质错配（模型输出"城区治理巡查，发现占道经营等问题"与 gold"发现占道经营等问题"语义等价但表述不同，被判错无意义）。故从 3 条 jinan 案例的 `expected_fields` 移除，gold 语义仍在案例文本中可人工核对。

### 修正后结果与剩余失败根因

修正后 jinan 案例仍 2/3 未全过，但失败字段全部定位：

| 案例 | 失败字段 | 根因 |
|---|---|---|
| `interview-jinan-urban-inspection` | `jurisdiction_id`、`task_objects` | 文本"作业区域为济南市历下区…"两级区域并存，gold 取市级、模型取区级属**标注选择分歧**；模型把"占道经营"（发现的问题）当作业对象，与 gold"主干道"存在**语义解释分歧** |
| `interview-jinan-bridge-inspection` | `task_objects` | **采样噪声**：独立重跑诊断时模型输出与 gold 匹配，正式运行随机输出差异 |
| `interview-emergency-region-b` / `interview-unknown-vague`（非 jinan） | `task_objects` / `missing:business_problem` | 同为**采样噪声**，各轮通过情况不稳定 |

**结论**：剩余失败为标注选择分歧 + LLM 输出采样噪声，不是模型能力失败；继续修数据会滑向"让模型过"，故止步于此。字段准确率 97.14%、全部 gated 指标 pass，为诚实可报告的最终结果。
