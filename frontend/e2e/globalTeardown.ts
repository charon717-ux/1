import { existsSync, readFileSync, unlinkSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const pidFile = path.resolve(__dirname, '..', '..', 'frontend', '.e2e-backend.pid')

export default async function globalTeardown(): Promise<void> {
  if (process.env.VITE_API_MODE !== 'real') return
  if (!existsSync(pidFile)) return

  const pid = Number.parseInt(readFileSync(pidFile, 'utf8'), 10)
  try {
    process.kill(pid)
  } catch {
    // already gone
  }
  try {
    unlinkSync(pidFile)
  } catch {
    // ignore
  }
}
