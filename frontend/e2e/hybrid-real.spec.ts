import { expect, test } from '@playwright/test'

// F2 real-backend E2E smoke.
//
// Drives the REAL FastAPI backend (seeded in-memory repo, fake providers) through
// the Vite dev proxy. The hybrid endpoint is exercised for real — it is NEVER
// mocked via page.route. We assert:
//   * real-mode composer (scenario selector, "真实后端" badge, no "模拟数据")
//   * a result panel renders with a valid final-status banner
//   * the five result tabs are present
//   * no contract-mismatch error leaks through
//   * the conflicts tab shows the real relation produced by the deterministic engine

const FINAL_STATUS_TITLES = [
  '分析完成',
  '待人工确认',
  '信息不足，未得出确定性结论',
  '需人工介入',
  '分析执行失败',
]

test.describe('F2 real backend hybrid analysis (no mock)', () => {
  test('drives the real backend end-to-end via the dev proxy', async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: '任务工作台' }).click()

    // Real-mode composer: scenario selector present, mock badge absent, real badge present.
    const select = page.locator('#ws-scenario-select')
    await expect(select).toBeVisible()
    await expect(page.getByText('模拟数据')).toHaveCount(0)
    await expect(page.locator('.ws-real-badge')).toBeVisible()

    // Pick the deterministic-conflict scenario (seeded in scripts/run_e2e_backend.py).
    await select.selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()

    // Result panel appears (not blank, not a mock fallback).
    const results = page.locator('.ws-results')
    await expect(results).toBeVisible({ timeout: 30_000 })

    // A valid final-status banner is shown (honesty-first, real backend).
    const bannerTitle = page.locator('.ws-review-banner strong')
    await expect(bannerTitle).toBeVisible()
    const titleText = (await bannerTitle.textContent())?.trim() ?? ''
    expect(FINAL_STATUS_TITLES).toContain(titleText)

    // Five result tabs are present.
    for (const label of ['概览', '需求', '冲突与依赖', '政策证据', '执行记录']) {
      await expect(page.getByRole('tab', { name: label })).toBeVisible()
    }

    // No contract-mismatch leakage (would render as an error state title).
    await expect(page.getByText('前后端接口契约不一致')).toHaveCount(0)

    // Real relation produced by the deterministic engine is rendered.
    await page.getByRole('tab', { name: '冲突与依赖' }).click()
    await expect(page.getByText('冲突关系（1）')).toBeVisible()
  })

  test('restores a real Fake-backend analysis without submitting it again', async ({ page }) => {
    let hybridRequests = 0
    page.on('request', (request) => {
      if (request.url().includes('/api/requirement-relations/analyze-hybrid')) hybridRequests += 1
    })

    await page.goto('/workspace')
    await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.locator('.ws-results')).toBeVisible()
    await expect(page.locator('.ws-review-banner strong')).toBeVisible()
    expect(hybridRequests).toBe(1)

    await page.reload()
    await expect(page.locator('.ws-results')).toBeVisible()
    await expect(page.locator('.ws-review-banner strong')).toBeVisible()
    expect(hybridRequests).toBe(1)
    await expect(page.locator('.ws-real-badge')).toBeVisible()
  })
})
