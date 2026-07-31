# Frontend Phase F1 — Validation Record

**Status:** COMPLETE (both closing conditions met)
**Date:** 2026-07-31
**Branch:** `phase-05-frontend`

## Closing conditions

- [x] Playwright E2E passes
- [x] Backend pytest offline regression passes

## Gates executed

| Gate | Command | Result |
| --- | --- | --- |
| Backend pytest (offline) | `PYTHONPATH= LARA_LLM_PROVIDER=fake LARA_EMBEDDING_PROVIDER=fake LARA_RERANKER_PROVIDER=none pytest --basetemp=.pytest-tmp/frontend-f1` | 556 passed, 1 warning (pytest cache write permission) |
| Frontend lint | `npm run lint` | clean |
| Frontend test | `npm run test` | 36 passed (7 files) |
| Frontend build | `npm run build` | success (265 kB / 81.8 kB gzip) |
| Secret scan | `python scripts/scan_secrets.py --tracked-only` | high=0 medium=0 total=0 |
| Playwright E2E | `npx playwright test` | 6 passed |

## Notes / environment

- **Backend default `.env` lands on a live provider.** The repo `.env` contains a
  duplicate `LARA_LLM_PROVIDER`: it is set to `fake` early, then later a real
  provider block (`openai_compatible` + a real API key) is uncommented. Under
  pydantic-settings the later value wins, so a bare `pytest` would attempt the live
  provider and hit the network. The offline run explicitly overrides
  `LARA_LLM_PROVIDER=fake` (and embedding/reranker to `fake`/`none`). Recommend
  fixing `.env` (remove or guard the real-provider block) so the default regression
  stays offline by construction.
- **Playwright browser.** The sandbox network cannot reach the Playwright CDN, so the
  managed chromium could not be downloaded. Validation drove the system Microsoft Edge
  (Chromium core) through a temporary `channel: 'msedge'` config. The committed
  `playwright.config.ts` still targets the Playwright chromium; in a networked
  environment `npx playwright install chromium` then `npm run test:e2e` is the
  canonical path. The mock-route fix below is browser-agnostic and applies to both.
- **Two corrective fixes** were required for F1 acceptance and are committed on top of
  the 4 F1 feature commits (the 4 commits are left intact):
  1. `fix(frontend)`: restore `WorkspacePage` to the `workspace` route (its e2e + unit
     tests depend on it) and expose `AgentWorkspace` at a new `agent` route with a nav
     item. F1 had placed `AgentWorkspace` on `workspace`, which displaced the
     interview page and broke its existing e2e.
  2. `fix(e2e)`: the test mock pattern `**/api/**` also matched Vite-served frontend
     modules under `/src/api/*.ts` (introduced by F1's new API layer), hijacking them
     with HTTP 404 and blanking the whole app. The mock now skips any `/src/` path and
     only intercepts real backend routes.

## F1 deliverables (unchanged)

Three-column app shell, Agent conversation area, bottom composer, Hybrid API adapter
layer (snake_case DTO → camelCase ViewModel), structured result views (5-tab panel +
honesty-first `ReviewStatusBanner`), policy-evidence components, Mock/Real mode, and
36 frontend tests. Backend offline regression and Playwright E2E are both green, so F1
is formally closed.
