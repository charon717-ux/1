# 明日任务清单（2026-08-09）— 已全部收尾

> 从 NEXT-STEPS 的剩余收尾中抽出，均为**可选**、**非代码缺口**。按优先级排序。
> 开工前先读 `docs/NEXT-STEPS.md`（当前分支/提交、约束、验证命令、已知坑）+ `AGENTS.md` 门禁。

## 分支状态（今日已闭环）

- 分支 `codex/frontend-f2.5-unified-workbench`，工作区含今日改动（T1/T2/T3 收尾 + 测试修正，未提交）。
- 产品愿景**全部环节已闭环**：对话输入 → 联网搜索 + 政策库 → 冲突分析 → 报告导出。
- 评测收尾也已闭环：济南场景真实模型评测（T2）+ 语义精确率阈值实测（T3）。

## ✅ T1 — 演示脚本/PPT 对齐（2026-08-09 完成）

- `docs/demo-script.md` 已补「自然语言对话」主演示流（对话 tab → 一条龙 → 五标签 → Word/Excel 导出）。
- 联网搜索作为能力展示章节已补（`LARA_ALLOW_WEB_SEARCH=true` 时演示 .gov.cn 命中，否则明示离线语料）。
- `.visual-acceptance/` 已补拍 11/12/13（对话 tab、一条龙结果、导出栏聚焦）；目验清单见
  `docs/visual-acceptance-f25.md` §6。

## ✅ T2 — 真实模型评测补济南场景（2026-08-09 完成）

- 黄金集 `golden-requirements-v1.1 → v1.4`；真实模型（deepseek-v4-flash，付费）21 条全跑，
  **17/21 逐项全过，同集阈值状态 ready**；关键字段准确率 97.14%，department_alias/stakeholders/area_description 修正后均 100%。
- 5 处标注缺陷已修（v1.3）；business_problem 按 prompt 语义（自由简短摘要）移出严格匹配（v1.4）。
- 剩余 4 条失败定位为**标注选择分歧 + LLM 采样噪声**，非模型能力失败；未继续修数据以免滑向让模型通过。
- 完整报告 + 人工诊断附录：`docs/deepseek-v4-flash-real-evaluation-v1.4.md`；
  状态：`docs/real-model-evaluation-status.md` §P1-4。
- v1.4 版本升级后的一致性测试已修正（编码 v1.4 语义），全套单测 537 passed。

## ✅ T3 — 语义精确率阈值实测（2026-08-09 完成，付费 run 已执行）

- `holdout-v2`（55 案例）`hybrid_full` + `min_confidence=0.5`，deepseek-v4-flash，55/55 成功、83 次调用。
- **门控后 P=0.7500**（历史未门控基线 0.4773）、R=0.5854、F1=0.6575；**FP 23→8**。门控在真实模型上有效分离 TP/FP。
- 诚实限制：对比混杂 deepseek-chat→flash + prompt v1→v2，非仅门控所致；over_abstentions=12；prompt_version 报告字段为空。
- 按用户决定：接受 0.5 为实测验证过的默认，**不再付费跑阈值扫描/A-B**。详见 `docs/phase-4b-semantic-precision.md`。

## T4 — C 盘"大头"排查（机器环境，纯报告）— 未选

- 报告 C 盘 ~94GB 被哪些目录占用（已清：Temp 886M / npm-cache 655M / pip 321M / Roaming npm 711M）。
- 纯只读排查 + 报告，不删任何东西除非用户确认。用户未要求本次做。

## 优先级与取舍（今日执行情况）

```
必须：T1 演示脚本/PPT（答辩直接相关）        → ✅ 完成
其次：T2 济南场景评测                        → ✅ 完成（17/21 + 诊断记录）
看时间：T3 阈值实测（付费门控，可砍）         → ✅ 完成（P=0.75，接受 0.5）
随时：T4 C 盘排查（零风险）                  → 未选
```
