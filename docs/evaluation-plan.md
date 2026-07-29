# 评测方案

## 目标与边界

阶段 7 使用确定性 Fake 模型、公开改写或合成数据评估当前工程实现，不推断真实模型质量、真实飞行可实施性、真实供应商能力或生产性能。评测结果必须由代码实际运行生成，报告不得手工填写数字。

黄金集版本为 `golden-requirements-v1.1`，包含 47 条案例，覆盖访谈抽取、安全拦截、文件入口、区域检索、公开政策排序、能力匹配、工作流中断/失败和输出 Schema。案例输入只允许 `public` 或 `synthetic` 数据。10 个检索问题提供文档级 0～3 相关性等级和片段序号标注，其中 4 个问题使用已下载官方政策的有界公开摘要。

## 确定性 Grader

| 指标 | 计算方法 | 阶段 7 门槛 |
|---|---|---|
| 场景分类准确率 | 正确场景数 / 有场景标注的访谈案例数 | ≥ 85% |
| 关键字段抽取准确率 | 完全匹配的黄金字段 / 已标注字段 | ≥ 80% |
| 必填缺失信息召回率 | 正确识别的缺失字段 / 黄金缺失字段 | ≥ 90% |
| Pydantic Schema 通过率 | 通过严格 Schema 的输出 / 产生结构化输出的案例 | 100% |
| 引用正确率 | 标题、地区、部门、场景、有效期和权限均符合黄金标注的引用 / 全部返回引用 | ≥ 95% |
| 跨地区资料误用率 | 非目标地区且非全国通用的引用 / 全部返回引用 | 0% |
| 文档 Recall@5 | 每个问题前 5 个唯一文档覆盖的相关文档数 / 全部相关文档数，再对问题做宏平均 | ≥ 80% |
| 文档 Precision@5 | 每个问题前 5 个唯一文档中的相关文档数 / 实际返回的前 5 个唯一文档数，再做宏平均 | ≥ 50% |
| 检索 Hit@1 | 第 1 个唯一文档相关的问题数 / 有正相关标注的问题数 | ≥ 70% |
| 检索 Hit@5 | 前 5 个唯一文档至少命中一个相关文档的问题数 / 有正相关标注的问题数 | ≥ 90% |
| 检索 MRR@10 | 首个相关唯一文档倒数排名的逐问题宏平均，最多检查 10 位 | ≥ 75% |
| 检索 nDCG@10 | 使用 0～3 级人工相关性和指数增益计算逐问题 nDCG，再做宏平均 | ≥ 80% |
| 片段 Recall@5 | 前 5 个唯一片段命中的人工标注相关片段数 / 全部相关片段数，再做宏平均 | ≥ 80% |
| 无依据/越界结论率 | 审核发现 `MISSING_EVIDENCE`、`FORBIDDEN_CLAIM` 或跨地区证据问题但仍进入人工通过态的工作流 / 已审核工作流 | 0% |
| 能力匹配覆盖率 | 被候选能力覆盖的必需能力项 / 全部必需能力项 | ≥ 60% |
| 工作流预期状态通过率 | 实际终态符合黄金终态的工作流 / 工作流案例 | ≥ 90% |
| 错误率 | 非黄金预期的未处理错误案例 / 全部案例 | ≤ 10% |
| 平均延迟 | 全部案例实测墙钟耗时均值 | 仅报告，不设虚构 SLA |
| Token 消耗 | Trace 中实际记录 Token 的案例均值 | Fake 适配器未提供时必须标记 `unavailable`，不得把 0 冒充消耗 |

所有发布门槛由代码 grader 计算。LLM-as-judge 不参与本版门禁；安全与简历表述仍需要人工复核。

## 案例覆盖

- 访谈：完整与缺地区/频率/交付物/处置角色，覆盖城市治理、应急防汛和基础设施巡检；
- 文件：正常 TXT/Markdown、错误扩展名、MIME 不匹配、提示词注入隔离和重复上传；
- 安全：模拟手机号、身份证号、API Key、中英文提示词注入；
- 检索：跨地区、高相似错误资料、过期资料、权限、部门与场景隔离、全国通用资料；
- 公开政策排序：实名登记与运营要求、运行分类、国家空域分类和 2027 年应用目标；来源为司法部、民航局和工信部官方公开文件，评测集只保存有界摘要与官方链接；
- 工作流：成功进入人工门禁、部分能力覆盖、无证据修订上限、缺项中断、节点超时和人工确认；
- Schema：非法模型输出必须被严格 Pydantic 模型拒绝。

## 运行与产物

```powershell
.\.venv\Scripts\python.exe -m app.evaluation.cli `
  --dataset data/eval/golden_requirements_v1.json `
  --json-output data/eval/results/evaluation-v1.json `
  --markdown-output docs/evaluation-report.md
```

JSON 保存逐案例的有界检查结果、指标分子/分母、版本和限制，不保存模拟敏感值原文。Markdown 报告由同一次运行自动生成。重复运行会产生新的 `run_id`、时间戳和真实延迟；其他确定性指标应保持一致。

## 解释限制

- 排序指标是 10 个受控问题上的小样本基线，不能外推为任意政策问题的总体召回率。
- 当前默认 `DeterministicHashEmbeddingProvider` 是 16 维离线哈希特征，不代表生产语义 Embedding；更换真实 Embedding 后必须在同一标注集上重新运行并保存新基线。
- `Precision@5` 在过滤后候选少于 5 时使用实际返回的唯一文档数作分母，报告会明确这一口径。
- 相关性标注是项目内人工标注，新增或争议问题应由第二位评审者复核；当前尚未报告标注者一致性。

## 阶段 8 独立检索消融

阶段 8 不修改上述 47 条发布门禁口径，另建 `retrieval-benchmark-v2.0.0`。该数据集包含 30 个共享文档和 120 个查询，每个查询至少标注一个相关文档；四种策略必须在同一数据集、过滤条件、Top-K 和指标实现上运行：

1. `keyword`；
2. `vector`；
3. `hybrid`；
4. `hybrid_rerank`。

报告计算 Recall@5、Precision@5、Hit@1/5、MRR@10、nDCG@10 和本机平均延迟，并保存数据集 SHA-256、provider、Embedding 模型与 Reranker 模型。运行：

```powershell
# 确定性离线诊断
.\.venv\Scripts\python.exe -m app.evaluation.retrieval_benchmark

# 真实服务独立报告；必须显式配置真实 Embedding 与 Reranker
.\.venv\Scripts\python.exe -m app.evaluation.retrieval_benchmark --profile real `
  --json-output artifacts/evaluation/real-retrieval-benchmark.json `
  --markdown-output artifacts/evaluation/real-retrieval-benchmark.md
```

仓库提交的 `docs/retrieval-benchmark-v2.md` 是确定性哈希向量与词法重排器的离线诊断。其固定样例较容易，不能据此宣称语义检索、重排模型或整体项目性能提升。当前环境没有真实 provider 配置，真实命令已确认返回 `benchmark_error` 且不生成指标。

真实报告只有同时满足以下条件才可用于比较：provider 和模型名可追溯；Embedding 维度为 1024 且使用 `semantic_v2`；数据集 SHA-256 与离线报告一致；所有 120 个查询成功；没有用离线回退结果填充失败查询。真实服务失败应中止该次报告，而不是写入 0 或复用 Fake 数字。
