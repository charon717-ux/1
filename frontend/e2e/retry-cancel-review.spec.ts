import { expect, test } from '@playwright/test'

test.describe('F2.3 client cancellation and retry', () => {
  test('stops waiting, preserves the cancelled run, and explicitly retries', async ({ page }) => {
    page.on('dialog', (dialog) => dialog.accept())
  await page.goto('/workspace')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByRole('button', { name: '停止等待' })).toBeVisible()
    await page.getByRole('button', { name: '停止等待' }).click({ force: true })
    await expect(page.getByText('已停止等待响应')).toBeVisible()
    await expect(page.getByText('后端同步任务可能仍在执行。')).toBeVisible()
    await expect(page.getByText(/原始运行（cancelled）/)).toBeVisible()

    await page.getByRole('button', { name: '重新执行' }).click()
    await expect(page.getByText('分析完成（演示数据）')).toBeVisible()
    await expect(page.getByText(/原始运行（cancelled） → 第 1 次重试（completed）/)).toBeVisible()
  })
})
