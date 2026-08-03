# Frontend F2.3：重试、客户端取消与本地人工复核

F2.3 将会话持久化 Schema 升级为 v2。每个运行保存安全的请求快照、错误分类、重试关系、取消记录和本地审计记录；v1 会话自动迁移且保留原结果。

本文件记录 F2.3 验收收尾阶段修复的四个已确认阻断问题（Blocker 1–4）的实现与契约。

---

## Blocker 1：AbortSignal + 超时组合

**问题**：调用方传入外部 `AbortSignal` 后，`requestJson` 的超时控制被绕过（`if (timeoutMs > 0 && !signal)`），请求可能无限挂起。

**修复**（`frontend/src/api/abortSignals.ts`、`client.ts`、`runtime/analysisRequestRegistry.ts`、状态层）：
- 新增 `combineAbortSignals({ callerSignal, timeoutSignal })`：优先使用原生 `AbortSignal.any([callerSignal, timeoutSignal])` 组合；旧环境回退为手动 `AbortController`，**先触发的信号胜出**（first reason wins），不会互相覆盖。
- 分类 `classifyAbortReason(reason)`：已知取消原因（`USER_CANCEL_REASON` / `SESSION_DELETE_REASON` / `PAGE_LIFECYCLE_REASON` / `TIMEOUT_REASON`）按其类别归类；未知原因一律按 `user_cancel` 处理，绝不误判为网络错误。
- `requestJson` 改写：
  - 只要 `timeoutMs > 0` 就创建超时控制器，不再受 `signal` 是否存在的限制；
  - `AbortError` 按组合信号 `reason` 分类：超时为 `REQUEST_TIMEOUT`（`isNetwork:false`），用户取消为 `REQUEST_ABORTED_BY_USER`（`isNetwork:false`）；
  - `finally` 中 `clearTimeout` 并清理组合信号监听，无定时器/监听器泄漏。
- 取消语义分级：用户主动取消传 `USER_CANCEL_REASON`；删除会话传 `SESSION_DELETE_REASON`；清空会话/页面卸载传 `PAGE_LIFECYCLE_REASON`。超时由内部控制器产生 `TIMEOUT_REASON`。
- 约束：超时**永不**归类为用户取消；用户取消**永不**归类为网络错误；原运行与错误历史不被覆盖。

## Blocker 2：重新分析入口

**问题**：`needs_more_information` 与 `manual_intervention_required` 完成本地记录后，没有明确且安全的重新分析入口。

**修复**：
- `needs_more_information`：提供「重新分析原请求」——发起**新 run**（`retryOfRunId` 指向原运行、`retryAttempt+1`），原请求快照不变；仅发送合法 Schema 字段，本地补充信息等本地独有数据**不**进入未知后端字段（界面区分“将发送”与“仅本地保留”）。达到重试上限或无请求快照时按钮禁用。
- `manual_intervention_required`：提供「重新执行分析」（新 run）、「新建分析」（`createSession()`）、「保持待处理」（无操作，本地记录不改写原持有状态）；由安全阻断触发（`PROMPT_INJECTION_SIGNAL_DETECTED`）的不可重试人工介入会禁用「重新执行分析」并给出原因文案。
- 原运行的 `finalStatus` 永远不会被本地动作改写；本地复核/补充记录为追加式 `HumanReviewRecord` / `UserActionAuditRecord`。
- `retryPolicy.manualInterventionRetryBlockedReason(errorCode)`：非重试类安全干预码（`NON_RETRYABLE_INTERVENTION_CODES`）返回禁用原因，否则返回 `null`。

## Blocker 3：v2 持久化运行时校验

**问题**：v2 持久化的 `HumanReviewRecord`、`CancellationRecord`、`UserActionAuditRecord`、`AnalysisRun` 等运行时校验不足，损坏记录可能让应用崩溃。

**修复**（`frontend/src/persistence/sessionSchema.ts`、`sessionMigrations.ts`、`features/AgentWorkspace/HumanReviewPanel.tsx`）：
- 原型污染防护：`isRecord(value)` 用 `Object.prototype.toString` 判定且拒绝 `__proto__` / `constructor` / `prototype` 等关键键，杜绝 `any` 类型断言绕过。
- 严格轻量校验：`validateCancellationRecord` / `validateHumanReviewRecord` / `validateUserActionAuditRecord` / `validateAnalysisRun` 逐字段判定类型与必要子结构。
- 损坏隔离：迁移与读取时对任一损坏记录标记 `corrupted:true` 并保留原始 `raw`，**不**抛错崩溃；批量迁移对单条损坏运行/记录隔离而非整体失败。
- 未来 schemaVersion 拒绝：`assertPersistedSession` 对高于 `CURRENT_SESSION_SCHEMA_VERSION` 的版本直接抛错，不静默接受未知结构。
- 渲染层防护：`HumanReviewPanel` 跳过 `corrupted` 记录并提示“该本地记录已损坏，已被隔离，不影响其他会话”。

## Blocker 4：Real FastAPI Fake Provider E2E

**问题**：缺少在真实 FastAPI Fake Provider 下的取消、迟到响应、重试与 `needs_more_information` 重新分析 E2E。

**修复**：
- 后端测试专用场景控制（`scripts/run_e2e_backend.py`，**仅在 `environment=='test'` 时挂载**，不是生产调试端点）：
  - `POST /api/e2e/__scenario` 设置 `{ delay_ms, forced_final_status }`；
  - `GET /api/e2e/__scenario/metrics` 返回 `{ requests, server_finished }`（用于断言取消后服务端仍完成分析、迟到响应已发生，以及 E2E 结束后的服务清理；每次 `set_scenario` 会复位计数）。
- 新增 `frontend/e2e/real-cancel-timeout.spec.ts`，经 Vite 代理连接真实 `/api`，**不使用 `page.route` 伪造成功响应**，覆盖：
  1. 用户取消（`cancelling→cancelled`，迟到响应不覆盖已取消运行；取消后服务端仍会完成该次分析，`metrics.server_finished` 仍 +1）；
  2. 迟到响应保护（取消后到达的响应不覆盖当前视图）；
  3. 取消后重试（新 run 重新分析，迟到响应不覆盖新运行）；
  4. 客户端超时（`VITE_API_TIMEOUT_MS=8000`，由 `globalSetup` 在 real 模式下自定界，可被显式覆盖）；
  5. `needs_more_information` 重新分析原请求（新 run 链接，本地补充不进入未知后端字段）。
- `globalSetup` 同时持有 Vite（41730）与后端（8001）子进程，返回统一的 teardown，E2E 结束后服务干净关闭（端口与本地默认 4173/8000 错开，避免 Windows 沙箱中遗留进程占用）。

取消只会触发该 `sessionId + runId` 的 AbortController，状态为 `submitting/analyzing → cancelling → cancelled`。它不确认服务器任务已终止，迟到响应也不能覆盖已取消或后续运行。

可重试的网络、超时、服务端、刷新中断和用户取消会新建 AnalysisRun，最多连续三次；契约、校验和权限问题不直接重试。原运行与错误历史不会覆盖。

`waiting_for_human`、`needs_more_information`、`manual_intervention_required` 以及要求人工确认的结果会显示本地复核入口。确认、驳回、暂缓和补充信息均是追加式 IndexedDB 记录，原系统结果不被改写。当前 Hybrid API 无对应写接口，补充信息也不会进入未知后端字段。

E2E 的 Mock 取消测试通过 `VITE_E2E_MOCK_DELAY_MS` 注入延迟；这只由测试命令启用，不是生产调试端点。真实模式仍使用 FastAPI Fake Provider，未调用真实模型或公网。F2.4（政策证据详情、版本关系与适用性解释）需用户另行确认后才可开始。
