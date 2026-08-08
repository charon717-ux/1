import { writeFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

// P1-1 视觉审计（程序化补充）。在无法人眼审图时提取客观指标，写进
// .visual-acceptance/audit.json 供人工复核：
//   * 横向溢出（scrollWidth > clientWidth）
//   * 设计 token 是否真实存在（CSS 自定义属性，而非硬编码值）
//   * 圆角 / 阴影 / 字号 / 间距的「不同取值数」——取值越单一越像模板均匀卡片
//   * 主文本 vs 背景的 WCAG 对比度
// 运行：npm.cmd run test:e2e:visual（与 visual-acceptance.spec.ts 共用 visual 项目）。

type Audit = {
  surface: string
  viewport: { w: number; h: number }
  horizontalOverflow: boolean
  scrollWidth: number
  clientWidth: number
  radiiDistinct: number
  shadowsDistinct: number
  fontSizeDistinct: number
  fontFamilyDistinct: number
  colorSurfaceToken: string
  colorTextToken: string
  colorAccentToken: string
  hardcodedColorCount: number
  bodyFont: string
  headingFont: string
  contrastRatio: number
}

const AUDIT_JS = (surfaceLabel: string) => {
  const rootCs = getComputedStyle(document.documentElement)
  const token = (name: string) => rootCs.getPropertyValue(name).trim()

  const distinct = (prop: keyof CSSStyleDeclaration): string[] => {
    const values = new Set<string>()
    for (const el of document.querySelectorAll('*')) {
      const value = getComputedStyle(el)[prop] as unknown as string
      if (value && value !== 'none' && value !== '0px' && value !== 'normal') values.add(value)
    }
    return [...values].slice(0, 16)
  }

  // Hardcoded colors (not var(--x) and not in a <style>/token rule) on inline
  // `color`/`background` styles — a smell of bypassing the token system.
  let hardcodedColorCount = 0
  for (const el of document.querySelectorAll('[style*="color"], [style*="background"]')) {
    const style = el.getAttribute('style') ?? ''
    if (/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/.test(style)) hardcodedColorCount += 1
  }

  const parseRgb = (value: string): [number, number, number] | null => {
    const match = value.match(/rgba?\((\d+)[,\s]+(\d+)[,\s]+(\d+)/)
    return match ? [Number(match[1]), Number(match[2]), Number(match[3])] : null
  }
  const luminance = (rgb: [number, number, number]): number => {
    const [r, g, b] = rgb.map((v) => {
      const c = v / 255
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const ratio = (a: [number, number, number], b: [number, number, number]): number => {
    const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x)
    return (l1 + 0.05) / (l2 + 0.05)
  }

  const bodyBg = parseRgb(getComputedStyle(document.body).backgroundColor) ?? [255, 255, 255]
  const heading = document.querySelector<HTMLElement>('.ws-review-banner strong')
    ?? document.querySelector<HTMLElement>('h1, h2, h3')
  const headingColor = heading ? parseRgb(getComputedStyle(heading).color) : null

  return {
    surface: surfaceLabel,
    viewport: { w: window.innerWidth, h: window.innerHeight },
    horizontalOverflow:
      document.documentElement.scrollWidth > document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
    radiiDistinct: distinct('borderRadius').length,
    shadowsDistinct: distinct('boxShadow').length,
    fontSizeDistinct: distinct('fontSize').length,
    fontFamilyDistinct: distinct('fontFamily').length,
    colorSurfaceToken: token('--color-surface'),
    colorTextToken: token('--color-text'),
    colorAccentToken: token('--color-accent'),
    hardcodedColorCount,
    bodyFont: getComputedStyle(document.body).fontFamily,
    headingFont: heading ? getComputedStyle(heading).fontFamily : '',
    contrastRatio: headingColor ? Number(ratio(headingColor, bodyBg).toFixed(2)) : 0,
  }
}

async function audit(page: Page, surface: string, results: Audit[]): Promise<void> {
  results.push((await page.evaluate(AUDIT_JS, surface)) as Audit)
}

async function runDeterministic(page: Page): Promise<void> {
  await page.goto('/workspace')
  await page.locator('#ws-scenario-select').selectOption('deterministic-conflict')
  await page.getByRole('button', { name: '开始混合冲突分析' }).click()
  await expect(page.locator('.ws-results')).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.ws-review-banner strong')).toBeVisible()
}

test.use({ viewport: { width: 1440, height: 900 } })

test('P1-1 audit: workbench + policy surfaces, writes audit.json', async ({ page }) => {
  const results: Audit[] = []

  await runDeterministic(page)
  await audit(page, '03-overview@1440', results)

  await page.getByRole('tab', { name: '需求' }).click()
  await audit(page, '04-requirements@1440', results)
  await page.getByRole('tab', { name: '冲突与依赖' }).click()
  await audit(page, '05-conflicts@1440', results)
  await page.getByRole('tab', { name: '执行记录' }).click()
  await audit(page, '07-execution@1440', results)

  // Narrow viewport overflow check on the same surface.
  await page.setViewportSize({ width: 1024, height: 768 })
  await page.getByRole('tab', { name: '概览' }).click()
  await audit(page, '03-overview@1024', results)

  // Policy evidence surfaces.
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/workspace')
  await page.locator('#ws-scenario-select').selectOption('policy-evidence-real')
  await page.getByRole('button', { name: '开始混合冲突分析' }).click()
  await expect(page.locator('.ws-results')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('tab', { name: '政策证据' }).click()
  await expect(page.locator('.pe-detail')).toBeVisible()
  await audit(page, '08-evidence-list@1440', results)

  await page.getByRole('button', { name: '查看证据详情' }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible({ timeout: 5_000 })
  await audit(page, '09-evidence-drawer@1440', results)

  writeFileSync('.visual-acceptance/audit.json', JSON.stringify(results, null, 2))
})
