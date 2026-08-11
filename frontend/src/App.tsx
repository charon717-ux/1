import { useCallback, useEffect, useState } from 'react'

import { AppShell, type PageId } from './components/AppShell'
import { AnalysisSessionProvider, useAnalysisSessions } from './state/AnalysisSessionContext'
import { AgentWorkspace } from './features/AgentWorkspace'
import { EvaluationPage } from './features/EvaluationPage'
import { HomePage } from './features/HomePage'
import { SafetyPage } from './features/SafetyPage'
import { UploadPage } from './features/UploadPage'

function pageFromPath(pathname: string): PageId {
  const segment = pathname.split('/').filter(Boolean)[0]
  return segment === 'home' || segment === 'workspace' || segment === 'files' || segment === 'evaluation' || segment === 'safety'
    ? segment
    : segment === 'agent'
      ? 'workspace'
    : 'workspace'
}

function sessionIdFromPath(pathname: string): string | null {
  const segments = pathname.split('/').filter(Boolean)
  return (segments[0] === 'agent' || segments[0] === 'workspace') && segments[1] ? segments[1] : null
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
  const navigate = useCallback((page: PageId) => go(`/${page}`), [go])
  const navigateAgent = useCallback((sessionId: string, replace = false) => {
    selectSession(sessionId)
    go(`/workspace/${sessionId}`, replace)
  }, [go, selectSession])

  return (
    <AppShell activePage={activePage} onNavigate={navigate}>
      {activePage === 'home' && <HomePage onStart={() => navigate('workspace')} />}
      {activePage === 'workspace' && (
        <AgentWorkspace
          requestedSessionId={sessionIdFromPath(pathname)}
          onRouteChange={navigateAgent}
          onOpenFiles={() => navigate('files')}
        />
      )}
      {activePage === 'files' && <UploadPage />}
      {activePage === 'evaluation' && <EvaluationPage />}
      {activePage === 'safety' && <SafetyPage />}
    </AppShell>
  )
}

export default function App() {
  return <AnalysisSessionProvider><AppContent /></AnalysisSessionProvider>
}
