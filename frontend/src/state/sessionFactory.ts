import { apiMode } from '../api/client'
import type { ChatMessage } from '../features/AgentWorkspace/ConversationThread'
import {
  CURRENT_SESSION_SCHEMA_VERSION,
  type AnalysisSession,
  type SessionDataSource,
} from './sessionTypes'

const WELCOME_MESSAGE = '你好，我是低空需求分析助手。请描述需要核查的无人机需求场景（建议至少两项需求），系统将执行确定性规则与语义模型的混合冲突分析，并附可追溯的政策证据。'

function createId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `session-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export function currentDataSource(): SessionDataSource {
  return apiMode === 'real' ? 'real_fake_backend' : 'mock'
}

export function createAnalysisSession(title = '新分析', now = new Date().toISOString()): AnalysisSession {
  const welcome: ChatMessage = {
    id: `welcome-${createId()}`,
    kind: 'assistant',
    content: WELCOME_MESSAGE,
    timestamp: now,
  }
  return {
    schemaVersion: CURRENT_SESSION_SCHEMA_VERSION,
    sessionId: createId(),
    title,
    createdAt: now,
    updatedAt: now,
    lastOpenedAt: now,
    dataSource: currentDataSource(),
    messages: [welcome],
    analysis: null,
    runs: [],
    reviewRecords: [],
    userActionAuditRecords: [],
    ui: { activeTab: 'overview' },
  }
}

export function titleFromScenario(value: string): string {
  const normalized = value.trim().replace(/\s+/g, ' ')
  return normalized ? normalized.slice(0, 24) : '新分析'
}
