# NEXT-STEPS — 继续工作交接（2026-08-10）

> 本文件是**自包含**的交接入口。新会话或其他智能体接手前，先读本文件 + `AGENTS.md`，再按需深入下文索引的文档。它记录「当前状态 → 已完成 → 剩余工作 → 约束 → 验证命令 → 已知坑」。
>
> **2026-08-09 收尾完成**：T1 演示脚本/PPT、T2 济南场景真实模型评测、T3 语义精确率阈值实测均已闭环（见 `docs/TASKS-TOMORROW.md`）。

## 1. 当前状态

- **仓库**：`github.com/zhaowenbo1520/low-altitude-requirement-agent`（PRIVATE）
- **分支**：`codex/frontend-f2.5-unified-workbench`（含今日未提交改动：T1/T2/T3 收尾 + 测试修正）；主分支 `phase-03-hybrid-conflict-agent`
- **项目**：第八届中国研究生AI创新大赛 · **济南地方赛道**（13+34 产业链、中国算谷、低空经济、智能网联、工业大模型）
- **最近提交**（`git log --oneline -4`）：
  - `c75a3a8` docs: add TASKS-TOMORROW for 2026-08-09 remaining wrap-up
  - `b455b9e` docs: mark Phase 4B precision gate (P2-5) complete; correct remaining-work
  - `2bfc2ea` feat(websearch): P2-6B runtime .gov.cn web search tool ← **产品愿景闭环**
  - `cbdb3e7` feat(pipeline): P2-6A one-shot natural-language requirement pipeline
  - `748083a` fix(eval): P2-5 semantic-precision confidence gate

## 2. 基线体检结论（2026-08-08 全部实测通过）

质量门全绿，代码层健康。之前所有 Real E2E 失败均定位为**环境故障 + 两处小配置/类型问题**，非业务 bug：

| 门禁 | 结果 |
|---|---|
| pytest | 609 passed |
| ruff check / format | 通过 |
| mypy（`app scripts conftest.py`） | **168 文件 0 错** |
| 密钥扫描 / 前后端契约 | 通过，无漂移 |
| eslint / vitest / build | 通过 / 229 passed / green |
| Mock E2E | 13/13 |
| **Real E2E（默认配置）** | **15/15（39.7s）** |

## 3. 已完成修复（无需重做）

- **Real E2E 配置缺陷**：`frontend/playwright.config.ts` real 项目补 `workers: 1`。原因：real 项目 3 个 spec（hybrid-real / real-cancel-timeout / policy-evidence-real）共享**同一个 E2E 后端进程**的全局 `_Scenario` 状态（`delay_ms` / `forced_final_status`），并行 worker 会让一个文件的场景污染另一个文件的请求 → 间歇性 8s 客户端超时。
- **mypy 4 错**：`scripts/run_e2e_backend.py` 87/411/425 行 —— `analyze()` override 补 `payload: HybridConflictAnalysisRequest -> HybridConflictAnalysisResponse`、删失效 `# type: ignore[override]`、两个场景端点补返回标注。
- **C 盘应急**：曾 0 字节，清 npm/pip/Temp 缓存后恢复到 4.5GB（详见 §7）。

## 4. 剩余工作（按优先级）

### 最终愿景（产品形态，2026-08-08 对齐）

> **对话式需求工程系统**：用户在对话框用自然语言提出需求 → 智能体对话澄清（访谈）→ 联网搜索 + 政策库检索 → 多智能体冲突/依赖分析 → 输出分析结论 + Word/Excel 报告。

**现状 vs 愿景差距**（已核实代码）：

| 愿景环节 | 现状 |
|---|---|
| ① 自然语言对话输入 | ✅ P2-6A 工作台「自然语言对话」tab（一条龙抽取→冲突→证据→报告） |
| ② 联网搜索 | ✅ P2-6B `search_web` 工具（公开 .gov.cn + 来源校验 + 缓存，`LARA_ALLOW_WEB_SEARCH` 门控） |
| ③ 政策库检索 | ✅ Phase 4A 完整（证据链 + 适用性 + 页码定位） |
| ④ 分析回答 | ✅ 9 节点 HybridConflictWorkflow + 人类评审 |
| ⑤ 报告导出 Word/Excel | ✅ P1 已交付（导出按钮复用；详见 P1 完成记录） |

**结论**：产品愿景全部环节已闭环。2026-08-09 收尾的剩余可做项（演示脚本/PPT、济南场景评测、
语义精确率阈值实测）均已闭环——均非代码缺口。

### P0 — 数据侧（✅ 已完成 2026-08-08）

1. **济南/山东省低空政策语料摄入 ✅**
   - 新增 3 份**真实公开源**（https + .gov.cn + 已下载校验）到 `data/public/policies/phase8_sources.json`（26→29 源）：
     - `jinan-low-altitude-implementation-2024` 济南市低空经济高质量发展实施方案（2024-11-06）
     - `jinan-low-altitude-implementation-2024-interp` 该方案政策解读（2024-11-07）
     - `shandong-low-altitude-implementation-roundup-2025` 山东省交通厅：日照/青岛/济南/枣庄相继印发方案（2025-03-14）
   - `knowledge_documents` 30→**33** 行（jinan 3 份 / shandong 1 份）。`phase8_sources.lock.json` 含真实 sha256。
   - 重现：`python -m app.cli.policy_source_snapshots verify && python -m app.cli.policy_source_snapshots index`
2. **政策证据 backfill（Phase 4A）✅**
   - 新增 `scripts/seed_policy_evidence.py`（dry-run 默认，`--write-db` 写 `local-dev.db`；幂等 upsert）。用确定性 `build_policy_document_and_version` 从真实语料构建 **7 份政策**（济南办法/实施方案 + 民航法/无人机暂行条例/CCAR-92/空域分类/通航装备方案），按 `knowledge_document_id` 关联，`effective_from` 取自正文或 manifest。
   - 结果：`policy_documents`=7、`policy_versions`=7、`policy_jurisdiction_scopes`=2（均 >0）；`GET /api/policy-evidence/policies/{id}/versions` 返回真实数据。
   - 重现：`python -m scripts.seed_policy_evidence --write-db`
3. **过程中发现并修复的 2 处集成缺口（代码，已带测试）**
   - `/api/policy-evidence/search` 真实依赖 500：`get_policy_version_provider` 误用 `@asynccontextmanager`（FastAPI yield 依赖）。已移除装饰器（`app/api/policy_evidence_routes.py`）。测试曾 override 依赖掩盖了该 bug。
   - **slug/GB 码双命名约定缺口**：知识库/需求用 slug（`jinan`/`national`…），适用性判定只认 GB 码 → slug 查询对全部政策证据判 `jurisdiction_mismatch`。已在 `query_context_from_jurisdiction_id` 加 `_JURISDICTION_SLUG_CODES` 映射（`app/services/policy_applicability.py`），济南链路现返回 `applicable`。新增 5 个单测。
   - 验证：jinan 查询 `/api/policy-evidence/search` → 命中济南办法（applicable/effective 2026-03-01）+ 实施方案（applicable），解读正确标 missing_metadata。

### P1 — 产品收尾（必做，演示直接相关）

4. **人工视觉验收 F2.5 统一工作台 ✅ 已完成 2026-08-08（P1-1）**：桌面形态、视觉质量（勿做成模板感）、对照 5 个真实场景走一遍。相关：`frontend/src/features/AgentWorkspace/`、`frontend/src/fixtures/realApiScenarios.ts`；报告见 `docs/visual-acceptance-f25.md`。
5. **报告导出 Word/Excel ✅ 已完成 2026-08-08（P1-2）**：`python-docx` + `openpyxl` 生成「需求清单 / 冲突结论 / 政策证据」报告；新增下载端点 + 前端导出按钮。
6. **演示脚本/PPT 更新到 F2.5 ✅ 已完成 2026-08-09（T1）**：`docs/demo-script.md` 对齐当前工作台 + 现场演示流程 + 一句话卖点（济南专项叙事）+ 联网搜索能力展示章节；补拍对话 tab/一条龙/导出截图。
7. **真实模型评测补济南专项场景 ✅ 已完成 2026-08-09（T2）**：黄金集 v1.1→v1.4（新增 3 条济南案例 + 5 处标注修正 + business_problem 移出严格匹配）；真实模型（deepseek-v4-flash）21 条全跑 **17/21 逐项全过，ready**；剩余失败定位为标注选择分歧 + 采样噪声。报告 `docs/deepseek-v4-flash-real-evaluation-v1.4.md`。

### P2 — 看时间（按序，时间紧则砍）

8. **对话入口 + 一条龙串联（最终愿景核心）**：
   - **P2-6A ✅ 已完成 2026-08-08**：`POST /api/pipeline/run` 接受 1–5 条自然语言需求，单轮抽取 → 自动确认 → 混合冲突分析 → 政策证据 → 报告可导出，一次返回 `{ sessions, analysis, notes }`。
     - 后端：`app/schemas/pipeline.py`、`app/services/requirement_pipeline_service.py`、`app/api/pipeline_routes.py`；`InterviewService` 新增 `single_shot=True`（不追问、缺省字段 defer 后确认，`auto_complete`）；E2E harness 用镜像仓库把抽取草稿写进共享需求仓库（复现 SQL 同表语义）。
     - 前端：`src/api/pipeline.ts`（`runPipeline` + `splitRequirementBlocks`）；`Composer` 真实后端新增「自然语言对话」tab（`#ws-pipeline-text`，多条用空行分隔）；`AgentWorkspace.handleSubmit` pipeline 分支复用 `startRun/completeRun` 状态机，`pipelineSource` 标记禁止错误重跑。报告导出按钮直接复用。
     - 测试：后端 +9（pytest 573→582）、前端 +8（vitest 221→229）、Real E2E +1（`pipeline-real.spec.ts`，15/15）。fake 抽取模型标题补动作词「开展」，使 E2E/demo 出 `completed`。
   - **P2-6B ✅ 已完成 2026-08-08**：运行时 WebSearch 工具（`search_web`，语义智能体第二证据工具）。
     - 后端：`app/security/web_fetch.py`（异步 SSRF 防护 + 有界抓取 + 文本抽取，从快照管线提取）；
       `app/services/web_search_service.py`（真实 + Fake）；`app/tools/web_search_tool.py`；
       `app/prompts/semantic_conflict_v3.py`（双证据工具指引）；`allow_web_search` 门控（默认关）。
     - 发现机制：对 `phase8_sources.json` 清单做字符 bigram 重叠评分（无分词库、确定性、诚实）；
       抓取经 SSRF 校验 + 5MB 上限；`data/public/web_search/` 缓存（raw/ + processed/ + sha256 index）。
     - 管线：无独立客户端开关，联网搜索随 `enable_policy_evidence` + 服务端 `allow_web_search` 注册；
       响应 `web_search_used` 据 agent_trace 如实报告（代码评审收敛：移除易误导的
       `enable_web_search` 请求字段）。
     - 测试：后端 +31（pytest 582→613）、mypy 163→168 文件；前端无改动；Real E2E 15/15（harness 注入 Fake）。
     - 详见 `docs/phase-p2-6b-web-search.md`。现场演示需管理员显式 `LARA_ALLOW_WEB_SEARCH=true`。
9. **~~联网搜索（最终愿景，最后）~~ ✅ 已由 P2-6B 完成**：运行时 WebSearch 工具，仅公开 .gov.cn 源 +
   来源校验 + 缓存（复用 snapshot/锁机制）。边界：仅公开数据。
10. **Phase 4B 语义冲突精确率优化 ✅ 已完成 2026-08-08（P2-5）**：确定性层 P=1.000/R=0.512 已到安全天花板；
    `SemanticConflictAgent` 新增 `min_confidence` 门控（低置信度具体结论 → 弃权 + 人工复核，不进 merge），
    修掉 `hybrid_full` 精确率从 1.0 崩到 0.477 的误报根因。详见 `docs/phase-4b-semantic-precision.md`。
    **真实模型门控实测 ✅ 已完成 2026-08-09（T3）**：`holdout-v2` 55 案例 `hybrid_full` + 0.5 门控
    （deepseek-v4-flash）实测 P=0.7500（未门控基线 0.4773）、R=0.5854、F1=0.6575，FP 23→8；
    门控有效分离 TP/FP。按用户决定接受 0.5 为实测默认，不再跑阈值扫描/A-B；对比混杂
    deepseek-chat→flash + prompt v1→v2 已在文档如实注明。产物：
    `artifacts/evaluation/semantic-conflicts-v1/real-holdout-v2-precision-gate/`。
11. **~~桌面壳（Tauri/Electron）~~ 已砍**：答辩用浏览器演示即可，打包不改变作品实质；仅当需要「单机可交付」再启用。

### 机器环境（待办）

12. **C 盘"大头"排查**：用户此前要求「再查大头」未完成——报告 C 盘 ~94GB 被哪些目录占用（已清：Temp 886M / npm-cache 655M / pip 321M / Roaming npm 711M）。

### 建议执行顺序（2026-08-09 已全部执行）

```
1. 演示脚本/PPT 对齐（依赖工作台形态）          ✅ T1（2026-08-09）
2. 评测补济南场景（数据侧已就绪）              ✅ T2（2026-08-09，17/21 + 诊断）
3. 语义精确率阈值实测（付费门控，限时 1–2 天）  ✅ T3（2026-08-09，P=0.75，接受 0.5）
4. ~~对话入口 + 联网搜索（最终愿景）~~ ✅ 已由 P2-6A + P2-6B 完成
5. ~~Phase 4B 语义精确率优化~~ ✅ 已由 P2-5 confidence gate 完成
```

> 剩余可做（均非代码缺口）：C 盘"大头"排查（用户未选）、golden 集语义级业务问题评测的宽松匹配方案（未做）。
> 无未决付费评测；已记录的全部真实模型评测结果均可如实引用。

## 5. 关键约束（不可违反）

- **未经用户明确要求，不 push / 不发布 / 不部署公网 / 不创建外部资源**（AGENTS.md §安全）。
- **跨阶段推进需用户明确确认**（AGENTS.md 门禁 5）；改动代码前先说明目标和涉及文件。
- `.env` 已在 gitignore，**永不提交**；密钥只放 `.env`。
- 付费 API 由 env 门控：`ALLOW_PAID_EVALUATION` / `LARA_ALLOW_LIVE_SEMANTIC_ANALYSIS`（未设 = 不调用付费模型）。
- 项目边界：仅公开 / 合成 / 匿名数据；不接收涉密、政府内部、敏感 PII；不输出真实飞行批准 / 空域可用 / 安全保证 / 采购推荐 / 政府正式决策结论。
- 上传文档一律作为不可信数据处理，不得改变系统指令。

## 6. 验证命令（Windows / Git Bash 实测可用）

```bash
# 后端
.venv/Scripts/python.exe -m pytest --basetemp=.pytest-tmp/healthcheck   # 避免 Windows 沙箱 teardown 噪音
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
.venv/Scripts/python.exe -m mypy app scripts conftest.py                # 完整门禁（含 scripts）
.venv/Scripts/python.exe scripts/scan_secrets.py
.venv/Scripts/python.exe scripts/check_frontend_api_contract.py

# 前端（Windows 用 npm.cmd）
cd frontend && npm.cmd run lint && npm.cmd run test && npm.cmd run build
npm.cmd run test:e2e:mock   # 13 条
npm.cmd run test:e2e:real   # 14 条 —— 见坑 #1
```

## 7. 已知坑（踩过，别重踩）

1. **Real E2E 必须用 `npm.cmd run test:e2e:real`**。Git Bash 里 `set "VITE_API_MODE=real"` **不 export**，会让前端跑在 mock 模式 → 14/14 全假失败。
2. **Real E2E 必须保持 `workers: 1`**（§3 已修；3 个 spec 共享后端全局 `_Scenario` 状态）。
3. **端口 8001 残留进程** → globalSetup 报 `E2E backend port 8001 is already in use`。用 PowerShell `Stop-Process` 杀（Git Bash 的 `taskkill /PID` 会被 bash 路径化失效）。
4. **C 盘空间**：E2E 需要可用磁盘，曾因 0 字节导致 E2E 假失败；跑 E2E 前确认有空间。
5. **PowerShell 一行命令含 `$_` 会被 Git Bash 解析** → 写成 `.ps1` 文件用 `-File` 跑。
6. Playwright 用系统 Microsoft Edge（`PLAYWRIGHT_CHANNEL=msedge`），无需下载 chromium。

## 8. 相关文档索引

- 总览：`docs/PROJECT_PLAN.md`、`docs/product-scope.md`
- 政策证据链：`docs/phase-4a-policy-evidence-chain.md`、`docs/frontend-f2-policy-evidence-details.md`
- 前端契约/工作台：`docs/frontend-f2-api-contract.md`、`docs/frontend-f2-policy-contract.md`
- 评测：`docs/deepseek-v4-flash-real-evaluation-v1.4.md`（济南专项，2026-08-09）、`docs/real-model-evaluation-status.md`
- 语义精确率门控实测：`docs/phase-4b-semantic-precision.md`（T3，P=0.75）
- 对话入口/一条龙：`docs/phase-p2-6a-requirement-pipeline.md`
- 联网搜索：`docs/phase-p2-6b-web-search.md`
- 演示：`docs/demo-script.md`、`docs/demo-conversation-templates.md`
- 数据边界：`docs/data-policy.md`、`docs/security.md`

## 9. 当前未提交阶段：Frontend F2.6 对话优先 Agent（2026-08-09）

- 已将根路由切换为 Agent 对话入口，移除用户必须手工选择分析模式的交互；左侧材料与历史保留，首次分析后右侧证据与风险在追问期间保留。
- 后端新增 `/api/agent-chat/turn` 和对话规划/工具控制层，复用一条龙分析、政策 RAG 与公开网页搜索；外部模型和联网能力继续受显式配置门禁约束。
- 自动化基线：后端 620 passed；前端 212 passed；Real E2E 15 passed；Ruff、format、mypy、ESLint、build、密钥扫描和契约检查均通过。
- 接手时先读 `docs/phase-f2-6-conversation-agent.md`。8000 后端与 5173 前端已启动，Playwright 已完成首轮分析与继续追问；剩余工作只有用户确认是否关闭 F2.6。

## 10. 当前阶段：Frontend F2.10 政务协同工作台（2026-08-10）

- 已完成 64px TopBar、300/中央/350 三栏、单 Agent Turn 主容器、大型中央 Composer、常驻证据风险栏的前端重构。
- 阶段条和执行记录由真实 SSE/Agent event 动态生成；风险证据按 relation type 与 requirement pair 精确关联，未把全部政策无差别塞入右栏。
- 隐藏无真实能力支撑的文件限定开关与分析模式；空闲右栏仅保留一段空状态说明。
- 当前验证：ESLint 通过、Vitest 218/218、生产构建通过、F2.10 Playwright 视觉用例通过。旧 Mock E2E 含 F2.5 选择器，首次回归因等待旧元素耗时而中止，不能标记为通过；Real E2E 本阶段未执行。
- 五张截图位于 `frontend/output/playwright/f2.10/`。接手时先读 `docs/phase-f2-10-government-workspace.md`，下一步是用户视觉验收后的定向微调与旧 E2E 选择器迁移。

### F2.10.1（2026-08-10，待用户视觉验收）

- 已修复中央 Composer：工作区、左右栏和中央时间线独立滚动，Composer 固定在 Agent 主区底部；视口 1440×900 实测 Composer `bottom=884`、document 无页面滚动、时间线可独立滚动。
- 已新增 `GET /api/knowledge/documents`，读取 33 份真实已索引的公开/合成 RAG 文档安全元数据；不返回正文/chunk/checksum/embedding/分数，不改 RAG 或政策证据逻辑。左栏使用真实 document ID 做“本轮引用”精确关联。
- F2.8 现为确定性自然语言表达层，不新加 LLM 调用；它只把既有 Pipeline/Evidence/Suggestion 转成连续回答。任务 ID 映射标题，最后再以 UUID regex 防御泄漏。
- 新证据：后端 739 pytest 通过；前端 222 Vitest、lint、build、F2.10.1 viewport Playwright 通过。截图在 `frontend/output/playwright/f2.10.1/`（`idle-1700x960.png`、`completed-1700x960.png`、`followup-1700x960.png`、`completed-1440x900.png`）。
- 已知全库门禁遗留：Ruff 被本轮前已有的 `app/main.py`、Planner/诊断脚本/测试格式问题阻断；全库 mypy 被冻结 `app/agents/conversation_planner.py` 的 `AgentAction` 非显式导出阻断。本次涉及文件 Ruff/format 与 mypy 均通过，未为清绿修改冻结模块。
