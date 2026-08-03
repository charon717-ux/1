import { render as baseRender, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { AgentWorkspace } from './AgentWorkspace'
import { adaptAnalysisResponse } from '../../adapters/hybridAnalysisAdapter'
import { buildMockAnalysisResponse } from '../../api/mock/hybridAnalysisMock'
import { analyzeHybrid } from '../../api/hybridAnalysis'
import type { FinalStatus } from '../../types/analysis'
import { AnalysisSessionProvider } from '../../state/AnalysisSessionContext'
import { InMemorySessionRepository } from '../../persistence/inMemorySessionRepository'

function render(ui: React.ReactElement) {
  return baseRender(<AnalysisSessionProvider repository={new InMemorySessionRepository()}>{ui}</AnalysisSessionProvider>)
}

vi.mock('../../api/hybridAnalysis')

function mockAnalysis(finalStatus: FinalStatus = 'completed') {
  vi.mocked(analyzeHybrid).mockResolvedValue(
    adaptAnalysisResponse(buildMockAnalysisResponse({ finalStatus })),
  )
}

function completedRequest() {
  return expect.objectContaining({
    requirementIds: ['REQ-2026-001', 'REQ-2026-002'],
    enableSemanticAnalysis: true,
    enablePolicyEvidence: true,
    requireHumanConfirmation: true,
  })
}

afterEach(() => vi.resetAllMocks())

describe('AgentWorkspace — idle state', () => {
  beforeEach(() => mockAnalysis())

  it('renders the workspace header and a welcome message', () => {
    render(<AgentWorkspace />)
    expect(screen.getByRole('heading', { name: '低空需求冲突分析' })).toBeInTheDocument()
    expect(screen.getByText(/我是低空需求分析助手/)).toBeInTheDocument()
  })

  it('shows the mock badge in demo mode', () => {
    render(<AgentWorkspace />)
    expect(screen.getAllByText('模拟数据').length).toBeGreaterThan(0)
  })

  it('shows an empty state in the results panel before analysis', () => {
    render(<AgentWorkspace />)
    expect(screen.getByText('尚未开始分析')).toBeInTheDocument()
  })

  it('fills the scenario textarea from a starter prompt', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    const starters = screen.getAllByRole('button', { name: /…$/ })
    await user.click(starters[0])
    const textarea = screen.getByLabelText('需求场景描述') as HTMLTextAreaElement
    expect(textarea.value).toContain('无人机')
  })
})

describe('AgentWorkspace — conversation flow', () => {
  beforeEach(() => mockAnalysis())

  it('posts a user message and a system status line on submit', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.type(screen.getByLabelText('需求场景描述'), '两项无人机任务空域重叠')
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(await screen.findByText('两项无人机任务空域重叠', { selector: '.chat-message p' })).toBeInTheDocument()
    expect(screen.getByText(/已接收 2 条需求，启动混合冲突分析工作流/)).toBeInTheDocument()
    expect(analyzeHybrid).toHaveBeenCalledWith(completedRequest())
  })

  it('passes explicit requirement IDs through the request', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.type(screen.getByLabelText('需求 ID（可选，留空使用演示 ID）'), 'REQ-AAA, REQ-BBB')
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await waitFor(() =>
      expect(analyzeHybrid).toHaveBeenCalledWith(
        expect.objectContaining({ requirementIds: ['REQ-AAA', 'REQ-BBB'] }),
      ),
    )
  })

  it('disables the composer while a request is in flight', async () => {
    const user = userEvent.setup()
    let resolveAnalysis!: (value: ReturnType<typeof adaptAnalysisResponse>) => void
    vi.mocked(analyzeHybrid).mockImplementation(() => new Promise((resolve) => { resolveAnalysis = resolve }))
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(screen.getByRole('button', { name: '开始混合冲突分析' })).toBeDisabled()
    resolveAnalysis(adaptAnalysisResponse(buildMockAnalysisResponse()))
    await waitFor(() => expect(screen.getByRole('button', { name: '开始混合冲突分析' })).toBeEnabled())
  })
})

describe('AgentWorkspace — completed analysis', () => {
  beforeEach(() => mockAnalysis('completed'))

  it('shows the completed (info) review banner', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(await screen.findByText('分析完成（演示数据）')).toBeInTheDocument()
  })

  it('populates the overview tab with resource usage', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(await screen.findByText('资源消耗')).toBeInTheDocument()
    expect(screen.getByText('Token 总量')).toBeInTheDocument()
    expect(screen.getByText('400')).toBeInTheDocument()
  })

  it('lists conflict relations with type and severity labels', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    await user.click(screen.getByRole('tab', { name: '冲突与依赖' }))
    expect(await screen.findByText('空间冲突')).toBeInTheDocument()
    expect(screen.getByText('高')).toBeInTheDocument()
    expect(screen.getByText(/作业空域在市中心医院上空/)).toBeInTheDocument()
  })

  it('renders dependency edges', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    await user.click(screen.getByRole('tab', { name: '冲突与依赖' }))
    expect(await screen.findByText(/巡检航线划设应先于配送航线/)).toBeInTheDocument()
  })

  it('lists policy evidence with applicability and support status', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    await user.click(screen.getByRole('tab', { name: '政策证据' }))
    expect(await screen.findByText('民用无人驾驶航空器运行安全管理规则')).toBeInTheDocument()
    expect(screen.getByText('适用')).toBeInTheDocument()
    expect(screen.getByText('支持')).toBeInTheDocument()
  })

  it('shows the evidence review summary', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    await user.click(screen.getByRole('tab', { name: '政策证据' }))
    expect(await screen.findByText(/证据复核：通过/)).toBeInTheDocument()
  })

  it('renders execution record traces with node status', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    await user.click(screen.getByRole('tab', { name: '执行记录' }))
    expect(await screen.findByText('deterministic_conflict_engine')).toBeInTheDocument()
    expect(screen.getByText('semantic_conflict_analysis')).toBeInTheDocument()
  })

  it('aggregates requirements with counts on the requirements tab', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    await user.click(screen.getByRole('tab', { name: '需求' }))
    expect(await screen.findByText('REQ-2026-001')).toBeInTheDocument()
    expect(screen.getByText('REQ-2026-002')).toBeInTheDocument()
  })
})

describe('AgentWorkspace — honest status states', () => {
  it('NEEDS_MORE_INFORMATION shows an honest banner and never claims 未发现冲突', async () => {
    mockAnalysis('needs_more_information')
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(await screen.findByText('信息不足，未得出确定性结论')).toBeInTheDocument()
    expect(screen.getByText(/信息不足以判定部分冲突/)).toBeInTheDocument()
    expect(screen.queryByText('未发现冲突')).not.toBeInTheDocument()
  })

  it('NEEDS_MORE_INFORMATION explains why no policy evidence was cited', async () => {
    mockAnalysis('needs_more_information')
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('信息不足，未得出确定性结论')
    await user.click(screen.getByRole('tab', { name: '政策证据' }))
    expect(await screen.findByText(/因证据不足，相关语义判断已回避/)).toBeInTheDocument()
  })

  it('WAITING_FOR_HUMAN shows the pending-confirmation banner', async () => {
    mockAnalysis('waiting_for_human')
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(await screen.findByText('待人工确认', { selector: '.ws-review-banner strong' })).toBeInTheDocument()
  })

  it('FAILED shows an error state with the backend error code', async () => {
    mockAnalysis('failed')
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    expect(await screen.findByText('分析执行失败')).toBeInTheDocument()
    expect(screen.getByText('ENGINE_TIMEOUT')).toBeInTheDocument()
    expect(screen.getByText(/分析执行失败（ENGINE_TIMEOUT）/)).toBeInTheDocument()
  })
})

describe('AgentWorkspace — tab switching', () => {
  beforeEach(() => mockAnalysis('completed'))

  it('switches between result tabs without losing context', async () => {
    const user = userEvent.setup()
    render(<AgentWorkspace />)
    await user.click(screen.getByRole('button', { name: '开始混合冲突分析' }))
    await screen.findByText('分析完成（演示数据）')
    const panel = screen.getByRole('tabpanel')
    await user.click(screen.getByRole('tab', { name: '冲突与依赖' }))
    expect(within(panel).getByText('空间冲突')).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: '概览' }))
    expect(within(panel).getByText('资源消耗')).toBeInTheDocument()
  })
})
