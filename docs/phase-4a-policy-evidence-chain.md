# Phase 4A — 政策证据链（Policy Evidence Chain）

> 状态：**engineering_complete_real_policy_evaluation_pending**
> 即：工程实现与 Fake（离线、确定性）评测管线已完成并通过；**真实政策专项评测尚未执行**。
> 本文档的任何"100%"指标均指**评测管线与预期行为的一致性**，不代表真实模型或真实政策语料上的效果。

## 1. 背景

阶段三（Phase 3）已建成混合冲突智能体（确定性规则引擎 + LLM 语义分析 + 语义门控 + 证据审查）。在阶段三的真实评测中，模型**从未**断言 `potential_policy_conflict`，证据审查链路也**只在 Fake 管线中验证过**——即政策证据链在真实模型路径下并未被真正触发。Phase 4A 的目标是把这条"政策证据链"工程建设完整：

- 证据要能**定位回原文**（页码 / 章节 / 段落 / 字符区间），而不是只返回一段文本；
- 政策要有**逻辑身份（PolicyDocument）+ 具体版本（PolicyVersion）**，版本带生效/失效日期、地区、状态、版本关系；
- 检索要能按**地区、有效期、版本状态**过滤，且不伪造任何元数据；
- 证据审查（Evidence Review）要能**确定性地拒绝**错地区、错时间、过期、被替代、被撤销、无页码、无据的证据，并在潜在政策冲突但无适用证据时**强制弃权**；
- 以上全部以**可审计、可复现、不调付费 API** 的方式交付，并把真实政策效果评测明确列为后续事项。

## 2. 阶段三中政策证据链未被真实触发的问题

阶段三的 `EvidenceReference` 只有 `document_id / chunk_id / quoted_summary`，没有：

- 稳定的页码或章节定位（PDF 解析不保留页码）；
- 政策版本维度（现行 / 修订 / 废止、生效日期、地区范围）；
- 确定性的适用性判定（日期 / 地区 / 版本状态）；
- 可注入到混合工作流的"无适用证据即弃权"机制。

真实评测里，Fake 语义智能体按设计弃权（`needs_more_information`），因此政策证据链在真实模型路径上从未被端到端触发。Phase 4A 在**工程与 Fake 集成层面**补完这条链，但**真实模型政策冲突能力仍未被验证**（见第 22、23 节）。

## 3. 页码感知解析架构

- `app/parsers/pdf.py` 的 `PdfDocumentParser` 现在返回带 `pages` 的 `ParsedDocument`，每个页面记录 1‑based 页码与文本；`app/db/models.KnowledgeChunkRecord` 增加 `page_start` / `page_end`（可为 null）。
- 迁移 0007 以**非破坏性** `batch_alter_table` 在已有 `knowledge_chunks` 上加这两列（nullable），不丢弃已有数据。
- 非 PDF（DOCX / HTML / TXT）不保证稳定页码，使用章节 / 段落 / 字符区间定位（见第 4 节）。

## 4. PDF / DOCX / HTML / TXT 定位差异

| 格式 | 定位方式 | 说明 |
|---|---|---|
| PDF | `locator_type=page`，`page_start`/`page_end` 1‑based | 有文本层时保留页码；无文本层（扫描件）返回 `OCR_NOT_AVAILABLE` 并 **defer**，不伪造页码 |
| DOCX / HTML | `section` / `paragraph` / `character_range` | 无稳定页码，使用章节标题 / 段落序号 / 字符偏移 |
| TXT | `character_range` / `file` | 纯文本，使用字符偏移或整文件定位 |
| 任何格式缺失定位 | `locator_type=unavailable` | 明确为"无法定位"，**绝不输出假页码** |

`EvidenceLocator`（`app/schemas/policy_evidence.py`）是稳定指回原文的指针，所有页码 1‑based，0‑based 偏移不被混用；缺失定位时 `locator_type=unavailable`。

## 5. EvidenceLocator

见第 4 节。关键约束（schema 校验）：

- `page` 定位必须提供 `page_start`；`page_end` 可省略（单页规范化为 `page_end == page_start`）；
- `page_end >= page_start`；`character_end >= character_start`；
- `source_document_hash` 必须是 64 位十六进制；`locator_confidence ∈ [0,1]`。

## 6. EvidenceReferenceV2

`EvidenceReferenceV2` 是带页码 / 版本感知的证据引用，由 `build_evidence_reference_v2` 从检索命中（`RetrievalHit` 携带带页码的 chunk）构建：

- `locator`：页码优先，否则 `unavailable`（不伪造）；
- `applicability`：来自解析出的政策版本 + 查询上下文的确定性判定；
- `evidence_support_status`：工具**不**断言支持，由确定性审查决定；默认 `unverifiable`；
- `excerpt`：最长 500 字符（超出截断并加省略号，绝不膨胀为全文）；
- 完整政策文本仍通过 `document_id + locator` 回溯，工具只返回最短支撑片段。

## 7. PolicyDocument

`PolicyDocument`（`policy_documents` 表 / `PolicyDocumentRecord`）表示政策的**逻辑身份**，与单一版本区分：

- `policy_id`（稳定主键）、`policy_family_id`（家族键，不靠标题自动合并）、`title`、`document_number`、`issuing_authorities`、`policy_level`、`jurisdiction_scope`、`source_url`、`media_type`；
- `knowledge_document_id`（UUID，可空）：把政策元数据链接到知识库检索 `document_id`，供生产 `PolicyVersionProvider` 解析；合成 / 回填数据允许为空。

## 8. PolicyVersion

`PolicyVersion`（`policy_versions` 表）表示政策的**一个具体发布版本**：

- `version_id`（稳定主键）、`policy_id`、`version_label`、`publication_date`、`effective_from`、`effective_to`、`status`、`status_as_of`；
- 版本关系 JSON 字段：`supersedes/superseded_by/amends/amended_by/repeals/repealed_by/references`（均为列表，默认为空，**绝不自动伪造关系**）；
- `source_document_hash`、`parser_version`、`extraction_method=deterministic`、`metadata_confidence`、`requires_human_review`、`review_status`；
- 唯一约束：`version_id`（迁移 `uq_policy_version_id`，SQLite 与 PostgreSQL 均创建）。

**硬规则**：`published` 不等同于 `effective`；`effective_from` 仅在有显式依据（"自发布之日起施行"或具体"自…起施行"）时设置，否则保持 `None`；`status=repealed` 必须能追溯到废止文书，否则标 `requires_human_review`。

## 9. PolicyVersionRelation

`PolicyVersionRelation`（`policy_version_relations` 表）表示两个版本间的**有向关系**：`supersedes / superseded_by / amends / amended_by / repeals / repealed_by / implements / references`。强关系（替代 / 废止 / 修订）要求显式来源引用；仅靠标题相似度得到的关系为 `is_candidate` 且默认 `requires_human_review`，`confirmed_by_human` 默认 `False`。

## 10. JurisdictionScope

`JurisdictionScope`（`policy_jurisdiction_scopes` 表）描述版本适用地区：优先标准行政区划编码（`country_code` / `province_codes` / `city_codes` / `district_codes`），无编码时退回 `named_regions` / `organization_scope`。**未知范围必须显式化**——系统不会假定项目自身所在地适用。唯一约束：`scope_key`。

## 11. PolicyApplicabilityService

`app/services/policy_applicability.py` 是**确定性**适用性服务，**不调用任何模型**：

- `query_context_from_jurisdiction_id`：把 `CN` / `CN-BJ` / `CN-BJ-HD` 这类连字符地区 id 解析为累积的省 / 市 / 区编码集合；
- `evaluate_version_applicability`：综合**日期维度**（未来生效 / 已过期 / 未知）、**地区维度**（不匹配 / 未知 / 适用）、**版本状态维度**（废止 / 被替代 / 未知 / 潜在适用）给出 `PolicyApplicability`；
- `select_applicable_version`：若恰有一个适用版本则选中；若多个适用版本，则**全部返回并要求人工复核**（绝不静默选"最新上传=最新有效"）；若无适用版本，返回最强非适用原因。

所有阈值与规则显式可测；未知元数据一律得到 `uncertain`——绝不静默判为 `applicable`。

## 12. 日期、地区和版本判断规则

- **日期**：`effective_from` 与 `effective_to` 均未知 → `uncertain`；查询日期早于 `effective_from` → `future_effective`；晚于 `effective_to` → `expired`；`effective_from` 已知、`effective_to` 未知 → 适用（除非其他维度否定）。
- **地区**：无任何显式范围 → `uncertain`；组织范围仅匹配同组织；国家级（仅 `country_code`）在其国家内适用；与查询地区有省 / 市 / 区 / 命名区域 / 国家重叠 → 适用，否则 `jurisdiction_mismatch`。
- **版本状态**：`repealed` → 拒绝；`superseded` → 拒绝；`unknown` → `uncertain`；`published/effective/amended/expired/draft` 由日期维度决定，除非显式无效。
- 组合：硬否定（地区不匹配 / 废止 / 被替代 / 未来生效 / 过期）优先；不确定性传播；仅当地区与日期均适用才判 `applicable`，置信度 1.0，否则 0.0。

## 13. search_policy_evidence 升级

`app/tools/policy_evidence_tool.py` 复用既有**过滤优先混合检索 + 重排器**（不另建检索系统）。新增能力：

- 注入 `PolicyVersionProvider` 时，对每个命中构建 `EvidenceReferenceV2`，附带确定性适用性判定与显式定位（页码可用时，否则 `unavailable`，绝不伪造）；
- 支持 `version_id`（按版本号过滤）与 `exclude_statuses`（排除生命周期状态如 `expired`）参数；
- 输出 `has_applicable_evidence` 与 `applicability_summary`（各状态计数）；未注入 provider 时保持旧行为，不产出 V2 引用。

## 14. Evidence Review 升级

`app/services/policy_evidence.py` 的 `review_policy_evidence` 确定性审查，拒绝类别（每条作为 finding）：

- `no_page_locator`（定位器 unavailable）
- `wrong_region`（jurisdiction_mismatch）
- `wrong_time`（future_effective）
- `expired` / `superseded` / `repealed`
- `not_applicable` / `missing_metadata` / `uncertain_applicability`
- `unsupported_low_score`（适用但相关性低于 `MIN_SUPPORT_SCORE=0.30`）

当关系类型为 `POTENTIAL_POLICY_CONFLICT` 且**不存在适用 + 被支持的证据**时，设置 `force_abstention=True`——即要求把模型主张降级为弃权。审查**不猜测法律效果**，只对照实际抽取（或显式标记缺失）的元数据分类。

## 15. Hybrid 工作流集成

`app/services/hybrid_conflict_workflow.py` 在证据审查节点接入政策证据工具：当启用 `enable_policy_evidence` 时注册 `SearchPolicyEvidenceTool`，并在 `evidence_review` 节点执行 `review_policy_evidence`。四策略评测（`app/evaluation/policy_evidence/strategies.py`）中的两个 hybrid 策略分别运行"跳过审查"与"启用审查"的完整工作流，验证工具被注册、工作流跑通、审查节点执行。**在 Fake 模式下，语义智能体按设计弃权**，因此 hybrid 策略是**集成冒烟**（integration smoke），仅验证管线接通与节点执行，不代表真实政策判断能力。

## 16. API

`app/api/policy_evidence_routes.py`（全部确定性，不调付费模型，缺失数据返回 404 而非猜测）：

- `POST /api/policy-evidence/search`：复用的升级版 `search_policy_evidence`（DB 支撑的 `PolicyVersionProvider`）；
- `GET /api/policies/{policy_id}/versions`：政策文档与其版本；
- `GET /api/policy-versions/{version_id}`：单个版本；
- `POST /api/policy-versions/{version_id}/applicability`：在查询日期 + 地区下的确定性适用性研判。

## 17. 数据迁移

- 迁移 `0007`：在 `knowledge_chunks` 加 `page_start/page_end`；新建 `policy_documents` / `policy_versions` / `policy_jurisdiction_scopes` / `policy_version_relations` / `evidence_references_v2`；含唯一索引 `uq_policy_version_id`、`uq_jurisdiction_scope_key`（**SQLite 与 PostgreSQL 均创建**，已修正此前仅 PG 创建的缺陷）、各查询索引。
- 迁移 `0008`：在 `policy_documents` 加可空 `knowledge_document_id`（UUID，索引），供生产 provider 解析检索 `document_id`。
- 完整迁移链在 SQLite 上**实际执行**并通过：`0006 → 0008`、`0008 → 0006`（downgrade）、`0006 → 0008`（re-upgrade）；Phase 3 已有数据在往返中保留；新字段默认值为 null / `unknown` / 安全默认，**不伪造**生效日期、失效日期、政策状态、地区范围或版本关系。
- PostgreSQL：DDL 已修正为方言无关（唯一约束两种方言同路径）；本环境**无可用 PostgreSQL 容器**，真实 PG 迁移标记为 **UNAVAILABLE**，未伪称已验证。

## 18. Backfill

`scripts/backfill_policy_evidence_metadata.py` + `app/services/policy_backfill.py`：

- 默认 **dry-run / Fake**，绝不触碰数据库或调用付费 API（`write_db` / 非 fake provider 均被拒绝）；
- 写入（或在报告中记录）文档哈希、`parser_version`、定位器与可确定元数据；`unknown` 保持 `unknown`；**不覆盖** `human_confirmed` / `rejected` 字段；
- **幂等**：相同内容重跑得到稳定 `version_id`（由内容哈希派生），不重建版本、不重建关系；
- `--resume`：从中断点恢复，已完成文档不重复处理，失败文档可继续重试；
- **单文档失败隔离**：一个损坏文件被记入报告（ERROR），不终止整批；
- **人工字段保护**：`human_confirmed` 与 `rejected` 均不被自动抽取覆盖 / 重新激活；
- **扫描 PDF**：不批量 OCR，标记 `OCR_NOT_AVAILABLE` 并 `deferred`，不伪造页码。

生成的 `policy-metadata-backfill-report.json` 包含：总文档数、成功数、失败数、deferred 数、PDF 数、页码保留数、扫描 PDF 数、needs_review 数，以及（基于已处理覆盖的）元数据 / 日期 / 地区 / 状态完整率。需特别强调：这些"完整率"是**回填处理覆盖率**（已成功产出确定性元数据的文档占比），**不等于真实政策元数据完整度**——真实地区 / 状态完整率当前为 0（unknown 不伪造）。`policy-metadata-review-queue.json` 列出需人工复核的条目。

## 19. dev / holdout 专项数据集

- `data/eval/policy_evidence_dev_v1.json`：**30 例**（开发调优）；
- `data/eval/policy_evidence_holdout_v1.json`：**44 例**（冻结 holdout）；
- `data/eval/policy_evidence_holdout_v1.sha256`：冻结 SHA-256 锁文件，值为 `6467ca2ead8d3117d98d0c9a18e802adfc1215cb9accf0ebb879b0a28e6392ca`；
- 覆盖全部 **24 种**信任链案例类型（正向适用、各拒绝类别、检索-only、过滤变体、hybrid 集成）；
- 数据卫生：无跨案例重复语料、无模板复制场景、dev/holdout 无 ID 冲突、无文本重复、无"部门换名"模板；
- generator（`scripts/generate_policy_evidence_dataset.py`）完全确定性，重跑得到**字节一致**文件；
- 篡改 holdout（保持 JSON 合法但内容变化）会使 runner 的冻结校验失败并返回 **exit code 2**。

## 20. 四策略 Runner

`app/evaluation/policy_evidence/runner.py` + `strategies.py` 实现四策略评测：

1. `retrieval_without_applicability`：不带版本 provider 跑检索（隔离检索层）；
2. `retrieval_with_applicability`：带版本 provider，产出页码 / 版本感知 V2 引用与确定性适用性；
3. `hybrid_without_evidence_review`：完整 hybrid 工作流但跳过审查节点；
4. `hybrid_full_evidence_review`：完整 hybrid 工作流且启用审查节点。

Runner 安全属性：仅支持 `fake` provider（离线、确定性、零成本、零密钥）；冻结 holdout 的 SHA-256 校验；每（案例 × 策略）隔离，异常记失败不中断；`--resume` 支持。Fake 四策略在 dev 30/30、holdout 44/44 上**0 失败**运行（见第 21 节）。

## 21. Fake 评测结果

Fake（离线、确定性）四策略评测在 dev（30 例）与 holdout（44 例）上全部 **0 失败**运行。报告 `honesty_status = engineering_complete_real_policy_evaluation_pending`。

**100% 指标的真实含义（务必正确解读）**：

- 这里的"100% / 全绿"指**评测管线与预期行为的一致性**——即确定性适用性服务、证据审查、检索过滤、定位器构建按设计工作；
- 它**不代表**真实模型的政策检索准确率、真实适用性判断准确率，也**不代表** Evidence Review 已在真实模型中证明有效；
- 所有 Fake 案例的预期结果都是**针对确定性代码路径**预先写定的，因此全绿是工程正确性信号，不是政策领域效果信号。

## 22. 100% 指标的正确含义（重申）

- Fake 100% = 评测管线与预期一致（engineering consistency）。
- 不代表真实模型效果，不代表真实政策语料泛化。
- 当前 `honesty_status` 保持：`engineering_complete_real_policy_evaluation_pending`。

## 23. 真实评测 pending 状态

- 真实政策专项评测**未完成**（状态：pending / unavailable）；
- 调用次数：0；Token：null；成本：null；
- 未验证真实模型政策冲突能力；
- 未验证真实政策语料泛化；
- Hybrid 当前全部返回 `needs_more_information`（Fake 语义智能体按设计弃权）；
- 只有真实政策专项评测完成后，状态才能从 `engineering_complete_real_policy_evaluation_pending` 升级为 `real_evaluation_complete`，**绝不等同于后者**。

## 24. OCR 边界

- 扫描型 / 无文本层 PDF：**不批量 OCR**；
- 解析阶段返回 `OCR_NOT_AVAILABLE`，backfill 标记 `deferred`；
- 不伪造页码、不猜测正文；
- 真实 OCR 属于后续事项，不在此阶段声称具备。

## 25. unknown 与 needs_review

- 任何未知字段保持 `None` 或显式 `*_unknown` 枚举，**绝不猜测**；
- `unknown` 地区 / 日期 / 状态一律导向 `uncertain` 与 `requires_human_review`；
- `needs_review`（含 `auto_extracted` 初始态、deferred、人工确认待办）进入人工复核队列，不自动放行。

## 26. 法律意见和行政审批边界

- 本系统**不是法律意见引擎**，也不替代行政审批；
- 适用性判定是确定性元数据比对，不是法律效力裁决；
- 所有"适用 / 拒绝"结论均需人工复核确认后才可用于任何正式用途；
- 输出仅供辅助分析，不构成真实空域判断、飞行审批、安全保证或政府正式决策。

## 27. 已知限制

- 真实政策专项评测未完成；
- Fake Hybrid 仅为集成冒烟，不代表真实政策判断；
- OCR 未全面实现；
- `unknown` 元数据需要人工复核；
- 不构成法律意见，不替代行政审批；
- 确定性适用性规则覆盖常见情形，复杂层级 / 例外条款仍需人工判断；
- PostgreSQL 完整迁移与查询计划未在本环境实测（容器不可用）。

## 28. 前端所需 API 字段

前端接入政策证据链时，可消费以下 API 字段（均来自上述端点，确定性返回）：

- `search`：`policy_evidence[]`（含 `locator`、`applicability.status`、`applicability.reasons`、`policy_status`、`evidence_support_status`）、`has_applicable_evidence`、`applicability_summary`、`status`、`has_sufficient_evidence`；
- `GET versions`：`PolicyWithVersions`（policy + versions 列表，含 `effective_from/to`、`status`、`jurisdiction_scope`、版本关系 JSON）；
- `POST applicability`：`PolicyApplicability`（status + 三维适用性 + reasons + confidence + requires_human_review）。

前端应**明确展示** `requires_human_review` 与 `uncertain` 状态，并对 `locator_type=unavailable` 的证据标注"无法定位"，不得把 Fake/合成数据呈现为已确权政策结论。

## 29. Phase 4B 入口条件

Phase 4B（"LLM 语义精确率、Gate 和 implicit_dependency 优化"）**尚未开始**。进入 Phase 4B 的前提至少包括：

- Phase 4A 工程与 Fake 评测完成并封存（本阶段目标）；
- 前端正式开发可在 Phase 4A 封存后启动（属于独立工作流，不阻塞 4B）；
- OCR 与真实政策评测属于**后续事项**，可独立于或与 4B 并行规划；
- Phase 4B 不依赖"真实政策效果已验证"——但真实政策专项评测是整体可信度的独立前置，应另行安排。

---

**诚实状态重申**：本阶段交付的是完整、可审计、可复现的**政策证据链工程**与**离线 Fake 评测管线**。所有"通过 / 100%"指标均为工程一致性指标。真实模型政策冲突能力、真实政策语料泛化、法律效力裁决、行政审批替代——均**未验证**，列为后续事项。
