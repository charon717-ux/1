# 人工操作清单

本文档记录必须由项目负责人手动完成的安全操作。自动化脚本无法替代这些步骤。

## 1. 撤销旧 API 密钥（必须立即完成）

此前 `.env` 文件以明文形式存储了真实 API 密钥。虽然该文件已被 `.gitignore` 忽略且从未进入 Git 历史，但明文密钥在本地磁盘上存在过，存在泄露风险。

### 需要撤销的密钥

| 提供商 | 用途 | 风险 | 操作 |
|---|---|---|---|
| DeepSeek | LLM (deepseek-v4-flash) | 本地明文存储 | 登录 DeepSeek 控制台，撤销旧密钥 |
| SiliconFlow | Embedding (BAAI/bge-m3) + Reranker (BAAI/bge-reranker-v2-m3) | 本地明文存储 | 登录 SiliconFlow 控制台，撤销旧密钥 |

> 密钥值已从本地 `.env` 移除。当前 `.env` 默认使用 Fake Provider，不依赖任何真实密钥。

### 操作步骤

1. 登录 DeepSeek 开放平台，找到此前创建的 API Key，执行撤销/删除。
2. 登录 SiliconFlow 控制台，找到此前创建的 API Key，执行撤销/删除。
3. 确认撤销后，在下方勾选：

- [ ] DeepSeek 旧密钥已撤销
- [ ] SiliconFlow 旧密钥已撤销

## 2. 创建新密钥（仅在需要真实 Provider 时）

如需启用真实 LLM/Embedding/Reranker，按以下步骤操作：

1. 在 DeepSeek / SiliconFlow 控制台创建新的 API Key。
2. 通过操作系统环境变量注入，**不要写入 `.env` 文件**：
   ```powershell
   $env:LARA_LLM_API_KEY = "新的密钥"
   $env:LARA_EMBEDDING_API_KEY = "新的密钥"
   $env:LARA_RERANKER_API_KEY = "新的密钥"
   ```
   或在 Linux/macOS：
   ```bash
   export LARA_LLM_API_KEY="新的密钥"
   ```
3. 修改 `.env` 中的 `LARA_*_PROVIDER` 为 `openai_compatible` 并取消注释对应配置。
4. 运行 `python -m scripts.scan_secrets` 确认无明文密钥残留。

## 3. 禁止事项

- **不得**将 `.env` 提交到 Git。
- **不得**在代码、文档、测试或注释中硬编码真实密钥。
- **不得**在聊天、邮件或截图中粘贴完整密钥。
- **不得**将含密钥的 `.env` 文件打包进 Docker 镜像。

## 4. 密钥扫描

仓库提供 `scripts/scan_secrets.py` 用于自动扫描明文密钥：

```powershell
.\.venv\Scripts\python.exe -m scripts.scan_secrets
.\.venv\Scripts\python.exe -m scripts.scan_secrets --tracked-only
```

发现高风险模式时脚本返回非零退出码，可在 CI 中作为门禁使用。
