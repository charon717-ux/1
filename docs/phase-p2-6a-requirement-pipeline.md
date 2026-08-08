# P2-6A 对话入口 + 一条龙串联（2026-08-08）

## 目标

把「选场景 + 结构化参数」的工作台入口，换成「**用自然语言聊需求**」：用户输入 1–5 条
自然语言需求（多条用空行分隔），系统一次完成 **单轮抽取 → 自动确认 → 混合冲突分析 →
政策证据 → 报告可导出**，对应产品愿景的「对话式需求工程」。

## 后端：`POST /api/pipeline/run`

- **请求** `RequirementPipelineRequest`（[app/schemas/pipeline.py](../../app/schemas/pipeline.py)）：
  `requirements`（1–5 条，每条 ≤4000 字符，空白拒绝）、`enable_semantic_analysis`（默认
  False，付费门控）、`enable_policy_evidence`（默认 True）、`require_human_confirmation`、
  `data_classification`（默认 `internal_demo`）。
- **流程**（[app/services/requirement_pipeline_service.py](../../app/services/requirement_pipeline_service.py)）：
  1. 每条文本 → `InterviewService.start(..., single_shot=True, max_question_rounds=1)`：
     单轮抽取，不追问；未补字段自动 defer（保留在 `missing_information` 供诚实展示与人工
     跟进）后 `confirm` → `completed` / `ready_for_analysis`；
  2. 收集全部 draft id → `HybridConflictAnalysisService.analyze`：
     - ≥2 条 → 完整跨部门工作流（冲突 + 政策证据，证据在两条及以上才会检索）；
     - 1 条 → 诚实降级为完整性检查，note 注明「仅提交一条需求」。
  3. 响应 `{ pipeline_id, created_at, requirements, draft_ids, sessions, analysis, notes }`：
     嵌入完整访谈会话（前端聊天展示抽取结果）+ 脱敏的 hybrid 分析。
- **与既有接口的关系**：复用访谈 + hybrid 分析服务，无重复逻辑。真实后端下 interview 与
  requirement 仓库共享 `RequirementDraftRecord` 表，所以抽取的 draft id 天然可被
  `analyze-hybrid` 解析。

## 关键设计点

- **`InterviewService.single_shot`**（[app/services/interviews.py](../../app/services/interviews.py)）：
  不走多轮追问；缺省字段 defer 后确认，保证「提取到哪算哪、缺的如实标记」，绝不假装完整。
- **E2E harness 镜像仓库**（[scripts/run_e2e_backend.py](../../scripts/run_e2e_backend.py)）：
  `InMemoryInterviewRepository` 与 seed 需求仓库是两个 dict，抽出的草稿会 404。用
  `_MirroredInterviewRepository` 把每次 draft 写入共享需求仓库，复现 SQL 同表语义。
- **fake 抽取模型标题补动作词**：`normalize_requirement_draft` 用标题推 `action`
  （开展/禁止…），fake 模型的固定标题原来不含动作词 → 完整性工具把 `action` 判为阻塞 →
  一律 `needs_more_information`。已在 [app/interview/fake_model.py](../../app/interview/fake_model.py)
  把三个场景标题改为「开展…」，使 E2E/demo 能出 `completed`（真实 LLM 抽取本就会带动作词）。

## 前端

- [src/api/pipeline.ts](../../frontend/src/api/pipeline.ts)：`runPipeline`（POST + 适配 +
  契约校验）+ `splitRequirementBlocks`（空行切分）。
- [Composer.tsx](../../frontend/src/features/AgentWorkspace/Composer.tsx)：真实后端 Composer
  顶部两个 tab——「联调场景」（保留 `#ws-scenario-select` 与「开始混合冲突分析」，Real E2E
  不破）与「自然语言对话」（`#ws-pipeline-text` + 块数预览 + 「开始一条龙分析」）。
- [AgentWorkspace.tsx](../../frontend/src/features/AgentWorkspace/AgentWorkspace.tsx)：
  `handleSubmit` 新增 `mode === 'pipeline'` 分支，走既有 `startRun/completeRun` 状态机，
  结果用 `adaptAnalysisResponse` 复用全部面板；`requestSnapshot.pipelineSource` 标记使
  一条龙运行**不支持「重新执行」**（端点不同），UI 禁用并提示。
- 报告导出按钮（Word/Excel）直接复用，不新增代码。

## 测试与门禁

- 后端：`tests/unit/test_requirement_pipeline_service.py`（5）+ `tests/integration/test_pipeline_api.py`（4）
  → pytest 573→**582**。
- 前端：`src/api/pipeline.test.ts`（4）+ `src/features/AgentWorkspace/Composer.test.ts`（4）
  → vitest 221→**229**。
- Real E2E：`frontend/e2e/pipeline-real.spec.ts`（真实后端 15/15，含该 spec）。demo 用的两条
  需求文本见该 spec / `docs/demo-script.md`。

## 诚实限制

- 单条需求只出完整性检查与信息缺口，不构成跨部门冲突分析（note 明示）。
- 抽取缺省字段不假装完整：defer + 保留 `missing_information`，分析仍可能返回
  `needs_more_information`（业务降级状态，HTTP 200），这是诚实边界而非错误。
- 语义分析默认关闭，需 `LARA_ALLOW_LIVE_SEMANTIC_ANALYSIS` 授权后才调用付费模型。
