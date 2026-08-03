import { SessionPersistenceError } from './persistenceErrors'
import { assertPersistedSession, isRecord } from './sessionSchema'
import {
  CURRENT_SESSION_SCHEMA_VERSION,
  currentRun,
  type AnalysisSession,
  type AnalysisRun,
} from '../state/sessionTypes'

function interruptedRun(run: AnalysisRun): AnalysisRun {
  if (run.status !== 'submitting' && run.status !== 'analyzing') return run
  return {
    ...run,
    status: 'interrupted',
    finishedAt: new Date().toISOString(),
    errorCode: 'ANALYSIS_INTERRUPTED',
    errorMessage: '上一次分析在页面关闭或刷新时中断，无法自动恢复执行。可以重新提交该分析。',
  }
}

export function migratePersistedSession(raw: unknown): AnalysisSession {
  if (!isRecord(raw) || typeof raw.schemaVersion !== 'number') {
    throw new SessionPersistenceError('会话数据无法恢复，可删除。', 'CORRUPTED')
  }
  if (raw.schemaVersion > CURRENT_SESSION_SCHEMA_VERSION) {
    throw new SessionPersistenceError('会话来自更高版本，当前应用不能安全读取。', 'CORRUPTED')
  }
  try {
    assertPersistedSession(raw)
  } catch {
    throw new SessionPersistenceError('会话数据无法恢复，可删除。', 'CORRUPTED')
  }

  const session: AnalysisSession = {
    ...raw,
    schemaVersion: CURRENT_SESSION_SCHEMA_VERSION,
    dataSource: raw.dataSource === 'real_fake_backend' ? 'real_fake_backend' : 'mock',
    analysis: raw.analysis ?? null,
    ui: { activeTab: typeof raw.ui.activeTab === 'string' ? raw.ui.activeTab as AnalysisSession['ui']['activeTab'] : 'overview' },
    runs: raw.runs.map(interruptedRun).slice(-20),
  }
  return currentRun(session)?.status === 'interrupted'
    ? { ...session, updatedAt: new Date().toISOString() }
    : session
}
