import { spawn, type ChildProcess } from 'node:child_process'
import { existsSync, unlinkSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(__dirname, '..', '..')
const venvPython = path.join(repoRoot, '.venv', 'Scripts', 'python.exe')
const backendScript = path.join(repoRoot, 'scripts', 'run_e2e_backend.py')
const pidFile = path.join(repoRoot, 'frontend', '.e2e-backend.pid')

const BACKEND_URL = 'http://127.0.0.1:8000/openapi.json'

async function waitForBackend(timeoutMs: number): Promise<void> {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(BACKEND_URL)
      if (res.ok) return
    } catch {
      // not ready yet
    }
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  throw new Error(`E2E backend did not become ready at ${BACKEND_URL}`)
}

export default async function globalSetup(): Promise<void> {
  // Only the real-mode E2E needs the seeded backend. The mock project runs the
  // frontend against intercepted routes and must not start a real server.
  if (process.env.VITE_API_MODE !== 'real') return

  if (existsSync(pidFile)) {
    try {
      unlinkSync(pidFile)
    } catch {
      // ignore
    }
  }

  const child: ChildProcess = spawn(venvPython, [backendScript], {
    cwd: repoRoot,
    stdio: 'ignore',
  })
  if (child.pid === undefined) {
    throw new Error('Failed to spawn E2E backend process')
  }
  writeFileSync(pidFile, String(child.pid))
  await waitForBackend(30_000)
}
