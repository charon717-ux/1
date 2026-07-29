import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from './App'

afterEach(() => vi.unstubAllGlobals())

describe('App shell', () => {
  it('shows the full demo navigation and the non-negotiable project boundary', () => {
    render(<App />)

    expect(screen.getByRole('button', { name: '项目首页' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '需求工作台' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '文件入口' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '评测结果' })).toBeInTheDocument()
    expect(
      screen.getAllByText(/不构成真实空域判断、飞行审批、安全保证、采购建议/).length,
    ).toBeGreaterThan(0)
  })

  it('labels evaluation metrics as not evaluated instead of inventing numbers', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: '评测结果' }))

    expect(screen.getByRole('heading', { name: '评测结果' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getAllByText('未评测').length).toBeGreaterThan(0))
    expect(screen.queryByText(/\d+(\.\d+)?%/)).not.toBeInTheDocument()
  })
})
