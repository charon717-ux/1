# P2-6B 联网搜索（2026-08-08）

## 目标

给语义冲突智能体补上**实时联网搜索**：在离线政策语料（快照 + sha256 锁）之外，允许它在
分析时搜索**公开 .gov.cn 网站**获取最新 / 未索引内容。对应产品愿景「对话式需求工程系统」
中的「联网搜索 + 政策库检索」环节。

**边界（不可违反）**：仅公开数据；仅 HTTPS .gov.cn 源；来源校验 + 缓存（复用快照/锁机制）；
`LARA_ALLOW_WEB_SEARCH` 门控（默认关，不配置不发起任何外呼）；绝不编造结果。

## 架构

```
RequirementPipelineService ──> HybridConflictAnalysisService ──> ToolRegistry
                                                                      ├─ validate_requirement_completeness
                                                                      ├─ analyze_deterministic_relations
                                                                      ├─ search_policy_evidence  （离线语料，Phase 4A）
                                                                      └─ search_web              （实时 .gov.cn，P2-6B 新增）
                                                                            └─ WebSearchService
                                                                                 ├─ _discover   按 bigram 匹配清单（phase8_sources.json）
                                                                                 ├─ _fetch      经 SSRF 防护的异步抓取
                                                                                 └─ 缓存         raw/ + processed/ + index（sha256 校验）
```

`search_web` 是语义智能体的**第二个可选证据工具**（`allowed_tools` 从仅
`search_policy_evidence` 扩展为两者）。提示词 v3 明确：优先用离线语料，实时搜索只补
离线语料没有的最新 / 未索引辖区内容；两个工具都可能返回空，空即如实说明，不编造。

## 新增文件

| 文件 | 职责 |
|---|---|
| `app/security/web_fetch.py` | 从 `policy_source_snapshots.py` 提取的**异步** SSRF 防护 + 有界抓取 + PDF/HTML 文本抽取（CLI 同步版本语义不变） |
| `app/schemas/web_search.py` | `WebSearchArgs` / `WebSearchResult` / `WebSearchOutput`（严格 Pydantic） |
| `app/services/web_search_service.py` | 真实 `WebSearchService`（发现 → 抓取 → 缓存）+ `FakeWebSearchService`（演示/测试双） |
| `app/tools/web_search_tool.py` | `WebSearchTool(BaseTool)`，完全镜像 `SearchPolicyEvidenceTool` 模式 |
| `app/prompts/semantic_conflict_v3.py` | v2 冻结拷贝 + 双证据工具指引，`PROMPT_VERSION="semantic_conflict_v3"` |
| 测试 | `tests/unit/test_web_fetch.py`、`test_web_search_service.py`、`test_web_search_tool.py`、`tests/integration/test_web_search_pipeline.py` |

## 修改文件

| 文件 | 改动 |
|---|---|
| `app/config.py` | `allow_web_search`（默认 False，门控）、`web_search_timeout_seconds`、`web_search_max_bytes` |
| `app/schemas/pipeline.py` | `RequirementPipelineResponse.web_search_used`（真实报告工具是否触发） |
| `app/services/hybrid_conflict_analysis_service.py` | 构造注入 `web_search_service`；`_build_tool_registry` 仅当 `enable_policy_evidence and allow_web_search` 且注入了服务时注册 `WebSearchTool` |
| `app/agents/semantic_conflict_agent.py` | `allowed_tools += ("search_web",)`；`_call_tool`/`_summarize_tool` 适配 `WebSearchOutput`；默认 prompt 升 v3 |
| `app/services/requirement_pipeline_service.py` | 透传 `enable_web_search`；据 `agent_trace` 判定 `web_search_used`；未授权时追加诚实 note |
| `app/api/dependencies.py` | `get_web_search_service` 依赖 |
| `scripts/run_e2e_backend.py` | 注入 `FakeWebSearchService` + `allow_web_search=True` |

## 关键设计点

- **发现机制**：无分词库，用**字符级 bigram 重叠**对 `phase8_sources.json` 清单评分——
  对中文是确定性、语言无关的做法（"济南市低空经济实施方案" 与标题
  "济南市低空经济高质量发展实施方案" 虽有中间插入词，仍共享多数 bigram）。该清单本身就
  是快照管线锁定的同一份 HTTPS .gov.cn 源，发现不发明 URL。
- **抓取安全**：`validate_gov_url`（HTTPS + .gov.cn + DNS 仅全局 IP + 无凭据/仅 443 端口）
  在每次跳转前校验；`fetch_bounded` 流式 + 硬上限（`web_search_max_bytes`，默认 5MB）。
- **缓存**：`data/public/web_search/` 下 `raw/`（sha256 文件名）+ `processed/`（提取文本）+
  `web_search.index.json`（url → filename/sha256/text_hash/fetched_at）。命中时校验 sha256；
  超过 TTL（24h）重新抓取。与快照管线的校验语义一致。
- **诚实空结果**：发现为空 → `status="none"`；抓取失败只跳过该条不拖垮整次搜索；
  `FakeWebSearchService` 对未识别查询也如实返回 `none`，绝不编造命中。
- **门控**：**无独立客户端开关**——联网搜索随「政策证据检索」选项走（`enable_policy_evidence`），
  且需服务端 `allow_web_search=True` 两者皆满足才注册 `search_web` 工具（代码评审后收敛，
  避免一个「看起来能单独开关、实际被政策证据选项覆盖」的误导性字段）。`web_search_used`
  只如实报告工具是否真的触发，不猜测原因。

## 测试与门禁

- 后端新增 **27** 个测试（web_fetch 7 / service 7 / tool 5 / pipeline 集成 4 / hybrid 门控 4，
  含参数化安全用例）→ pytest **582 → 613**。
- ruff / format 全绿；mypy **168 文件 0 错**；密钥扫描 0；前后端契约无漂移。
- 前端无代码改动（无新增 UI 开关，按计划由服务端 env 门控）——vitest 229 / build 绿。
- **Real E2E 15/15**（E2E harness 注入 Fake 联网搜索，pipeline-real 全流程不破）。

## 诚实限制

- 实时搜索是「在已知公开 .gov.cn 源清单里匹配 + 抓取最新内容」，不是通用搜索引擎；
  对离线语料已覆盖的内容，仍优先走 `search_policy_evidence`（页码/版本定位）。
- 联网搜索**默认关闭**：需要现场演示时由管理员显式开启 `LARA_ALLOW_WEB_SEARCH=true`。
- 搜索结果不构成审批 / 许可 / 合规认定；所有语义结论均需人工确认。
