# 项目实施计划

## 计划元数据

- 项目：低空场景需求工程多智能体系统
- 基础主线阶段 0—8：工程实现完成
  - 专项增强：
    - Phase 4A：工程完成，真实政策专项评测 pending
    - Frontend F1—F2.4：完成
    - Phase 4B：未开始
    - Frontend F2.4：已完成并验收关闭
    - 完整三服务 Compose 干净环境构建：待网络条件恢复后补验
- 当前开发状态：
  - 政策证据链 Phase 4A：工程与 Fake 评测完成，真实政策专项评测 pending
  - Frontend F2.3：已完成并验收关闭
  - Frontend F2.4：已完成并验收关闭
  - Phase 4B：尚未开始
- 下一阶段：
  - 前端主线：Frontend F2.4 政策证据详情、版本关系与适用性解释交互（已完成并验收关闭）
  - 后端优化主线：Phase 4B LLM 语义精确率、Gate 与 implicit_dependency 优化
- 当前状态：代码与本地数据闭环完成；真实 LLM 访谈、Embedding/Reranker 与 PostgreSQL 检索均已运行；政策证据链工程与离线 Fake 评测管线完成
- 复杂度：Large
- 最后更新：2026-08-04

## 阶段 0 审查结论

- 工作区最初没有业务文件、依赖清单或可运行代码。
- `.agents`、`.codex` 和 `.git` 是环境预置的空目录，不构成可复用项目。
- 不存在用户未提交改动，也没有需要删除、重构或弃用的模块。
- 结论：按绿地项目建设，采用单仓库模块化单体；不引入迁移旧系统的兼容负担。
- 本机已发现 Python 3.12.7、Node.js 24.15.0、npm 11.12.1、Git 2.54.0、Docker 29.3.1 和 Docker Compose 5.1.1。
- PowerShell 执行策略阻止 `npm.ps1`，后续统一使用 `npm.cmd`。
- Docker CLI 与 Daemon 均为 29.3.1；2026-07-22 已启动 pgvector 数据库服务并通过健康检查。用户级 Docker 配置仍有访问警告，但不影响经授权运行本项目数据库容器。

## 已冻结的技术决策

| 领域 | 决策 |
|---|---|
| 仓库 | 单仓库，模块化单体，后端与前端分别管理 |
| 后端 | Python 3.11/3.12、FastAPI、Pydantic v2、SQLAlchemy 2、Alembic |
| 数据库 | PostgreSQL + pgvector + PostgreSQL 全文检索 |
| Agent 编排 | LangGraph 或等价显式状态图；确定性 supervisor |
| 模型 | Fake 模型为测试基线；真实模型走 OpenAI-compatible 适配层 |
| 前端 | React + TypeScript + Vite |
| 质量 | pytest、Ruff、mypy、Vitest、Playwright |
| 部署 | Docker Compose；不使用 Kubernetes、Kafka 或微服务拆分 |

完整理由和后果见 `docs/adr/0001-system-architecture.md`。

## 分阶段计划

| 阶段 | 状态 | 主要交付物 | 阶段退出条件 |
|---|---|---|---|
| 0. 现状审查与方案冻结 | 已完成 | Git 基线、`AGENTS.md`、ADR、计划、验收矩阵、边界说明 | 文档一致、Git 可识别、无业务代码、阻塞项明确 |
| 1. 工程骨架与领域模型 | 已完成 | FastAPI、配置、领域 Schema、数据库模型、Alembic、Fake LLM、基础测试、Compose 初版 | 健康检查、迁移、单测、Lint、类型检查通过 |
| 2. 文件入口与安全预检 | 已完成 | 五类解析器、上传校验、Excel 导入、安全网关、审计 | 解析/拒绝/隔离路径测试通过，敏感原文不落日志 |
| 3. 访谈与结构化抽取 | 已完成 | 会话、三类模板、抽取、缺项、追问、合并、人工编辑 | 对话补全形成可追溯 RequirementDraft |
| 4. RAG 与区域隔离 | 已完成 | 入库切分、混合检索、元数据过滤、EvidenceReference | 地区、权限、有效期隔离测试通过 |
| 5. 多智能体与能力匹配 | 已完成 | 三 Agent、工具、状态图、匹配、POC、审核退回、Trace | Agent 差异、循环上限、人工确认闭环通过 |
| 6. 前端与完整演示 | 已完成 | 对话、上传、工作台、证据、匹配、POC、Trace、评测页面 | 关键成功/失败/退回/拦截 E2E 可演示 |
| 7. 评测与工程化收尾 | 实现完成/环境验收受阻 | 至少 30 条黄金数据、真实报告、完整文档、Demo、Bug 复盘、简历描述 | 全量质量门禁已通过；干净环境 Compose 启动受 Docker Hub 网络阻塞 |
| 8. 真实模型与 RAG 优化 | 已完成 | OpenAI-compatible 适配、双向量 Profile、重排、30 份政策资料、120 问消融 | 18 条 LLM 同集诊断与 120 问真实检索已运行；局限和非泛化边界已记录 |

## 阶段执行规则

每个阶段遵循：检查现状 → 声明目标与文件 → 最小闭环 → 测试 → Lint/类型检查 → Diff 自查 → 更新计划 → 汇报。只有用户确认后才能进入下一阶段。

## 阶段 1 完成记录

- 建立 FastAPI 应用工厂、`/health`、`/ready` 和统一领域错误基础结构。
- 建立集中配置与安全 CORS 校验；默认 Fake 模型和本地 SQLite 开发配置不依赖密钥。
- 建立 RequirementDraft、KnowledgeDocument、EvidenceReference、CapabilityProfile、ScenarioTemplate、AgentRun、AgentStep 严格 Schema。
- 使用 `TraceableValue` 区分用户事实、文档抽取、Agent 推断和待确认项，并校验来源/置信度/确认状态。
- 建立七张 SQLAlchemy 表、异步会话工厂和首个 Alembic 迁移；迁移在临时空数据库上验证通过。
- 建立确定性 Fake LLM 及无敏感 Prompt 回显的失败路径。
- 建立非 root API 镜像、PostgreSQL/pgvector Compose 服务、健康检查、依赖顺序和本地回环端口绑定。
- TDD 证据：RED 提交 `33b042c`；GREEN 提交 `5ccc46a`。
- 验证：16 项测试通过；覆盖率 94.06%；Ruff、Ruff format、mypy 通过；Compose 配置解析通过。
- 本地烟雾验证：空 SQLite 数据库升级到 `0001` 成功；真实 `/health` 与 `/ready` 均返回 200，数据库检查为 `ok`。
- 未验证：Docker Daemon 未运行，故镜像构建和容器启动仍待环境恢复后执行。

## 阶段 2 完成记录

- 建立统一解析协议与注册表，支持 PDF、DOCX、XLSX、Markdown、TXT；扫描型 PDF 明确返回 `OCR_NOT_AVAILABLE`。
- 建立上传策略：规范化文件名，同时校验允许扩展名、声明 MIME、内容特征、文件大小，以及 OOXML 条目数、解压总量、压缩比和加密标志。
- 上传和 Excel 导入均要求显式确认数据等级；`restricted` 数据确定性拒绝。
- 建立手机号、身份证号、API 密钥基础检测和中英文文档提示词注入信号检测；命中后进入隔离态。
- 隔离文档不保存原始字节、原文件名、抽取正文或解析元数据，API 只返回掩码发现项和原因码；审计事件只保存固定摘要。
- 建立 `uploaded_documents`、`document_audit_events` SQLAlchemy 模型、Repository 与 Alembic `0002` 迁移，并验证真实仓储往返与三条审计事件。
- 建立上传、查询与 Excel 逐行校验 API；Excel 阶段 2 不创建 `RequirementDraft`，避免越过阶段 3。
- 恶意软件扫描仅完成可替换接口；默认 `NoOpMalwareScanner` 明确报告 `not_configured`，这是已知残余风险，不宣称具备病毒查杀能力。
- TDD 证据：RED 提交 `825bc47`；GREEN 提交 `e7a15b1`。
- 验证：41 项测试通过；覆盖率 91.50%；Ruff、Ruff format、mypy、`pip check` 和 `git diff --check` 通过。
- 迁移验证：现有本地 SQLite 从 `0001` 升级到 `0002 (head)`，临时空数据库迁移测试通过。
- 未验证：Docker Daemon 仍未运行，故镜像构建和容器启动未验收。

## 阶段 3 完成记录

- 建立城市治理巡查、应急/防汛、基础设施巡检三类版本化场景模板，分别定义必填/选填字段、推荐问题、典型参与方/输出、证据类型和禁止假设。
- 建立版本化访谈 Prompt 与离线 `DeterministicFakeInterviewModel`；Fake 模型覆盖三类场景，只抽取输入中明确出现的受支持字段，不访问公网。
- 建立聊天和已解析文档两类会话入口；文档字段保留 `document:{id}` 来源，用户事实、文档抽取、场景推断和待确认项使用不同 provenance。
- 建立确定性缺项检测和优先级追问，每轮最多 3 问、总轮数 1～10；达到上限后进入人工处理状态，禁止无限循环。
- 建立回答合并、字段白名单人工编辑和最终人工确认；模板必填项完整，或缺失项已被用户明确标记为待人工确认并通过人工门禁时，才能把草稿转为 `ready_for_analysis`。
- 建立 `interview_sessions`、带显式顺序号的 `interview_messages`、RequirementDraft 持久化 Repository 和 Alembic `0003`；迁移同时写入三类模板。
- 建立模板列表、会话创建/查询、回答、草稿编辑和确认 API；统一请求校验错误不回显无效输入原文。
- 聊天内容在持久化前复用安全网关，敏感信息和提示词注入信号直接拒绝，错误响应不包含命中原文。
- TDD 证据：RED 提交 `94f152b`；GREEN 提交 `021ec1c`。
- 验证：59 项测试通过；覆盖率 91.64%；Ruff、Ruff format、mypy、`pip check` 和 `git diff --check` 通过。
- 迁移验证：本地 SQLite `0003` 完成降级到 `0002` 后重新升级，并确认为 `0003 (head)`；临时空数据库迁移及三类模板写入测试通过。
- 本阶段实际修复：消息仅按时间戳排序会在 SQLite 中乱序，改为持久化 `sequence_number`；FastAPI 默认校验错误会回显输入，改为固定脱敏错误结构。
- 未完成：真实模型抽取、能力匹配、方案生成和多 Agent 工作流属于后续阶段；Docker Daemon 仍未运行。

## 阶段 4 完成记录

- 建立确定性文本切分器，保存片段序号与字符偏移；建立可替换 `EmbeddingProvider` 协议和 16 维离线 `DeterministicHashEmbeddingProvider`，核心测试不访问公网。
- 建立严格知识入库、片段、检索范围、候选、结果和证据 Schema；只允许公开或合成知识进入索引。
- 建立内存与 SQLAlchemy Knowledge Repository；PostgreSQL 分支在计算全文/向量分数前强制执行数据等级、权限、地区、部门、场景和有效期过滤，SQLite 兼容路径同样先过滤后排序。
- 建立关键词与向量混合评分，结果转换为带文档、片段、有限摘要、地区和有效期信息的 `EvidenceReference`；跨地区高相似资料、过期资料和权限不足资料均有反例测试。
- 建立知识入库和检索 API；知识正文与查询复用内容安全网关，提示词注入或敏感内容使用稳定脱敏错误，不持久化命中正文。
- 建立 Alembic `0004`：`knowledge_chunks`、JSONB 权限标签、`VECTOR(16)`、过滤复合索引、HNSW 余弦索引和全文 GIN 索引；pgvector Compose 镜像由 0.8.0 更新为包含安全修复的 0.8.2。
- 地区通用别名、场景通用别名、Embedding 适配器、模型名和固定维度进入集中配置，未在业务服务中硬编码租户权限。
- TDD 证据：RED 提交 `4282f70`；GREEN 提交 `fee5b64`。
- 验证：69 项测试通过，覆盖率 91.06%；Ruff、Ruff format、mypy、`pip check`、`git diff --check` 和 Compose 配置解析通过。
- 迁移验证：本地 SQLite 从 `0003` 升级到 `0004`，完成降级到 `0003` 后重新升级并确认为 `0004 (head)`；临时空数据库迁移及 SQL Repository 往返测试通过。
- PostgreSQL 边界：`0003:0004` 增量 DDL 已在 PostgreSQL 方言下离线编译，确认包含 `CREATE EXTENSION vector`、JSONB、`VECTOR(16)`、HNSW 和全文 GIN；Docker Daemon 未运行，故真实 PostgreSQL/pgvector 容器迁移、查询计划和性能未验收。
- 已知限制：Fake Embedding 不代表真实语义召回效果；未运行性能基准；PostgreSQL `simple` 全文配置不是中文分词方案；真实模型、能力匹配、三个 Agent、审核工作流和 Trace 属于阶段 5。

## 阶段 5 完成记录

- 建立三个职责、工具集和结构化输出均不同的 Agent：需求访谈/抽取、区域知识与能力匹配、证据与安全审核；确定性 supervisor 负责路由、重试、超时、循环上限和人工门禁。
- 使用 LangGraph 显式状态图串联需求完整性分析、能力匹配、证据审核和有界修订；缺少信息时进入 `waiting_for_user`，审核通过后进入 `waiting_for_human`，默认最多修订 2 次，超限后要求人工处理。
- 建立可配置的能力匹配评分，输出覆盖项、缺口、冲突、证据、分项评分、置信度和人工核验标记；所有候选仅用于工程比较，不构成采购或资质认定结论。
- 生成结构化 POC 草案，明确背景、问题、目标/非目标、参与方、数据、能力、流程、集成、验证计划、可观测指标、风险依赖、假设、缺失信息、证据和人工确认项。
- 建立 Agent Run、Trace 和人工确认 API；Trace 仅保存有界摘要、结构化工具观察、重试次数和稳定错误码，不写入原始敏感全文或人工确认备注。
- Alembic `0005` 扩展 Agent Run 状态并写入 3 条明确标记的合成能力档案；已验证 `0005 -> 0004 -> 0005` 往返迁移。
- TDD 证据：RED 提交 `e2a5ccb`；GREEN 提交 `9097902`。
- 验证：80 项测试通过，覆盖率 91.05%；Ruff、Ruff format、mypy、`pip check`、`git diff --check` 和 Compose 配置解析通过。
- 已知限制：默认 Agent 与匹配数据均为确定性离线演示实现；没有真实模型质量结论、真实供应商资质结论或生产级分布式恢复能力。Docker Daemon 仍未运行，真实 PostgreSQL/pgvector 容器验收留待环境恢复。

## 阶段 6 完成记录

> 说明：阶段 6 指早期完整演示前端；Frontend F1/F2.x 是基于 Phase 3、Phase 4A 后端能力开展的第二轮正式产品化前端，不是对阶段 6 完成状态的否定。

- 建立 React 19 + TypeScript + Vite 前端，按应用外壳、页面、功能组件、工作区状态 Hook、API 适配层和严格响应类型分层；前端默认中文并使用相对 `/api` 路径。
- 建立项目首页、需求工作台、文件/Excel 入口、评测页和安全边界页；工作台串联访谈补充、人工确认、合成证据入库、三 Agent 运行、能力匹配、证据、POC、Trace 与最终人工确认/退回。
- 成功路径展示候选能力、覆盖/缺口/冲突、证据、POC 和 Trace；失败路径只显示后端稳定错误码和有界消息；人工退回进入明确终止态；提示词注入隔离结果可见且不回显原始内容。
- 评测页在黄金数据尚未运行时只显示“未评测”，没有占位准确率、召回率、延迟或性能数字；首页、侧栏与安全页持续显示项目边界声明。
- 建立文档/Excel 上传前的显式数据确认，只有 `public` 和 `synthetic` 可选；生产页面不使用 `dangerouslySetInnerHTML`、本地敏感全文缓存或普通控制台日志。
- 建立响应式布局；Playwright CLI 在桌面与 390×844 手机视口完成截图检查，并据此修复 CSS Grid 最小内容宽度造成的横向溢出。修复后手机 `scrollWidth` 与视口均为 390px，页面控制台 0 error/0 warning。
- TDD 证据：RED 提交 `794dfa1`；GREEN 提交 `24b498d`。
- 验证：前端 4 项 Vitest、6 项 Playwright E2E、ESLint 和生产构建通过；后端 80 项测试通过、覆盖率 91.05%，Ruff、格式检查、mypy、`pip check`、`git diff --check` 和 Compose 配置解析通过。
- E2E 边界：浏览器关键状态使用受控 API mock 保证成功、失败、人工退回和隔离路径可复现；正常开发页面通过 Vite 代理连接真实 `/api`。前端容器、真实 PostgreSQL/pgvector 和干净环境全栈启动属于阶段 7，未提前标记为完成。

## 阶段 7 收口记录

- 建立 `golden-requirements-v1`：43 条合成黄金数据，覆盖访谈、安全、检索、上传、工作流和 Schema 六类；评测计划在实现前冻结指标口径与阈值。
- 建立确定性批量评测 Runner、CLI、报告服务和三个 API；同一 Pydantic 报告生成 JSON、Markdown 与前端展示，案例结果不保存输入原文。
- 基线与独立复跑均为 40/43 条案例逐项完全通过、发布门禁 `ready`；除本机延迟外的确定性指标值、分子、分母和状态完全一致。Fake 适配器没有 Token Trace，指标诚实标记为 `unavailable`。
- 前端评测页展示黄金集、评测器、运行 ID、案例数、12 个指标与限制；报告缺失或 API 不可用时只显示“未评测”。
- 建立前端多阶段镜像、非 root Nginx、API 代理与三服务 Compose；后端镜像包含黄金集和非 root 可写评测产物目录。
- 补齐架构、产品范围、数据政策、安全、API、评测、Demo、面试问答、Bug 复盘和保守简历描述。
- 质量验证：后端 84 项测试通过，覆盖率 89.57%；Ruff、格式检查、mypy 和 `pip check` 通过；前端 5 项 Vitest、6 项 Playwright E2E、ESLint 与生产构建通过。
- 真实数据库验证：Docker Desktop Engine 恢复，pgvector 0.8.2 容器健康；PostgreSQL 空库升级至 `0005 (head)`；连接该数据库的 `/health`、`/ready`、评测读取与 43 条批量运行均成功。
- 唯一未通过门禁：完整 `docker compose up --build -d` 在三次独立尝试中均因 `auth.docker.io` 匿名 Token 端点连接超时而无法拉取 Python、Node 和 Nginx 基础镜像。Compose 配置解析已通过，但未把三服务镜像构建或干净环境启动标记为成功。

## 阶段 7 交付后补充：公开政策种子语料（2026-07-16）

- 新增 4 份国家级官方公开政策清单和可重复同步命令，来源限定为司法部、民航局和工信部官网。
- 原始 PDF 本地落盘并记录 SHA-256；解析文本作为可重建派生物；数据库只保存检索元数据、正文分块和向量索引。
- 本地 SQLite 已实际写入 4 个知识文档和 182 个分块；重复入库验证为 `indexed=0 skipped=4`。
- 跨部门、具体场景检索冒烟返回 200，并命中 CCAR-92 与《无人驾驶航空器飞行管理暂行条例》。
- 新增清单/校验单元测试；全量 86 项 pytest 通过、覆盖率 86.67%，Ruff、格式检查、mypy 和 `pip check` 通过。

## 阶段 7 交付后补充：RAG 排序质量评测（2026-07-16）

- 将黄金集升级为 `golden-requirements-v1.1`，共 47 条案例；10 个检索问题具备文档级 0～3 相关性和片段序号标注，其中 4 个问题使用已下载官方政策的有界公开摘要与官方来源链接。
- 新增文档 Recall@5、Precision@5、Hit@1/5、MRR@10、nDCG@10 和片段 Recall@5；指标逐问题计算后做宏平均，去重规则、候选少于 5 时的 Precision 分母和阈值均在评测计划中冻结。
- 自动生成基线为 44/47 条案例逐项完全通过、发布门禁 `ready`；文档 Recall@5 100%、Precision@5 80%、Hit@1/5 100%、MRR@10 100%、nDCG@10 99.49%、片段 Recall@5 100%。
- 指标只代表 10 个受控问题与 16 维确定性哈希检索器的小样本基线，不外推为生产语义模型或任意政策问题质量；政策相关性当前为项目内单人标注，尚无标注者一致性结果。
- 验证：90 项 pytest 通过，覆盖率 87.54%；Ruff、格式检查、mypy、`pip check` 和 `git diff --check` 通过。

## 阶段 7 交付后补充：跨部门场景模拟评测（2026-07-16）

- 新增 `department-scenarios-v1`，覆盖城市管理、水务、应急、交通运输、住建、自然资源、农业农村、林业、生态环境和电力运维 10 类代表性需求主体；每条包含合成用户提问、业务目标、能力、数据、输出、约束和预期抽取字段。
- 建立独立诊断 Runner、CLI、JSON 与 Markdown 报告，实际调用 `InterviewService`、安全预检、三类场景模板和 `DeterministicFakeInterviewModel`；报告不保存用户提问副本，Markdown 目录只展示明确标记的合成提问。
- 当前实跑 4/10 个案例完整通过；场景分类 10/10、标注字段 84/97、部门识别 5/10、作业对象识别 5/10、需要继续追问 6/10。
- 直接适配水务、交通、住建和电力运维；暴露城市管理、自然资源、农业农村、林业、生态环境部门/对象词表，以及应急约束抽取缺口。该结果为诊断基线，不并入发布门禁，也不代表真实模型效果。
- 验证：92 项 pytest 通过，覆盖率 87.62%；Ruff、格式检查、mypy、`pip check` 和 `git diff --check` 通过。

## 阶段 8 完成记录（2026-07-20）

- 新增 OpenAI-compatible Chat Completions、Embedding 和 Reranker 适配层；请求使用有界超时/重试，响应经过严格 Schema、数量、顺序、维度和有限数校验，错误不回显密钥或原始敏感输入。
- 依赖工厂根据集中配置选择 Fake 或真实 provider。配置选择真实模式但缺少 base URL、密钥或模型时立即失败，不进行静默 Fake 回退；`GET /api/providers/status` 只公开实际 provider、模型、维度、profile 和配置状态。
- Alembic `0006` 非破坏性保留 `legacy_hash_v1 VECTOR(16)`，新增隔离的 `semantic_v2 VECTOR(1024)`、模型/profile 元数据和 PostgreSQL HNSW 索引；批量回填 CLI 支持 dry-run、分批、断点式幂等重跑。
- 混合检索支持关键词、向量、混合三种显式模式和可配置权重；可选 Reranker 只处理完成权限、地区、部门、场景、有效期过滤后的有界候选，失败时保留混合结果并写入稳定回退原因。
- 建立 `retrieval-benchmark-v2.0.0`：30 个有界公开摘要/合成文档、120 个带相关文档标注的查询，在共享语料上比较 keyword、vector、hybrid、hybrid+rerank。已提交报告是确定性离线诊断，不代表真实语义模型质量或改进幅度。
- 扩充 26 份可实际下载的政府公开 PDF/HTML 来源，与原有 4 份合计 30 份。快照记录最终 URL、SHA-256、字节数和解析字符数；本地复核通过并幂等写入 SQLite，共 30 个公开文档、682 个分块，第二次阶段 8 入库为 `indexed=0 skipped=26`。
- 政策原始快照和解析文本是 Git 忽略的可重建文件；目录与锁文件纳入版本控制。公开页面联系方式在索引副本中掩码，原始快照不改写；征求意见稿和失效资料保留类型/时间元数据，不能直接作为当前有效结论。
- 补齐 10 类部门 Fake 词表后，跨部门合成诊断为 10/10 完整通过，各项字段覆盖均为 100%；该结果只证明固定规则覆盖固定合成样例，不代表真实 LLM 或真实部门效果。
- 本地 SQLite 完成 `0006 -> 0005 -> 0006 (head)` 往返迁移；2026-07-22 又在 PostgreSQL/pgvector 0.8.2 空库完成 `0006 (head)`、30 个文档、682 个分块和 682 个 `semantic_v2` 真实向量入库。
- 使用进程级临时密钥完成 `deepseek-v4-flash` 真实需求抽取评测：最终 Prompt 1.3 在 18 条合成访谈案例上 18/18 调用成功、17/18 逐项完全通过，场景准确率 100%、关键字段严格准确率 99.17%、缺失召回与 Schema 通过率均为 100%。Prompt 在同一 18 条集合上迭代，因此这些数字是 in-sample 诊断，不是独立 holdout 泛化结果；密钥、原始提示词和模型原文未写入报告。
- DeepSeek Chat API 不提供本项目所需的 Embedding/Reranker 端点；现已通过独立 OpenAI-compatible Embedding/Reranker 服务完成 120 问真实档位。四条策略的核心排序指标在当前集上全部饱和为 100%，只证明链路可用，不证明真实模型相对关键词有增益。
- PostgreSQL 实跑修复两项 SQLite 未暴露的问题：父文档必须先 flush 再写分块；pgvector 距离必须使用返回标量的 `cosine_distance()` 比较器。真实 Uvicorn API 检索已使用 BGE-M3 与 Reranker 返回 3 条结果且无回退。
- 全量验证：123 项 pytest 通过，覆盖率 84.70%；Ruff、格式、mypy、`pip check`、`git diff --check` 通过；前端沿用 2026-07-20 已通过的 ESLint、5 项 Vitest、生产构建和 6 项 Playwright E2E 结果。
- 2026-07-22 真实模型联调修复前端可空字段白屏：`area_description`、`frequency` 与 `timeliness_requirement` 类型与后端 Schema 对齐，频率和时效缺失时显示“待补充”；新增空值回归测试，前端 6 项 Vitest、ESLint、生产构建与 6 项 Playwright E2E 均通过。
- 容器边界：PostgreSQL/pgvector `0006`、语料、向量、两个 HNSW 索引和真实 API 检索已验收；完整 API/前端镜像本轮未重新构建，不能表述为三服务 Compose 全量通过。

## 阶段 8 交付后补充：受控大模型访谈与企业对话工作台（2026-07-22）

- 将访谈链路拆分为“真实模型结构化抽取 → 确定性缺口选择与轮次控制 → 真实模型自然表达”。模型只能改写代码选定的最多 3 个追问，不能决定流程结束、人工确认或补造业务事实；Fake 模式继续提供完全离线、确定性的测试基线。
- 新增版本化访谈表达 Prompt、严格响应 Schema、模型适配器和依赖工厂，并补充服务层与 OpenAI-compatible 适配层测试。
- 需求工作台改为企业 Copilot 双栏布局：左侧连续对话，右侧实时需求档案、核心信息完成度、缺失项和人工门禁；移除预填标准答案，保留完整证据、Agent、POC 与 Trace 演示链路。
- 使用合成防汛需求完成真实 DeepSeek API 冒烟，接口返回自然追问且未回退 Fake。该结果仅证明调用链路可用，不是自然对话质量或抽取泛化评测。
- 依据企业 Copilot 交互复盘升级访谈表达 Prompt 至 `interview-dialogue-1.1.0`：回复自然包含理解总结、当前判断和优先追问，禁止机械编号问卷、内部字段名和无事实补造；空事实时使用中性过渡，不声称用户没有提供信息。
- 工作台新增由真实业务状态驱动的四阶段 Agent 工作流条，分别显示需求理解、知识检索、能力匹配和 POC 方案；顶部通过 provider 状态接口展示真实/离线模型名称，不硬编码 DeepSeek。首页定位调整为“低空应用需求分析 Agent”。
- 新增 5 套匿名化合成对话测试模板，覆盖城市治理、防汛、桥梁巡检、信息不完整追问和安全越权反例。使用 UTF-8 合成城市治理输入再次实测 DeepSeek，返回“理解业务问题 → 判断具体范围待明确 → 自然追问”的回复。
- 对话提交增加乐观消息展示：用户输入会在等待模型响应期间立即进入消息流并清空输入框；请求失败时恢复原输入，服务端返回后仍以正式会话消息为准。
- 增加 `deferred_information` 状态：用户明确表示某项或其余信息暂时无法确认时，确定性代码停止重复追问并转入人工复核；缺失项继续保留在需求与 POC 中，不能被模型当作已知事实。
- 验证：126 项后端测试通过，覆盖率 84.76%；Ruff、格式检查、mypy 和 `pip check` 通过。前端 7 项 Vitest、ESLint、生产构建和 6 项 Playwright E2E 通过。

## 政策证据链 Phase 4A 完成记录（2026-07-30，工程 + Fake 评测，真实评测 pending）

> 本专项（政策证据链）与上文"阶段 4 RAG"是不同工作。状态：
> **engineering_complete_real_policy_evaluation_pending**（工程完成，真实政策专项评测未完成）。

- 建成页码 / 版本感知的政策证据链：`EvidenceLocator`、V2 证据引用、政策文档与版本模型、确定性适用性服务（日期 / 地区 / 版本状态三维）、升级版 `search_policy_evidence` 与 Evidence Review、政策证据 API、Backfill 工具。
- 新增 Alembic 迁移 `0007`（页码列 + 五个政策证据表）与 `0008`（政策文档链接知识库 UUID）。迁移在 SQLite 上实际执行并通过 upgrade / downgrade(→0006) / re-upgrade、Phase 3 数据保留、新字段安全默认值、唯一约束（已修正为 SQLite 与 PostgreSQL 均创建）、索引、NOT NULL / FK 约束。**Phase 4A 开发与验收所在环境中没有可用 PostgreSQL 容器，因此 0007/0008 政策证据迁移只在 SQLite 实际往返验证。项目其他阶段已经完成 PostgreSQL/pgvector 0006、真实向量入库和检索验证，但 Phase 4A 新增政策证据表在 PostgreSQL 上仍需补充专项迁移验证。**
- Backfill 工具：默认 dry-run / Fake，不触碰数据库、不调付费 API；幂等（稳定 `version_id`）、`--resume`、单文档失败隔离、人工字段（human_confirmed / rejected）保护、扫描 PDF 标记 `OCR_NOT_AVAILABLE` 并 defer、不伪造页码。
- 专项数据集：dev 30 例 / holdout 44 例（冻结 SHA-256 `6467ca2ead8d3117d98d0c9a18e802adfc1215cb9accf0ebb879b0a28e6392ca`），覆盖全部 24 种信任链案例类型；dev/holdout 无 ID 冲突、无重复文本、无模板复制；generator 完全确定性、重跑字节一致；篡改 holdout 触发冻结校验失败并返回 exit code 2。
- 四策略 Fake 评测（retrieval_without_applicability / retrieval_with_applicability / hybrid_without_evidence_review / hybrid_full_evidence_review）：dev 30/30、holdout 44/44 均 0 失败运行。
- **诚实声明**：Fake 100% 表示评测管线与预期行为一致（工程一致性），**不代表真实模型政策检索 / 适用性判断准确率，也不代表 Evidence Review 已在真实模型中证明有效**。Fake 模式下 hybrid 策略仅为集成冒烟（语义智能体按设计弃权，全部返回 `needs_more_information`）。
- **未完成 / pending**：真实政策专项评测（调用次数 0、Token null、成本 null）；真实模型政策冲突能力；真实政策语料泛化；法律效力裁决；行政审批替代。以上均不声称已具备。
- **Phase 4B（LLM 语义精确率、Gate 和 implicit_dependency 优化）尚未开始**；前端正式开发可在本阶段封存后启动（独立工作流，不阻塞 4B）；OCR 全面实现与真实政策评测属于后续事项，可独立规划。
- 验证：后端 pytest 通过（含新增迁移测试 9 项、backfill 测试 10 项）、coverage ≥ 80%、Ruff、Ruff format、mypy 通过；密钥扫描未触发；前端 Vitest 与 build 通过。详见 [阶段四 A 报告](docs/phase-4a-policy-evidence-chain.md)。

## Frontend F2.2：分析会话持久化与恢复（2026-08-03）

- 建立版本化 `AnalysisSession` / `AnalysisRun` 前端领域模型、Repository 抽象、IndexedDB v1 存储与内存测试实现；展示状态不直接依赖组件内部状态。
- 工作台支持 `/agent` 与 `/agent/:sessionId`，侧栏支持新建、选择、重命名、删除和二次确认清空；会话数据仅保存于当前浏览器。
- 自动保存覆盖消息、运行、结果、标题和 Tab；保存失败或存储配额不足不影响内存中的当前会话，也不会重复调用 Hybrid API。
- 刷新时 `submitting` / `analyzing` 会标为 `interrupted`，明确不能继续执行且不自动重试；完成、信息不足、待人工确认和失败等终态可恢复。
- 以 `sessionId` 与 `runId` 防止跨会话、旧运行和删除后的陈旧响应覆盖当前视图。
- 未实现：云/多设备同步、取消、失败重试、人工复核写操作；F2.3 必须获得用户明确确认后才能开始。详见 [F2.2 会话持久化说明](frontend-f2-session-persistence.md)。

**Frontend F2.2 验收状态（2026-08-03）：CLOSED。** 已完成真实 FastAPI Fake Provider 下的提交后刷新恢复（不经 `page.route`），并修复 Windows 上 Playwright 服务关闭问题；后端 pytest 556 项、Ruff、Ruff format、mypy、前后端契约检查、密钥扫描，以及前端 ESLint、Vitest 67 项、生产构建、Mock 8 项与 Real 2 项 Playwright E2E 均通过。未进入 F2.3。

## Frontend F2.3：失败重试、请求取消与人工复核交互（2026-08-03）

**Frontend F2.3 验收状态（2026-08-03）：CLOSED。** 修复并验收四个阻断问题（Blocker 1–4），未进入 F2.4，未调用真实模型或公网，仅本地逻辑提交、未 push：
- **Blocker 1（AbortSignal + 超时组合）**：新增 `combineAbortSignals`（优先原生 `AbortSignal.any`，回退手动 first-reason-wins）与 `classifyAbortReason`；`requestJson` 在 `timeoutMs>0` 时**始终**创建超时控制器，按组合信号原因分类（超时为 `REQUEST_TIMEOUT`、用户取消为 `REQUEST_ABORTED_BY_USER`），`finally` 清理监听/定时器无泄漏。
- **Blocker 2（重新分析入口）**：`needs_more_information` 提供「重新分析原请求」（新 run，`retryOfRunId` 指向原运行，本地补充信息不进入未知后端字段）；`manual_intervention_required` 提供「重新执行分析」「新建分析」「保持待处理」，安全阻断触发的不可重试人工介入禁用「重新执行分析」并给原因；原运行 `finalStatus` 永不被本地动作改写。
- **Blocker 3（v2 持久化运行时校验）**：`sessionSchema.ts` 增加原型污染防护（拒绝 `__proto__`/`constructor`/`prototype`）、`validateCancellationRecord`/`validateHumanReviewRecord`/`validateUserActionAuditRecord`/`validateAnalysisRun` 严格轻量校验、损坏记录标记 `corrupted` 隔离不崩溃、`assertPersistedSession` 拒绝更高 `schemaVersion`；`HumanReviewPanel` 跳过损坏记录并提示。
- **Blocker 4（Real FastAPI Fake Provider E2E）**：`scripts/run_e2e_backend.py` 在 `environment=='test'` 时挂载 `/api/e2e/__scenario` 与 `/api/e2e/__scenario/metrics`（非生产端点）；新增 `frontend/e2e/real-cancel-timeout.spec.ts` 经 Vite 代理连接真实 `/api`，**不使用 `page.route` 伪造**，覆盖取消、迟到响应保护、取消后重试、客户端超时、needs_more 重新分析；`globalSetup` 同时持有 Vite（41730）与后端（8001）子进程并统一 teardown。根因修复：经 Vite 代理中止的 fetch 浏览器交付网络级错误（非 AbortError），`client.ts` 改为优先检查 `combinedSignal.aborted` 再按原因分类，超时现正确映射为 `REQUEST_TIMEOUT`（渲染「请求超时」）。

质量门禁（本地全绿，未 push）：
- 后端：pytest 556 passed、Ruff、Ruff format、mypy（145 源文件无问题）、前后端契约检查（aligned）、密钥扫描（high=0 / medium=0 / total=0）。
- 前端：ESLint 无错误、Vitest 124 passed、生产构建（`tsc -b && vite build`）、Mock 9 项 + Real 7 项 Playwright E2E 全绿。
- 约束遵守：取消/重试/复核仅落本地 IndexedDB 与前端运行态；Hybrid API 无取消/复核写端点，不宣称服务器已停止或已写回；未调用真实模型、未访问公网、未使用真实密钥；未进入 F2.4。

## Frontend F2.4：政策证据详情、版本关系与适用性解释交互（2026-08-04）

**Frontend F2.4 验收状态（2026-08-04）：CLOSED。** 全部质量门通过后标记关闭，未进入 F2.5、未进入 Phase 4B，仅本地逻辑提交、未 push：
- **详情抽屉（无障碍）**：`PolicyEvidenceDrawer` 为 `role="dialog"` + `aria-modal` + `aria-labelledby`，焦点管理、Esc 关闭、Tab 焦点陷阱；分区展示政策身份、定位、摘录、适用性、复核结论、版本关系、本地复核。
- **版本时间线/关系**：`PolicyVersionTimeline` 按生效日排序，对多个现行/有效版本给出「请勿默认最新上传即最新有效」警告；`PolicyVersionRelationList` 以中文标签展示替代/修订/废止/实施/引用/待确认。
- **适用性解释**：`ApplicabilityExplanation` 综合 + 三维（日期/地区/版本）分别展示，始终显示理由；置信度固定「规则判断置信度：」并附「基于规则引擎，非法律意见」；弃权提示。
- **证据支持/复核**：`EvidenceReviewFindings` 支持状态标签、相矛盾不自动选边、`force_abstention` 提示。
- **多证据分组**：`grouping.ts` 按政策身份→版本→证据三级分组，缺失 `policy_id` 回退 `doc:`/`title:`，不改写任何系统判定。
- **本地人工复核分层**：复用 F2.3 `HumanReviewRecord`（`backendWriteStatus:'not_supported'`），追加式 IndexedDB，原系统结果不改写；UI 明示「本地复核记录，尚未写回后端。」；刷新后持久化（IndexedDB）。
- **加载/缓存/错误**：`usePolicyEvidenceDetails` 错误种类映射 + 缓存守卫（发起请求前读取状态，修复「已缓存仍重取」缺陷）。
- **测试/E2E**：单元/组件测试 86 项（超 41 要求）；Mock E2E 4 项（`--project=mock`，不使用 `page.route`、不占后端端口）；真实模式 F2.3 E2E 7 项仍全绿（无回归）；**新增 F2.4 Real-backend E2E 7 项（`--project=real`，经 Vite 代理连真实 FastAPI，不使用 `page.route` 伪造）：E2E 后端在 `environment=='test'` 下播种政策仓库（内存 `InMemoryPolicyRepository` 覆盖 `get_policy_repository`，生产路径不触及），覆盖证据详情/版本关系/三维适用性/不可用定位/404 恢复/本地复核 A–G（见 feature doc §5）。**

质量门禁（本地全绿，未 push）：
- 后端：`pytest` 556 passed（coverage 85.76% ≥ 80%）、`ruff` 通过、`ruff format` 225 文件、`mypy`（145 源文件无问题）、前后端契约检查（aligned）、密钥扫描（high=0 / medium=0 / total=0）。
- 前端：`eslint` 无错误、`vitest` 212 passed、`npm run build` 绿、Mock E2E 13 项 + Real E2E 14 项全绿（F2.3 7 + F2.4 7）。
- 诚实性约束：不编造页码/章节、不以最新=有效、不自动选正确版本、不做法律效力判定、不写回后端、不展示全文、不提供法律意见、不替代行政审批、不 push；真实政策专项评测（Phase 4A）仍 pending。

## Frontend F2.5：统一任务工作台（2026-08-06，进行中）

- 目标：将原「02 需求工作台」和「03 智能体工作台」合并为一个可演示、可继续分析的三栏任务界面；不改变后端、政策 API、迁移或 Hybrid 响应契约。
- 已完成的最小闭环：导航仅保留「02 任务工作台」；`/workspace` 与 `/workspace/:sessionId` 承载左侧材料与历史任务、中央对话与工作流、右侧证据与风险/人工复核。旧 `/agent` 路径兼容映射到统一工作台。
- 数据边界：左侧材料区明确标记为公开改写或合成演示；其内容来自当前浏览器会话和已有分析结果，不伪造上传文件、政策名称、页码、风险结论或模型结果。政策证据详情与本地人工复核继续复用 F2.4 已有组件。
- 已验证：前端 ESLint 通过；Vitest 213 项通过；生产构建通过；Mock Playwright 13 项通过（含统一工作台、政策详情、取消重试与会话恢复）。
- 待完成：在新的统一路径下完成 Real Playwright 回归并进行人工视觉验收；真实后端用例需在不占用其专用端口的环境中运行。
- 阶段状态：**IN PROGRESS**。未调用真实模型、未运行 Phase 4B holdout、未 push。

## 假设

1. 第一版为单用户/模拟多部门展示原型，但数据模型从开始保留租户/部门隔离字段。
2. 默认离线 Fake 模型必须完成所有确定性验收；真实模型仅作为配置化增强。
3. 演示数据全部为公开改写或合成数据，仓库不包含真实政府内部资料。
4. OCR 不属于 MVP；扫描 PDF 返回清晰的“不支持/待扩展”状态。
5. 能力供给方使用公开或合成资料，匹配结果不具有采购或资质认定效力。

## 阻塞与风险

| 项目 | 影响 | 缓解/解除条件 |
|---|---|---|
| Docker Hub 鉴权端点连接超时 | 无法拉取 Python、Node、Nginx 基础镜像，阻塞完整三服务 Compose 构建 | 网络恢复后执行 `docker compose up --build -d`，检查三服务健康并跑浏览器冒烟 |
| Docker 用户配置访问警告 | Docker 命令持续产生警告，可能影响镜像操作 | 阶段 1 单独诊断配置权限，不在阶段 0 修改用户级配置 |
| 默认恶意软件扫描器未配置 | 文件格式与内容预检不能替代病毒查杀 | 接入隔离环境中的真实扫描器后，增加 clean/detected/error 集成测试 |
| 项目范围大 | 容易形成不可演示的半成品 | 严格按阶段最小闭环和验收矩阵推进 |
| 模型输出不稳定 | 自动化测试可能波动 | Fake 模型、Schema 校验、确定性规则和黄金数据优先 |
| 地区/权限过滤遗漏 | 造成错误证据引用 | 检索前强制过滤，并建立反例集成测试 |

## 阶段 0 退出清单

- [x] Git 仓库初始化完成，默认分支为 `main`。
- [x] 已记录空仓库、工具链和环境风险。
- [x] 已创建 `AGENTS.md`。
- [x] 已创建架构决策记录。
- [x] 已创建可执行阶段计划。
- [x] 已创建场景与工程验收矩阵。
- [x] 已写明产品与数据边界。
- [x] 已完成最终 Git/Diff 自查并将阶段状态更新为“已完成”。

## Frontend F2.6：对话优先 Agent（2026-08-09，待用户视觉确认）

- 根路由改为进入即对话，左侧保留材料与历史，中间承载连续自然语言会话，首次分析后右侧证据与风险在后续追问期间常驻。
- 新增对话 Agent 控制器和 `/api/agent-chat/turn`，由受控规划器决定直接回答、运行一条龙分析、政策 RAG 或公开网页搜索；复用既有工作流、证据链和安全门禁，不展示模型私有思维链。
- 默认 Fake Provider 下保持确定性离线演示；只有显式启用实时模型分析后才构建真实对话规划器，联网搜索仍由独立服务端开关控制。
- 验证：后端 620 项 pytest、Ruff、格式、mypy、密钥扫描、契约检查通过；前端 ESLint、212 项 Vitest、生产构建和 Real E2E 15 项通过。
- 详细范围、边界和遗留项见 [F2.6 对话优先 Agent](phase-f2-6-conversation-agent.md)。阶段需完成真实浏览器验收并获得用户确认后关闭。

## 最终录制一致性验收（2026-08-12）

- 范围：统一 Turn 1–5 的维度重叠与复合运行冲突语义，持久化采用的精确政策证据，并确保 Word/Excel 与最终会话状态一致。
- Turn 1 规则修正：两项运行任务的时间窗口、飞行高度区间和作业空间均明确重叠时，确定性规则生成 1 条 `TEMPORAL_ACTIVE_OVERLAP`；共享无人机/空域仅表示潜在资源竞争，不再据此生成 `implicit_dependency`，巡查与配送也不因对象均为无人机而判为重复需求。
- 实测：使用原始录制输入经 Real DeepSeek 同步接口复验，回答为“综合运行冲突已形成（engine relation 1 项）”，落库冲突字段为 `constraints.altitude`、`spatial_scope`、`time_window`，协调建议为调整时间窗口。
- 验收：全新 CID 的 Real DeepSeek 浏览器流程、Recording UI Smoke、Jinan Golden、Competition Acceptance 13/13、零 LLM 导出一致性检查均通过。
- 状态：可以录制；未 commit、tag、push、部署或创建外部资源。

## Jinan Golden Export 与展示层验收（2026-08-13）

- 统一以 `ConversationState -> Analysis Snapshot -> Export DTO` 为 Word/Excel 的唯一数据源，展示层使用 `displayName`，内部 requirement ID 仅保留在引擎和 DTO 内部字段。
- Word/Excel/UI 统一按 Original 输入顺序展示“公安部门无人机巡查任务”、“物流部门无人机配送任务”；冲突解释与 Excel 判断依据不再输出 UUID、`operate`、`left_id/right_id` 等内部字段。
- Word 风险章节已分离免责说明，字体保持宋体、黑色、单倍行距；Policy Excel 固定为政策名称/支持状态/摘要/出处四列，不展示整段 OCR。
- 全新 CID `50e92d60-161e-431d-83a9-ac4ec7b0cf2f` 已通过 Real DeepSeek 真实 UI Turn1–5，并从同一 UI 任务导出 Word/Excel；最终文件与截图位于 `frontend/output/playwright/jinan-golden-export/`。

## Frontend F2.10：政务协同工作台视觉重构（2026-08-10，待用户视觉验收）

- 将工作区重构为固定 64px TopBar 与“300px 材料和任务 / 中央 Agent 主交互 / 350px 证据和风险”桌面三栏，不恢复传统后台 Dashboard，也不做 ChatGPT 气泡流。
- 一个 Agent Turn 仅使用一个主任务容器；阶段与执行记录仅由真实 `AgentTurnEvent` / SSE action 动态映射，未执行的阶段不展示，不输出模型私有思维链。
- 右栏桌面常驻；风险仅展示与当前选中关系直接关联的政策证据，空状态只保留一段说明。未获后端支持的“仅基于已选文件”和“分析模式”控件未渲染。
- 本阶段只修改前端组件、样式、交互展示与 SSE UI 映射；Agent Runtime、SSE 协议语义、ConversationState、Pipeline、RAG 和政策证据链保持不变。
- 已验证：ESLint 通过、Vitest 218 项通过、生产构建通过、F2.10 Playwright 视觉用例 1 项通过；已输出 1700×960、1440×900、空闲、完成分析和连续追问截图。全量旧 Mock/Real E2E 尚未在本阶段完成回归，不标记为通过。
- 详细实现与验收图见 [F2.10 政务协同工作台](phase-f2-10-government-workspace.md)。阶段状态：**AWAITING VISUAL ACCEPTANCE**。

### F2.10.1 补充（2026-08-10，待用户视觉验收）

- Composer 改为中央主区固定底部，只有 ConversationTimeline 滚动；F2.10.1 Playwright 使用 viewport screenshot 验证 1700×960 和 1440×900，不使用 `fullPage:true`。
- 新增只读 `GET /api/knowledge/documents`，只读出真实已索引公开/合成 RAG 文档的安全元数据；左栏按真实 document ID 引用、jurisdiction、其他索引文档排序，不改变任何 RAG 或 Policy Evidence 行为。
- F2.8 改为确定性自然语言表达层，只表达既有 Pipeline/Evidence/Suggestion 结果；不重新判断风险或生成证据。requirement ID 优先映射任务标题，UUID regex 仅为最终展示防线。
- 验证：后端 739 pytest 通过；前端 222 Vitest、ESLint、构建和 F2.10.1 视口 Playwright 通过。全库 Ruff/mypy 的既有冻结模块问题如实保留在阶段文档中。
