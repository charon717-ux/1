import { APIRequestContext, expect, test } from '@playwright/test'

// F2.3 — Real FastAPI (Fake provider) cancellation / late-response / retry /
// timeout / re-analysis E2E.
//
// The hybrid endpoint is exercised for real through the Vite dev proxy; it is
// NEVER mocked via page.route. Scenario control (delay, forced final_status,
// metrics) is driven through the test-only `/api/e2e/__scenario` endpoints that
// the harness mounts ONLY when environment == "test" — there is no production
// backdoor and no public network / real API key involved.
//
// Run with: VITE_API_MODE=real npx playwright test --project=real

const ANALYZE = '/api/requirement-relations/analyze-hybrid'

async function setScenario(request: APIRequestContext, body: { delay_ms?: number; forced_final_status?: string | null }): Promise<void> {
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
  throw new Error('backend did not finish the (late) analysis within the timeout')
}

test.describe('F2.3 real backend cancellation / late-response / timeout / re-analysis', () => {
  // Each test needs a clean slate: leaked completed-analysis from a prior test's
  // localStorage persistence would restore an old session's AnalysisPanel on
  // mount, masking ErrorState / LoadingState in subsequent tests.
  test.beforeEach(async ({ page }) => {
    await page.goto('/workspace')
    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear() })
  })

  test('cancels an in-flight real request and preserves the cancelled run', async ({ page, request }) => {
    page.on('dialog', (dialog) => dialog.accept())
    await setScenario(request, { delay_ms: 4000 })
    await page.goto('/workspace')
    await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByRole('button', { name: '停止等待' })).toBeVisible()
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await expect(page.getByText(/原始运行（cancelled）/)).toBeVisible()
  })

  test('ignores a late response that arrives after the client cancelled', async ({ page, request }) => {
    page.on('dialog', (dialog) => dialog.accept())
    // Backend is slow; the client cancels long before the server responds.
    await setScenario(request, { delay_ms: 3000 })
    await page.goto('/workspace')
    await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByRole('button', { name: '停止等待' })).toBeVisible()
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()

    // The server keeps running and eventually emits a (late) response.
    await waitForServerFinished(request)

    // The late response must NOT override the cancelled client state.
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await expect(page.locator('.ws-results')).toHaveCount(0)
  })

  test('retries the real analysis after cancelling', async ({ page, request }) => {
    page.on('dialog', (dialog) => dialog.accept())
    await setScenario(request, { delay_ms: 1500 })
    await page.goto('/workspace')
    await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByRole('button', { name: '停止等待' })).toBeVisible()
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()

    // Reset so the retry returns a normal completed result (no forced delay).
    await setScenario(request, { delay_ms: 0 })
    await page.getByRole('button', { name: '重新执行' }).click()
    await expect(page.getByText('分析完成', { exact: true }).first()).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText(/原始运行（cancelled） → 第 1 次重试（completed）/)).toBeVisible()
  })

  test('surfaces a client timeout instead of waiting forever', async ({ page, request }) => {
    // Backend is slower than the client ceiling (VITE_API_TIMEOUT_MS, 8s in the
    // real E2E). The client must time out and report it honestly.
    await setScenario(request, { delay_ms: 15_000 })
    await page.goto('/workspace')
    await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByText('请求超时').first()).toBeVisible({ timeout: 15_000 })
  })

  test('re-analyses the original request from a needs_more_information result', async ({ page, request }) => {
    await setScenario(request, { delay_ms: 0, forced_final_status: 'needs_more_information' })

    const analyzeBodies: Record<string, unknown>[] = []
    page.on('request', (req) => {
      if (req.url().includes(ANALYZE) && req.method() === 'POST') {
        const raw = req.postData()
        if (raw) {
          try { analyzeBodies.push(JSON.parse(raw)) } catch { /* ignore non-JSON */ }
        }
      }
    })

    await page.goto('/workspace')
    await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByText('信息不足，未得出确定性结论')).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('button', { name: '重新分析原请求' })).toBeVisible()

    // Reset so the re-analysis yields a normal completed result.
    await setScenario(request, { delay_ms: 0, forced_final_status: null })
    await page.getByRole('button', { name: '重新分析原请求' }).click()
    await expect(page.getByText('分析完成', { exact: true }).first()).toBeVisible({ timeout: 20_000 })

    // The re-analysis must be sent with only legal schema fields — no local
    // supplement text leaks into unknown backend request fields.
    const reAnalysis = analyzeBodies.at(-1)
    expect(reAnalysis).toBeDefined()
    expect('supplementalInformation' in reAnalysis!).toBe(false)
    expect('fieldName' in reAnalysis!).toBe(false)
    expect('value' in reAnalysis!).toBe(false)
  })
})
