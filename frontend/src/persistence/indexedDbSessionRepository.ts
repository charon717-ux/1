import type { AnalysisSessionRepository } from './analysisSessionRepository'
import { SessionPersistenceError } from './persistenceErrors'
import { migratePersistedSession } from './sessionMigrations'
import { isRecord } from './sessionSchema'
import { SESSION_DATABASE_NAME, SESSION_OBJECT_STORE, sessionSummary, type AnalysisSession, type SessionSummary } from '../state/sessionTypes'

function openDatabase(): Promise<IDBDatabase> {
  if (!('indexedDB' in globalThis)) return Promise.reject(new SessionPersistenceError('当前浏览器不支持本地会话存储。', 'UNAVAILABLE'))
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(SESSION_DATABASE_NAME, 1)
    request.onupgradeneeded = () => request.result.createObjectStore(SESSION_OBJECT_STORE, { keyPath: 'sessionId' })
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(new SessionPersistenceError('本地会话存储不可用。', 'UNAVAILABLE'))
  })
}

function requestResult<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

export class IndexedDbSessionRepository implements AnalysisSessionRepository {
  async listSessions(): Promise<SessionSummary[]> {
    const database = await openDatabase()
    try {
      const values = await requestResult(database.transaction(SESSION_OBJECT_STORE).objectStore(SESSION_OBJECT_STORE).getAll())
      // A corrupt or newer session must not make every other local session
      // disappear. Keep a minimal removable summary rather than treating it
      // as valid analysis data.
      return (values as unknown[]).flatMap((value): SessionSummary[] => {
        try { return [sessionSummary(migratePersistedSession(value))] } catch {
          if (!isRecord(value) || typeof value.sessionId !== 'string') return []
          return [{
            sessionId: value.sessionId,
            title: '该会话数据无法恢复',
            updatedAt: typeof value.updatedAt === 'string' ? value.updatedAt : '',
            dataSource: 'mock',
            status: 'idle',
            isCorrupted: true,
          }]
        }
      }).sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    } finally { database.close() }
  }

  async getSession(sessionId: string): Promise<AnalysisSession | null> {
    const database = await openDatabase()
    try {
      const value = await requestResult(database.transaction(SESSION_OBJECT_STORE).objectStore(SESSION_OBJECT_STORE).get(sessionId))
      return value ? migratePersistedSession(value) : null
    } finally { database.close() }
  }

  async saveSession(session: AnalysisSession): Promise<void> {
    const database = await openDatabase()
    try {
      await requestResult(database.transaction(SESSION_OBJECT_STORE, 'readwrite').objectStore(SESSION_OBJECT_STORE).put(session))
    } catch (error) {
      const name = error instanceof DOMException ? error.name : ''
      throw new SessionPersistenceError(name === 'QuotaExceededError' ? '本地存储空间不足。' : '本地会话保存失败。', name === 'QuotaExceededError' ? 'QUOTA' : 'UNAVAILABLE')
    } finally { database.close() }
  }

  async deleteSession(sessionId: string): Promise<void> {
    const database = await openDatabase()
    try { await requestResult(database.transaction(SESSION_OBJECT_STORE, 'readwrite').objectStore(SESSION_OBJECT_STORE).delete(sessionId)) } finally { database.close() }
  }

  async clearSessions(): Promise<void> {
    const database = await openDatabase()
    try { await requestResult(database.transaction(SESSION_OBJECT_STORE, 'readwrite').objectStore(SESSION_OBJECT_STORE).clear()) } finally { database.close() }
  }
}
