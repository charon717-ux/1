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
  use: {
    ...devices['Desktop Edge'],
    channel,
    baseURL: 'http://127.0.0.1:4173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'mock', testMatch: /(workbench|session-persistence)\.spec\.ts/ },
    { name: 'real', testMatch: /hybrid-real\.spec\.ts/ },
  ],
})
