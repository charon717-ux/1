import { expect, test } from '@playwright/test'

// F2.4 Real-backend policy-evidence E2E (scenarios A–G).
//
// Drives the REAL FastAPI backend (seeded in-memory policy repo, fake
// providers) through the Vite dev proxy. The three Phase 4A policy endpoints
// are exercised for real:
//   GET  /api/policy-evidence/policies/{policy_id}/versions
//   GET  /api/policy-evidence/versions/{version_id}
//   POST /api/policy-evidence/versions/{version_id}/applicability
//
// NO page.route forging, NO public network, NO real provider/keys. The seeded
// evidence references are injected into the real analysis result by the test
// harness (scripts/run_e2e_backend.py, environment == "test") — the same seam
// already used to override final_status. Everything the UI renders comes from
// the real backend responses.

const PAGE_EXCERPT = '应当经空中交通管理机构批准'
const UNAVAIL_EXCERPT = '该条款来源定位信息缺失'
const MISSING_EXCERPT = '该证据指向的政策或版本在后端不存在'

async function runRealPolicyAnalysis(page: import('@playwright/test').Page) {
  await page.goto('/')
  // Guarantee a clean backend scenario state (no leaked delay / forced status
  // from a prior real-mode spec that shares the same E2E backend process).
  await page.request
    .post('/api/e2e/__scenario', { data: { delay_ms: 0, forced_final_status: null } })
    .catch(() => undefined)
  await page.getByRole('button', { name: '智能体工作台' }).click()
  // Real-mode composer: scenario selector present, real backend badge present.
  await expect(page.locator('#ws-scenario-select')).toBeVisible()
  await expect(page.locator('.ws-real-badge')).toBeVisible()
  await page.locator('#ws-scenario-select').selectOption('policy-evidence-real')
  await page.getByRole('button', { name: '开始混合冲突分析' }).click()
  // Generous ceiling: real-mode analysis through the Vite proxy can be slower
  // when the full Playwright suite runs multiple real specs back-to-back.
  await expect(page.locator('.ws-results')).toBeVisible({ timeout: 60_000 })
  await expect(page.locator('.ws-review-banner strong')).toBeVisible()
}

async function openDrawer(page: import('@playwright/test').Page, excerpt: string) {
  await page.getByRole('tab', { name: '政策证据' }).click()
  const card = page.locator('.pe-card', { hasText: excerpt })
  await expect(card).toBeVisible()
  await card.getByRole('button', { name: '查看证据详情' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  return dialog
}

// The drawer renders the policy title in BOTH the h3 title and the h4 identity
// block, so scope title assertions to the dialog title element.
const drawerTitle = (dialog: import('@playwright/test').Locator) =>
  dialog.locator('.pe-drawer__title')

test.describe('F2.4 policy evidence — real FastAPI backend (no page.route)', () => {
  // A. Evidence detail — real title / document number / version / page / excerpt,
  //    and confirm the policy endpoint was actually called (backend metrics).
  test('shows real policy identity and proves the policy endpoint was called', async ({ page }) => {
    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, PAGE_EXCERPT)

    await expect(drawerTitle(dialog)).toHaveText('民用无人驾驶航空器运行安全管理规则')
    await expect(dialog.getByText('CCAR-92')).toBeVisible()
    await expect(dialog.getByText('中国民用航空局')).toBeVisible()
    // Honest page locator (page 12), not a fabricated value.
    await expect(dialog.getByText('第 12 页')).toBeVisible()
    await expect(dialog.getByText(/应当经空中交通管理机构批准/)).toBeVisible()

    // Open the version timeline (real GET /versions) so the policy endpoint is hit.
    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    await expect(dialog.getByRole('button', { name: '2024年版' })).toBeVisible()

    // A.4: confirm the real policy-evidence endpoint was invoked (no forging).
    const metrics = await page.request.get('/api/e2e/__scenario/metrics')
    const body = (await metrics.json()) as { policy_endpoint_hits: number }
    expect(body.policy_endpoint_hits).toBeGreaterThanOrEqual(1)
  })

  // B. Version list — two real seeded versions, current evidence version
  //    highlighted, effective vs superseded statuses correct, candidate
  //    relation shown as 待确认.
  test('lists two real versions with correct statuses and a candidate relation', async ({ page }) => {
    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, PAGE_EXCERPT)

    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    await expect(dialog.getByRole('button', { name: '2024年版' })).toBeVisible()
    await expect(dialog.getByRole('button', { name: '2018年版' })).toBeVisible()

    // Effective (2024) vs superseded (2018) statuses render distinctly.
    await expect(dialog.locator('.pe-timeline').getByText('现行有效')).toBeVisible()
    await expect(dialog.getByText('已被替代')).toBeVisible()

    // B.3: selecting the evidence's own version (2024) marks it highlighted.
    await dialog.getByRole('button', { name: '2024年版' }).click()
    await expect(dialog.getByRole('button', { name: '2024年版' })).toHaveAttribute('aria-pressed', 'true')

    // B.5: the inferred candidate relation is flagged 待确认 (never auto-resolved).
    await expect(dialog.getByText('待确认')).toBeVisible()
  })

  // C. Single version detail — publication vs effective dates shown distinctly;
  //    status is "现行有效", never conflated with "已发布".
  test('shows publication and effective dates without conflating published and effective', async ({ page }) => {
    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, PAGE_EXCERPT)

    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    await dialog.getByRole('button', { name: '2024年版' }).click()

    // Identity block exposes发布日期 (2024-01-01) and 施行期间 (2024-04-01 — 至今).
    await expect(dialog.getByText('发布日期')).toBeVisible()
    await expect(dialog.getByText('2024年1月1日')).toBeVisible()
    await expect(dialog.getByText('施行期间')).toBeVisible()
    await expect(dialog.locator('.pe-identity').getByText('2024年4月1日 — 至今')).toBeVisible()
    // Status is "现行有效" (effective), NOT "已发布" (published).
    await expect(dialog.locator('.pe-identity').getByText('现行有效')).toBeVisible()
    await expect(dialog.getByText('已发布')).toHaveCount(0)
  })

  // D. Applicability — three dimensions + rule-confidence label; changing the
  //    region triggers a second real request (no stale cache reuse).
  test('evaluates applicability across three dimensions and re-requests on region change', async ({ page }) => {
    let applicabilityPosts = 0
    page.on('request', (request) => {
      if (request.method() === 'POST' && request.url().includes('/applicability')) applicabilityPosts += 1
    })

    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, PAGE_EXCERPT)

    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    await dialog.getByRole('button', { name: '2024年版' }).click()
    await dialog.getByRole('button', { name: '评估适用性' }).click()

    // Scope to the evaluated applicability block — the evidence also carries a
    // built-in (自带判定) applicability verdict, so the dimension labels would
    // otherwise resolve to two elements (strict-mode violation).
    const form = dialog.locator('.pe-applicability-form')
    await expect(form.getByText('综合适用性')).toBeVisible()
    await expect(form.getByText('日期适用性')).toBeVisible()
    await expect(form.getByText('地区适用性')).toBeVisible()
    await expect(form.getByText('版本适用性')).toBeVisible()
    await expect(form.getByText('规则判断置信度：')).toBeVisible()
    await expect(form.getByText(/基于规则引擎，非法律意见/)).toBeVisible()
    expect(applicabilityPosts).toBe(1)

    // Change the query region and re-evaluate -> a fresh POST (no stale cache).
    await dialog.getByLabel('查询地区').fill('CN-31')
    await dialog.getByRole('button', { name: '评估适用性' }).click()
    await expect(form.getByText('综合适用性')).toBeVisible()
    expect(applicabilityPosts).toBe(2)
  })

  // E. Unavailable locator — no fabricated page number; human-review hint shown.
  test('renders an honest unavailable locator with a human-review hint', async ({ page }) => {
    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, UNAVAIL_EXCERPT)

    // No fabricated page number.
    await expect(dialog.getByText('第 12 页')).toHaveCount(0)
    await expect(dialog.getByText('无法定位具体页码或章节（来源未提供精确定位）')).toBeVisible()
    // Honest human-review cue. The phrase also appears inside the unavailable
    // excerpt, so scope to the locator note element to avoid a strict-mode hit.
    await expect(dialog.locator('.pe-locator__note')).toContainText('引用时请注明')
    // Base identity still present (no white screen).
    await expect(drawerTitle(dialog)).toHaveText('民用无人驾驶航空器运行安全管理规则')
  })

  // F. Error recovery — a non-existent policy triggers a real 404; the drawer
  //    shows a safe error and the base evidence card stays intact.
  test('recovers safely from a real 404 on a non-existent policy', async ({ page }) => {
    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, MISSING_EXCERPT)

    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    // Real backend returns 404 for the unknown policy -> safe error state.
    await expect(dialog.getByText('未找到对应政策')).toBeVisible()
    // Drawer + base evidence identity remain (no white screen / crash).
    await expect(dialog).toBeVisible()
    await expect(drawerTitle(dialog)).toHaveText('未知政策（测试用不存在项）')
  })

  // G. Local human review — recorded in the browser only, never written back;
  //    persists across reload; original system state unchanged.
  test('records a local-only review that persists across reload and is never written back', async ({ page }) => {
    let reviewWrites = 0
    page.on('request', (request) => {
      const url = request.url()
      if (request.method() !== 'GET' && /review|human-review|policy-review/i.test(url)) reviewWrites += 1
    })

    await runRealPolicyAnalysis(page)
    const dialog = await openDrawer(page, PAGE_EXCERPT)

    // The local-only badge is always present (no backend write path).
    await expect(dialog.getByText('本地复核记录，尚未写回后端。')).toBeVisible()
    await dialog.getByRole('button', { name: '确认' }).click()
    await expect(dialog.getByText('本地审核历史')).toBeVisible()
    await expect(dialog.getByText('confirmed')).toBeVisible()

    // G.4: no review write endpoint was ever called.
    expect(reviewWrites).toBe(0)

    // G.3: persists across reload (IndexedDB), original system state intact.
    await page.reload()
    const dialog2 = await openDrawer(page, PAGE_EXCERPT)
    await expect(dialog2.getByText('本地审核历史')).toBeVisible()
    await expect(dialog2.getByText('confirmed')).toBeVisible()
    // Original system verdicts are unchanged by the local review. Scope the
    // composite verdict so the many per-dimension 适用 badges don't trip
    // strict mode.
    await expect(dialog2.locator('.pe-identity').getByText('现行有效')).toBeVisible()
    await expect(dialog2.locator('.pe-applicability__composite').getByText('适用', { exact: true })).toBeVisible()
  })
})
