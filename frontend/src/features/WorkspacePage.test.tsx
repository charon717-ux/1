import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { WorkspacePage } from './WorkspacePage'

const traceable = (value: string) => ({
  value,
  provenance: 'user_stated',
  source_ref: null,
  confidence: null,
  confirmed: false,
})

afterEach(() => vi.unstubAllGlobals())

describe('WorkspacePage', () => {
  it('shows the user message immediately while the AI response is pending', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => new Promise(() => undefined)))
    const user = userEvent.setup()
    render(<WorkspacePage />)

    const composer = screen.getByLabelText('场景描述')
    await user.type(composer, '我们希望使用无人机巡查城市道路。')
    await user.click(screen.getByRole('button', { name: '开始需求分析' }))

    expect(screen.getByText('我们希望使用无人机巡查城市道路。', { selector: '.chat-message p' })).toBeInTheDocument()
    expect(composer).toHaveValue('')
    expect(screen.getByRole('status')).toHaveTextContent('AI 正在分析需求')
  })

  it('renders missing optional facts as pending instead of crashing', async () => {
    const fetchMock = vi.fn().mockImplementation(async () =>
      new Response(
        JSON.stringify({
          session_id: '69930635-ffca-45c3-a271-6dc37c5f998a',
          status: 'waiting_for_user',
          question_round: 0,
          max_question_rounds: 5,
          messages: [
            {
              message_id: 'd132a850-0ac4-4833-8841-11b4be202bb4',
              role: 'user',
              content: '希望使用无人机开展汛期巡查。',
              created_at: '2026-07-22T07:04:16Z',
            },
            {
              message_id: 'f2238d64-b5a7-45ad-86e0-7f7576463c1b',
              role: 'assistant',
              content: '我已经记录了汛期巡查需求，接下来想确认执行频率和响应时效。',
              created_at: '2026-07-22T07:04:18Z',
            },
          ],
          draft: {
            id: '4be8ab64-9a10-4a5e-9318-2b4882daf38c',
            title: traceable('汛期巡查需求'),
            department_alias: traceable('应急管理部门'),
            jurisdiction_id: traceable('某市某区'),
            scenario_type: traceable('应急防汛'),
            business_problem: traceable('人工巡查覆盖速度慢'),
            objectives: [],
            task_objects: [],
            area_description: null,
            frequency: null,
            timeliness_requirement: null,
            expected_outputs: [],
            required_capabilities: [],
            required_data: [],
            required_integrations: [],
            stakeholders: [],
            constraints: [],
            assumptions: [],
            missing_information: ['frequency', 'timeliness_requirement'],
            deferred_information: [],
            clarification_questions: [],
            data_classification: 'synthetic',
            processing_status: 'needs_clarification',
            human_review_status: 'pending',
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal(
      'fetch',
      fetchMock,
    )
    const user = userEvent.setup()
    render(<WorkspacePage />)

    await user.clear(screen.getByLabelText('场景描述'))
    await user.type(screen.getByLabelText('场景描述'), '希望使用无人机开展汛期巡查。')
    await user.click(screen.getByRole('button', { name: '开始需求分析' }))

    expect(await screen.findByRole('heading', { name: '汛期巡查需求' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'AI 需求顾问' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '需求档案' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Agent 工作流' })).toBeInTheDocument()
    expect(screen.getByText('需求理解')).toBeInTheDocument()
    expect(screen.getByText('知识检索')).toBeInTheDocument()
    expect(screen.getByText('能力匹配')).toBeInTheDocument()
    expect(screen.getByText('POC 方案')).toBeInTheDocument()
    expect(screen.getByText(/接下来想确认执行频率和响应时效/)).toBeInTheDocument()
    expect(screen.getAllByText('待补充').length).toBeGreaterThanOrEqual(2)

    fetchMock.mockImplementation(() => new Promise(() => undefined))
    const answerComposer = screen.getByLabelText('补充回答')
    await user.type(answerComposer, '这些细节暂时无法确认。')
    await user.click(screen.getByRole('button', { name: '提交补充信息' }))

    expect(answerComposer).toHaveValue('')
    expect(screen.getByText('这些细节暂时无法确认。', { selector: '.chat-message p' })).toBeInTheDocument()
  })
})
