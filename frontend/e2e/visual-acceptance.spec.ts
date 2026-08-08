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
