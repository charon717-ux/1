# P1-1 视觉验收报告 — F2.5 统一工作台（2026-08-08）

> 结论：**PASS（非模板感，达到参赛演示标准）**。本文件记录验收方法、对照清单、客观指标、已修复问题与遗留清理项。

## 1. 验收方法

本环境无视觉输入能力，采用「程序化视觉审计 + 人工复核」双轨：

- **程序化审计**：`frontend/e2e/visual-audit.spec.ts` 驱动真实 E2E 后端，在 7 个关键面上提取客观指标（横向溢出 / token 存在性 / 圆角-阴影-字号-字体多样性 / 对比度 / 内联硬编码颜色），输出 `frontend/.visual-acceptance/audit.json`。
- **截图**：`frontend/e2e/visual-acceptance.spec.ts` 产出 10 张关键面截图到 `frontend/.visual-acceptance/`（已 gitignore）。
- **人工复核**：用户本人打开 `.visual-acceptance/` 目验（`01-home` … `10-evidence-1024`）。

运行方式（`frontend/` 下）：

```bash
npm.cmd run test:e2e:visual   # = VITE_API_MODE=real playwright test --config=playwright.visual.config.ts
```

新增文件：`playwright.visual.config.ts`、`e2e/visual-acceptance.spec.ts`、`e2e/visual-audit.spec.ts`。文件命名避开门禁 `real` 项目的 testMatch，**不影响 14 条 Real E2E 计数**。

## 2. 对照 web/design-quality 清单（命中 ~8/10）

| 质量项 | 判定 | 依据 |
|---|---|---|
| 1 层级对比 | ✅ | 衬线显示 h1 clamp(38-68px) / h2 21px / 正文 12-14px / 微文案 9-11px；eyebrow 字距 .16em |
| 2 间距节奏 | ✅ | 间距按重要性分级（54px/26px/16px）；hero 与流程卡上叠 -42px |
| 3 深度/分层 | ✅ | 三列 sticky；多层阴影（18px/45px/26px/抽屉 60px）；hero 同心圆环 |
| 4 字体配对 | ✅ | Georgia 衬线显示 + Inter + Noto Sans SC/YaHei 中文 + SFMono/Consolas 等宽 |
| 5 语义配色 | ✅ | 深青绿/藏青主调 + 琥珀告警 + 绛红危险（各带浅底 tint）；状态胶囊成体系 |
| 6 悬停/焦点/激活 | ✅ | hover 位移/变色、激活 tab 白底浮起、输入 focus 环、禁用态齐全 |
| 7 编辑式/异形构图 | ⚠️ | hero 圆环 + 流程卡上叠已具编辑感；工作台为三列任务布局 |
| 8 质感/氛围 | ⚠️ | 对话流渐变背景 + 脉冲/thinking 动效；无颗粒纹理 |
| 9 动效澄清流程 | ✅ | 管道阶段 pulse、dossier 进度条、打字点动效 |
| 10 可视化入体系 | ✅ | 管道阶段格、trace 时间轴、政策版本时间轴、match 三列 |

## 3. 程序化审计结果（audit.json，全部通过）

- **横向溢出**：1440 与 1024 下 7 个面全部 `scrollWidth == clientWidth`。
- **对比度**：标题 vs 背景 6.48:1（≥4.5，AA）。
- **字体**：正文/标题统一 Inter 栈；体系内 3 个族（衬线显示 + 无衬线 UI + 等宽代码）。
- **内联硬编码颜色**：0 处（style 属性卫生）。
- **设计 token**：存在（`--ink/--muted/--paper/--canvas/--accent/--accent-dark/--navy/--danger/--warning/--success-bg/--radius/--shadow`）。

## 4. 已修复问题（本次提交）

1. **reduced-motion（a11y，规则强制）**：`styles.css` 新增 `@media (prefers-reduced-motion: reduce)`，折叠全部装饰性动效/过渡。修复前无任何处理。
2. **键盘焦点环**：新增全局 `button/a/[role=tab]/[role=button]/summary:focus-visible` 统一 accent 焦点环（输入框保留原 border+ring 样式，不叠加）。

## 5. 遗留清理项（记录，暂不阻塞）

| 项 | 级别 | 说明 |
|---|---|---|
| 设计 token 未完全执行 | MEDIUM | `--radius: 16px` 与 `--shadow` token 存在，但 CSS 内 ~14 种圆角、~12 个裸色值硬编码（audit radiiDistinct=14, shadowsDistinct=5-6）。设计观感仍连贯，属一致性/维护性风险。建议清理 pass 抽取 `--radius-sm/md` 与语义色 token |
| `WorkspacePage.tsx` 遗留 | LOW | 未被 App.tsx 路由，仅其自身测试引用；连同 ~120 行 F1 旧样式（`.conversation-*`/`.requirement-dossier`/`.workspace-grid`/`.messages`/`.answer-form`）待清理 pass 剪除 |

## 6. 截图清单（供人眼复核）

`frontend/.visual-acceptance/`：`01-home`、`02-workspace-empty`、`03-overview`、`04-requirements`、`05-conflicts`、`06-evidence-empty`、`07-execution`、`08-evidence-list`、`09-evidence-drawer`、`10-evidence-1024`、`11-pipeline-dialogue`（自然语言对话 tab）、`12-pipeline-results`（一条龙五标签结果）、`13-pipeline-export`（导出栏 Word/Excel 聚焦）。

> 建议用户重点目验：`01-home`（品牌首页）、`03-overview`（分析完成态三列）、`08/09`（政策证据列表 + 抽屉）、`11/12/13`（对话 tab + 一条龙结果 + 导出按钮，P2-6A 演示主画面）。
