import type { ReactNode } from 'react'

import { BoundaryNotice } from './BoundaryNotice'

export type PageId = 'home' | 'workspace' | 'files' | 'evaluation' | 'safety'

const NAVIGATION: Array<{ id: PageId; label: string; eyebrow: string }> = [
  { id: 'home', label: '项目首页', eyebrow: '01' },
  { id: 'workspace', label: '智能体对话', eyebrow: '02' },
  { id: 'files', label: '文件入口', eyebrow: '04' },
  { id: 'evaluation', label: '评测结果', eyebrow: '05' },
  { id: 'safety', label: '安全边界', eyebrow: '06' },
]

export function AppShell({
  activePage,
  onNavigate,
  children,
}: {
  activePage: PageId
  onNavigate: (page: PageId) => void
  children: ReactNode
}) {
  if (activePage === 'workspace') {
    return <div className="app-shell app-shell--workspace"><main className="workspace-main">{children}</main></div>
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">低</span>
          <div>
            <strong>低空智策 Agent</strong>
            <small>对话式需求工程智能体</small>
          </div>
        </div>
        <nav aria-label="主要导航">
          {NAVIGATION.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-label={item.label}
              className={activePage === item.id ? 'nav-item nav-item--active' : 'nav-item'}
              aria-current={activePage === item.id ? 'page' : undefined}
              onClick={() => onNavigate(item.id)}
            >
              <span>{item.eyebrow}</span>
              {item.label}
            </button>
          ))}
        </nav>
        <BoundaryNotice compact />
      </aside>
      <main className="main-content">{children}</main>
    </div>
  )
}
