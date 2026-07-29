# 阶段一：工程基线冻结、安全修复与可复现性建设

## 概述

本阶段不改变产品业务行为，目标是建立稳定、安全、可复现的工程基线，为后续跨部门冲突分析开发提供可靠起点。

## 修改内容

### 1. Git 工作区与分支

- 创建分支 `phase/01-baseline-hardening`。
- 将阶段 8 全部未提交代码（52 个修改文件 + 大量未跟踪文件）整理并提交到版本控制。
- 未覆盖、丢弃或重置任何已有代码。

### 2. 安全清理

- **`.env`**：移除所有真实 API 密钥（DeepSeek `sk-****`、SiliconFlow `sk-****`），重置为 Fake Provider 默认配置，修复重复的 `LARA_RERANKER_PROVIDER` 定义。
- **`.env.example`**：确认为纯占位符模板，无真实值。
- **密钥扫描**：新增 `scripts/scan_secrets.py`，支持扫描 Git 已跟踪文件和工作目录，输出脱敏匹配，高风险时返回非零退出码。
- **Git 历史**：确认 `.env` 从未进入 Git 历史，无需重写历史。
- **已跟踪文件**：全量扫描确认无真实密钥（唯一的 `sk-` 是黄金集中的合成测试 fixture `sk-abcdefghijklmnopqrstuvwx`）。
- **人工操作清单**：新增 `docs/manual-actions.md`，记录旧密钥撤销和新密钥创建步骤。

### 3. 测试权限修复

- **根因**：pytest 默认 basetemp 位于 `C:\Users\...\Temp\pytest-of-<user>`，该目录存在 ACL 锁定子目录，导致 `tmp_path_factory` 扫描时 `PermissionError`。
- **修复**：新增 `conftest.py`，将 basetemp 固定到项目内 `.pytest-tmp/session-<pid>` 目录（gitignored）。每个会话使用 PID 唯一子目录，避免 pytest 清理旧目录时触发 `shutil.rmtree`（部分沙箱环境会拦截该调用）。
- **配置**：在 `pyproject.toml` 添加 `tmp_path_retention_policy = "failed"` 和 `tmp_path_retention_count = 1`。
- **结果**：此前 8 个 PermissionError 测试全部通过，连续三次运行稳定。

### 4. 配置一致性

- 确认 `app/config.py` 的 `model_validator` 已完整覆盖：Fake 不要求 Key、真实 Provider 必须有 Key、Embedding 维度必须匹配、HTTPS 强制、异常不回显密钥。
- 确认 `/api/providers/status` 端点不返回 API Key（已有测试 `"api_key" not in response.text`）。
- 确认 `SecretStr` 不出现在 `repr(settings)` 中（已有测试）。

### 5. 验收脚本

- 新增 `scripts/verify_phase1.py`：统一验收脚本，检查 Git 状态、密钥扫描、必要文件、后端测试、后端静态检查、前端测试、前端构建、Docker 配置。支持 `--skip-docker`、`--skip-e2e`、`--output`。
- 新增 `scripts/generate_baseline.py`：生成 `artifacts/baseline/manifest.json` 和 `report.md`，记录环境、Provider、数据哈希、迁移版本、测试结果、评测指标和 Docker 状态。

## 文件清单

| 文件 | 操作 | 说明 |
|---|---|---|
| `conftest.py` | 新增 | pytest basetemp 固定到项目内 |
| `.gitignore` | 修改 | 新增 `.pytest-tmp/`、`.workbuddy/`、`study/`；允许 `artifacts/baseline/` |
| `.env` | 修改 | 移除真实密钥，重置为 Fake 默认 |
| `pyproject.toml` | 修改 | 新增 tmp_path 保留策略 |
| `scripts/__init__.py` | 新增 | scripts 包初始化 |
| `scripts/scan_secrets.py` | 新增 | 密钥扫描脚本 |
| `scripts/verify_phase1.py` | 新增 | 阶段一验收脚本 |
| `scripts/generate_baseline.py` | 新增 | 基线清单生成脚本 |
| `tests/unit/test_scan_secrets.py` | 新增 | 密钥扫描测试（9 项） |
| `tests/unit/test_verify_phase1.py` | 新增 | 验收脚本测试（5 项） |
| `docs/manual-actions.md` | 新增 | 人工操作清单（密钥撤销） |
| `docs/phase-1-baseline.md` | 新增 | 本文档 |
| `README.md` | 修改 | 更新为真实状态 |
| `artifacts/baseline/manifest.json` | 新增 | 机器可读基线清单 |
| `artifacts/baseline/report.md` | 新增 | 人类可读基线报告 |

## 测试结果

| 项目 | 结果 | 数量 |
|---|---|---|
| 后端 pytest | 通过 | 135 项（含 14 项新增） |
| Ruff lint | 通过 | — |
| Ruff format | 通过 | 132 文件 |
| mypy | 通过 | 93 源文件 |
| 前端 ESLint | 通过 | — |
| 前端 Vitest | 通过 | 7 项 |
| 前端 production build | 通过 | — |
| 前端 Playwright E2E | 通过 | 6 项 |

## Docker 结果

| 项目 | 结果 | 说明 |
|---|---|---|
| `docker compose config` | 通过 | 配置有效，默认 Fake Provider |
| Docker daemon | 不可用 | 守护进程未运行 |
| 镜像构建 | 未验证 | 需守护进程运行 |
| 容器启动 | 未验证 | 需守护进程运行 |

## 基线评测结果

- Provider：Fake（离线）
- 黄金集：`golden-requirements-v1.1`，47 条案例
- 数据库迁移：`0006`
- 数据集 SHA-256 已记录在 `artifacts/baseline/manifest.json`
- 评测指标使用确定性 Fake 模型，不代表真实模型效果
- 检索数据集指标可能饱和（100%），无法证明语义模型增益

## 未解决问题

1. Docker 守护进程未运行，三服务镜像构建和容器启动未验证。
2. 旧 DeepSeek 和 SiliconFlow API 密钥需人工撤销（见 `docs/manual-actions.md`）。
3. pytest 缓存目录（`.pytest_cache`）写入仍有权限警告，但不影响测试结果。

## 第二阶段入口条件

- [x] Git 工作区干净
- [x] 所有阶段 8 代码已提交
- [x] 无真实密钥在版本控制中
- [x] 默认 Fake Provider 可离线运行
- [x] 后端测试全通过（135 项）
- [x] 前端测试和构建全通过
- [x] 密钥扫描脚本可用
- [x] 验收脚本可用
- [x] 基线清单已冻结
- [ ] Docker 三服务构建验证（需守护进程运行）
- [ ] 旧 API 密钥人工撤销
