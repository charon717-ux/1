import { expect, test } from '@playwright/test'

// P1-1 视觉验收截图工具（不属于门禁）。
//
// 文件名故意避开 real 项目的 testMatch（hybrid-real|real-cancel-timeout|
// policy-evidence-real），所以 `npm run test:e2e:real` 不会执行它。显式运行：
//
//   cd frontend && npm.cmd run test:e2e:real -- visual-acceptance.spec.ts
//
// 截图输出到 frontend/.visual-acceptance/（已 gitignore），用于人工视觉验收，
// 对真实 E2E 后端（scripts/run_e2e_backend.py）驱动的 F2.5 工作台逐面截图。

const SHOT = '.visual-acceptance'

test.use({ viewport: { width: 1440, height: 900 } })

test('P1-1 capture: home + deterministic-conflict workbench surfaces', async ({ page }) => {
  await page.goto('/')
  await page.screenshot({ path: `${SHOT}/01-home.png`, fullPage: true })

  await page.getByRole('button', { name: '任务工作台' }).click()
  await page.screenshot({ path: `${SHOT}/02-workspace-empty.png` })

  const select = page.locator('#ws-scenario-select')
  await select.selectOption('deterministic-conflict')
  await page.getByRole('button', { name: '开始混合冲突分析' }).click()

  const results = page.locator('.ws-results')
  await expect(results).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.ws-review-banner strong')).toBeVisible()
  await page.screenshot({ path: `${SHOT}/03-overview.png` })

  await page.getByRole('tab', { name: '需求' }).click()
  await page.screenshot({ path: `${SHOT}/04-requirements.png` })

  await page.getByRole('tab', { name: '冲突与依赖' }).click()
  await page.screenshot({ path: `${SHOT}/05-conflicts.png` })

  await page.getByRole('tab', { name: '政策证据' }).click()
  await page.screenshot({ path: `${SHOT}/06-evidence-empty.png` })

  await page.getByRole('tab', { name: '执行记录' }).click()
  await page.screenshot({ path: `${SHOT}/07-execution.png` })
})

test('P1-1 capture: policy-evidence list + drawer + narrow desktop', async ({ page }) => {
  await page.goto('/workspace')
  const select = page.locator('#ws-scenario-select')
  await select.selectOption('policy-evidence-real')
  await page.getByRole('button', { name: '开始混合冲突分析' }).click()
  const results = page.locator('.ws-results')
  await expect(results).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.ws-review-banner strong')).toBeVisible()

  await page.getByRole('tab', { name: '政策证据' }).click()
  await expect(page.locator('.pe-detail')).toBeVisible()
  await page.screenshot({ path: `${SHOT}/08-evidence-list.png` })

  await page.getByRole('button', { name: '查看证据详情' }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible({ timeout: 5_000 })
  await page.screenshot({ path: `${SHOT}/09-evidence-drawer.png` })

  // Narrow desktop width — check for overflow / cramped layout.
  await page.setViewportSize({ width: 1024, height: 768 })
  await page.screenshot({ path: `${SHOT}/10-evidence-1024.png` })
})

// P2-6A / P2-6B capture: the natural-language one-shot pipeline (对话 tab →
// 一条龙分析 → 五标签结果 → 导出报告按钮)。与 pipeline-real.spec.ts 同一条
// 真实链路，补拍演示用关键面：11 对话 tab、12 一条龙结果、13 导出栏。
const RICH_REQUIREMENTS = [
  '我们拟开展城市河道无人机巡查，牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。',
  '我们拟开展水质监测无人机巡查，牵头部门是生态环境部门，区域为A区，范围是A区主干河道，每天1次，发现异常后45分钟内告警，交付巡查报告和问题清单，由生态环境部门处置。',
].join('\n\n')

test('P2-6A capture: pipeline dialogue tab + one-shot results + export bar', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: '任务工作台' }).click()

  await page.getByRole('tab', { name: '自然语言对话' }).click()
  const textarea = page.locator('#ws-pipeline-text')
  await expect(textarea).toBeVisible()
  await textarea.fill(RICH_REQUIREMENTS)
  await expect(page.locator('.ws-composer__hint')).toContainText('2')
  await page.screenshot({ path: `${SHOT}/11-pipeline-dialogue.png` })

  await page.getByRole('button', { name: '开始一条龙分析' }).click()
  await expect(page.getByText(/已抽取 2 条结构化需求/)).toBeVisible({ timeout: 30_000 })
  const results = page.locator('.ws-results')
  await expect(results).toBeVisible()
  await expect(page.locator('.ws-review-banner strong')).toBeVisible()
  await expect(page.getByRole('tab', { name: '政策证据' })).toBeVisible()
  await page.screenshot({ path: `${SHOT}/12-pipeline-results.png` })

  await expect(page.locator('.ws-export-bar')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Word 文档' })).toBeVisible()
  // 13 聚焦导出栏（Word/Excel 按钮），与 12 的全景结果面板区分开。
  const exportBar = page.locator('.ws-export-bar')
  await exportBar.scrollIntoViewIfNeeded()
  await exportBar.screenshot({ path: `${SHOT}/13-pipeline-export.png` })
})
