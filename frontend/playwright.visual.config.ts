import { defineConfig, devices } from '@playwright/test'

// P1-1 视觉验收截图专用配置。与门禁配置（playwright.config.ts）分离，避免给
// `test:e2e:real` 的 14 条 spec 计数引入额外文件。复用同一 globalSetup
// （启动 Vite 41730 + E2E 后端 8001）。
//
// 运行：
//   cd frontend && npm.cmd run test:e2e:visual
//   （等价于 set "VITE_API_MODE=real"&& playwright test --config=playwright.visual.config.ts）

const channel = process.env.PLAYWRIGHT_CHANNEL ?? 'msedge'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: 0,
  reporter: [['list']],
  globalSetup: './e2e/globalSetup.ts',
  use: {
    ...devices['Desktop Edge'],
    channel,
    baseURL: 'http://127.0.0.1:41730',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'visual', testMatch: /(visual-acceptance|visual-audit)\.spec\.ts/, workers: 1 }],
})
