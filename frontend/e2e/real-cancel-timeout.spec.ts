import { APIRequestContext, expect, test } from '@playwright/test'

const AGENT_TURN = '/api/agent-chat/turn'
const TASK = [
  '水务部门计划在A区主干河道开展无人机巡查，每周2次，发现异常后30分钟内告警。',
  '生态环境部门计划在A区同一河道开展无人机水质巡查，每天1次，发现异常后15分钟内告警。',
].join('\n\n')

async function setScenario(
  request: APIRequestContext,
  body: { delay_ms?: number; forced_final_status?: string | null },
): Promise<void> {
  await request.post('/api/e2e/__scenario', { data: body })
}

async function getMetrics(request: APIRequestContext): Promise<{ requests: number; server_finished: number }> {
  return (await request.get('/api/e2e/__scenario/metrics')).json()
}

async function waitForServerFinished(request: APIRequestContext, timeoutMs = 20_000): Promise<void> {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    if ((await getMetrics(request)).server_finished > 0) return
    await new Promise((resolve) => setTimeout(resolve, 200))
  }
  throw new Error('backend did not finish the late analysis within the timeout')
}

async function submitTask(page: import('@playwright/test').Page): Promise<void> {
  await page.goto('/workspace')
  await page.getByRole('textbox', { name: '向智能体描述任务或继续追问' }).fill(TASK)
  await page.getByRole('button', { name: '发送' }).click()
}

test.describe('real Agent cancellation, timeout and re-analysis', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/workspace')
    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear() })
  })

  test('cancels an in-flight real Agent request and preserves the cancelled run', async ({ page, request }) => {
    page.on('dialog', (dialog) => dialog.accept())
    await setScenario(request, { delay_ms: 4000 })
    await submitTask(page)
    await expect(page.getByRole('button', { name: '停止等待' })).toBeVisible()
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await expect(page.getByText(/原始运行（cancelled）/)).toBeVisible()
  })

  test('ignores a late response that arrives after the client cancelled', async ({ page, request }) => {
    page.on('dialog', (dialog) => dialog.accept())
    await setScenario(request, { delay_ms: 3000 })
    await submitTask(page)
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await waitForServerFinished(request)
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await expect(page.locator('.ws-results')).toHaveCount(0)
  })

  test('does not offer a broken direct retry for a cancelled one-shot Agent run', async ({ page, request }) => {
    page.on('dialog', (dialog) => dialog.accept())
    await setScenario(request, { delay_ms: 1500 })
    await submitTask(page)
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await expect(page.getByRole('button', { name: '重新执行' })).toBeDisabled()
    await expect(page.getByText('一条龙分析不支持直接重跑，请重新提交对话需求。')).toBeVisible()
  })

  test('surfaces a client timeout instead of waiting forever', async ({ page, request }) => {
    await setScenario(request, { delay_ms: 15_000 })
    await submitTask(page)
    await expect(page.getByText('请求超时').first()).toBeVisible({ timeout: 15_000 })
  })

  test('re-analyses through a natural-language follow-up', async ({ page, request }) => {
    await setScenario(request, { delay_ms: 0, forced_final_status: 'needs_more_information' })
    const agentBodies: Record<string, unknown>[] = []
    page.on('request', (req) => {
      if (req.url().includes(AGENT_TURN) && req.method() === 'POST') {
        const raw = req.postData()
        if (raw) {
          try { agentBodies.push(JSON.parse(raw)) } catch { /* ignore non-JSON */ }
        }
      }
    })

    await submitTask(page)
    await expect(page.getByText('信息不足，未得出确定性结论')).toBeVisible({ timeout: 30_000 })

    await setScenario(request, { delay_ms: 0, forced_final_status: null })
    await page.getByRole('textbox', { name: '向智能体描述任务或继续追问' })
      .fill('请根据上述任务重新分析，并补充考虑两个部门在同一区域的时间重叠。')
    await page.getByRole('button', { name: '发送' }).click()
    await expect(page.locator('.ws-results')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByText('运行需求工程工作流').last()).toBeVisible()

    expect(agentBodies).toHaveLength(2)
    const reAnalysis = agentBodies.at(-1)
    expect(reAnalysis).toBeDefined()
    expect('supplementalInformation' in reAnalysis!).toBe(false)
    expect('fieldName' in reAnalysis!).toBe(false)
    expect('value' in reAnalysis!).toBe(false)
  })
})
