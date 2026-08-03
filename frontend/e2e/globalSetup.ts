import { spawn, type ChildProcess } from 'node:child_process'
import { createServer as createTcpServer } from 'node:net'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { createServer as createViteServer, type ViteDevServer } from 'vite'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(__dirname, '..')
const repoRoot = path.resolve(frontendRoot, '..')
const venvPython = path.join(repoRoot, '.venv', 'Scripts', 'python.exe')
const backendScript = path.join(repoRoot, 'scripts', 'run_e2e_backend.py')
const BACKEND_URL = 'http://127.0.0.1:8000/openapi.json'

async function assertPortAvailable(port: number): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const server = createTcpServer()
    server.once('error', () => reject(new Error(`E2E backend port ${port} is already in use`)))
    server.listen(port, '127.0.0.1', () => {
      server.close((error) => (error ? reject(error) : resolve()))
    })
  })
}

async function waitForBackend(child: ChildProcess, timeoutMs: number): Promise<void> {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    if (child.exitCode !== null || child.signalCode !== null) {
      throw new Error(`E2E backend exited before becoming ready (exit code: ${child.exitCode ?? 'signal'})`)
    }
    try {
      if ((await fetch(BACKEND_URL)).ok) return
    } catch {
      // The direct child process has not bound its socket yet.
    }
    await new Promise((resolve) => setTimeout(resolve, 250))
  }
  throw new Error(`E2E backend did not become ready at ${BACKEND_URL}`)
}

async function stopChild(child: ChildProcess): Promise<void> {
  if (child.exitCode !== null || child.killed) return
  const exited = new Promise<void>((resolve) => child.once('exit', () => resolve()))
  child.kill()
  await Promise.race([
    exited,
    new Promise<void>((_, reject) => setTimeout(() => reject(new Error('E2E backend did not stop within 5 seconds')), 5_000)),
  ])
}

// Use Vite's API instead of Playwright's shell-based webServer launcher. The
// latter starts through cmd.exe on Windows and can leave its Vite child alive
// after all assertions have passed. This setup owns both direct child servers
// and returns their teardown to the same Playwright process.
export default async function globalSetup(): Promise<() => Promise<void>> {
  const vite: ViteDevServer = await createViteServer({
    root: frontendRoot,
    server: { host: '127.0.0.1', port: 4173, strictPort: true },
  })
  await vite.listen()

  let backend: ChildProcess | null = null
  try {
    if (process.env.VITE_API_MODE === 'real') {
      await assertPortAvailable(8000)
      backend = spawn(venvPython, [backendScript], {
        cwd: repoRoot,
        stdio: 'ignore',
        windowsHide: true,
      })
      if (backend.pid === undefined) throw new Error('Failed to start E2E backend')
      await waitForBackend(backend, 30_000)
    }
  } catch (error) {
    await vite.close()
    if (backend) await stopChild(backend).catch(() => undefined)
    throw error
  }

  return async () => {
    try {
      await vite.close()
    } finally {
      if (backend) await stopChild(backend)
    }
  }
}
