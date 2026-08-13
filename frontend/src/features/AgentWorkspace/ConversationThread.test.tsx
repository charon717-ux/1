import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { adaptAnalysisResponse } from '../../adapters/hybridAnalysisAdapter'
import { buildMockAnalysisResponse } from '../../api/mock/hybridAnalysisMock'
import { ConversationThread } from './ConversationThread'

describe('ConversationThread', () => {
  it('renders a live Agent turn as one task container with stages derived from real events', () => {
    render(
      <ConversationThread
        messages={[{ id: 'user-1', kind: 'user', content: '分析低空物流任务', timestamp: new Date().toISOString() }]}
        liveEvents={[{ kind: 'tool', label: '运行需求工程工作流', detail: '结构化抽取与政策证据。', status: 'running', toolName: 'run_requirement_pipeline' }]}
      />,
    )

    expect(screen.getByLabelText('Agent 正在执行')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: '本轮任务阶段' })).toHaveTextContent('需求工程分析')
    expect(screen.getByText('运行需求工程工作流')).toBeInTheDocument()
    expect(screen.getByText('正在基于当前任务推进受控分析…')).toBeInTheDocument()
    expect(screen.queryByText('政策检索')).not.toBeInTheDocument()
    expect(screen.queryByText('冲突检测')).not.toBeInTheDocument()
  })

  it('does not invent fixed stages for a policy-only follow-up', () => {
    render(
      <ConversationThread
        messages={[{
          id: 'assistant-1',
          kind: 'assistant',
          content: '已根据当前风险检索相关政策。',
          timestamp: new Date().toISOString(),
          action: 'search_policy',
          events: [
            { kind: 'tool', label: '检索政策知识库', detail: '命中 3 条资料。', status: 'completed', toolName: 'search_policy_evidence' },
            { kind: 'answer', label: '结合政策证据形成答复', detail: null, status: 'completed', toolName: null },
          ],
        }]}
      />,
    )

    const stages = screen.getByRole('list', { name: '本轮任务阶段' })
    expect(stages).toHaveTextContent('政策检索')
    expect(stages).toHaveTextContent('结果生成')
    expect(stages).not.toHaveTextContent('需求工程分析')
    expect(stages).not.toHaveTextContent('结构化分析')
  })

  it('preserves natural-answer paragraphs and replaces requirement IDs with display names', () => {
    render(
      <ConversationThread
        messages={[{
          id: 'assistant-2',
          kind: 'assistant',
          content: '需求 11111111-1111-1111-1111-111111111111 还缺少运行时间。\n\n这会影响时段重叠判断。',
          timestamp: new Date().toISOString(),
          requirementLabels: { '11111111-1111-1111-1111-111111111111': '无人机物流配送' },
        }]}
      />,
    )

    const answer = screen.getByLabelText('Agent 自然语言回答')
    expect(answer.querySelectorAll('p')).toHaveLength(2)
    expect(answer).toHaveTextContent('无人机物流配送还缺少运行时间。')
    expect(answer).not.toHaveTextContent('11111111-1111-1111-1111-111111111111')
  })

  it('uses original-input label order when analysis ids arrive reversed', () => {
    const base = buildMockAnalysisResponse()
    const [policeId, logisticsId] = base.requirement_ids
    const analysis = adaptAnalysisResponse({
      ...base,
      analysis_id: 'analysis-original-order',
      requirement_ids: [logisticsId, policeId],
    })
    render(
      <ConversationThread
        analysis={analysis}
        messages={[{
          id: 'assistant-order',
          kind: 'assistant',
          content: '分析完成。',
          timestamp: new Date().toISOString(),
          analysisId: 'analysis-original-order',
          requirementLabels: {
            [policeId]: '公安部门无人机巡查任务',
            [logisticsId]: '物流部门无人机配送任务',
          },
        }]}
      />,
    )

    expect(screen.getByText('公安部门无人机巡查任务、物流部门无人机配送任务')).toBeInTheDocument()
  })
})
