import { render as baseRender, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { adaptAnalysisResponse } from '../../adapters/hybridAnalysisAdapter'
import { sendAgentTurn, sendAgentTurnStream, type AgentTurnResult } from '../../api/agentChat'
import { buildMockAnalysisResponse } from '../../api/mock/hybridAnalysisMock'
import { InMemorySessionRepository } from '../../persistence/inMemorySessionRepository'
import { AnalysisSessionProvider } from '../../state/AnalysisSessionContext'
import type { FinalStatus } from '../../types/analysis'
import { AgentWorkspace } from './AgentWorkspace'

vi.mock('../../api/agentChat')

function renderWorkspace() {
  return baseRender(
    <AnalysisSessionProvider repository={new InMemorySessionRepository()}>
      <AgentWorkspace />
    </AnalysisSessionProvider>,
  )
}

function turnFor(finalStatus: FinalStatus = 'completed'): AgentTurnResult {
  const analysis = adaptAnalysisResponse(buildMockAnalysisResponse({ finalStatus }))
  return {
    conversationId: 'conv-test',
    action: 'analyze',
    answer: finalStatus === 'needs_more_information'
      ? '信息不足以判定部分冲突，已回避确定性结论。'
      : finalStatus === 'failed'
        ? '分析执行失败（ENGINE_TIMEOUT）。'
        : '分析完成，你可以继续追问。',
    events: [
      { kind: 'planning', label: '判断任务意图', detail: '识别当前任务。', status: 'completed', toolName: null },
      { kind: 'tool', label: '运行需求工程工作流', detail: '调用受控分析工具。', status: 'completed', toolName: 'run_requirement_pipeline' },
    ],
    citations: [],
    pipeline: {
      pipelineId: 'pip-test',
      createdAt: new Date().toISOString(),
      requirements: ['分析两项无人机任务'],
      draftIds: analysis.requirementIds,
      sessions: [],
      analysis,
      notes: [],
    },
  }
}

function mockTurn(result: AgentTurnResult) {
  vi.mocked(sendAgentTurn).mockResolvedValue(result)
  vi.mocked(sendAgentTurnStream).mockImplementation(async (request, onEvent, options) => {
    void sendAgentTurn(request, { signal: options?.signal })
    result.events.forEach(onEvent)
    return result
  })
}

async function submit(user: ReturnType<typeof userEvent.setup>, message = '分析两项无人机任务') {
  await user.type(
    await screen.findByRole('textbox', { name: '向智能体描述任务或继续追问' }),
    message,
  )
  await user.click(screen.getByRole('button', { name: '发送' }))
}

afterEach(() => vi.resetAllMocks())

describe('AgentWorkspace', () => {
  it('starts as a permanent three-column government collaboration workspace', async () => {
    renderWorkspace()
    expect(await screen.findByRole('heading', { name: '低空智策 · 济南低空经济多部门协同智能体' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '材料与任务' })).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: '证据与风险' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Agent 主交互区' })).toBeInTheDocument()
    expect(screen.getByText('完成分析后将在此关联展示风险、政策依据和待确认事项。')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: '历史任务' })).toBeInTheDocument()
    expect(screen.queryByText('当前上下文')).not.toBeInTheDocument()
    expect(screen.queryByText('仅基于已选文件')).not.toBeInTheDocument()
    expect(screen.queryByText('分析模式')).not.toBeInTheDocument()
  })

  it('posts the natural-language turn to the Agent controller', async () => {
    mockTurn(turnFor())
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user, '济南起步区计划开展无人机物流')

    expect((await screen.findAllByText('济南起步区计划开展无人机物流')).length).toBeGreaterThan(0)
    expect(sendAgentTurn).toHaveBeenCalledWith(
      expect.objectContaining({
        message: '济南起步区计划开展无人机物流',
        history: expect.any(Array),
        analysisSummary: null,
      }),
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    )
    expect(await screen.findByText('判断任务意图')).toBeInTheDocument()
  })

  it('disables the composer while a turn is running and supports stopping the wait', async () => {
    const pending = (_request: unknown, options?: { signal?: AbortSignal }) => new Promise<never>((_resolve, reject) => {
      options?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
    })
    vi.mocked(sendAgentTurn).mockImplementation(pending)
    vi.mocked(sendAgentTurnStream).mockImplementation((_request, _onEvent, options) => pending(_request, options))
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)

    expect(screen.getByRole('textbox', { name: '向智能体描述任务或继续追问' })).toBeDisabled()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await user.click(screen.getByRole('button', { name: '停止等待' }))
    expect(await screen.findByText('已停止等待响应')).toBeInTheDocument()
  })

  it('keeps the analysis, evidence and risk panel available after the Agent reply', async () => {
    mockTurn(turnFor())
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)

    expect(await screen.findByRole('complementary', { name: '证据与风险' })).toBeInTheDocument()
    expect(screen.getByText('A. 需求概述')).toBeInTheDocument()
    expect(screen.getByText('B. 风险与冲突')).toBeInTheDocument()
    expect(screen.getByText('C. 下一步建议')).toBeInTheDocument()
    expect(screen.getByText('当前选中风险')).toBeInTheDocument()
  })

  it('does not show a stale information-gap suggestion for a clean completed result', async () => {
    const turn = turnFor()
    if (!turn.pipeline) throw new Error('expected pipeline result')
    turn.pipeline.analysis = {
      ...turn.pipeline.analysis,
      finalStatus: 'completed',
      relations: [],
      issues: [],
      coordinationSuggestions: [{
        suggestionId: 'stale-gap',
        suggestionType: 'supplement_information',
        relatedRelationIds: [],
        suggestedAction: '语义分析因信息或证据不足未能给出结论，请补充相关材料或政策依据后复核。',
        responsibleParties: null,
        evidenceRefs: [],
        requiresHumanConfirmation: false,
        generationSource: 'llm',
      }],
    }
    mockTurn(turn)

    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)

    expect(await screen.findByText('本次未生成新的协调建议。')).toBeInTheDocument()
    expect(screen.queryByText(/信息或证据不足未能给出结论/)).not.toBeInTheDocument()
  })

  it('keeps policy evidence in the right rail and execution events in the central turn', async () => {
    mockTurn(turnFor())
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)
    await screen.findByText('A. 需求概述')
    const central = screen.getByRole('region', { name: 'Agent 主交互区' })
    const evidenceRail = screen.getByRole('complementary', { name: '证据与风险' })
    expect(within(central).getByText('运行需求工程工作流')).toBeInTheDocument()
    expect(within(evidenceRail).getByText('政策依据')).toBeInTheDocument()
    expect(within(evidenceRail).queryByText('执行记录')).not.toBeInTheDocument()
  })

  it('honestly renders insufficient-information results', async () => {
    mockTurn(turnFor('needs_more_information'))
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)

    expect(await screen.findByText('信息不足，未得出确定性结论')).toBeInTheDocument()
    expect(screen.getByText(/信息不足以判定部分冲突/)).toBeInTheDocument()
    expect(screen.queryByText('未发现冲突')).not.toBeInTheDocument()
  })

  it('keeps human review local without overwriting the Agent result', async () => {
    mockTurn(turnFor('waiting_for_human'))
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)
    await screen.findByText('待人工确认', { selector: '.ws-review-banner strong' })

    expect(screen.getByText('本地复核记录，尚未写回后端。')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '确认' }))
    expect(await screen.findByText('本地审核历史')).toBeInTheDocument()
    expect(screen.getByText('待人工确认', { selector: '.ws-review-banner strong' })).toBeInTheDocument()
  })

  it('renders a safe failure state from a failed analysis', async () => {
    mockTurn(turnFor('failed'))
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)

    expect((await screen.findAllByText('分析执行失败')).length).toBeGreaterThan(0)
    expect(screen.getByText('ENGINE_TIMEOUT')).toBeInTheDocument()
  })

  it('keeps previous analysis visible while a follow-up turn is running', async () => {
    const first = turnFor()
    vi.mocked(sendAgentTurn).mockResolvedValueOnce(first).mockImplementationOnce(() => new Promise(() => undefined))
    vi.mocked(sendAgentTurnStream)
      .mockImplementationOnce(async (request, onEvent, options) => {
        void sendAgentTurn(request, { signal: options?.signal })
        first.events.forEach(onEvent)
        return first
      })
      .mockImplementationOnce(() => new Promise(() => undefined))
    const user = userEvent.setup()
    renderWorkspace()
    await submit(user)
    await screen.findByText('A. 需求概述')

    await submit(user, '如果只保留起降点评估，风险会降低吗？')
    await waitFor(() => expect(sendAgentTurnStream).toHaveBeenCalledTimes(2))
    expect(screen.getByText('A. 需求概述')).toBeInTheDocument()
  })
})
