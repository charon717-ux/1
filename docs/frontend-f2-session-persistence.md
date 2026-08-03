# Frontend F2.2：本地分析会话与页面恢复

## 范围

本功能只在浏览器本地保存 Hybrid 冲突分析的展示状态，不新增后端会话表、云同步、登录、多设备同步、WebSocket/SSE 或后台任务。默认 Provider 仍为 Fake；本功能不调用真实模型或付费 API。

## 会话模型

`AnalysisSession` 是独立于 React 组件的版本化领域对象，包含 UUID `sessionId`、标题、创建/更新时间、数据来源、已脱敏的消息、`AnalysisViewModel`、运行记录和当前结果 Tab。`AnalysisRun` 使用独立 `runId`，状态可为 `submitting`、`analyzing`、完成终态、`failed` 或 `interrupted`。数据来源严格标记为“模拟数据”或“真实接口·Fake 后端”。

## 持久化与迁移

- IndexedDB 数据库：`low-altitude-analysis-sessions`
- Object Store：`sessions`，主键为 `sessionId`
- 当前 schema：v1；迁移入口为 `migratePersistedSession`
- 页面只依赖 `AnalysisSessionRepository`；测试使用 `InMemorySessionRepository`，浏览器使用 `IndexedDbSessionRepository`。

未来版本或关键字段缺失的数据会被拒绝为损坏会话，不能伪装为有效分析，也不会阻断其他会话加载。侧栏会保留“该会话数据无法恢复”的最小可删除条目。当前版本对 `submitting` 和 `analyzing` 运行记录进行一次安全迁移：标为 `interrupted`，提示可重新提交，不会自动重试。

## 自动保存、保留与恢复

会话消息、运行开始/结束/失败、结果、标题和选中 Tab 都会更新本地记录；关键节点立即写入，普通 UI 更新以 350ms debounce 保存。保存失败不会影响当前内存会话，也不会重新发送 Hybrid 请求；配额错误显示“本地存储空间不足”。默认最多保留 30 个会话、每会话最多 20 次运行，清理时跳过当前会话和待人工确认会话。

刷新或重新打开浏览器会恢复完成、信息不足、待人工确认、失败等已终态。同步 Hybrid 请求在刷新/关闭后不能继续，运行记录会诚实显示为中断；没有自动重试、取消控制或后台继续执行。

## 路由、会话列表与异步保护

工作台支持 `/agent` 和 `/agent/:sessionId`。新建、选择与浏览器前进/后退都会同步 URL；不存在的 ID 会创建一个新的空会话而不会出现白页。侧栏提供新建、重命名、删除与二次确认的清空历史；删除当前会话后切换到最近的剩余会话。

所有异步分析结果同时以 `sessionId` 与 `runId` 校验。切到另一会话、同一会话新开运行，或删除会话后到达的旧响应都会被丢弃，不能覆盖当前页面或复活已删数据。

## 本地数据安全

允许保存用户输入、结构化展示模型、Trace 摘要、证据展示字段和安全摘要错误码。禁止保存 API Key、Authorization Header、Cookie、System Prompt、模型隐藏推理、完整异常堆栈、完整政策正文、原始后端响应和真实 Provider 凭据。数据仅保存在当前浏览器；不支持云同步或多设备同步。

## 验证

Vitest 覆盖内存仓储往返、删除/清空、未来 schema 拒绝与运行中断迁移。Playwright 覆盖 Mock 完成分析后的真实 IndexedDB 刷新恢复，以及持久化 `analyzing` 运行恢复为 `interrupted`；真实后端联调仍使用 F2.1 的 FastAPI Fake Provider 流程，不通过 `page.route` 伪造 Hybrid 响应。

## 已知限制与 F2.3 入口

本阶段未实现失败重试按钮、真实取消、人工复核写操作、云同步或多设备同步。具备进入 F2.3“失败重试、取消控制和人工复核交互”的前提，但需用户明确确认后再开始。

## F2.2 验收关闭记录（2026-08-03）

**状态：CLOSED。** 本轮完成的是真实前后端契约下的会话持久化验收，不调用真实模型或付费 API，也没有启动 F2.3。

- Mock 项目覆盖 IndexedDB 完成态刷新恢复与 `analyzing -> interrupted` 迁移；共 8 项 Playwright 用例通过。
- Real 项目直接启动 `scripts/run_e2e_backend.py` 的 FastAPI Fake Provider，不使用 `page.route` 伪造 Hybrid 响应；提交一次后刷新可恢复结果，且请求计数保持为一次；共 2 项 Playwright 用例通过。
- Playwright 服务启动改为由 `globalSetup` 直接托管 Vite 与可选 FastAPI 子进程，测试断言完成后能正常退出；验收后未发现监听 4173 或 8000 端口的残留进程。
- 全量门禁已通过：后端 pytest 556 项、Ruff、Ruff format、mypy（app、scripts、conftest）、前后端 Hybrid 契约检查和密钥扫描；前端 ESLint、Vitest 67 项、生产构建及全部 Playwright E2E。
