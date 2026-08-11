# Frontend F2.10：政务协同工作台视觉重构

## 状态

2026-08-10 已完成前端实现和首轮浏览器截图，等待用户视觉验收。未修改后端 Agent、SSE 协议语义、ConversationState、Pipeline、RAG 或政策证据链。

## 组件映射

| 原有表面 | F2.10 组件 | 处理方式 |
|---|---|---|
| AppShell 工作区侧栏 | `WorkspaceTopBar` + 工作区专用 Shell | 工作区不再渲染传统 Dashboard 导航 |
| TaskRail | `MaterialsTaskPanel` | 保留真实会话切换和新建任务；文件区不伪造已选文件 |
| ConversationThread | `ConversationThread` | 用户消息改为浅蓝信息条；每个 Agent Turn 一个任务容器 |
| Composer | `Composer` | 改为中央底部大输入区；只保留上传入口、字数和真实提交动作 |
| AnalysisPanel / 右侧 Tab | `EvidenceRiskPanel` | 常驻展示当前风险、直接关联政策、版本替代、待人工确认 |

## 数据与显示边界

- `AgentTurnEvent.kind`、`toolName` 与 `status` 决定本轮阶段名称和状态；没有事件时才使用真实 action 作为单阶段回退。
- 右栏证据用 relation type 与无序 requirement ID pair 精确匹配 semantic decision，结果按 evidence ID 去重。
- 连续追问不覆盖上一轮结构化分析；只有携带当前 `analysisId` 的分析 Turn 展示 A/B/C 摘要。
- mock 截图明确显示“模拟环境/演示数据”，不冒充真实政策判断。

## 验证

- `npm.cmd run lint`：通过。
- `npm.cmd test`：35 个测试文件，218 项通过。
- `npm.cmd run build`：通过。
- `VITE_API_MODE=mock npx.cmd playwright test --project=f2-10-visual`：1 项通过，输出五张截图。
- 全量旧 Mock E2E 首次运行因 F2.5 旧选择器长等待而中止；Real E2E 未运行，均不声明通过。

## F2.10.1：固定 Composer、知识库元数据与自然语言表达（2026-08-10）

### 范围

- 中央主区采用 `AgentWorkspaceMain -> ConversationTimeline -> WorkspaceComposer` 的固定高度 flex 布局；只有 `.workspace-conversation__feed` 可以纵向滚动，Composer 使用 `flex: none` 保持在视口底部。
- 新增只读 `GET /api/knowledge/documents`，仅返回实际有索引 chunk 的公开/合成知识库文档安全元数据。响应不含正文、checksum、embedding、chunk 内容、检索分数或排序信息；不会影响建库、召回、过滤、排序或 Policy Evidence。
- 左栏新增“政策知识库”，默认显示六项。排序为本轮 `document_id` 精确引用、当前 jurisdiction、其余文档；“本轮引用”只取 semantic decision 的真实 `policyEvidenceRefs.documentId`。
- F2.8 保持为**确定性表达层**：已有 Pipeline、Evidence Review 与协调建议先形成受控事实，再转换为连续自然语言。没有新增 LLM 调用，避免触及冻结的 provider、Planner 和 ConversationAgent 边界；该路径不是 LLM answer generation，现有确定性逻辑即 provider 失败时的稳定表达回退。
- requirement ID 的正式映射来自 `draft.id -> draft.title`；中央摘要、右栏待确认项与 F2.8 文本均使用显示名称。UUID 正则只作为最后一道展示防线。

### 验证证据

- `local-dev.db`：`knowledge_documents = 33`；`GET /api/knowledge/documents?limit=1` 实测返回 `total: 33`，并只返回安全元数据字段。
- 实测完成分析和连续追问：本轮没有 `policyEvidenceRefs`，中央引用 document ID 集合与右栏 EvidenceReference 均为 0；空集合不伪造证据。组件将两处均从同一 semantic decision 引用集合派生。
- 浏览器 UUID 泄漏扫描：0 个 UUID；F2.8 成品没有报告式 `【…】` 标题，也没有 requirement/relation/trace ID。
- 视口验收：1440×900 时 Composer `bottom=884`，ConversationTimeline `clientHeight=630`、`scrollHeight=1464`，document `scrollHeight=clientHeight=900`。
- 后端：`pytest -q --basetemp=.pytest-tmp/f2101` 739 通过；本次文件 Ruff check/format 通过；本次 5 个后端模块 mypy 通过。全库 Ruff 与全库 mypy 仍分别被本轮前已存在的 Planner/诊断脚本/测试 lint，以及 `conversation_planner.py` 的 `AgentAction` 导出问题阻断，未改动冻结模块掩盖它们。
- 前端：ESLint 通过，Vitest 37 文件/222 测试通过，生产构建通过，F2.10.1 Playwright 视口用例通过（未使用 `fullPage:true`）。
