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
    baseURL: 'http://127.0.0.1:41730',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'mock', testMatch: /(workbench|session-persistence|retry-cancel-review|policy-evidence)\.spec\.ts/, workers: 1 },
    { name: 'f2-10-visual', testMatch: /f2-10-visual\.spec\.ts/, workers: 1 },
    // Real specs share ONE E2E backend process and its global _Scenario state
    // (delay_ms / forced_final_status). Parallel workers would make one file's
    // scenario leak into another's requests, so the real project must run with
    // a single worker.
    { name: 'real', testMatch: /(hybrid-real|real-cancel-timeout|policy-evidence-real|pipeline-real)\.spec\.ts/, workers: 1 },
  ],
})
