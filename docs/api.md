# API 摘要

交互式完整契约由 FastAPI 在 `/docs` 和 `/openapi.json` 自动生成。错误统一为 `{"error":{"code":"...","message":"..."}}`；请求校验错误不回显无效原文。

| 路径 | 方法 | 用途 |
|---|---|---|
| `/health` | GET | 进程健康 |
| `/ready` | GET | 数据库就绪 |
| `/api/documents/upload` | POST | 文件预检、解析或隔离 |
| `/api/imports/excel` | POST | Excel 逐行校验 |
| `/api/interviews` | POST | 创建访谈会话 |
| `/api/interviews/{id}/answers` | POST | 合并回答并重算缺项 |
| `/api/interviews/{id}/draft` | PATCH | 人工编辑白名单字段 |
| `/api/interviews/{id}/confirm` | POST | 确认完整需求 |
| `/api/knowledge/documents` | POST | 安全入库、切分和索引 |
| `/api/knowledge/search` | POST | 过滤优先混合检索 |
| `/api/agent-runs` | POST | 启动有界三 Agent 工作流 |
| `/api/agent-runs/{id}` | GET | 读取匹配、POC 与状态 |
| `/api/agent-runs/{id}/trace` | GET | 读取脱敏 Trace |
| `/api/agent-runs/{id}/confirm` | POST | 最终人工确认或退回 |
| `/api/evaluations/run` | POST | 执行当前版本的 47 条批量评测，返回 201 |
| `/api/providers/status` | GET | 返回实际 provider、模型、Embedding 维度/profile 和配置状态，不返回密钥 |
| `/api/evaluations/summary` | GET | 读取最新或提交的基线报告 |
| `/api/evaluations/runs/{id}` | GET | 按运行 ID 读取报告 |

评测运行会写入忽略版本控制的 `artifacts/evaluation`；提交到仓库的基线位于 `data/eval/results/evaluation-v1.json`，由 CLI 自动生成，不应手改。

`/api/providers/status` 的 `runtime_mode=real` 表示至少一个真实 provider 被选择，不等于所有组件均配置完成，也不等于真实评测已通过。调用方应分别检查 `llm`、`embedding` 和 `reranker` 的 `configured` 字段。
