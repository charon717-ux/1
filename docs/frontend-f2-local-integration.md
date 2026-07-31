# F2 前端 ↔ 真实后端本地联调指南

本文件说明如何在本地把前端（F2 真实模式）连到真实 FastAPI 后端进行端到端联调与冒烟测试。
所有步骤均**离线、无网络、无付费 Provider、无真实 API Key**。

## 0. 前置条件

- 仓库后端 `.venv` 已安装（`fastapi` / `uvicorn` / `httpx` 等）；前端 `node_modules` 已安装。
- 默认 Provider 全部为 Fake（`LARA_LLM_PROVIDER=fake` 等），与 F1 基线一致。
- 旧真实 API Key 已撤销；本指南不要求任何真实密钥。

## 1. 两种运行模式

前端通过构建期环境变量 `VITE_API_MODE` 决定模式：

| 模式 | 值 | 行为 |
|---|---|---|
| Mock（默认） | 其它任何值 | 前端内置合成数据，Composer 保留 F1 自由文本行为，**不连后端** |
| Real | `real` | 真实 `POST /api/requirement-relations/analyze-hybrid`，经 Vite `/api` 代理打到后端 |

> 真实模式**绝不静默回退到 Mock**：任何失败都显示为明确的错误态（网络/业务/`CONTRACT_MISMATCH`）。

## 2. 手动启动真实后端（可选）

```bash
# 仓库根目录
LARA_LLM_PROVIDER=fake LARA_EMBEDDING_PROVIDER=fake LARA_RERANKER_PROVIDER=none \
  .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

更推荐用本任务提供的**种子化 E2E 后端**（见第 4 节），它用内存仓库预置需求，无需数据库。

前端 dev server：

```bash
cd frontend
VITE_API_MODE=real npm run dev -- --host 127.0.0.1 --port 4173
```

Vite 代理（`vite.config.ts`）已将 `/api`、`/health`、`/ready` 转发到 `http://127.0.0.1:8000`
（可用 `VITE_DEV_PROXY_TARGET` 覆盖）。打开 `http://127.0.0.1:4173` → 点击「智能体工作台」
→ 真实模式下 Composer 出现**联调场景选择器**（4 个预置合法场景），选择后提交即打真实后端。

## 3. 真实联调场景（`frontend/src/fixtures/realApiScenarios.ts`）

每个场景都是**完全结构化的合法请求**（稳定 UUID + 分析开关），**不含**任何伪装成结构化字段的自由文本。
UUID 必须与后端种子一致，否则后端返回 404 / 400。

| 场景 id | 需求 UUID | 语义层 | 预期要点 |
|---|---|---|---|
| `deterministic-conflict` | `…8001` / `…8002` | 关 | 两条相似河道巡查需求，确定性规则检出冲突关系 |
| `no-conflict` | `…8003` / `…8004` | 关 | 差异需求，诚实给出无关系 / 信息不足结论 |
| `info-insufficient` | `…8005` / `…8006` | 开 | fake provider 离线跑语义层，验证证据不足时回避 |
| `needs-human-review` | `…8007` / `…8008` | 开 | 要求人工确认，验证 `waiting_for_human` 类状态 |

> 语义层在 `llm_provider=fake` 时被授权离线运行（不会调用真实模型）；`allow_live_semantic_analysis`
> 仍为 `False`，真实模型调用被显式禁止。

## 4. 自动化 E2E 冒烟（推荐）

### 4.1 真实后端 E2E（F2）

`scripts/run_e2e_backend.py` 构建真实 FastAPI app，把混合分析服务依赖替换为
**内存种子仓库**（8 个场景 UUID 预置），用 fake provider 在 `127.0.0.1:8000` 提供服务。
混合端点被**真实**执行，绝不用 `page.route` 模拟。

Playwright 配置（`frontend/playwright.config.ts`）分两个项目：

```bash
# F2 真实后端 E2E（会由 globalSetup 自动起后端，teardown 自动关）
cd frontend
VITE_API_MODE=real npx playwright test --project=real

# F1 Mock E2E（拦截路由，不连真实后端）
VITE_API_MODE=mock npx playwright test --project=mock
```

- 浏览器：系统 Microsoft Edge 通道（`channel: 'msedge'`），沙箱内不下载 chromium。
- 两个项目**分开运行**，各自显式设置 `VITE_API_MODE`。
- `webServer.reuseExistingServer` 已设为 `false`，确保注入的 `VITE_API_MODE` 生效（避免复用残留的
  错误模式 dev server）。
- 真实 E2E 断言：场景选择器可见、显示「真实后端」徽标且无「模拟数据」、结果面板渲染、5 个结果 tab 存在、
  合法最终状态横幅、冲突 tab 显示真实检出的关系、无 `CONTRACT_MISMATCH` 泄漏。

### 4.2 后端 PID 文件

`frontend/.e2e-backend.pid` 由 Playwright globalSetup/Teardown 管理，已加入 `.gitignore`；
正常情况下 teardown 会自动清理并结束后端进程。

## 5. 离线契约漂移检查

```bash
.venv/Scripts/python.exe scripts/check_frontend_api_contract.py
```

读实时 `app.openapi()`，断言请求/响应契约与前端预期一致；漂移即非零退出。

## 6. 安全与合规红线

- **不调用任何付费 API**，不发起任何出站网络请求（fake provider 完全离线）。
- **不泄露密钥**：后端错误响应不含 `sk-`；前端错误态只展示 `error_code` 与脱敏消息。
- **Trace 脱敏**：`node_traces` 仅含有界的输入/输出摘要，无 system prompt、无模型隐藏推理、无 API Key、
  无完整政策原文。
- 真实模式请求中**不包含** `api_key` / `provider` 字段（OpenAPI `additionalProperties: false` 已禁止）。

## 7. 常见问题

- **前端仍显示「模拟数据」**：`VITE_API_MODE` 未生效。确认 dev server 是本次新启动的
  （`reuseExistingServer:false` 已规避复用），且启动命令带 `VITE_API_MODE=real`。
- **提交后 422 / 400 / 404**：检查是否发了非 `null` 的预算（超服务端上限）或非 UUID 的需求 ID。
  真实模式应使用 `realApiScenarios.ts` 中的场景，勿手填 ID。
- **语义场景 403**：说明 `llm_provider` 不是 `fake` 或 `allow_live_semantic_analysis` 被误开。
  本地联调保持 fake + 关闭实时语义开关即可离线跑语义层。
- **Edge 未安装**：本环境用 `channel:'msedge'`；本机无 Edge 时可用 `PLAYWRIGHT_CHANNEL=chrome`
  （需另行安装对应浏览器）覆盖。
