# F2.4 政策证据接口契约对齐记录

本文件记录 F2.4（政策证据详情、版本关系与适用性解释交互）前端与后端的接口契约，
以及前端侧的诚实性（honesty）不变量。契约真相来源是后端 `app/schemas/policy_evidence.py`
与 `app/api/policy_evidence_routes.py`；前端 DTO 必须对齐后端，不得为迁就前端而修改后端
业务 schema。本任务**未修改任何后端业务 schema**，也未修改政策适用性判定规则、Evidence
Review 阈值或 `SemanticConflictAgent`。

基础契约对齐（DTO ↔ ViewModel 修正、新增政策文档/版本 schema、离线契约检查扩展）已先于
功能开发在提交 `851455a` 完成，本文件是对该契约的集中说明与补充。

---

## 1. 政策证据相关端点（Phase 4A 新增）

真实路径前缀 `/api/policy-evidence/`：

| 方法 | 路径 | 响应 | 说明 |
|---|---|---|---|
| GET | `/api/policy-evidence/policies/{policy_id}/versions` | `PolicyWithVersions` | 取某政策（逻辑身份）的全部版本与关系 |
| GET | `/api/policy-evidence/versions/{version_id}` | `PolicyVersion` | 取单个版本明细 |
| POST | `/api/policy-evidence/versions/{version_id}/applicability` | `PolicyApplicability` | 按 `query_date` + `jurisdiction_id` 评估三维适用性 |

请求体（`POST .../applicability`）：

```json
{ "query_date": "2026-08-04", "jurisdiction_id": "CN" }
```

- 前端 `PolicyApplicabilityRequestDTO` → 仅 `query_date` / `jurisdiction_id` 两个字段，
  不携带任何写回字段；后端无对应写端点。
- 前端 `api/policyEvidence.ts` 提供 `getPolicyVersions` / `getPolicyVersion` /
  `evaluateVersionApplicability`；Mock 模式（`VITE_API_MODE=mock`）由
  `api/mock/policyEvidenceMock.ts` 原生提供上述 fixture（POL-CAAC-URSAR / VER-URSAR-2024 /
  VER-URSAR-2018），**不需要 `page.route` 伪造、不占用后端端口**。

> 离线契约检查 `scripts/check_frontend_api_contract.py` 已扩展，验证这四个政策证据端点存在、
> 声明 400/404、响应含 `PolicyWithVersions` / `PolicyVersion` / `PolicyApplicability` 形状，
> 且 `PolicyApplicability` 的三维字段为 `ApplicabilityStatus` 枚举。

---

## 2. DTO（snake_case）↔ ViewModel（camelCase）适配器

组件**只消费** `*ViewModel` 形状，原始 `DTO` 由 `src/adapters/policyEvidenceAdapter.ts` 归一化：

| 领域 | DTO（`src/types/policyEvidence.ts`、`src/types/policyVersions.ts`） | ViewModel |
|---|---|---|
| 证据引用 | `EvidenceReferenceV2DTO` | `EvidenceReferenceViewModel`（别名 `PolicyEvidenceViewModel`） |
| 适用性 | `PolicyApplicabilityDTO` | `PolicyApplicabilityViewModel` |
| 地区范围 | `JurisdictionScopeDTO` | `JurisdictionScopeViewModel` |
| 复核结论 | `EvidenceReviewResultDTO` / `EvidenceReviewFindingDTO` | `EvidenceReviewResultViewModel` / `EvidenceReviewFindingViewModel` |
| 政策文档 | `PolicyDocumentDTO` | `PolicyDocumentViewModel` |
| 政策版本 | `PolicyVersionDTO` | `PolicyVersionViewModel` |
| 版本关系 | `PolicyVersionRelationDTO` / 版本上的并行 id 列表 | `PolicyVersionRelationViewModel` |

- 版本关系：后端在 `PolicyVersion` 上以并行 id 列表存储（`supersedes_version_ids`、
  `amended_by_version_ids` 等 7 类），适配器 `adaptPolicyVersionRelations` 将其统一展开为
  `PolicyVersionRelationViewModel[]`，并保留 `isCandidate`（未知关系不自动解析）、
  `confirmedByHuman`、`confidence`。
- 每条证据的复核 findings：适配器把分析级 `EvidenceReviewResult.findings` 按 `evidence_id`
  过滤后挂到对应 `EvidenceReferenceViewModel.reviewFindings`，并附带聚合 `reviewResult`。

---

## 3. 关键契约不变量（诚实性）

前端严格遵守以下不变量，违反即视为契约漂移：

1. **适用性三维字段是枚举，不是日期字符串。**
   `PolicyApplicability.date_applicability` / `jurisdiction_applicability` /
   `version_applicability` 均为 `ApplicabilityStatus` 枚举
   （`applicable` / `not_applicable` / `uncertain` / `superseded` / `expired` / `repealed` /
   `future_effective` / `jurisdiction_mismatch` / `missing_metadata`）。前端绝不作为日期解析。
2. **`policy_id` 可为空。** 合成检索结果可能解析不出逻辑政策 id；前端空值安全，不臆造政策。
3. **`jurisdiction_scope` 是结构化对象，不是裸字符串。** 前端
   `normalizeJurisdictionScope` 将对象归一为展示串（如 `CN 31 全国`），Mock 的字符串原样透传。
4. **页码 1-based；`unavailable` 绝不编造页码/章节。**
   `LocatorType` 六值：`page` / `section` / `paragraph` / `character_range` / `file` /
   `unavailable`。`locatorDescription` 在 `unavailable` 时诚实报告“无法定位”，不补一个假页码。
5. **`published` ≠ `effective`。** `PolicyStatus` 八值中仅 `effective`（现行有效）表示正在施行；
   `published` 仅公开未施行。版本时间线对“多个现行/有效版本”给出诚实警告，不默认最新=有效。
6. **置信度永远标注为“规则判断置信度”，不是“法律有效概率”。**
   UI 文案固定为“规则判断置信度：”，并附“基于规则引擎，非法律意见”。
7. **从不展示政策全文**，只展示引用定位（页码/章节）、摘录（最长截 120 字）与来源标注。

> 以上不变量同时被单元测试锁定：`labels.test.ts`（页码/章节诚实、摘录截断不编造页码）、
> `ApplicabilityExplanation.test.tsx`（始终显示理由、规则置信度标签、弃权提示）、
> `EvidenceLocatorSection.test.tsx`（unavailable 诚实提示）。

---

## 4. 错误与状态严格分离

`usePolicyEvidenceDetails` 将加载状态建模为 `idle | loading | success | error`，并映射错误种类：

| 前端错误种类 | 触发 |
|---|---|
| `policy_not_found` | 政策 id 在后端/ Mock 不存在（404） |
| `version_not_found` | 版本 id 不存在（404） |
| `network_error` | 网络失败（`isNetwork:true`） |
| `timeout` | 请求超时（内部控制器，非用户取消） |
| `validation_error` | 响应结构非法 |
| `contract_mismatch` | 响应字段类型与 DTO 不符 |
| `unknown` | 兜底 |

- 同一 key（`policy:{id}` / `version:{id}` / `{versionId}|{queryDate}|{jurisdictionId}`）已
  `success` 或 `loading` 时不再重复请求（缓存守卫在发起请求前读取状态，修复了一处“已缓存仍重取”
  的真实缺陷）。
- 真实模式**绝不静默回退到 Mock**；非 2xx 抛 `ApiClientError`（区分网络/业务），网络失败标
  `isNetwork:true`。

---

## 5. 关系类型枚举

`PolicyVersionRelationType` 九值：`supersedes`（替代）/ `superseded_by`（被替代）/
`amends`（修订）/ `amended_by`（被修订）/ `repeals`（废止）/ `repealed_by`（被废止）/
`implements`（实施）/ `references`（引用）/ `unknown`（待确认）。前端 `RELATION_TYPE_LABELS`
提供中文标签；未知关系显示“待确认关系”而非崩溃。

---

## 6. 后端侧约束（本任务不改动）

- 政策适用性规则、Evidence Review 阈值、语义冲突判定逻辑均属后端业务，F2.4 **未触碰**。
- `SemanticConflictAgent` 与冲突检测规则未改动。
- 后端 `SqlAlchemyPolicyRepository` 读取数据库；E2E 真实模式后端（`scripts/run_e2e_backend.py`）
  仅播种需求仓库，**未播种政策仓库**，因此真实模式政策端点当前会 404。F2.4 的 E2E 采用 Mock
  模式覆盖（不依赖后端政策数据、不使用 `page.route`），符合“不伪造成功响应、不留端口残留”的约束。
- 真实政策专项评测（Phase 4A `real_policy_evaluation_pending`）仍 pending，F2.4 不声称已具备。
