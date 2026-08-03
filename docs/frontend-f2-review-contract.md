# F2.3 后端能力核查（2026-08-03）

核查对象是本地 FastAPI OpenAPI 与 `app/api` 路由，不访问公网。

## 已存在能力

- `POST /api/requirement-relations/analyze-hybrid`：同步 Hybrid 分析。
- `POST /api/agent-runs/{run_id}/confirm` 与 `POST /api/interviews/{session_id}/confirm`：分别属于既有 Agent/访谈工作流，不是 Hybrid 关系复核写接口，F2.3 不调用它们。

## 不存在能力

- Hybrid 任务取消、恢复或后台任务状态端点。
- Hybrid 关系确认/驳回写端点。
- Hybrid 人工复核写端点。
- Hybrid 补充信息写端点。

因此 F2.3 的 AbortController 仅停止浏览器等待；界面必须表述为“已停止等待响应。后端同步任务可能仍在执行。”所有复核与补充信息仅保存至当前浏览器 IndexedDB，标记为 `local_browser` / `not_supported`，不会写入未知字段或声称已写回后端。

## 测试专用场景控制（仅 `environment=='test'`）

为支持 Real FastAPI Fake Provider 下的取消 / 迟到响应 / 超时 E2E，`scripts/run_e2e_backend.py` 在 `environment=='test'` 时挂载两个**测试专用**端点，生产构建不加载，不是生产调试端点：

- `POST /api/e2e/__scenario`：设置 `{ delay_ms, forced_final_status }`，让下一次分析人为延迟或强制返回指定终态。
- `GET /api/e2e/__scenario/metrics`：返回 `{ analyzecalls, last_delay_ms, last_forced_final_status }`，用于断言“迟到响应已发生”“取消后服务端仍完成一次分析”以及 E2E 结束后的服务清理。

这些端点只服务于本地/CI 的 Playwright 真实后端 E2E，不影响任何业务读写路径；正常 `app` 启动（非 test 环境）不会暴露 `__scenario` 路由。
