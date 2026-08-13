import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import App from './App'

afterEach(() => vi.unstubAllGlobals())
beforeEach(() => window.history.replaceState({}, '', '/workspace'))

describe('App shell', () => {
  it('opens directly on the government collaboration workspace', () => {
    render(<App />)

    expect(screen.getByRole('heading', { name: '低空智策 · 济南低空经济多部门协同智能体' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '材料与任务' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Agent 主交互区' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '证据与处置' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: '主要导航' })).not.toBeInTheDocument()
  })

  it('labels evaluation metrics as not evaluated instead of inventing numbers', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: '知识库管理' }))
    await user.click(screen.getByRole('button', { name: '评测结果' }))

    expect(screen.getByRole('heading', { name: '评测结果' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getAllByText('未评测').length).toBeGreaterThan(0))
    expect(screen.queryByText(/\d+(\.\d+)?%/)).not.toBeInTheDocument()
  })

  it('keeps the evidence rail visible in the idle workspace without fake detail cards', () => {
    render(<App />)

    const rail = screen.getByRole('complementary', { name: '证据与处置' })
    expect(rail).toHaveTextContent('完成分析后将在此关联展示风险、政策依据和待确认事项。')
    expect(rail.querySelectorAll('section')).toHaveLength(0)
  })
})
