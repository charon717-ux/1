import { expect, test } from '@playwright/test'

const RICH_REQUIREMENTS = [
  '水务部门计划在A区主干河道开展无人机巡查，每周2次，发现异常后30分钟内告警，交付巡查报告和标注影像。',
  '生态环境部门计划在A区主干河道开展无人机水质巡查，每天1次，发现异常后15分钟内告警，交付巡查报告和问题清单。',
].join('\n\n')

test.describe('conversation-first one-shot pipeline (real backend, no mock)', () => {
  test('accepts natural language and returns an auditable, exportable analysis', async ({ page }) => {
    let agentRequests = 0
    page.on('request', (request) => {
      if (request.url().includes('/api/agent-chat/turn')) agentRequests += 1
    })

    await page.goto('/')
    await expect(page.locator('.ws-real-badge')).toBeVisible()
    const textarea = page.getByRole('textbox', { name: '向智能体描述任务或继续追问' })
    await textarea.fill(RICH_REQUIREMENTS)
    await page.getByRole('button', { name: '发送' }).click()

    await expect(page.locator('.agent-execution')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText('run_requirement_pipeline')).toBeVisible()
    await expect(page.locator('.ws-results')).toBeVisible()
    await expect(page.locator('.ws-review-banner strong')).toBeVisible()

    for (const label of ['概览', '需求', '冲突与依赖', '政策证据', '执行记录']) {
      await expect(page.getByRole('tab', { name: label })).toBeVisible()
    }
    await expect(page.locator('.ws-export-bar')).toBeVisible()
    await expect(page.getByText('前后端接口契约不一致')).toHaveCount(0)
    expect(agentRequests).toBe(1)
  })
})
