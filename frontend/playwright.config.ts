import { defineConfig, devices } from '@playwright/test'

// Two E2E projects, run separately with explicit env:
//   F1 Mock E2E : VITE_API_MODE=mock  npx playwright test --project=mock
//   F2 Real E2E : VITE_API_MODE=real  npx playwright test --project=real
// The real project additionally starts the seeded FastAPI backend via
// globalSetup (scripts/run_e2e_backend.py) — the hybrid endpoint is exercised
// for real, never mocked with page.route.
//
// Browser: system Microsoft Edge channel (no chromium download in sandbox).
// Override with PLAYWRIGHT_CHANNEL if your local environment differs.

const channel = process.env.PLAYWRIGHT_CHANNEL ?? 'msedge'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  globalSetup: './e2e/globalSetup.ts',
  globalTeardown: './e2e/globalTeardown.ts',
  use: {
    ...devices['Desktop Edge'],
    channel,
    baseURL: 'http://127.0.0.1:4173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'mock', testMatch: /workbench\.spec\.ts/ },
    { name: 'real', testMatch: /hybrid-real\.spec\.ts/ },
  ],
  webServer: {
    command: 'npm.cmd run dev -- --host 127.0.0.1 --port 4173',
    url: 'http://127.0.0.1:4173',
    env: { VITE_API_MODE: process.env.VITE_API_MODE ?? 'mock' },
    // Always start a fresh dev server so the injected VITE_API_MODE is honoured
    // (a reused server from a prior run may be in the wrong mode).
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
