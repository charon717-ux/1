# 阶段二：统一需求约束模型与确定性跨部门关系分析内核

## 概述

本阶段把“跨部门需求冲突分析”从概念落地为一个**可测试、可解释、可复现**的**确定性**能力。核心约束：不使用自由 LLM 判断、不使用复杂 Tool Calling、不使用 ReAct 循环、不引入图数据库（Neo4j）、不调用任何付费 LLM/Embedding/Reranker API。整套分析在内核层完全由确定性 Python 代码完成，可在 Fake 离线模式下运行，结果可逐条解释（每条关系/问题都带 `rule_id`、依据字段和稳定 ID）。

分析流水线：

`统一需求模型` → `需求标准化（Adapter）` → `候选需求对生成（O(n²)）` → `确定性规则检测（17 对联+7 单元）` → `依赖关系图构建（Kahn 拓扑+迭代环检测）` → `结构化分析结果` → `单元测试 + 黄金集评测`。

## 修改内容

### 1. Git 工作区与分支

- 创建分支 `phase-02-deterministic-conflict-core`（基于阶段一基线 `79b1476`）。
- 分 6 个提交推进：schemas → adapter/comparison → engine/rules → dependency graph → service/api → eval/runner。
- 未覆盖、丢弃或重置任何已有代码；工作树在阶段末尾保持干净。

### 2. 统一需求约束模型（schemas）

- 新增 `app/schemas/requirement_relations.py`：
  - `NormalizedRequirement`：跨部门比较的统一入参模型（`extra="forbid"`）。字段包含 `requirement_id`、`source_requirement_id`、`department`、`action`、`object_name`、`scenario_type`、`spatial_scope`（region_codes / named_areas / excluded_areas / exclusive_use）、`time_window`、`prerequisites`、`resources`（resource_type / resource_id / usage_mode / purpose）、`policy_constraints`、`responsible_departments`、`exclusive_lead`、`claims_sole_approval`、`constraints`、`raw_text`。
  - 关系/问题/分析响应模型：`RequirementRelation`、`RequirementIssue`、`DeferredCheck`、`ConflictAnalysisSummary`、`DependencyGraphResult`、`ConflictAnalysisResponse`。
  - 三态判定在比较层完成，模型只承载结论；关系 ID 与分析 ID 通过 SHA-256 确定性生成。
- 新增 `app/schemas/requirement_analysis.py`：分析与评测相关的辅助响应结构（与阶段一可追溯需求草稿模型解耦，避免污染既有抽取链路）。

### 3. 需求标准化与确定性比较（adapter / comparison）

- 新增 `app/domain/requirement_adapter.py`：`RequirementDraft → NormalizedRequirement` 的适配器。纯字段映射与规范化（地区码归一、时间窗口解析、资源/政策约束拆包），**不调用 LLM、不做任何猜测**。无法映射的字段保持为空，交由下游三态比较判定为“未知”。
- 新增 `app/domain/comparison.py`：确定性比较助手，全部采用**三态返回（`True`/`False`/`None`）**：
  - `None` 表示“信息不足，无法判定”，**绝不**被当作冲突。
  - 时间窗口重叠考虑跨午夜（分钟级区间求交）；空间范围重叠对空集返回 `None`（因此不同的 region 不会误报冲突）；资源匹配要求两侧都有 `resource_id`；政策允许/禁止冲突在时间未知时仍保留冲突但置 `requires_human_review=True`。

### 4. 确定性规则引擎（engine / rules）

- 新增 `app/domain/conflict_rules/base.py`：
  - `ConflictRule` / `IssueRule` Protocol 接口，统一 `rule_id`、`description`、结构化 `evaluate`（成对或单元）。
  - `DeterministicConflictEngine`：O(n²) 枚举候选需求对 → 逐条规则评估 → 按 `(rule_id, 需求对)` 哈希去重 → 稳定排序。所有控制流（循环上限、稳定顺序、确定性 ID）由代码保证。
  - `ENGINE_VERSION` 常量；`EngineStats` 统计；`RuleEvaluationError` 错误码。
- 规则按职责拆分（`app/domain/conflict_rules/`）：
  - `duplicate.py`：完全归一重复、高字段重叠重复。
  - `temporal.py`：允许/禁止时间重叠、共享排他资源时间重叠、前置依赖顺序违反。
  - `spatial.py`：允许/禁止空间重叠、要求/排除空间重叠、排他使用重叠。
  - `resource.py`：资源排他双占、资源不兼容用途（`RESOURCE_CAPACITY_EXCEEDED` 设计为已延期检查，见遗留项）。
  - `responsibility.py`：多排他牵头、审批权属冲突、缺失牵头（单元）。
  - `policy.py`：允许/禁止政策冲突、要求但缺证据（单元）。
  - `dependency.py`：显式引用依赖、作业需场地、作业需应急预案、数据共享需授权。
  - `information_gap.py`：空间/时间/资源身份/责任/政策证据 5 类缺项提示（单元，可用 `analyze(...)` 参数关闭）。
- 启用规模：**17 条成对规则 + 7 条单元规则**，1 条延期检查（`RESOURCE_CAPACITY_EXCEEDED` 诚实报告而非伪造）。

### 5. 依赖关系图（dependency graph）

- 新增 `app/domain/dependency_graph.py`：由显式依赖与作业-场地/作业-预案/数据-授权等结构化依赖边构建有向图。
  - 使用 **Kahn 拓扑排序**判定可排序性；用**迭代环检测**（不依赖 networkx）识别闭环。
  - 输出 `DependencyGraphResult`：节点、边、是否含环、环路径、拓扑序。冲突类关系（见 `ConflictAnalysisResponse._CONFLICT_RELATION_TYPES` 的 5 类）不进入依赖边。

### 6. 服务层与 API（service / routes）

- 新增 `app/services/requirement_relation_service.py`：`RequirementRelationService` 编排——加载草稿 → 适配标准化 → 引擎分析 →（可选）过滤 `INFORMATION_GAP` → 构建依赖图 → 组装 `ConflictAnalysisResponse`。错误统一为 `RequirementRelationError(ValueError)`，带 `code` / `message` / `status_code`。
- 新增 `app/api/requirement_relation_routes.py`：`POST /api/requirement-relations/analyze`，请求携带需求 ID 列表（≥2 个互异）与可选 `include_information_gaps` 开关。
- 接入 `app/api/dependencies.py`（DI `get_requirement_relation_service`）、`app/exceptions.py`（错误处理器）、`app/main.py`（路由挂载）。

### 7. 黄金集与确定性评测（eval / benchmark）

- 新增 `data/eval/conflict_rules_v1.json`：`version: "conflict-rules-v1"`，`data_classification: "synthetic"`（合成数据，非真实政府资料）。共 **25 个案例 / 51 条合成需求**，覆盖全部 17 条启用成对规则；含 5 个负例（期望关系为空）与 1 个三节点环例（期望 `has_cycle: true`）。
- 新增 `app/evaluation/conflict_rules_benchmark.py`：确定性评测器。
  - 指标（12 项）：需求对精确率/召回率/F1、关系类型准确率、规则准确率、负例误报率、依赖边精确率/召回率/F1、环检测准确率、Schema 合法率、平均延迟(ms)。
  - 运行 `build_default_engine().analyze` + `build_dependency_graph`，与数据集期望逐项比对；结果通过 SHA-256 摘要 `crb-{sha256[:16]}` 复现。
  - 产出 `write_benchmark_json` / `write_benchmark_markdown`（中文报告，含安全免责声明“不构成任何真实飞行批准”）。

## 文件清单

| 文件 | 操作 | 说明 |
|---|---|---|
| `app/schemas/requirement_relations.py` | 新增 | 统一需求约束与关系/分析响应模型 |
| `app/schemas/requirement_analysis.py` | 新增 | 分析与评测辅助响应结构 |
| `app/domain/requirement_adapter.py` | 新增 | 草稿→统一模型适配器（无 LLM） |
| `app/domain/comparison.py` | 新增 | 三态确定性比较助手 |
| `app/domain/conflict_rules/__init__.py` | 新增 | 规则注册表与默认引擎构建 |
| `app/domain/conflict_rules/base.py` | 新增 | 引擎基类与 Protocol 接口 |
| `app/domain/conflict_rules/duplicate.py` | 新增 | 重复类规则 |
| `app/domain/conflict_rules/temporal.py` | 新增 | 时间类规则 |
| `app/domain/conflict_rules/spatial.py` | 新增 | 空间类规则 |
| `app/domain/conflict_rules/resource.py` | 新增 | 资源类规则（含延期检查） |
| `app/domain/conflict_rules/responsibility.py` | 新增 | 责任类规则 |
| `app/domain/conflict_rules/policy.py` | 新增 | 政策类规则 |
| `app/domain/conflict_rules/dependency.py` | 新增 | 依赖类规则 |
| `app/domain/conflict_rules/information_gap.py` | 新增 | 缺项提示规则（单元） |
| `app/domain/dependency_graph.py` | 新增 | 依赖图与环检测（无 networkx） |
| `app/services/requirement_relation_service.py` | 新增 | 分析服务编排 |
| `app/api/requirement_relation_routes.py` | 新增 | `POST /analyze` 端点 |
| `app/api/dependencies.py` | 修改 | 注入 `RequirementRelationService` |
| `app/exceptions.py` | 修改 | 注册 `RequirementRelationError` 处理 |
| `app/main.py` | 修改 | 挂载关系分析路由 |
| `data/eval/conflict_rules_v1.json` | 新增 | 25 案例合成黄金集 |
| `app/evaluation/conflict_rules_benchmark.py` | 新增 | 确定性评测器 |
| `tests/unit/test_comparison.py` | 新增 | 比较助手测试 |
| `tests/unit/test_requirement_adapter.py` | 新增 | 适配器测试 |
| `tests/unit/test_conflict_rules.py` | 新增 | 规则引擎测试 |
| `tests/unit/test_dependency_graph.py` | 新增 | 依赖图与环检测测试 |
| `tests/unit/test_conflict_rules_benchmark.py` | 新增 | 评测器测试（5 项） |
| `tests/integration/test_requirement_relation_api.py` | 新增 | 端点集成测试（6 项） |
| `docs/phase-2-deterministic-conflict-core.md` | 新增 | 本文档 |
| `README.md` | 修改 | 更新已实现/未实现功能 |

## 测试结果

| 项目 | 结果 | 说明 |
|---|---|---|
| 后端 pytest | 通过 | 249 项（较阶段一 +114；覆盖率 86.45%，≥80% 要求达标） |
| Ruff lint | 通过 | 无违规 |
| Ruff format | 通过 | 156 文件合规 |
| mypy | 通过 | 105 源文件，无类型错误 |
| 冲突规则基准 | 通过 | 25/25 案例，pair_f1=1.0，edge_f1=1.0，负例误报率=0.0，环检测准确率=1.0，Schema 合法率=1.0 |

## 确定性评测结果（conflict-rules-v1）

- Provider：Fake（离线，内核不依赖任何模型）
- 数据集：25 案例 / 51 条合成需求 / 5 负例 / 1 三节点环例
- 覆盖：17 条启用成对规则全部被案例命中
- 全部 12 项指标达到确定性目标（完美分），且跨多次运行可复现
- 指标为合成黄金集上的确定性内核结果，**不代表真实跨部门业务效果**，不应用于真实飞行批准或政府决策

## 未解决问题 / 遗留项

1. **`RESOURCE_CAPACITY_EXCEEDED` 延期**：资源容量上限检查已设计但无可靠数据源（真实容量/占用为内部未公开信息），按 AGENTS.md 安全边界**诚实延期**，在响应中作为 `deferred_checks` 返回，而非伪造结果。
2. **仍无“冲突协调 Agent”**：本阶段只交付确定性分析内核与 API；是否由第三个 Agent 消费该内核做协调建议、是否用 LLM 生成自然语言解释，属于后续阶段决策，不在本阶段范围。
3. **数据集规模有限**：25 案例为面试展示用最小闭环，不能视为泛化保证。
4. **未 push、未部署公网**：按 AGENTS.md 阶段门禁，未经用户明确确认不跨阶段、不 push、不发布。

## 第三阶段入口条件

- [x] Git 工作区干净（阶段二 6 提交已落地）
- [x] 统一需求约束模型与确定性内核可用
- [x] 17 成对 + 7 单元规则启用，1 延期检查诚实报告
- [x] 依赖图与环检测可用（无外部图数据库）
- [x] 分析 API 与集成测试通过
- [x] 合成黄金集 + 确定性评测器通过（12 项指标确定性达标）
- [x] 后端测试 249 项 + 覆盖率 86.45% + ruff + mypy 全绿
- [ ] 用户确认是否进入第三阶段（协调 Agent / 解释生成 / 真实容量接入）
- [ ] push 与公网发布需用户明确授权
