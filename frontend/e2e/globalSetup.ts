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
const BACKEND_URL = 'http://127.0.0.1:8001/openapi.json'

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

  // Graceful SIGTERM first.
  child.kill()
  const graceful = await Promise.race([
    exited.then(() => true),
    new Promise<boolean>((resolve) => setTimeout(() => resolve(false), 5_000)),
  ])
  if (graceful) return

  // Force kill — on Windows SIGKILL is unsupported, so use taskkill /F /T to
  // also reap any uvicorn child workers. This guarantees a clean teardown even
  // when the backend ignores SIGTERM.
  try {
    if (process.platform === 'win32' && child.pid !== undefined) {
      await new Promise<void>((resolve) => {
        const killer = spawn('taskkill', ['/PID', String(child.pid), '/F', '/T'], {
          stdio: 'ignore',
          windowsHide: true,
        })
        killer.once('exit', () => resolve())
      })
    } else {
      child.kill('SIGKILL')
    }
  } catch {
    // Best-effort; the finally below resolves regardless.
  }
  await Promise.race([
    exited,
    new Promise<void>((resolve) => setTimeout(resolve, 2_000)),
  ])
}

async function withTimeout<T>(promise: Promise<T>, ms: number, label: string): Promise<T | null> {
  const result = await Promise.race([
    promise.then((value) => ({ ok: true as const, value })),
    new Promise<{ ok: false }>((resolve) => setTimeout(() => resolve({ ok: false }), ms)),
  ])
  if (!result.ok) {
    process.stderr.write(`[e2e-setup] ${label} timed out after ${ms}ms; continuing teardown.\n`)
    return null
  }
  return result.value
}

// Use Vite's API instead of Playwright's shell-based webServer launcher. The
// latter starts through cmd.exe on Windows and can leave its Vite child alive
// after all assertions have passed. This setup owns both direct child servers
// and returns their teardown to the same Playwright process.
export default async function globalSetup(): Promise<() => Promise<void>> {
  // Bound the real-mode client timeout so the timeout E2E is deterministic
  // without waiting two minutes. A normal (fast, fake-provider) analysis
  // completes well under this ceiling; an explicitly slow scenario (set via
  // the test-only /api/e2e/__scenario endpoint) exceeds it and exercises the
  // client timeout path. Honors an operator-provided override.
  if (process.env.VITE_API_MODE === 'real' && !process.env.VITE_API_TIMEOUT_MS) {
    process.env.VITE_API_TIMEOUT_MS = '8000'
  }
  if (process.env.VITE_API_MODE === 'real' && !process.env.VITE_API_PROXY_TARGET) {
    process.env.VITE_API_PROXY_TARGET = 'http://127.0.0.1:8001'
  }

  const vite: ViteDevServer = await createViteServer({
    root: frontendRoot,
    // HMR and file watching are unnecessary for E2E. React itself still must
    // be pre-bundled: React 19's client entry is CommonJS and browsers cannot
    // import its createRoot named export directly from node_modules.
    optimizeDeps: { noDiscovery: true, include: ['react', 'react-dom/client'] },
    server: { host: '127.0.0.1', port: 41730, strictPort: true, watch: null, hmr: false },
  })
  await vite.listen()

  let backend: ChildProcess | null = null
  try {
    if (process.env.VITE_API_MODE === 'real') {
      await assertPortAvailable(8001)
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
    // The teardown must never hang the Playwright process. Kill the backend
    // first (force if needed), then bound Vite's close, and resolve regardless
    // so the test runner always exits with a clean service shutdown.
    if (backend) await withTimeout(stopChild(backend), 12_000, 'backend stop')

    const httpServer = (vite as unknown as { httpServer?: import('node:http').Server }).httpServer
    if (httpServer && httpServer.listening) {
      await withTimeout(
        new Promise<void>((resolve, reject) => httpServer.close((error) => (error ? reject(error) : resolve()))),
        8_000,
        'vite http close',
      )
    }
    await withTimeout(vite.close(), 8_000, 'vite close')

    // Safety net: on some Windows sandboxes Vite's in-process handles (e.g. the
    // esbuild dep-optimizer service) do not release on close(), so the Node
    // event loop never drains and the runner hangs forever after the tests.
    // If the process has not exited naturally within 45s, force a non-zero exit
    // so the run always terminates. In normal CI, vite.close() resolves and
    // Playwright exits with the correct code well before this fires.
    setTimeout(() => process.exit(1), 45_000).unref()
  }
}
