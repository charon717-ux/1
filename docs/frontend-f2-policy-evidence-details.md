# Frontend F2.4：政策证据详情、版本关系与适用性解释交互

F2.4 在「智能体工作台 → 政策证据」标签页内，构建政策证据的详情抽屉、版本关系时间线、
三维适用性解释、证据支持/复核结论，以及「系统结果 vs 本地人工复核」的分层展示。所有数据来自
Phase 4A 已建成的政策证据链（页码/版本感知），前端**只读消费**后端 `ViewModel`，不修改任何后端
业务规则。

本文件为 F2.4 的功能说明、诚实性约束、测试与验收收尾记录。

---

## 1. 严格边界（禁止项，全程遵守）

F2.4 严格限定为「前端展示与本地分层」，不触碰任何后端业务判定：

- 不修改政策适用性规则（`app/services/policy_applicability.py`）。
- 不修改 Evidence Review 阈值（`app/services/policy_evidence.py`）。
- 不修改 `SemanticConflictAgent` 与冲突检测规则。
- 不进入 Phase 4B（LLM 语义精确率 / Gate / implicit_dependency 优化）。
- 不做法律效力自动判定；置信度只标注「规则判断置信度」，绝不标注「法律有效概率」。
- 不自动选取「正确」的冲突版本；多个版本并列时给出诚实提示，由人工确认。
- 不以「上传时间」或「最新版本」作为生效/有效的默认依据（`published` ≠ `effective`；
  时间线对多个现行/有效版本给出「请勿默认最新上传即最新有效」警告）。
- 绝不编造页码 / 章节 / 文档号；`unavailable` 定位如实报告「无法定位」。
- 不展示政策全文，只展示引用定位、摘录（最长截 120 字）与来源标注。
- 不提供法律意见、不替代行政审批、不触发推送。
- 不进入 F2.5；所有提交仅本地逻辑提交，**不 push**。

> 以上边界同时被单元测试与 E2E 锁定（见第 5、6 节）。

---

## 2. 已交付的前端能力（对应规格 Sections 5–16）

### 2.1 领域模型与适配器（基础提交 `851455a` 已对齐）
- `types/policyEvidence.ts`：`EvidenceReferenceViewModel` / `PolicyApplicabilityViewModel` /
  `JurisdictionScopeViewModel` / `EvidenceReviewResultViewModel` / `EvidenceReviewFindingViewModel` /
  `PolicyEvidenceGroupViewModel`，以及 `PolicyStatus`(8) / `LocatorType`(6) / `ApplicabilityStatus`(9) /
  `EvidenceSupportStatus`(6) 枚举。
- `types/policyVersions.ts`：`PolicyDocumentViewModel` / `PolicyVersionViewModel` /
  `PolicyVersionRelationViewModel`，以及 `PolicyVersionRelationType`(9)。
- `api/policyEvidence.ts` + `adapters/policyEvidenceAdapter.ts`：DTO(snake_case) → ViewModel(camelCase)；
  版本关系从并行 id 列表展开为 `PolicyVersionRelationViewModel[]`，保留 `isCandidate`（未知关系不自动解析）。

### 2.2 证据详情抽屉（`PolicyEvidenceDrawer.tsx`）
- `role="dialog"` + `aria-modal="true"` + `aria-labelledby`（无障碍契约）。
- 打开时焦点移至关闭按钮，关闭后焦点归还触发元素；支持 Esc 关闭与 Tab 焦点陷阱。
- 内部分区：政策身份、证据定位、摘录、适用性解释（证据自带判定）、证据支持与复核结论、
  版本关系与适用性、本地人工复核。

### 2.3 版本时间线与关系（`PolicyVersionTimeline.tsx` / `PolicyVersionRelationList.tsx`）
- 按 `effectiveFrom` 排序的纵向时间线；窄屏降级为堆叠列表（CSS）。
- 诚实警告（`role="alert"`）：多个现行/有效版本、关系指向列表外版本、高置信度无证据关系。
- 关系以「替代 / 修订 / 废止 / 实施 / 引用 / 待确认」中文标签展示，未知关系显示「待确认关系」。

### 2.4 适用性解释（`ApplicabilityExplanation.tsx`）
- 综合状态 + 三维（日期 / 地区 / 版本）分别展示，始终显示判定理由。
- 置信度固定标注「规则判断置信度：」，并附「基于规则引擎，非法律意见」。
- 当规则要求弃权（无适用且支持的必要证据）时显示弃权提示。

### 2.5 证据支持与复核结论（`EvidenceReviewFindings.tsx`）
- 支持状态标签（支持 / 部分支持 / 不支持 / 相矛盾 / 无法核实 / 不适用）。
- 相矛盾时显示「系统未自动判定哪条正确」。
- `force_abstention`（模型结论需降级为弃权）时给出明确提示；findings 列表逐项展示。

### 2.6 多证据分组（`PolicyEvidenceDetailView.tsx` / `PolicyEvidenceCard.tsx` / `grouping.ts`）
- 按逻辑政策身份 → 版本 → 证据引用三级分组；缺失 `policy_id` 时回退 `doc:` / `title:` 键。
- 分组不改变任何系统判定（verdicts 原样透传）。
- 基础卡片展示标题、状态、定位、支持/适用徽标，并提供「查看证据详情」入口。

### 2.7 本地人工复核分层（`LocalEvidenceReviewPanel.tsx`，复用 F2.3）
- 复用 F2.3 的 `HumanReviewRecord`（`reviewType` 含 `evidence_review` / `relation_review`、
  `relatedEvidenceIds` / `relatedRelationIds`、`persistenceScope:'local_browser'`、
  `backendWriteStatus:'not_supported'`）。
- 确认 / 驳回 / 暂缓 / 补充信息均为追加式 IndexedDB 记录，**原系统结果不被改写**。
- 当前 Hybrid API 无对应写端点，补充信息不进入未知后端字段；明确展示「本地复核记录，尚未写回后端。」

### 2.8 加载 / 缓存 / 错误（`usePolicyEvidenceDetails.ts`）
- 加载状态建模为 `idle | loading | success | error`，错误种类映射：
  `policy_not_found` / `version_not_found` / `network_error` / `timeout` / `validation_error` /
  `contract_mismatch` / `unknown`。
- 缓存守卫在**发起请求前**读取状态，已 `success` / `loading` 的 key 不再重复请求
  （修复了一处「已缓存仍重取」的真实缺陷）。
- 适用性以 `{versionId}|{queryDate}|{jurisdictionId}` 为键缓存。

### 2.9 会话持久化（IndexedDB）
- 本地复核记录随会话/运行落入 IndexedDB（`AnalysisSessionContext` + `InMemorySessionRepository`），
  刷新后可恢复（E2E 已覆盖：刷新后「本地审核历史」仍在）。

### 2.10 无障碍与响应式
- 抽屉为模态对话框，焦点管理与 Esc 关闭；时间线窄屏堆叠；文案对比度满足基本可读。

---

## 3. 与规格禁止项的对应验证

| 禁止项 | 前端实现保证 |
|---|---|
| 编造页码/章节 | `locatorDescription` 在 `unavailable` 时如实报告；`buildCitation` 只用真实定位，摘录截 120 字不补页码 |
| 最新=有效 | 时间线对多有效版本给「请勿默认最新上传即最新有效」警告；`published` ≠ `effective` 标签区分 |
| 自动选正确版本 | 多版本并列仅提示，不自动选中「正确」版本 |
| 法律效力判定 | 置信度仅「规则判断置信度」，附「非法律意见」 |
| 写回后端 | 本地复核 `backendWriteStatus:'not_supported'`，UI 明示未写回 |
| 展示全文 | 仅定位 + 摘录（≤120 字）+ 来源 |

---

## 4. 测试（规格 Section 17）

- **单元/组件测试 86 项**（远超要求的 41 项），分布在 15 个测试文件，覆盖：
  - 标签与分组（`labels.test.ts` 16 / `grouping.test.ts` 7）
  - 状态徽标（`PolicyStatusBadge` 3 / `EvidenceSupportBadge` 3）
  - 分区展示（`EvidenceLocatorSection` 3 / `EvidenceExcerptSection` 3 / `PolicyIdentitySection` 4）
  - 适用性解释（`ApplicabilityExplanation` 6）、复核结论（`EvidenceReviewFindings` 5）
  - 版本关系与时间线（`PolicyVersionRelationList` 4 / `PolicyVersionTimeline` 6）
  - 卡片与详情（`PolicyEvidenceCard` 5 / `PolicyEvidenceDrawer` 7）
  - 加载/缓存/错误（`usePolicyEvidenceDetails` 10）、本地复核（`LocalEvidenceReviewPanel` 4）
- 重点锁定诚实性：unavailable 不编造页码、摘录截断不补页码、规则置信度标签、弃权提示、
  相矛盾不自动选边、多版本警告、本地复核不写回。

## 5. 端到端测试（规格 Section 18）

- **F2.4 Mock E2E 4 项**（`e2e/policy-evidence.spec.ts`，`--project=mock`）：
  1. 列出政策证据并打开无障碍详情抽屉（模态、`aria-modal`、Esc 关闭、页码定位、复制引用）；
  2. 版本时间线 + 多版本人工复核警告；
  3. 三维适用性评估 + 规则置信度标签；
  4. 本地人工复核记录（不写回、刷新后 IndexedDB 持久化）。
- 采用前端 **Mock 模式**（`VITE_API_MODE=mock`），由 `api/mock/policyEvidenceMock.ts` 原生提供
  fixture，**不使用 `page.route` 伪造、不占用后端端口**（符合「不伪造成功响应、不留端口残留」约束）。
- **F2.4 Real E2E 7 项**（`e2e/policy-evidence-real.spec.ts`，`--project=real`，经 Vite 代理连真实
  FastAPI，**不使用 `page.route` 伪造、不留端口残留**）：E2E 后端（`scripts/run_e2e_backend.py`，
  `environment=='test'`）现已**播种政策仓库**——`InMemoryPolicyRepository` 覆盖 `get_policy_repository`
  （仅 test 环境挂载，生产启动路径不触及）——提供 1 份政策（`POL-CAAC-URSAR-E2E` / CCAR-92）+ 2 个版本
  （2024 现行有效、2018 已被替代）+ 候选关系（REFERENCES，待确认）+ 3 条证据引用（page 第 12 页 /
  unavailable 缺定位 / missing 指向不存在政策）。覆盖：A 真实标题/文号/版本/页码/摘录 + 后端
  `policy_endpoint_hits` 指标证明政策接口被真实调用；B 两版本状态正确 + 候选「待确认」；C 发布日与施行日
  区分、不把「已发布」当「现行有效」；D 三维适用性 + 规则置信度标签、改地区触发第二次真实请求（无陈旧缓存）；
  E honest unavailable 定位（不编造页码）+ 引用提示；F 不存在政策真实 404 → 安全错误 + 基础卡片完好
  （白屏防护）；G 本地复核仅浏览器、刷新后 IndexedDB 持久化、绝无写回、原始系统判定不变。
- 真实模式 `hybrid-real` / `real-cancel-timeout`（F2.3）仍全绿，确认 F2.4 改动未引入回归。

---

## 6. 质量门（规格 Section 20，本地全绿，未 push）

后端（Python 3.12 venv）：
- `pytest`：**556 passed**（coverage **85.76%** ≥ 80% required）
- `ruff check .`：All checks passed
- `ruff format --check .`：225 files already formatted
- `mypy app`：Success，145 source files no issues（strict）
- 离线前后端契约检查：`scripts/check_frontend_api_contract.py` → OK，无漂移
- 密钥扫描 `scripts/scan_secrets.py`：high=0 / medium=0 / total=0

前端：
- `eslint .`：无错误
- `vitest run`：**212 passed**（28 files，含 F2.4 86 项 policy 测试）
- `npm run build`（`tsc -b && vite build`）：green
- Mock E2E：**13 passed**（含 F2.4 policy-evidence 4 项）
- Real E2E：**14 passed**（F2.3 真实 FastAPI Fake Provider 7 项 + F2.4 真实政策 API 7 项 A–G；均经 Vite 代理连真实 FastAPI，不使用 `page.route` 伪造、不留端口残留）

约束遵守：仅本地逻辑提交、未 push；未调用真实模型或公网；未使用真实密钥；未进入 F2.5 / Phase 4B；
本地复核仅落 IndexedDB，不写回后端。

---

## 7. 逻辑提交（规格 Section 21，6 个，不 push）

1. `feat(frontend): F2.4 policy-evidence 标签/分组/状态徽标/定位/摘录/身份分区`
2. `feat(frontend): F2.4 证据详情抽屉、版本时间线/关系、适用性解释、复核结论、本地复核面板`
3. `feat(frontend): F2.4 分组卡片/详情视图、标签页接入、样式与会话本地复核支持`
4. `test(frontend): F2.4 单元/组件测试（86 项）+ 修复详情 hook 缓存守卫`
5. `test(frontend): F2.4 Mock E2E + Playwright 配置 + 诚实 Mock fixture（页码/多版本）`
6. `docs(frontend): F2.4 政策证据详情与契约说明、PROJECT_PLAN 验收关闭`

---

## 8. 验收状态（规格 Section 22 / 23）

**Frontend F2.4 验收状态（2026-08-04）：CLOSED。** 全部质量门通过后标记关闭；未进入 F2.5、未进入
Phase 4B；仅本地逻辑提交、未 push。F2.4 现已补齐**真实 FastAPI 测试后端**下的政策 API 端到端验证
（A–G 七项，E2E 后端在 `environment=='test'` 下播种内存政策仓库），此前仅以 Mock 覆盖；F2.3 真实
后端 E2E 仍全绿，确认无回归。真实政策专项评测（Phase 4A `real_policy_evaluation_pending`）仍 pending，
F2.4 不声称已具备法律效力裁决或行政审批替代能力。
