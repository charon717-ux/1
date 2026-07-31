# F2.1 前端 ↔ 真实后端接口契约对齐记录

本文件记录 F1（前端 Mock）假设与 F2 真实后端契约之间的差异，以及对应的前端修正。
所有结论均来自 `scripts/check_frontend_api_contract.py`（读实时 `app.openapi()`）与
`scripts/_probe_hybrid.py`（跑真实 `HybridConflictAnalysisService`，fake provider）的实测结果。

契约边界：**后端契约是真相来源（source of truth）**，前端 DTO 必须对齐后端，不允许为迁就
前端而修改后端业务 schema。本任务未修改任何后端业务 schema。

## 1. 核心状态枚举：`FinalStatus`

| 项 | F1 Mock 假设 | 真实后端 | 修正 |
|---|---|---|---|
| 大小写 | `COMPLETED` / `FAILED` / `WAITING_FOR_HUMAN` …（大写） | `completed` / `failed` / `waiting_for_human` / `needs_more_information` / `manual_intervention_required`（小写，`str` 枚举） | 前端 DTO、ViewModel、UI 全部改为小写；`FINAL_STATUS_VALUES` / `FINAL_STATUS_LABELS` 用小写 |

> 这是最容易导致运行时契约不一致（CONTRACT_MISMATCH）的坑：F1 用大写，真实后端返回小写，
> 直接相等比较会失败。前端现在以 `FINAL_STATUS_VALUES` 集合校验，未知值走兜底 label。

## 2. 关系类型：`RelationType`

- 真实后端在确定性 + 语义层会产出语义枚举值：`semantic_duplicate`、`implicit_dependency`、
  `responsibility_ambiguity`、`potential_policy_conflict`、`no_relation`、`insufficient_information`
  （F1 Mock 仅覆盖 `duplicate` / `spatial_overlap` / `responsibility_ambiguity` 等少量值）。
- 修正：`analysis.ts` 的 `RelationType` 已扩展覆盖全部语义枚举；`RELATION_TYPE_LABELS` 补齐；
  UI 渲染使用 `relationTypeLabel()` 安全兜底（未知枚举显示原始值而非崩溃）。

## 3. 证据值：`evidence_values`

| 项 | F1 Mock | 真实后端 | 修正 |
|---|---|---|---|
| 类型 | `string[]` | `dict[str, object]`（如 `{"action":"operate","object_name_left":"河道",...}`） | DTO 改为 `Record<string, unknown> \| string[] \| null`；Adapter 将对象归一化为 `string[]`（如 `"action: operate"`）；UI `FieldList` 直接渲染 `string[]` |

## 4. 证据评审结论：`findings`

- `RequirementRelation.evidence_review.findings` 与 `HybridConflictAnalysisResponse.policy_evidence_review.findings`
  在真实后端为**对象数组**（`{ code, detail }` 或 `{ code, detail, relates_to_pair }`），F1 Mock 为 `string[]`。
- 修正：DTO 改为 `Array<EvidenceReviewFindingDTO | string>`；Adapter `normalizeFindings` 将对象格式化为
  `"[CODE] detail"` 字符串，保证 UI（如 `PolicyEvidenceView`）无需按对象解析。

## 5. 证据引用：`evidence_refs`

- `CoordinationSuggestion.evidence_refs` / `SemanticConflictDecision.evidence_refs`：F1 Mock 为 `string[]`，
  真实后端为**对象数组**（`EvidenceReferenceV2` 形状）。
- 修正：DTO 改为 `Array<Record<string, unknown>> | string[]`；Adapter 保留原始对象（不在前端层展开，
  避免泄漏未脱敏字段），需要展示 `jurisdiction_scope` 等时走 `policyEvidenceAdapter` 的归一化。

## 6. Token 用量：`token_usage` / `usage`

| 项 | F1 Mock | 真实后端 | 修正 |
|---|---|---|---|
| `ToolRecordDTO.token_usage` | `Record<string, number>` | `TokenUsage` 对象（`prompt_tokens` / `completion_tokens` / `total_tokens` / `call_count` / `model_name` / `est_cost_usd`） | 新增 `TokenUsageDTO`；`trace.ts` 同步更新 |
| `UsageDTO.prompt/completion/total_tokens` | 数字（如 400） | `null`（fake provider 不伪造 token / 费用） | 改为 `number \| null`；UI 用 `?.toLocaleString()` 做 null 安全 |

> 关键不变量：**fake provider 绝不伪造 token 计数或费用**，因此前端必须把 token 字段视为可空。

## 7. 政策证据：`jurisdiction_scope`

- `EvidenceReferenceV2DTO.jurisdiction_scope`：F1 Mock 为字符串（如 `"national"`），真实后端为
  `JurisdictionScope` **对象**（`country_code` / `province_codes` / `city_codes` / …）。
- 修正：DTO 字段类型放宽为 `unknown | null`；`policyEvidenceAdapter.normalizeJurisdictionScope`
  将对象归一化为展示字符串（如 `"national 省:31"`），Mock 的字符串原样透传。

## 8. 请求预算与需求 ID（真实联调前置条件）

| 项 | F1 Mock | 真实后端 | 修正 |
|---|---|---|---|
| `max_llm_calls` / `max_tool_calls` / `max_workflow_steps` | 固定值 8 / 16 / 12（超过服务端上限 3 / 6 / 8 → 真实后端返回 **422**） | 服务端上限 `SERVER_MAX_LLM_CALLS=3` / `6` / `8`；客户端只能缩小，传 `null` 用服务端默认 | 前端真实模式请求统一传 `null`（见 `hybridAnalysisAdapter.adaptAnalysisRequest`） |
| `requirement_ids` | `REQ-2026-001` 等演示 ID（非 UUID） | 后端按 UUID 解析：格式非法 → **400**，未知 UUID → **404** | 真实模式改用 `frontend/src/fixtures/realApiScenarios.ts` 中的稳定 UUID 场景 |

## 9. 错误与状态严格分离

- `error_code` 与 `final_status` 严格区分：`final_status=failed` 时 `error_code` 必填；`completed` 时禁止出现。
- 前端运行时校验（`frontend/src/api/contract.ts`）在以下情况抛 `ContractMismatchError`：
  - 响应不是对象；
  - `final_status` 缺失或不在 `FINAL_STATUS_VALUES`；
  - `requirements` / `relations` / `issues` 等集合类型错误；
  - `trace`（`node_traces` / `agent_trace`）无法安全解析。
- 真实模式**绝不静默回退到 Mock**：非 2xx → `ApiClientError`（区分网络/业务错误）；网络失败 → `isNetwork: true`；
  超时 / `AbortSignal` 支持已加入 `requestJson`。

## 10. 离线契约漂移检查

`scripts/check_frontend_api_contract.py` 读实时 `app.openapi()`，断言：
- 端点存在且声明 400/403/404/422；
- 请求 schema 禁止 `additionalProperties`（无 `api_key` / `provider` 注入），预算上限 = 3/6/8；
- 响应包含全部核心字段，`final_status` 枚举 = 小写 5 值，`usage.*_tokens` 可空。

漂移即非零退出，可作为本地 / CI 质量门。
