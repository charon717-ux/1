# Bug 与失败复盘

## 1. SQLite 消息顺序不稳定

- 现象：多条消息在同一时间精度内写入时，仅按 `created_at` 排序会偶发错序。
- 原因：时间戳不是严格单调且相同值没有稳定次级排序键。
- 修复：为会话消息持久化显式 `sequence_number`，Repository 按序号排序。
- 防复发：集成测试一次写入多条消息并断言顺序；教训是业务顺序不能隐含依赖墙钟时间。

## 2. 请求校验错误可能泄露输入

- 现象：FastAPI/Pydantic 默认 422 详情可能包含无效输入片段，与“不把敏感原文放入错误响应”的边界冲突。
- 原因：直接沿用框架默认异常序列化。
- 修复：全局捕获 `RequestValidationError`，只返回稳定错误码和固定消息。
- 防复发：API 测试提交带敏感标记的无效载荷，断言响应中不存在原文。

## 3. 手机布局横向溢出

- 现象：390×844 视口下文档宽度达到 688px，页面可横向滚动。
- 原因：CSS Grid 子项默认 `min-width:auto`，长内容抬高了网格的最小内容宽度。
- 修复：关键网格列改为 `minmax(0, 1fr)`，并允许子项收缩/换行。
- 防复发：Playwright 加入 390px 视口并断言 `scrollWidth <= innerWidth`；修复后两者均为 390px。

## 4. 完整 Compose 构建受外部网络阻断

- 现象：Docker Engine 恢复后，pgvector 镜像成功拉取，但 Python、Node、Nginx 基础镜像在 Docker Hub 匿名 Token 端点两次连接超时。
- 归因：外部镜像仓库网络可用性，不是已观察到的项目 Dockerfile 编译错误；由于构建未完成，也不能反向宣称 Dockerfile 已被完整验证。
- 处置：保留 Compose 静态解析；使用已拉取 pgvector 容器完成真实空库迁移与 API 就绪验证；把完整三服务启动保留为明确未通过项。
- 后续：网络恢复后重新执行 `docker compose up --build -d`，检查三服务健康和浏览器路径，再更新验收记录。
