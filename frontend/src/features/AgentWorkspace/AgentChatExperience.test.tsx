import { render as baseRender, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { adaptAnalysisResponse } from '../../adapters/hybridAnalysisAdapter'
import { buildMockAnalysisResponse } from '../../api/mock/hybridAnalysisMock'
import { sendAgentTurn, sendAgentTurnStream, type AgentTurnResult } from '../../api/agentChat'
import { InMemorySessionRepository } from '../../persistence/inMemorySessionRepository'
import { AnalysisSessionProvider } from '../../state/AnalysisSessionContext'
import { AgentWorkspace } from './AgentWorkspace'

vi.mock('../../api/agentChat')

function renderWorkspace() {
  return baseRender(
    <AnalysisSessionProvider repository={new InMemorySessionRepository()}>
      <AgentWorkspace />
    </AnalysisSessionProvider>,
  )
}

function analyzedTurn() {
  return {
    conversationId: 'conv-agent-ui',
    action: 'analyze' as const,
    answer: '已完成第一轮分析，你可以继续追问政策依据或调整任务条件。',
    events: [
      { kind: 'planning' as const, label: '判断任务意图', detail: '识别为新的低空任务。', status: 'completed' as const, toolName: null },
      { kind: 'tool' as const, label: '运行需求工程工作流', detail: '已调用政策检索。', status: 'completed' as const, toolName: 'run_requirement_pipeline' },
      { kind: 'answer' as const, label: '形成可继续追问的答复', detail: null, status: 'completed' as const, toolName: null },
    ],
    citations: [],
    pipeline: {
      pipelineId: 'pip-agent-ui',
      createdAt: new Date().toISOString(),
      requirements: ['分析济南起步区无人机物流方案'],
      draftIds: ['REQ-2026-001', 'REQ-2026-002'],
      sessions: [],
      notes: [],
      analysis: adaptAnalysisResponse(buildMockAnalysisResponse()),
    },
  }
}

function mockTurns(...results: AgentTurnResult[]) {
  vi.mocked(sendAgentTurn).mockReset()
  vi.mocked(sendAgentTurnStream).mockReset()
  for (const result of results) {
    vi.mocked(sendAgentTurn).mockResolvedValueOnce(result)
    vi.mocked(sendAgentTurnStream).mockImplementationOnce(async (request, onEvent, options) => {
      void sendAgentTurn(request, { signal: options?.signal })
      result.events.forEach(onEvent)
      return result
    })
  }
}

afterEach(() => vi.resetAllMocks())

describe('AgentWorkspace — conversation-first Agent experience', () => {
  it('opens directly on a focused Agent conversation instead of a dashboard', async () => {
    renderWorkspace()

    expect(await screen.findByRole('heading', { name: '低空智策 · 济南低空经济多部门协同智能体' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: '向智能体描述任务或继续追问' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '材料与任务' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '证据与处置' })).toBeInTheDocument()
  })

  it('renders auditable planning and tool events inside the Agent reply', async () => {
    mockTurns(analyzedTurn())
    const user = userEvent.setup()
    renderWorkspace()

    await user.type(
      await screen.findByRole('textbox', { name: '向智能体描述任务或继续追问' }),
      '分析济南起步区无人机物流方案',
    )
    await user.click(screen.getByRole('button', { name: '发送' }))

    expect(await screen.findByText('已完成第一轮分析，你可以继续追问政策依据或调整任务条件。')).toBeInTheDocument()
    expect(screen.getByText('判断任务意图')).toBeInTheDocument()
    expect(screen.getByText('运行需求工程工作流')).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '证据与处置' })).toBeInTheDocument()
  })

  it('sends previous turns and the current analysis summary on follow-up', async () => {
    mockTurns(analyzedTurn(), {
        conversationId: 'conv-agent-ui',
        action: 'search_policy',
        answer: '我已继续检索济南政策库，并基于当前任务上下文回答。',
        events: [
          { kind: 'tool', label: '检索政策知识库', detail: '命中 3 条资料。', status: 'completed', toolName: 'search_policy_evidence' },
        ],
        citations: [],
        pipeline: null,
      })
    const user = userEvent.setup()
    renderWorkspace()
    const textbox = await screen.findByRole('textbox', { name: '向智能体描述任务或继续追问' })

    await user.type(textbox, '分析济南起步区无人机物流方案')
    await user.click(screen.getByRole('button', { name: '发送' }))
    await screen.findByText('已完成第一轮分析，你可以继续追问政策依据或调整任务条件。')

    const followUpBox = screen.getByRole('textbox', { name: '向智能体描述任务或继续追问' })
    await user.type(followUpBox, '这个判断有哪些政策依据？')
    await user.click(screen.getByRole('button', { name: '发送' }))

    await waitFor(() => expect(sendAgentTurn).toHaveBeenCalledTimes(2))
    expect(vi.mocked(sendAgentTurn).mock.calls[1][0]).toEqual(expect.objectContaining({
      message: '这个判断有哪些政策依据？',
      analysisSummary: expect.stringContaining('当前分析状态'),
      history: expect.arrayContaining([
        expect.objectContaining({ role: 'user', content: '分析济南起步区无人机物流方案' }),
        expect.objectContaining({ role: 'assistant', content: expect.stringContaining('已完成第一轮分析') }),
      ]),
    }))
  })
})
