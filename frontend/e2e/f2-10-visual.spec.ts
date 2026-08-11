import { expect, test, type Page } from '@playwright/test'

const OUTPUT = 'output/playwright/f2.10.1'

async function expectComposerInViewport(page: Page) {
  const composer = page.getByLabel('向智能体描述任务或继续追问').locator('..')
  await expect(composer).toBeVisible()
  const box = await composer.boundingBox()
  expect(box).not.toBeNull()
  expect((box?.y ?? Number.POSITIVE_INFINITY) + (box?.height ?? 0)).toBeLessThanOrEqual(page.viewportSize()!.height)
}

async function expectTimelineOwnsScrolling(page: Page) {
  const metrics = await page.locator('.workspace-conversation__feed').evaluate((feed) => ({
    feedCanScroll: feed.scrollHeight > feed.clientHeight,
    documentCanScroll: document.documentElement.scrollHeight > window.innerHeight + 1,
  }))
  expect(metrics.feedCanScroll).toBe(true)
  expect(metrics.documentCanScroll).toBe(false)
}

test('F2.10.1 keeps the composer inside the viewport while only the timeline scrolls', async ({ page }) => {
  await page.setViewportSize({ width: 1700, height: 960 })
  await page.goto('/workspace')
  await expect(page.getByRole('heading', { name: '低空智策 · 济南低空经济多部门协同智能体' })).toBeVisible()
  await expect(page.getByRole('complementary', { name: '证据与风险' })).toBeVisible()
  await expectComposerInViewport(page)
  await page.screenshot({ path: `${OUTPUT}/01-idle-1700x960.png` })

  const composer = page.getByLabel('向智能体描述任务或继续追问')
  await composer.fill('请评估起步区无人机物流航线方案的可行性，并识别潜在政策冲突。')
  await page.getByRole('button', { name: '发送' }).click()
  await expect(page.getByText('A. 需求概述')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByLabel('Agent 自然语言回答')).toBeVisible()
  await expectComposerInViewport(page)
  await page.screenshot({ path: `${OUTPUT}/02-completed-1700x960.png` })

  for (let index = 0; index < 6; index += 1) {
    await composer.fill(`连续追问 ${index + 1}：请说明还需要补充哪些运行条件。`)
    await page.getByRole('button', { name: '发送' }).click()
    await expect(page.getByText(`连续追问 ${index + 1}：请说明还需要补充哪些运行条件。`)).toBeVisible()
  }
  await page.locator('.workspace-conversation__feed').evaluate((element) => { element.scrollTop = element.scrollHeight })
  await expectTimelineOwnsScrolling(page)
  await expectComposerInViewport(page)
  await expect(page.locator('body')).not.toContainText(/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/i)
  await page.screenshot({ path: `${OUTPUT}/03-follow-up-1700x960.png` })

  await page.setViewportSize({ width: 1440, height: 900 })
  await expectComposerInViewport(page)
  await page.screenshot({ path: `${OUTPUT}/04-completed-1440x900.png` })
})
