import { useState } from 'react'

import { AppShell, type PageId } from './components/AppShell'
import { EvaluationPage } from './features/EvaluationPage'
import { HomePage } from './features/HomePage'
import { SafetyPage } from './features/SafetyPage'
import { UploadPage } from './features/UploadPage'
import { AgentWorkspace } from './features/AgentWorkspace'
import { WorkspacePage } from './features/WorkspacePage'

export default function App() {
  const [activePage, setActivePage] = useState<PageId>('home')

  return (
    <AppShell activePage={activePage} onNavigate={setActivePage}>
      {activePage === 'home' && <HomePage onStart={() => setActivePage('workspace')} />}
      {activePage === 'workspace' && <WorkspacePage />}
      {activePage === 'agent' && <AgentWorkspace />}
      {activePage === 'files' && <UploadPage />}
      {activePage === 'evaluation' && <EvaluationPage />}
      {activePage === 'safety' && <SafetyPage />}
    </AppShell>
  )
}
