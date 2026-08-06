import { expect, test } from '@playwright/test'

test.describe('F2.2 local analysis sessions', () => {
  test('restores a completed mock analysis after a page refresh', async ({ page }) => {
    await page.goto('/workspace')
    const composer = page.getByLabel('需求场景描述')
    await expect(composer).toBeVisible()
    await composer.fill('会话恢复验证：两项无人机任务存在时间重叠。')
    await page.getByRole('button', { name: '开始混合冲突分析' }).click()
    await expect(page.getByText('分析完成（演示数据）')).toBeVisible()
    await expect(page).toHaveURL(/\/workspace\/[0-9a-f-]+/)

    await page.reload()
    await expect(page.locator('.chat-message--user').getByText('会话恢复验证：两项无人机任务存在时间重叠。')).toBeVisible()
    await expect(page.getByText('分析完成（演示数据）')).toBeVisible()
    await expect(page.getByText('模拟数据').first()).toBeVisible()
  })

  test('turns a persisted in-flight run into an interrupted run after reload', async ({ page }) => {
    const sessionId = '00000000-0000-4000-8000-000000000001'
    const now = new Date().toISOString()
    await page.goto('/')
    await page.evaluate(async ({ sessionId: id, timestamp }) => {
      await new Promise<void>((resolve, reject) => {
        const request = indexedDB.open('low-altitude-analysis-sessions', 1)
        request.onupgradeneeded = () => request.result.createObjectStore('sessions', { keyPath: 'sessionId' })
        request.onerror = () => reject(request.error)
        request.onsuccess = () => {
          const transaction = request.result.transaction('sessions', 'readwrite')
          transaction.objectStore('sessions').put({
            schemaVersion: 1, sessionId: id, title: '中断测试', createdAt: timestamp, updatedAt: timestamp, lastOpenedAt: timestamp,
            dataSource: 'mock', messages: [], analysis: null, ui: { activeTab: 'overview' },
            runs: [{ runId: 'run-interrupted', status: 'analyzing', startedAt: timestamp, finishedAt: null, errorCode: null, errorMessage: null }],
          })
          transaction.oncomplete = () => { request.result.close(); resolve() }
          transaction.onerror = () => reject(transaction.error)
        }
      })
    }, { sessionId, timestamp: now })

    await page.goto(`/workspace/${sessionId}`)
    await expect(page.locator('.session-interrupted')).toHaveText('上一次分析在页面关闭或刷新时中断，无法自动恢复执行。可以重新提交该分析。')
    await expect(page.getByRole('button', { name: '开始混合冲突分析' })).toBeEnabled()
  })
})
