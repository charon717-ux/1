import { apiMode } from '../../api/client'
import type { AnalysisSession } from '../../state/sessionTypes'
import type { ProviderStatusResponse } from '../../types/api'
import { providerLabel } from './shared'

export function WorkspaceTopBar({
  sessions,
  currentSessionId,
  providerStatus,
  onSelectSession,
  onOpenKnowledge,
}: {
  sessions: AnalysisSession[]
  currentSessionId: string
  providerStatus?: ProviderStatusResponse | null
  onSelectSession: (sessionId: string) => void
  onOpenKnowledge?: () => void
}) {
  return (
    <header className="gov-topbar">
      <div className="gov-topbar__brand">
        <span className="gov-topbar__mark" aria-hidden="true">低</span>
        <h1>低空智策 · 济南低空经济多部门协同智能体</h1>
      </div>
      <label className="gov-topbar__task">
        <span>当前任务：</span>
        <select
          aria-label="当前任务"
          value={currentSessionId}
          onChange={(event) => onSelectSession(event.target.value)}
        >
          {sessions.map((candidate) => (
            <option key={candidate.sessionId} value={candidate.sessionId}>{candidate.title}</option>
          ))}
        </select>
      </label>
      <div className="gov-topbar__actions">
        <button type="button" className="gov-topbar__knowledge" onClick={onOpenKnowledge}>知识库管理</button>
        <span
          className="gov-topbar__status"
          title={apiMode === 'mock'
            ? '当前为模拟环境'
            : providerStatus ? `接入模型：${providerLabel(providerStatus)}` : undefined}
        >
          <i aria-hidden="true" />
          系统状态：
          {apiMode === 'mock'
            ? '模拟环境'
            : providerStatus?.runtime_mode === 'real'
              ? '已就绪'
              : '已连接'}
        </span>
        <span className="gov-topbar__avatar" aria-label="当前用户">政</span>
      </div>
    </header>
  )
}
