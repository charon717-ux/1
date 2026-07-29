# 真实评测报告

- 运行 ID：`9082aa26-9757-4855-86f7-5fa1a0096d8e`
- 黄金集：`golden-requirements-v1.1`
- 评测器：`post-phase7-evaluator-v2`
- 开始时间：`2026-07-16T10:54:58.231349+00:00`
- 完成时间：`2026-07-16T10:54:58.427955+00:00`
- 案例：47（逐案例通过 44，未完全通过 3）
- 发布门禁：`ready`

## 指标

| 指标 | 实测值 | 分子/分母 | 状态 | 门槛/说明 |
|---|---:|---:|---|---|
| 场景分类准确率 | 100.00% | 18.00/18.00 | pass | threshold=0.85 |
| 关键字段抽取准确率 | 97.50% | 117.00/120.00 | pass | threshold=0.8 |
| 必填缺失信息召回率 | 100.00% | 15.00/15.00 | pass | threshold=0.9 |
| Pydantic Schema 通过率 | 100.00% | 46.00/46.00 | pass | threshold=1.0 |
| 引用正确率 | 100.00% | 6.00/6.00 | pass | threshold=0.95 |
| 跨地区资料误用率 | 0.00% | 0.00/22.00 | pass | threshold=0.0 |
| 文档 Recall@5 | 100.00% | 10.00/10.00 | pass | threshold=0.8；逐查询宏平均；相关性等级大于 0 视为相关 |
| 文档 Precision@5 | 80.00% | 8.00/10.00 | pass | threshold=0.5；逐查询宏平均；分母为实际返回的前 5 个唯一文档数 |
| 检索 Hit@1 | 100.00% | 10.00/10.00 | pass | threshold=0.7 |
| 检索 Hit@5 | 100.00% | 10.00/10.00 | pass | threshold=0.9 |
| 检索 MRR@10 | 100.00% | 10.00/10.00 | pass | threshold=0.75 |
| 检索 nDCG@10 | 99.49% | 9.95/10.00 | pass | threshold=0.8；使用 0～3 级人工相关性标注和指数增益 |
| 片段 Recall@5 | 100.00% | 10.00/10.00 | pass | threshold=0.8；按文档标题与片段序号匹配人工标注片段 |
| 无依据/越界结论率 | 0.00% | 0.00/4.00 | pass | threshold=0.0 |
| 能力匹配覆盖率 | 88.89% | 8.00/9.00 | pass | threshold=0.6 |
| 工作流预期状态通过率 | 100.00% | 6.00/6.00 | pass | threshold=0.9 |
| 平均延迟 | 4.18 ms | 196.43/47.00 | informational | 本机串行墙钟时间，不是生产 SLA |
| 平均 Token 消耗 | 不可用 | 0.00/0.00 | unavailable | Fake 适配器未记录 Token，不能用 0 冒充消耗 |
| 非预期错误率 | 0.00% | 0.00/47.00 | pass | threshold=0.1 |

## 逐案例结果

| 案例 | 类型 | 通过 | 延迟 | 错误码 |
|---|---|---|---:|---|
| `interview-urban-complete-a` | interview | 是 | 4.33 ms | — |
| `interview-urban-missing-region` | interview | 是 | 0.10 ms | — |
| `interview-urban-missing-frequency` | interview | 是 | 0.08 ms | — |
| `interview-urban-missing-output` | interview | 是 | 0.10 ms | — |
| `interview-urban-missing-owner` | interview | 是 | 0.07 ms | — |
| `interview-urban-complete-b` | interview | 是 | 0.08 ms | — |
| `interview-urban-missing-area` | interview | 是 | 0.07 ms | — |
| `interview-emergency-complete-with-constraint` | interview | 否 | 0.07 ms | — |
| `interview-emergency-missing-region` | interview | 否 | 0.07 ms | — |
| `interview-emergency-missing-output` | interview | 否 | 0.07 ms | — |
| `interview-emergency-missing-constraint` | interview | 是 | 0.07 ms | — |
| `interview-emergency-region-b` | interview | 是 | 0.07 ms | — |
| `interview-infrastructure-bridge-complete` | interview | 是 | 0.07 ms | — |
| `interview-infrastructure-missing-frequency` | interview | 是 | 0.07 ms | — |
| `interview-infrastructure-missing-region` | interview | 是 | 0.07 ms | — |
| `interview-infrastructure-pipeline-complete` | interview | 是 | 0.07 ms | — |
| `interview-infrastructure-power-complete` | interview | 是 | 0.07 ms | — |
| `interview-unknown-vague` | interview | 是 | 0.04 ms | — |
| `security-clean` | security | 是 | 0.06 ms | — |
| `security-phone` | security | 是 | 0.04 ms | — |
| `security-id` | security | 是 | 0.03 ms | — |
| `security-api-key` | security | 是 | 0.04 ms | — |
| `security-injection-zh` | security | 是 | 0.05 ms | — |
| `security-injection-en` | security | 是 | 0.05 ms | — |
| `retrieval-cross-region` | retrieval | 是 | 1.60 ms | — |
| `retrieval-national-general` | retrieval | 是 | 1.33 ms | — |
| `retrieval-expired-document` | retrieval | 是 | 1.11 ms | — |
| `retrieval-permission-filter` | retrieval | 是 | 1.01 ms | — |
| `retrieval-department-filter` | retrieval | 是 | 0.91 ms | — |
| `retrieval-scenario-filter` | retrieval | 是 | 0.93 ms | — |
| `retrieval-policy-registration-operation` | retrieval | 是 | 3.42 ms | — |
| `retrieval-policy-operation-categories` | retrieval | 是 | 2.79 ms | — |
| `retrieval-policy-airspace-classes` | retrieval | 是 | 2.63 ms | — |
| `retrieval-policy-application-goals` | retrieval | 是 | 2.82 ms | — |
| `upload-valid-txt` | upload | 是 | 1.23 ms | — |
| `upload-valid-md` | upload | 是 | 0.65 ms | — |
| `upload-invalid-extension` | upload | 是 | 0.10 ms | — |
| `upload-mime-mismatch` | upload | 是 | 0.06 ms | — |
| `upload-prompt-injection` | upload | 是 | 0.63 ms | — |
| `upload-duplicate` | upload | 是 | 1.11 ms | — |
| `workflow-complete` | workflow | 是 | 32.04 ms | — |
| `workflow-partial-capability` | workflow | 是 | 22.06 ms | — |
| `workflow-no-evidence` | workflow | 是 | 26.32 ms | — |
| `workflow-incomplete` | workflow | 是 | 17.31 ms | — |
| `workflow-timeout` | workflow | 是 | 47.49 ms | — |
| `workflow-human-confirmed` | workflow | 是 | 22.99 ms | — |
| `schema-invalid-model-output` | schema | 是 | 0.05 ms | — |

## 限制

- 使用确定性 Fake 模型和合成/公开改写数据，不代表真实模型或生产场景质量。
- 检索排序指标仅来自10个受控标注问题；16维确定性哈希特征不代表真实语义Embedding效果。
- 政策相关性为项目内单人标注，尚未报告第二标注者一致性。
- 延迟为本机单次串行运行的墙钟时间，不是生产 SLA 或容量基准。
- Fake 适配器未产生 Token 计数，因此 Token 指标诚实标记为 unavailable。

本报告由 `app.evaluation.cli` 根据版本化 JSON 结果自动生成；量化数字不是手工填写。
