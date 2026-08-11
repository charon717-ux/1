import { expect, test } from '@playwright/test'

// Real FastAPI + Fake Provider. The browser uses the same conversation-first
// entry as production; no page.route response forging is used.

const RICH_REQUIREMENTS = [
  '水务部门计划在A区主干河道开展无人机巡查，每周2次，发现异常后30分钟内告警，交付巡查报告和标注影像。',
  '生态环境部门计划在A区主干河道开展无人机水质巡查，每天1次，发现异常后15分钟内告警，交付巡查报告和问题清单。',
].join('\n\n')

const FINAL_STATUS_TITLES = [
  '分析完成',
  '待人工确认',
  '信息不足，未得出确定性结论',
  '需人工介入',
  '分析执行失败',
]

async function submitAgentTask(page: import('@playwright/test').Page): Promise<void> {
  await page.goto('/')
  const input = page.getByRole('textbox', { name: '向智能体描述任务或继续追问' })
  await input.fill(RICH_REQUIREMENTS)
  await page.getByRole('button', { name: '发送' }).click()
  await expect(page.locator('.ws-results')).toBeVisible({ timeout: 60_000 })
}

test.describe('conversation Agent with the real FastAPI backend', () => {
  test('runs the analysis tool through the dev proxy and renders the result workspace', async ({ page }) => {
    await submitAgentTask(page)

    await expect(page.getByText('模拟数据')).toHaveCount(0)
    await expect(page.locator('.ws-real-badge')).toBeVisible()
    await expect(page.locator('.agent-execution')).toBeVisible()
    await expect(page.getByText('run_requirement_pipeline')).toBeVisible()

    const bannerTitle = page.locator('.ws-review-banner strong')
    const titleText = (await bannerTitle.textContent())?.trim() ?? ''
    expect(FINAL_STATUS_TITLES).toContain(titleText)

    for (const label of ['概览', '需求', '冲突与依赖', '政策证据', '执行记录']) {
      await expect(page.getByRole('tab', { name: label })).toBeVisible()
    }
    await expect(page.getByText('前后端接口契约不一致')).toHaveCount(0)
  })

  test('restores a completed Agent analysis without submitting it again', async ({ page }) => {
    let agentRequests = 0
    page.on('request', (request) => {
      if (request.url().includes('/api/agent-chat/turn')) agentRequests += 1
    })

    await submitAgentTask(page)
    expect(agentRequests).toBe(1)

    await page.reload()
    await expect(page.locator('.ws-results')).toBeVisible()
    await expect(page.locator('.ws-review-banner strong')).toBeVisible()
    expect(agentRequests).toBe(1)
    await expect(page.locator('.ws-real-badge')).toBeVisible()
  })
})
