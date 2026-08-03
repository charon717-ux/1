import { useCallback, useEffect, useState } from 'react'

import { AppShell, type PageId } from './components/AppShell'
import { AnalysisSessionProvider, useAnalysisSessions } from './state/AnalysisSessionContext'
import { AgentWorkspace } from './features/AgentWorkspace'
import { EvaluationPage } from './features/EvaluationPage'
import { HomePage } from './features/HomePage'
import { SafetyPage } from './features/SafetyPage'
import { UploadPage } from './features/UploadPage'
import { WorkspacePage } from './features/WorkspacePage'

function pageFromPath(pathname: string): PageId {
  const segment = pathname.split('/').filter(Boolean)[0]
  return segment === 'workspace' || segment === 'files' || segment === 'evaluation' || segment === 'safety' || segment === 'agent'
    ? segment
    : 'home'
}

function agentIdFromPath(pathname: string): string | null {
  const segments = pathname.split('/').filter(Boolean)
  return segments[0] === 'agent' && segments[1] ? segments[1] : null
}

function formatUpdatedAt(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function SessionSidebar({ onNavigateToSession }: { onNavigateToSession: (sessionId: string) => void }) {
  const { sessions, corruptedSessions, currentSessionId, createSession, renameSession, deleteSession, clearSessions } = useAnalysisSessions()
  const create = () => onNavigateToSession(createSession().sessionId)
  const rename = (sessionId: string, title: string) => {
    const next = window.prompt('重命名分析会话', title)
    if (next) renameSession(sessionId, next)
  }
  const remove = (sessionId: string) => {
    if (!window.confirm('删除此本地分析会话？此操作不会删除服务端数据。')) return
    const remaining = sessions.filter((session) => session.sessionId !== sessionId)
    deleteSession(sessionId)
    if (sessionId === currentSessionId && remaining[0]) onNavigateToSession(remaining[0].sessionId)
  }
  const clear = () => {
    if (!window.confirm('清空全部本地分析历史？')) return
    if (!window.confirm('再次确认：此操作不可恢复。')) return
    clearSessions()
  }
  return (
    <section className="session-history" aria-label="分析会话">
      <div className="session-history__header"><strong>分析会话</strong><button type="button" onClick={create}>新建</button></div>
      <p>仅保存在当前浏览器</p>
      <div className="session-history__list">
        {sessions.map((session) => (
          <article key={session.sessionId} className={session.sessionId === currentSessionId ? 'session-item session-item--active' : 'session-item'}>
            <button type="button" className="session-item__select" onClick={() => onNavigateToSession(session.sessionId)} aria-current={session.sessionId === currentSessionId ? 'page' : undefined}>
              <strong>{session.title}</strong><small>{session.dataSource === 'mock' ? '模拟数据' : '真实接口·Fake后端'} · {formatUpdatedAt(session.updatedAt)}</small>
            </button>
            <div className="session-item__actions"><button type="button" aria-label={`重命名 ${session.title}`} onClick={() => rename(session.sessionId, session.title)}>重命名</button><button type="button" aria-label={`删除 ${session.title}`} onClick={() => remove(session.sessionId)}>删除</button></div>
          </article>
        ))}
        {corruptedSessions.map((session) => (
          <article key={session.sessionId} className="session-item session-item--corrupted">
            <div className="session-item__select"><strong>该会话数据无法恢复</strong><small>可删除此损坏的本地会话</small></div>
            <div className="session-item__actions"><button type="button" aria-label="删除损坏会话" onClick={() => remove(session.sessionId)}>删除</button></div>
          </article>
        ))}
      </div>
      {sessions.length > 0 && <button type="button" className="session-history__clear" onClick={clear}>清空历史</button>}
    </section>
  )
}

function AppContent() {
  const [pathname, setPathname] = useState(() => window.location.pathname)
  const activePage = pageFromPath(pathname)
  const { selectSession } = useAnalysisSessions()

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname)
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  const go = useCallback((path: string, replace = false) => {
    window.history[replace ? 'replaceState' : 'pushState']({}, '', path)
    setPathname(path)
  }, [])
  const navigate = useCallback((page: PageId) => go(page === 'home' ? '/' : `/${page}`), [go])
  const navigateAgent = useCallback((sessionId: string, replace = false) => {
    selectSession(sessionId)
    go(`/agent/${sessionId}`, replace)
  }, [go, selectSession])

  return (
    <AppShell activePage={activePage} onNavigate={navigate} agentSessions={activePage === 'agent' ? <SessionSidebar onNavigateToSession={navigateAgent} /> : undefined}>
      {activePage === 'home' && <HomePage onStart={() => navigate('workspace')} />}
      {activePage === 'workspace' && <WorkspacePage />}
      {activePage === 'agent' && <AgentWorkspace requestedSessionId={agentIdFromPath(pathname)} onRouteChange={navigateAgent} />}
      {activePage === 'files' && <UploadPage />}
      {activePage === 'evaluation' && <EvaluationPage />}
      {activePage === 'safety' && <SafetyPage />}
    </AppShell>
  )
}

export default function App() {
  return <AnalysisSessionProvider><AppContent /></AnalysisSessionProvider>
}
