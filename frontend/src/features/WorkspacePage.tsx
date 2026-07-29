import { FormEvent, useEffect, useRef, useState } from 'react'

import { ErrorBanner } from '../components/ErrorBanner'
import { StatusBadge } from '../components/StatusBadge'
import { useDemoWorkspace } from '../hooks/useDemoWorkspace'
import { api } from '../lib/api'
import type { InterviewMessage, ProviderStatusResponse, TraceableValue } from '../types/api'
import { RunPanel } from './RunPanel'

const STARTER_PROMPTS = [
  '汛期河道与积水点巡查',
  '桥梁与道路设施巡检',
  '城市治理问题点位巡查',
]

const FIELD_LABELS: Record<string, string> = {
  scenario_type: '应用场景',
  jurisdiction_id: '任务地区',
  department_alias: '牵头部门',
  business_problem: '业务问题',
  task_objects: '作业对象',
  area_description: '作业范围',
  frequency: '执行频率',
  timeliness_requirement: '响应时效',
  expected_outputs: '交付成果',
  stakeholders: '协同与处置部门',
  constraints: '任务约束',
}

const SCENARIO_LABELS: Record<string, string> = {
  urban_governance_inspection: '城市治理巡查',
  emergency_flood_control: '应急防汛',
  infrastructure_inspection: '基础设施巡检',
}

function optionalValue(value: TraceableValue<string> | null): string {
  return value?.value && value.value !== 'unknown' ? value.value : '待补充'
}

function displayScenario(value: string): string {
  return value === 'unknown' ? '待识别' : (SCENARIO_LABELS[value] ?? value)
}

function Values({ values }: { values: Array<{ value: string }> }) {
  return values.length ? (
    <div className="dossier-tags">
      {values.map((item) => <span key={item.value}>{item.value}</span>)}
    </div>
  ) : <span className="dossier-empty">待补充</span>
}

function Message({ message, pending = false }: { message: InterviewMessage; pending?: boolean }) {
  const isAssistant = message.role === 'assistant'
  return (
    <article className={`chat-message chat-message--${message.role}${pending ? ' chat-message--pending' : ''}`}>
      <span className="chat-message__avatar" aria-hidden="true">{isAssistant ? 'AI' : '你'}</span>
      <div>
        <div className="chat-message__meta">
          <strong>{isAssistant ? '需求顾问' : '需求方'}</strong>
          {pending ? <span>已发送 · 等待 AI</span> : (
            <time dateTime={message.created_at}>
              {new Date(message.created_at).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}
            </time>
          )}
        </div>
        <p>{message.content}</p>
      </div>
    </article>
  )
}

function createPendingMessage(content: string): InterviewMessage {
  return {
    message_id: `pending-${Date.now()}`,
    role: 'user',
    content,
    created_at: new Date().toISOString(),
  }
}

function DossierFact({ label, value }: { label: string; value: string }) {
  const pending = value === '待补充' || value === '待识别'
  return (
    <div className={pending ? 'dossier-fact dossier-fact--pending' : 'dossier-fact'}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}

type WorkflowState = 'ready' | 'active' | 'done' | 'locked'

function AgentWorkflow({
  sessionStatus,
  operation,
  hasEvidence,
  hasRun,
  hasPoc,
}: {
  sessionStatus: string | null
  operation: string | null
  hasEvidence: boolean
  hasRun: boolean
  hasPoc: boolean
}) {
  const understanding: WorkflowState = operation === 'start-interview' || operation === 'answer-interview'
    ? 'active'
    : sessionStatus === 'completed' ? 'done' : sessionStatus ? 'active' : 'ready'
  const retrieval: WorkflowState = operation === 'index-evidence'
    ? 'active'
    : hasEvidence ? 'done' : sessionStatus === 'completed' ? 'ready' : 'locked'
  const matching: WorkflowState = operation === 'run-agents'
    ? 'active'
    : hasRun ? 'done' : hasEvidence ? 'ready' : 'locked'
  const poc: WorkflowState = hasPoc ? 'done' : operation === 'run-agents' ? 'active' : hasEvidence ? 'ready' : 'locked'
  const stages = [
    ['需求理解', understanding, understanding === 'active' ? '正在分析并更新画像' : understanding === 'done' ? '需求已经人工确认' : '等待场景描述'],
    ['知识检索', retrieval, retrieval === 'active' ? '正在加载受控证据' : retrieval === 'done' ? '证据已进入检索范围' : retrieval === 'ready' ? '可以加载演示证据' : '需求确认后启动'],
    ['能力匹配', matching, matching === 'active' ? '正在比较能力与缺口' : matching === 'done' ? '候选能力已形成' : matching === 'ready' ? '等待运行专业 Agent' : '证据准备后启动'],
    ['POC 方案', poc, poc === 'active' ? '正在生成草案' : poc === 'done' ? '草案等待人工复核' : poc === 'ready' ? '与能力分析同步生成' : '能力匹配后生成'],
  ] as const

  return (
    <section className="agent-workflow" role="region" aria-label="Agent 工作流">
      <header><strong>Agent 工作流</strong><span>确定性阶段控制</span></header>
      <ol>
        {stages.map(([label, state, detail], index) => (
          <li key={label} className={`agent-stage agent-stage--${state}`} aria-current={state === 'active' ? 'step' : undefined}>
            <span>{state === 'done' ? '✓' : String(index + 1).padStart(2, '0')}</span>
            <div><strong>{label}</strong><small>{detail}</small></div>
          </li>
        ))}
      </ol>
    </section>
  )
}

export function WorkspacePage() {
  const workspace = useDemoWorkspace()
  const [initialMessage, setInitialMessage] = useState('')
  const [answer, setAnswer] = useState('')
  const [pendingUserMessage, setPendingUserMessage] = useState<InterviewMessage | null>(null)
  const [providerStatus, setProviderStatus] = useState<ProviderStatusResponse | null>(null)
  const feedRef = useRef<HTMLDivElement>(null)
  const busy = workspace.operation !== null
  const session = workspace.session

  useEffect(() => {
    const feed = feedRef.current
    if (feed) feed.scrollTop = feed.scrollHeight
  }, [session?.messages.length, pendingUserMessage, busy])

  useEffect(() => {
    let active = true
    void api.getProviderStatus()
      .then((status) => { if (active) setProviderStatus(status) })
      .catch(() => { /* The interview error path remains independent from status discovery. */ })
    return () => { active = false }
  }, [])

  const submitInitial = async (event: FormEvent) => {
    event.preventDefault()
    const content = initialMessage.trim()
    if (!content || busy) return
    setInitialMessage('')
    setPendingUserMessage(createPendingMessage(content))
    const succeeded = await workspace.startInterview(content)
    setPendingUserMessage(null)
    if (!succeeded) setInitialMessage(content)
  }

  const submitAnswer = async (event: FormEvent) => {
    event.preventDefault()
    const content = answer.trim()
    if (!content || busy) return
    setAnswer('')
    setPendingUserMessage(createPendingMessage(content))
    const succeeded = await workspace.answerInterview(content)
    setPendingUserMessage(null)
    if (!succeeded) setAnswer(content)
  }

  const draft = session?.draft
  const deferredInformation = new Set(draft?.deferred_information ?? [])
  const coreValues = draft ? [
    draft.scenario_type.value,
    draft.jurisdiction_id.value,
    draft.department_alias.value,
    draft.frequency?.value,
    draft.timeliness_requirement?.value,
  ] : []
  const completedCore = coreValues.filter((value) => value && value !== 'unknown').length
  const progress = Math.round((completedCore / 5) * 100)

  return (
    <div className="page page--workspace">
      <header className="workspace-topbar">
        <div className="agent-profile">
          <span className="agent-profile__avatar" aria-hidden="true">低</span>
          <div>
            <p className="eyebrow">REQUIREMENT COPILOT</p>
            <h1>AI 需求顾问</h1>
            <span>通过对话澄清场景，右侧同步形成可追溯需求档案</span>
          </div>
        </div>
        <div className="model-connection">
          <span aria-hidden="true" />
          {providerStatus?.llm?.model
            ? `${providerStatus.runtime_mode === 'real' ? '真实模型' : '离线模型'} · ${providerStatus.llm.model}`
            : '受控 AI 需求访谈'}
        </div>
      </header>

      {workspace.error && <ErrorBanner error={workspace.error} onClose={workspace.clearError} />}

      <AgentWorkflow
        sessionStatus={session?.status ?? null}
        operation={workspace.operation}
        hasEvidence={Boolean(workspace.evidenceIndex)}
        hasRun={Boolean(workspace.run)}
        hasPoc={Boolean(workspace.run?.poc_draft)}
      />

      <div className="copilot-layout">
        <section className="conversation-console" aria-label="需求访谈对话">
          <header className="conversation-toolbar">
            <div>
              <strong>{session ? '需求澄清会话' : '新建需求会话'}</strong>
              <span>{session ? `第 ${session.question_round + 1} 轮，共 ${session.max_question_rounds} 轮上限` : '公开或匿名化合成信息'}</span>
            </div>
            {session ? <StatusBadge status={session.status} /> : <span className="status status--neutral">等待描述</span>}
          </header>

          <div className="chat-feed" ref={feedRef} aria-live="polite">
            <article className="chat-message chat-message--assistant chat-message--welcome">
              <span className="chat-message__avatar" aria-hidden="true">AI</span>
              <div>
                <div className="chat-message__meta"><strong>需求顾问</strong><span>会话开始</span></div>
                <p>你好，我会和你一起梳理低空应用需求。请先描述业务问题、使用部门和期望解决的场景；不确定的信息可以直接说“待确认”。</p>
              </div>
            </article>

            {!session && !pendingUserMessage && (
              <div className="starter-prompts" aria-label="场景示例">
                <span>可以从这些场景开始</span>
                <div>
                  {STARTER_PROMPTS.map((prompt) => (
                    <button type="button" key={prompt} onClick={() => setInitialMessage(`我们希望开展${prompt}。`)}>
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {session?.messages.map((message) => <Message key={message.message_id} message={message} />)}
            {pendingUserMessage && <Message message={pendingUserMessage} pending />}

            {busy && (
              <div className="assistant-thinking" role="status">
                <span /><span /><span />
                AI 正在分析需求并组织下一步追问
              </div>
            )}
          </div>

          {!session && (
            <form className="chat-composer" onSubmit={submitInitial}>
              <label htmlFor="initial-message">场景描述</label>
              <textarea
                id="initial-message"
                value={initialMessage}
                maxLength={4000}
                rows={4}
                placeholder="例如：某区应急管理部门希望在汛期使用无人机巡查河道和易积水点……"
                onChange={(event) => setInitialMessage(event.target.value)}
              />
              <footer>
                <small>{initialMessage.length} / 4000 · 请勿填写真实敏感信息</small>
                <button className="button button--primary" disabled={busy || !initialMessage.trim()}>
                  开始需求分析 <span aria-hidden="true">↗</span>
                </button>
              </footer>
            </form>
          )}

          {session?.status === 'waiting_for_user' && (
            <form className="chat-composer" onSubmit={submitAnswer}>
              <label htmlFor="answer">补充回答</label>
              <textarea
                id="answer"
                value={answer}
                maxLength={4000}
                rows={3}
                placeholder="直接回答顾问的问题，也可以说明哪些信息暂时无法确认……"
                onChange={(event) => setAnswer(event.target.value)}
              />
              <footer>
                <small>{answer.length} / 4000 · 每轮最多追问 3 项</small>
                <button className="button button--primary" disabled={busy || !answer.trim()}>
                  提交补充信息 <span aria-hidden="true">↗</span>
                </button>
              </footer>
            </form>
          )}

          {session?.status === 'ready_for_review' && (
            <div className="conversation-gate">
              <div>
                <strong>{deferredInformation.size ? '暂无法确认的信息已转入人工复核' : '需求信息已达到当前模板要求'}</strong>
                <span>请在右侧核对需求档案，再执行人工确认。</span>
              </div>
              <button type="button" className="button button--primary" disabled={busy} onClick={() => void workspace.confirmRequirement()}>
                人工确认需求草稿
              </button>
            </div>
          )}

          {session?.status === 'question_limit_reached' && (
            <div className="conversation-gate conversation-gate--warning">
              <div><strong>自动追问已达到轮次上限</strong><span>请由人工编辑缺失字段后再继续。</span></div>
            </div>
          )}
        </section>

        <aside className="requirement-dossier" aria-label="实时需求档案">
          <header className="dossier-header">
            <div><p className="eyebrow">LIVE REQUIREMENT</p><h2>需求档案</h2></div>
            <span>{session ? `${completedCore}/5 核心项` : '等待对话'}</span>
          </header>

          {!draft ? (
            <div className="dossier-placeholder">
              <span aria-hidden="true">◎</span>
              <strong>对话开始后自动整理</strong>
              <p>部门、地区、场景、频率和时效会随着交流实时更新，未确认信息不会被模型补造。</p>
            </div>
          ) : (
            <>
              <div className="dossier-progress" aria-label={`核心信息完成度 ${progress}%`}>
                <div><span>核心信息完成度</span><strong>{progress}%</strong></div>
                <span><i style={{ width: `${progress}%` }} /></span>
              </div>

              <section className="dossier-title">
                <span>当前需求</span>
                <h3>{draft.title.value}</h3>
                <StatusBadge status={session.status} />
              </section>

              <dl className="dossier-facts">
                <DossierFact label="应用场景" value={displayScenario(draft.scenario_type.value)} />
                <DossierFact label="任务地区" value={optionalValue(draft.jurisdiction_id)} />
                <DossierFact label="牵头部门" value={optionalValue(draft.department_alias)} />
                <DossierFact label="执行频率" value={optionalValue(draft.frequency)} />
                <DossierFact label="响应时效" value={optionalValue(draft.timeliness_requirement)} />
              </dl>

              <section className="dossier-section"><h3>作业对象</h3><Values values={draft.task_objects} /></section>
              <section className="dossier-section"><h3>所需能力</h3><Values values={draft.required_capabilities} /></section>
              <section className="dossier-section"><h3>预期交付</h3><Values values={draft.expected_outputs} /></section>

              {draft.missing_information.length > 0 && (
                <section className="dossier-missing">
                  <div><strong>还需确认</strong><span>{draft.missing_information.length} 项</span></div>
                  <ul>{draft.missing_information.map((field) => (
                    <li key={field}>
                      {FIELD_LABELS[field] ?? field}
                      {deferredInformation.has(field) ? '（待人工确认）' : ''}
                    </li>
                  ))}</ul>
                </section>
              )}

              {session.status === 'completed' && (
                <div className="workflow-actions">
                  <div className="notice notice--success">需求已经人工确认，可以进入证据与 Agent 分析。</div>
                  <button type="button" className="button button--secondary" disabled={busy || !!workspace.evidenceIndex} onClick={() => void workspace.indexDemoEvidence()}>
                    {workspace.evidenceIndex ? `演示证据已入库（${workspace.evidenceIndex.chunk_count} 段）` : '加载合成演示证据'}
                  </button>
                  <button type="button" className="button button--primary" disabled={busy} onClick={() => void workspace.runAgents()}>
                    运行三个专业 Agent
                  </button>
                </div>
              )}
            </>
          )}
        </aside>
      </div>

      {workspace.run && <RunPanel run={workspace.run} busy={busy} onConfirm={(approved) => void workspace.confirmRun(approved)} />}
    </div>
  )
}
