import { expect, test } from '@playwright/test'

// P2-6A Real-backend E2E: the one-shot natural-language pipeline.
//
// Drives the REAL FastAPI backend (scripts/run_e2e_backend.py, fake providers)
// through the Vite dev proxy. The user types free-text requirements in the
// "自然语言对话" tab; the frontend POSTs to /api/pipeline/run (single-shot
// extraction -> hybrid conflict analysis -> policy evidence), then renders the
// extracted drafts in the chat and the analysis in the workbench panels.
//
// The endpoint is exercised for real — it is NEVER mocked via page.route.

const RICH_REQUIREMENTS = [
  '我们拟开展城市河道无人机巡查，牵头部门是水务部门，区域为A区，范围是A区主干河道，每周2次，发现异常后30分钟内告警，交付巡查报告和标注影像，由水务部门处置。',
  '我们拟开展水质监测无人机巡查，牵头部门是生态环境部门，区域为A区，范围是A区主干河道，每天1次，发现异常后45分钟内告警，交付巡查报告和问题清单，由生态环境部门处置。',
].join('\n\n')

test.describe('P2-6A one-shot pipeline (real backend, no mock)', () => {
  test('type requirements in natural language and get a ready-to-export analysis', async ({ page }) => {
    let pipelineRequests = 0
    page.on('request', (request) => {
      if (request.url().includes('/api/pipeline/run')) pipelineRequests += 1
    })

    await page.goto('/')
    await page.getByRole('button', { name: '任务工作台' }).click()

    // Real-mode composer: scenario selector present by default, real badge on.
    await expect(page.locator('#ws-scenario-select')).toBeVisible()
    await expect(page.locator('.ws-real-badge')).toBeVisible()

    // Switch to the natural-language dialogue tab.
    await page.getByRole('tab', { name: '自然语言对话' }).click()
    const textarea = page.locator('#ws-pipeline-text')
    await expect(textarea).toBeVisible()
    await textarea.fill(RICH_REQUIREMENTS)

    // The composer previews how many requirement blocks will be processed.
    await expect(page.locator('.ws-composer__hint')).toContainText('2')

    await page.getByRole('button', { name: '开始一条龙分析' }).click()

    // The chat reports the extracted requirements (real backend, not mock).
    await expect(page.getByText(/已抽取 2 条结构化需求/)).toBeVisible({ timeout: 30_000 })

    // Result panel renders with the analysis from the real backend.
    const results = page.locator('.ws-results')
    await expect(results).toBeVisible()
    const bannerTitle = page.locator('.ws-review-banner strong')
    await expect(bannerTitle).toBeVisible()
    const titleText = (await bannerTitle.textContent())?.trim() ?? ''
    expect(['分析完成', '待人工确认', '信息不足，未得出确定性结论', '需人工介入', '分析执行失败']).toContain(titleText)

    // All five result tabs are present.
    for (const label of ['概览', '需求', '冲突与依赖', '政策证据', '执行记录']) {
      await expect(page.getByRole('tab', { name: label })).toBeVisible()
    }

    // Report export bar (Word/Excel) is present — the one-shot pipeline ends
    // at a ready-to-export report.
    await expect(page.locator('.ws-export-bar')).toBeVisible()

    // No contract-mismatch leakage.
    await expect(page.getByText('前后端接口契约不一致')).toHaveCount(0)

    // The endpoint was exercised for real exactly once (never page.route-mocked).
    expect(pipelineRequests).toBe(1)
  })
})
