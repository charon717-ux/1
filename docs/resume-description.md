# 简历项目描述（保守版）

## 一句话

独立实现低空场景需求工程多智能体面试原型，将合成场景描述转为可追溯需求、过滤后证据、能力覆盖分析和需人工确认的 POC 草案。

## 可选要点

- 使用 FastAPI、Pydantic、SQLAlchemy/Alembic 和 React/TypeScript 构建模块化单体，覆盖对话访谈、五类文件入口、混合检索、三 Agent 有界工作流与人工门禁。
- 设计检索前置过滤，按数据等级、权限、地区、部门、场景和有效期隔离证据，并输出包含来源范围的结构化引用。
- 以确定性 Supervisor 控制 Agent 路由、超时、重试和修订上限；三个 Agent 使用不同工具和 Schema，支持审核退回与脱敏 Trace。
- 建立 47 条公开/合成黄金数据和 19 项批量评测指标，补充文档 Recall/Precision、Hit Rate、MRR、nDCG 与片段 Recall；基线运行 44/47 案例逐项完全通过，所有冻结门禁指标通过，并明确小样本、Fake Embedding 与本机延迟限制。
- 建立 121 项后端测试与前端 Vitest/Playwright 检查；本地验证真实 pgvector 容器从空库迁移至 Alembic `0005` 并通过 API 就绪检查，阶段 8 的 `0006` 在 SQLite 完成往返迁移。
- 设计 OpenAI-compatible LLM/Embedding/Reranker 适配层与双 Embedding Profile，保留 16 维离线基线并新增 1024 维语义向量增量回填，禁止跨模型向量混排。
- 构建 30 文档、120 查询的共享语料消融框架，比较关键词、向量、混合与重排链路；扩充并哈希锁定 30 份政府公开资料，本地实际入库 682 个分块。
- 接入 `deepseek-v4-flash` 完成 18 条合成需求访谈的真实在线调优/诊断；在版本化 Prompt 1.3 下取得 100% 场景分类、99.17% 关键字段严格准确率、100% 缺失信息召回与 Schema 通过率，17/18 案例逐项完全通过，并明确结果为同集调优、未经独立 holdout 验证。

## 不应写入简历的表述

不要声称“已在政府/低空项目落地”“提升真实业务效率”“达到生产准确率”“真实模型召回率达到某数值”“完成真实供应商推荐”“通过空域或安全验证”。DeepSeek 的真实数字只来自同一 18 条合成访谈调优/诊断样本，不是独立 holdout；阶段 8 的 120 问检索报告仍是离线链路诊断，不是真实语义模型效果。

## 证据索引

- 评测数据与报告：`data/eval/`、`docs/evaluation-report.md`
- 阶段 8 检索消融：`docs/retrieval-benchmark-v2.md`、`app/evaluation/retrieval_benchmark.py`
- DeepSeek 真实访谈评测：`docs/deepseek-real-evaluation-analysis.md`、`data/eval/results/deepseek-v4-flash-interview-prompt-v1.3.json`
- 公开政策快照：`data/public/policies/phase8_sources.json`、`data/public/policies/phase8_sources.lock.json`
- 三 Agent 与工作流：`app/agents/`、`app/services/agent_workflow.py`
- 安全与检索：`app/security/`、`app/services/knowledge.py`
- 自动化验证：`tests/`、`frontend/src/**/*.test.tsx`、`frontend/e2e/`
