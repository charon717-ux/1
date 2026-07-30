# 低空场景需求工程多智能体系统

这是一个面向技术展示的工程原型：把模糊的低空应用场景描述和公开/合成材料，转换为可核查、可比较、可匹配、可人工评审的结构化需求与 POC 方案草稿。

> 本项目基于公开资料和匿名化合成数据构建，仅用于学习、研究和技术展示。系统输出仅供辅助分析，不构成真实空域判断、飞行审批、安全保证、采购建议或政府正式决策。禁止上传国家秘密、工作秘密、敏感个人信息、未公开空域信息和未经授权的内部文件。

## 当前状态

**阶段一基线已冻结**：工程基线、安全修复与可复现性建设完成。默认使用 Fake Provider，可在无网络、无 API 密钥环境下完整运行。

**阶段二已完成**：统一需求约束模型与确定性跨部门关系分析内核（无 LLM 自由判断、无 Tool Calling、无外部图数据库），可在 Fake 离线模式完整运行。

**阶段三已完成**：混合冲突智能体（确定性规则引擎 + LLM 语义分析 + 语义门控 + 受限 Tool Calling），并已在真实模型（DeepSeek `deepseek-chat`）上完成一次受控冻结评测（55 例冻结 holdout v2，160 次付费调用，约 ¥0.71）。真实评测结论：确定性层 P=1.000/R=0.513 生产可用；LLM 语义层精确率 0.477–0.500，仅适合作为人工复核候选生成器，不适合自动裁决；政策证据链路尚未获得真实验证。

实施状态以 [项目计划](docs/PROJECT_PLAN.md)、[阶段一报告](docs/phase-1-baseline.md)、[阶段二报告](docs/phase-2-deterministic-conflict-core.md) 和 [阶段三报告](docs/phase-3-hybrid-conflict-agent.md) 为准。

## 当前已实现功能

- PDF、DOCX、XLSX、Markdown、TXT 文件解析与 Excel 批量导入
- 文档安全预检（扩展名、MIME、内容特征、大小、OOXML 限制、注入检测、敏感信息检测）
- 对话式需求访谈与确定性缺项追问（三类场景模板）
- 结构化需求抽取（Fake 确定性 + 真实 LLM OpenAI-compatible 适配层）
- 统一、可追溯的结构化需求草稿（TraceableValue 来源标注）
- 按地区、部门、场景、有效期和权限约束的过滤优先混合检索
- LangGraph 显式状态图编排的确定性三节点工作流（需求校验 → 能力匹配 → 证据安全审核）
- 可解释的能力匹配评分与带证据的 POC 草案
- 双人工门禁（需求确认 + Agent 确认）
- Agent Trace 持久化与脱敏查询
- 版本化评测体系（47 条黄金集 + 检索消融 + 跨部门诊断）
- 31 份公开政策原文与 SHA-256 锁文件
- React 前端（工作台、上传、评测、安全边界）
- Docker Compose（PostgreSQL/pgvector + FastAPI + Nginx）
- **统一需求约束模型与确定性跨部门关系分析内核（阶段二）**：
  - 统一 `NormalizedRequirement` 模型与 `RequirementDraft → NormalizedRequirement` 适配器（无 LLM、无猜测）
  - 确定性三态比较（未知→不判冲突）+ 17 条成对规则、7 条单元缺项规则（重复/时间/空间/资源/责任/政策/依赖）
  - 依赖关系图与闭环检测（Kahn 拓扑 + 迭代环检测，无 Neo4j）
  - `POST /api/requirement-relations/analyze` 结构化输出：关系、缺项、延期检查、人工复核标记、依赖图
  - 合成黄金集（25 案例/51 需求）确定性评测，12 项指标全绿，可复现
- **混合冲突智能体（阶段三）**：
  - `SemanticConflictAgent`：受限 Tool Calling（≤3 LLM 调用/≤6 工具调用），输出 Pydantic 强校验，非法主决策降级为安全弃权（不产生关系）
  - `HybridConflictWorkflow`：LangGraph 9 节点工作流（规范化 → 确定性引擎 → 语义门控 → 语义分析 → 证据审查 → 关系合并）
  - `POST /api/requirement-relations/analyze-hybrid`：混合分析 API（默认 Fake 离线；真实调用需显式付费闸门授权）
  - 四策略评测体系（deterministic_only / llm_direct / hybrid_without_evidence_review / hybrid_full），Fake 与真实结果严格分开报告
  - **真实模型评测已完成**（冻结 holdout v2，55 合成案例）：确定性层 P=1.000/R=0.513/F1=0.678；hybrid F1=0.519（P=0.477/R=0.568）；注入处理率 1.0、无据政策断言 0；详见[阶段三报告](docs/phase-3-hybrid-conflict-agent.md)

## 当前未实现功能

以下功能尚未实现或未获真实验证，不应在展示中声称已具备：

- **政策冲突断言与证据引用的真实验证**：真实评测中模型从未断言 `potential_policy_conflict`，证据审查链路只在 Fake 管线中验证过
- **LLM 语义判定的生产级精确率**：真实评测精确率 0.477–0.500，当前仅定位为"人工复核候选生成器"
- **资源容量上限检查**：`RESOURCE_CAPACITY_EXCEEDED` 已设计，因无可靠容量数据源（内部未公开信息），阶段二按安全边界诚实延期，仅作为 `deferred_checks` 返回
- **政策版本状态机**：现行/修订/废止状态、新旧关联、上下位关系未实现
- **ReAct 自主反思循环**：当前修订节点仅做字段拼接，无 LLM 观察-再决策
- **证据页码引用**：PDF 解析不保留页码
- **前端知识库管理页与报告导出**
- **OCR**（扫描型 PDF 直接拒绝）

## 技术栈

- 后端：Python 3.11/3.12、FastAPI、Pydantic v2、SQLAlchemy 2、Alembic、LangGraph
- 数据：PostgreSQL + pgvector + PostgreSQL 全文检索（本地开发可用 SQLite）
- 前端：React 19、TypeScript、Vite
- 验证：pytest、Ruff、mypy、Vitest、Playwright
- 模型：默认 Fake 离线；可配置 OpenAI-compatible LLM、1024 维 Embedding 与 Reranker
- 部署：Docker Compose

## Fake 模式快速启动（推荐）

要求 Python 3.11 或 3.12，Node.js/npm。

### 后端

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

服务监听 `http://127.0.0.1:8000`。

### 前端

另开一个终端：

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

浏览器访问 `http://127.0.0.1:5173`。Vite 会把 `/api`、`/health`、`/ready` 代理到 `127.0.0.1:8000`。

## 数据库迁移

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head    # 升级到最新
.\.venv\Scripts\python.exe -m alembic current          # 查看当前版本
```

本地默认使用 SQLite（`local-dev.db`）。Docker Compose 使用 PostgreSQL/pgvector。

## 运行测试

### 后端

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy app scripts conftest.py
```

### 前端

```powershell
Set-Location frontend
npm.cmd run lint
npm.cmd run test
npm.cmd run build
npm.cmd run test:e2e
```

## 运行阶段一验收

统一验收脚本检查 Git 状态、密钥扫描、必要文件、后端测试/静态检查、前端测试/构建、Docker 配置：

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_phase1 --skip-docker --skip-e2e
.\.venv\Scripts\python.exe -m scripts.verify_phase1 --output artifacts/phase1-verification.json
```

## 运行离线评测

默认使用 Fake Provider 和离线数据，不调用付费 API：

```powershell
.\.venv\Scripts\python.exe -m app.evaluation.cli --dataset data/eval/golden_requirements_v1.json
```

生成基线清单：

```powershell
.\.venv\Scripts\python.exe -m scripts.generate_baseline
```

## Docker Compose 启动

```powershell
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build -d
```

Compose 包含 PostgreSQL/pgvector 0.8.2、非 root FastAPI 和 Nginx 前端，宿主机端口只绑定本机回环地址。默认使用 Fake Provider，不依赖真实 API 密钥。

```powershell
docker compose logs -f       # 查看日志
docker compose down           # 停止
docker compose down -v        # 停止并删除数据卷
```

## 配置真实 Provider

真实 LLM/Embedding/Reranker 通过环境变量配置，**不要将密钥写入 `.env` 文件**：

```powershell
$env:LARA_LLM_PROVIDER = "openai_compatible"
$env:LARA_LLM_MODEL = "deepseek-chat"
$env:LARA_LLM_API_BASE = "https://api.deepseek.com"
$env:LARA_LLM_API_KEY = "你的密钥"
```

配置项统一使用 `LARA_` 前缀，示例见 `.env.example`。`GET /api/providers/status` 只返回 provider、model 和配置状态，不返回密钥。

## 安全注意事项

- `.env` 已被 `.gitignore` 忽略，不得提交
- 密钥扫描：`python -m scripts.scan_secrets`
- 旧密钥撤销指南：[docs/manual-actions.md](docs/manual-actions.md)
- 上传文件必须显式确认数据等级，`restricted` 数据被拒绝
- 检测到敏感信息或注入信号时文档进入隔离态，不保存原始内容
- 恶意软件扫描器当前为 `not_configured`（已知残余风险）

## 数据来源

- 公开政策原文：4 份国家级（司法部、民航局、工信部官网）+ 26 份地方政府公开文件
- 评测数据：47 条合成黄金集（含公开政策改写）、120 问检索消融集、10 类跨部门诊断集
- 所有数据为公开改写或合成数据，仓库不包含真实政府内部资料
- 政策原始 PDF/HTML 是 Git 忽略的可重建文件；目录与 SHA-256 锁文件纳入版本控制

## 已知限制

- 检索数据集指标可能饱和（100%），无法证明语义模型增益
- 阶段一 LLM 需求抽取评测在同集上调优，不是独立 holdout 泛化结果（阶段三语义冲突评测已改用冻结 holdout）
- 阶段三真实评测仅覆盖单一模型（deepseek-chat）、单一温度（0.0），55 例合成数据规模小，分类型指标置信区间宽
- PostgreSQL 全文检索使用 `simple` 配置，非中文分词
- Docker Hub 网络可能阻塞镜像拉取
- 当前为单用户/模拟多部门展示原型

## 多智能体工作流边界

- `requirement_interview_agent` 负责需求 Schema 校验、答案合并和缺项检测
- `regional_capability_matching_agent` 复用过滤优先检索，进行可解释能力比较并生成 POC 草案
- `evidence_safety_review_agent` 校验证据、地区与有效期、输出 Schema、禁止性结论和注入信号
- 确定性 supervisor 控制节点路由、超时、重试、修订上限和人工门禁
- 当前默认使用 Fake/合成数据保证离线可重复测试

## API 端点

服务默认监听 `http://127.0.0.1:8000`：

- `GET /health`：进程健康状态
- `GET /ready`：数据库可用性
- `GET /api/providers/status`：模型、Embedding 与 Reranker 配置状态
- `POST /api/documents/upload`：上传、解析并安全预检
- `GET /api/documents/{document_id}`：查询文档元数据
- `POST /api/imports/excel`：校验需求导入表
- `GET /api/scenario-templates`：查询场景模板
- `POST /api/interviews`：启动需求访谈
- `GET /api/interviews/{session_id}`：查询会话与需求草稿
- `POST /api/interviews/{session_id}/answers`：补充回答
- `PATCH /api/interviews/{session_id}/draft`：人工编辑草稿
- `POST /api/interviews/{session_id}/confirm`：人工确认草稿
- `POST /api/knowledge/documents`：安全预检、切分并索引知识资料
- `POST /api/knowledge/search`：过滤优先混合检索
- `POST /api/agent-runs`：启动三节点工作流
- `GET /api/agent-runs/{run_id}`：查询工作流状态
- `GET /api/agent-runs/{run_id}/trace`：查询脱敏 Agent Trace
- `POST /api/agent-runs/{run_id}/confirm`：人工确认或退回
- `POST /api/evaluations/run`：执行批量评测
- `GET /api/evaluations/summary`：读取最新报告
- `POST /api/requirement-relations/analyze`：确定性跨部门关系分析（重复/冲突/依赖/缺项/人工复核）
- `POST /api/requirement-relations/analyze-hybrid`：混合冲突分析（确定性 + LLM 语义，默认 Fake 离线）
- `GET /docs`：OpenAPI 页面

## 交付文档

- [阶段一报告](docs/phase-1-baseline.md)、[阶段二报告](docs/phase-2-deterministic-conflict-core.md)、[阶段三报告](docs/phase-3-hybrid-conflict-agent.md)、[人工操作清单](docs/manual-actions.md)
- [架构](docs/architecture.md)、[产品范围](docs/product-scope.md)、[数据政策](docs/data-policy.md)、[安全说明](docs/security.md)
- [API 摘要](docs/api.md)、[评测计划](docs/evaluation-plan.md)、[评测报告](docs/evaluation-report.md)
- [Demo 脚本](docs/demo-script.md)、[面试问答](docs/interview-guide.md)、[简历描述](docs/resume-description.md)
