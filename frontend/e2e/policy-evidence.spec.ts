import { expect, test } from '@playwright/test'

// F2.4 Policy-Evidence detail / version / applicability E2E.
//
// Runs against the FRONTEND'S OWN mock data layer (VITE_API_MODE=mock) — the
// same app code paths exercised by the unit tests, but in a real browser. This
// is deliberately NOT page.route forging: the mock policy fixtures
// (POL-CAAC-URSAR / VER-URSAR-2024 / VER-URSAR-2018) are served by the app's
// internal mock provider, so no network is intercepted and no backend port is
// left running. It exercises:
//   * the grouped policy-evidence list + base card
//   * the accessible detail drawer (role=dialog, aria-modal, Esc-to-close)
//   * locator rendering (honest page/section, never a fabricated page)
//   * version timeline with a multi-version human-review warning
//   * applicability evaluation (3 dimensions + rule-confidence label)
//   * local human-review layering (never written back; persisted in IndexedDB)

const STARTER = '汛期河道巡查与医疗物资配送两项无人机任务，作业空域均在市中心医院附近，请核查是否存在空域冲突。'

async function runAnalysis(page: import('@playwright/test').Page) {
  await page.goto('/')
  await page.getByRole('button', { name: '任务工作台' }).click()
  await page.getByLabel('需求场景描述').fill(STARTER)
  await page.getByRole('button', { name: '开始混合冲突分析' }).click()
  await expect(page.getByText('分析完成（演示数据）')).toBeVisible({ timeout: 30_000 })
}

async function openFirstEvidenceDrawer(page: import('@playwright/test').Page) {
  await page.getByRole('tab', { name: '政策证据' }).click()
  await expect(page.getByRole('heading', { name: '民用无人驾驶航空器运行安全管理规则' })).toBeVisible()
  await page.getByRole('button', { name: '查看证据详情' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  return dialog
}

test.describe('F2.4 policy evidence detail (mock backend, no page.route)', () => {
  test('lists policy evidence and opens the accessible detail drawer', async ({ page }) => {
    await runAnalysis(page)
    const dialog = await openFirstEvidenceDrawer(page)

    // Accessibility contract: modal dialog labelled by the evidence title.
    await expect(dialog).toHaveAttribute('aria-modal', 'true')
    await expect(dialog).toHaveAttribute('aria-labelledby')

    // Identity + honest locator (the seeded evidence has a page locator).
    await expect(dialog.getByText('第 12 页')).toBeVisible()
    // The drawer has two copy buttons (header + excerpt); the header one is first.
    await expect(dialog.getByRole('button', { name: '复制引用' }).first()).toBeVisible()

    // Esc closes the drawer.
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
  })

  test('renders the version timeline with a multi-version human-review warning', async ({ page }) => {
    await runAnalysis(page)
    const dialog = await openFirstEvidenceDrawer(page)

    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    // Both versions of the CCAR-92 family are present.
    await expect(dialog.getByRole('button', { name: /2024年版/ })).toBeVisible()
    await expect(dialog.getByRole('button', { name: /2018年版/ })).toBeVisible()
    // The family has more than one valid version -> honest "do not assume latest = valid" warning.
    await expect(dialog.getByText(/请勿默认/)).toBeVisible()
  })

  test('evaluates applicability across the three dimensions with a rule-confidence label', async ({ page }) => {
    await runAnalysis(page)
    const dialog = await openFirstEvidenceDrawer(page)

    await dialog.getByRole('button', { name: '查看版本关系' }).click()
    await dialog.getByRole('button', { name: /2024年版/ }).click()
    await dialog.getByRole('button', { name: '评估适用性' }).click()

    // Composite + three dimensions all render.
    await expect(dialog.getByText('综合适用性').first()).toBeVisible()
    await expect(dialog.getByText('日期适用性').first()).toBeVisible()
    await expect(dialog.getByText('地区适用性').first()).toBeVisible()
    await expect(dialog.getByText('版本适用性').first()).toBeVisible()
    // Confidence is labelled as a rule verdict, never a legal-validity odds.
    await expect(dialog.getByText('规则判断置信度：').first()).toBeVisible()
    await expect(dialog.getByText(/基于规则引擎，非法律意见/).first()).toBeVisible()
  })

  test('records a local human review that is never written back and persists across reload', async ({ page }) => {
    await runAnalysis(page)
    const dialog = await openFirstEvidenceDrawer(page)

    // The local-only badge must always be present (no backend write).
    await expect(dialog.getByText('本地复核记录，尚未写回后端。')).toBeVisible()
    await dialog.getByRole('button', { name: '确认' }).click()
    await expect(dialog.getByText('本地审核历史')).toBeVisible()
    await expect(dialog.getByText('confirmed')).toBeVisible()

    // Persistence: refresh restores the local review from IndexedDB.
    await page.reload()
    const dialog2 = await openFirstEvidenceDrawer(page)
    await expect(dialog2.getByText('本地审核历史')).toBeVisible()
    await expect(dialog2.getByText('confirmed')).toBeVisible()
  })
})
