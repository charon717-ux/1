# 系统架构

## 总览

系统采用模块化单体：React 前端只调用 FastAPI；确定性服务控制安全、检索、工作流与人工门禁；三个 Agent 通过不同接口完成不同职责；Repository 隔离 SQLite 与 PostgreSQL/pgvector。

```mermaid
flowchart LR
  U["面试演示用户"] --> FE["React 工作台"]
  FE --> API["FastAPI API"]
  API --> SEC["上传与内容安全网关"]
  API --> INT["访谈与结构化抽取"]
  API --> RET["过滤优先的混合检索"]
  API --> SUP["确定性 Supervisor"]
  SUP --> A1["需求访谈 Agent"]
  SUP --> A2["区域能力匹配 Agent"]
  SUP --> A3["证据安全审核 Agent"]
  A2 --> RET
  SUP --> HITL["人工确认或退回"]
  SEC --> REPO["Repository"]
  INT --> REPO
  RET --> REPO
  SUP --> REPO
  REPO --> DB["PostgreSQL + pgvector"]
```

## 关键边界

- `app/api` 负责 HTTP 契约和稳定错误；`app/schemas` 负责严格领域输入输出。
- `app/services` 负责确定性业务控制；重试、超时、修订上限和人工门禁不交给模型决定。
- `app/agents` 的三个 Agent 具有不同工具集合和结构化输出，不以角色 Prompt 冒充多智能体。
- `app/retrieval` 先按数据等级、权限、地区、部门、场景和有效期过滤，再做关键词/向量排序。
- `app/evaluation` 读取版本化黄金集，执行真实代码路径，并从同一报告模型生成 JSON、Markdown 和前端指标。
- 默认 Fake 模型与 Fake Embedding 可离线复现；它们不代表真实模型质量。

## 主要状态流

需求草稿先经过缺项追问和人工确认，随后进入能力匹配与证据审核。审核退回只允许有限次修订；超时、修订超限或缺少证据时进入明确失败/人工处理状态。即使审核通过，仍需最终人工确认才能完成。

## 部署

`docker-compose.yml` 定义 `frontend`、`api`、`db` 三个服务。Nginx 提供 SPA 并反向代理 API；API 启动前执行 Alembic；数据库使用 pgvector 0.8.2。所有宿主机端口仅绑定 `127.0.0.1`，容器移除额外 Linux capabilities，API 与前端均使用非 root 用户。
